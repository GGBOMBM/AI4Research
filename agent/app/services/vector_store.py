from __future__ import annotations

import asyncio
import logging
from typing import Any

from pymilvus import DataType, MilvusClient

from ..config import Settings
from ..errors import VectorStoreError

logger = logging.getLogger(__name__)


class VectorStore:
    """Milvus paper-chunk index with a mandatory user_id partition and task filter."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.collection = settings.milvus_collection
        self.client = MilvusClient(uri=settings.milvus_uri)
        self._ensured = False
        self._lock = asyncio.Lock()

    async def ensure_collection(self) -> None:
        if self._ensured:
            return
        async with self._lock:
            if self._ensured:
                return
            try:
                await asyncio.to_thread(self._ensure_collection_sync)
                self._ensured = True
            except VectorStoreError:
                raise
            except Exception as exc:
                logger.warning("Milvus collection initialization failed: %s", exc.__class__.__name__)
                raise VectorStoreError() from exc

    def _ensure_collection_sync(self) -> None:
        if not self.client.has_collection(self.collection):
            schema = self.client.create_schema(auto_id=False, enable_dynamic_field=False)
            schema.add_field("chunk_id", DataType.VARCHAR, is_primary=True, max_length=64)
            schema.add_field(
                "embedding",
                DataType.FLOAT_VECTOR,
                dim=self.settings.embedding_dim,
            )
            schema.add_field("user_id", DataType.INT64, is_partition_key=True)
            schema.add_field("task_id", DataType.VARCHAR, max_length=64)
            schema.add_field("paper_id", DataType.VARCHAR, max_length=128)
            schema.add_field("paper_index", DataType.INT32)
            schema.add_field("title", DataType.VARCHAR, max_length=1024)
            schema.add_field("section", DataType.VARCHAR, max_length=64)
            schema.add_field("chunk_index", DataType.INT32)
            schema.add_field("year", DataType.INT32)
            schema.add_field("doi", DataType.VARCHAR, max_length=256)
            schema.add_field("source", DataType.VARCHAR, max_length=32)
            schema.add_field("text", DataType.VARCHAR, max_length=8192)

            index_params = self.client.prepare_index_params()
            index_params.add_index(
                field_name="embedding",
                index_type="AUTOINDEX",
                metric_type="COSINE",
            )
            self.client.create_collection(
                collection_name=self.collection,
                schema=schema,
                index_params=index_params,
                consistency_level="Strong",
            )
            logger.info("Created Milvus collection %s (dim=%s)", self.collection, self.settings.embedding_dim)

        self.client.load_collection(collection_name=self.collection)

    async def replace_task_chunks(self, user_id: int, task_id: str, rows: list[dict[str, Any]]) -> None:
        await self.ensure_collection()
        try:
            await asyncio.to_thread(self._replace_task_chunks_sync, user_id, task_id, rows)
        except VectorStoreError:
            raise
        except Exception as exc:
            logger.warning("Milvus upsert failed: %s", exc.__class__.__name__)
            raise VectorStoreError() from exc

    def _replace_task_chunks_sync(self, user_id: int, task_id: str, rows: list[dict[str, Any]]) -> None:
        filter_expr = f'user_id == {int(user_id)} and task_id == "{task_id}"'
        self.client.delete(collection_name=self.collection, filter=filter_expr)
        if rows:
            self.client.upsert(collection_name=self.collection, data=rows)
            self.client.flush(collection_name=self.collection)

    async def search(
        self,
        user_id: int,
        task_id: str,
        query_vector: list[float],
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        await self.ensure_collection()
        try:
            return await asyncio.to_thread(self._search_sync, user_id, task_id, query_vector, limit)
        except VectorStoreError:
            raise
        except Exception as exc:
            logger.warning("Milvus search failed: %s", exc.__class__.__name__)
            raise VectorStoreError() from exc

    def _search_sync(self, user_id: int, task_id: str, query_vector: list[float], limit: int) -> list[dict[str, Any]]:
        filter_expr = f'user_id == {int(user_id)} and task_id == "{task_id}"'
        output_fields = [
            "chunk_id",
            "paper_id",
            "paper_index",
            "title",
            "section",
            "chunk_index",
            "year",
            "doi",
            "source",
            "text",
        ]
        results = self.client.search(
            collection_name=self.collection,
            data=[query_vector],
            anns_field="embedding",
            limit=max(1, limit),
            filter=filter_expr,
            output_fields=output_fields,
            search_params={"metric_type": "COSINE", "params": {}},
        )
        hits: list[dict[str, Any]] = []
        for group in results or []:
            for hit in group or []:
                if not isinstance(hit, dict):
                    continue
                entity = hit.get("entity") if isinstance(hit.get("entity"), dict) else hit
                score = hit.get("distance", hit.get("score", 0.0))
                hits.append(
                    {
                        "chunk_id": entity.get("chunk_id"),
                        "paper_id": entity.get("paper_id"),
                        "paper_index": int(entity.get("paper_index") or 0),
                        "title": entity.get("title") or "",
                        "section": entity.get("section") or "abstract",
                        "chunk_index": int(entity.get("chunk_index") or 0),
                        "year": int(entity.get("year") or 0),
                        "doi": entity.get("doi"),
                        "source": entity.get("source"),
                        "text": entity.get("text") or "",
                        "score": float(score) if isinstance(score, (int, float)) else 0.0,
                    }
                )
        hits.sort(key=lambda item: item["score"], reverse=True)
        return hits
