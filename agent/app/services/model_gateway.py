from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any

import httpx

from ..config import Settings
from ..errors import ModelError

logger = logging.getLogger(__name__)


@dataclass
class ChatResult:
    content: str
    usage: dict[str, Any]
    finish_reason: str | None
    model: str


@dataclass
class RerankItem:
    index: int
    score: float


@dataclass
class EmbeddingResult:
    vectors: list[list[float]]
    usage: dict[str, Any]
    model: str


@dataclass
class RerankResult:
    items: list[RerankItem]
    usage: dict[str, Any]
    model: str


class _ProviderError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"provider returned HTTP {status_code}")
        self.status_code = status_code


def _merge_usage(target: dict[str, Any], source: dict[str, Any] | None) -> None:
    if not isinstance(source, dict):
        return
    for key, value in source.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            target[key] = int(target.get(key, 0)) + int(value)
        elif key not in target:
            target[key] = value


class ModelGateway:
    """OpenAI-compatible chat/embedding + BGE rerank gateway."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        if not settings.llm_base_url or not settings.llm_api_key or not settings.llm_chat_model:
            raise ValueError("LLM_BASE_URL / LLM_API_KEY / LLM_CHAT_MODEL must be configured")
        if not settings.embedding_base_url or not settings.embedding_api_key or not settings.embedding_model:
            raise ValueError("EMBEDDING_BASE_URL / EMBEDDING_API_KEY / EMBEDDING_MODEL must be configured")
        if settings.embedding_dim <= 0:
            raise ValueError("EMBEDDING_DIM must be positive")

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        max_tokens: int = 1500,
        temperature: float = 0.2,
        stream: bool = False,
    ) -> ChatResult:
        if stream:
            return await self._chat_stream(
                messages,
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                retries=self.settings.llm_chat_http_retries,
            )
        return await self._chat_non_stream(
            messages,
            base_url=self.settings.llm_base_url,
            api_key=self.settings.llm_api_key,
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=self.settings.chat_timeout_seconds,
        )

    async def review_chat(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
        temperature: float = 0.0,
    ) -> ChatResult:
        """Call the optional independent reviewer/verifier model."""
        if max_tokens is None:
            max_tokens = self.settings.reviewer_llm_max_tokens
        return await self._chat_non_stream(
            messages,
            base_url=self.settings.reviewer_llm_base_url,
            api_key=self.settings.reviewer_llm_api_key,
            model=self.settings.reviewer_llm_model,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=self.settings.reviewer_llm_timeout_seconds,
        )

    async def fast_review_chat(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
        temperature: float = 0.0,
    ) -> ChatResult:
        """Call the non-reasoning fast reviewer tier."""
        if max_tokens is None:
            max_tokens = self.settings.fast_reviewer_llm_max_tokens
        return await self._chat_non_stream(
            messages,
            base_url=self.settings.fast_reviewer_llm_base_url,
            api_key=self.settings.fast_reviewer_llm_api_key,
            model=self.settings.fast_reviewer_llm_model,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=self.settings.fast_reviewer_llm_timeout_seconds,
        )

    async def _chat_non_stream(
        self,
        messages: list[dict[str, str]],
        *,
        base_url: str,
        api_key: str,
        model: str,
        max_tokens: int,
        temperature: float,
        timeout: float,
    ) -> ChatResult:
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        try:
            body = await self._post_json(
                f"{base_url}/chat/completions",
                api_key,
                payload,
                timeout,
                retries=self.settings.llm_chat_http_retries,
            )
        except _ProviderError as exc:
            logger.warning("Chat provider HTTP failure status=%s model=%s", exc.status_code, model)
            raise ModelError() from exc

        choices = body.get("choices") if isinstance(body, dict) else None
        if not choices:
            raise ModelError()
        first = choices[0] or {}
        message = first.get("message") or {}
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        if not isinstance(content, str) or not content.strip():
            raise ModelError()
        return ChatResult(
            content=content,
            usage=body.get("usage") or {},
            finish_reason=first.get("finish_reason"),
            model=model,
        )

    async def _chat_stream(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        max_tokens: int,
        temperature: float,
        retries: int = 2,
    ) -> ChatResult:
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(float(self.settings.chat_timeout_seconds), connect=15.0),
                ) as client:
                    async with client.stream(
                        "POST",
                        f"{self.settings.llm_base_url}/chat/completions",
                        headers=headers,
                        json=payload,
                    ) as response:
                        if response.status_code != 200:
                            await response.aread()
                            last_error = _ProviderError(response.status_code)
                            if (
                                response.status_code in {408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524}
                                and attempt < retries
                            ):
                                await asyncio.sleep(1.5 * (2 ** attempt))
                                continue
                            logger.warning(
                                "Streaming chat provider HTTP failure status=%s model=%s",
                                response.status_code,
                                model,
                            )
                            raise ModelError() from last_error

                        content_parts: list[str] = []
                        usage: dict[str, Any] = {}
                        finish_reason: str | None = None
                        async for line in response.aiter_lines():
                            if not line or not line.startswith("data:"):
                                continue
                            data_text = line[5:].strip()
                            if data_text == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data_text)
                            except json.JSONDecodeError:
                                continue
                            if not isinstance(chunk, dict):
                                continue
                            chunk_usage = chunk.get("usage")
                            if isinstance(chunk_usage, dict) and chunk_usage:
                                usage = chunk_usage
                            for choice in chunk.get("choices") or []:
                                if not isinstance(choice, dict):
                                    continue
                                delta = choice.get("delta") or {}
                                content = delta.get("content") if isinstance(delta, dict) else None
                                if isinstance(content, list):
                                    content = "".join(
                                        part.get("text", "") for part in content if isinstance(part, dict)
                                    )
                                if isinstance(content, str):
                                    content_parts.append(content)
                                if choice.get("finish_reason"):
                                    finish_reason = str(choice["finish_reason"])

                        content = "".join(content_parts)
                        if not content.strip():
                            raise ModelError()
                        return ChatResult(
                            content=content,
                            usage=usage,
                            finish_reason=finish_reason,
                            model=model,
                        )
            except ModelError:
                raise
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt < retries:
                    await asyncio.sleep(1.5 * (2 ** attempt))
                    continue
                logger.warning(
                    "Streaming chat transport failure model=%s error=%s",
                    model,
                    exc.__class__.__name__,
                )
                raise ModelError() from exc
        raise ModelError() from last_error

    async def embed(self, texts: list[str]) -> list[list[float]]:
        result = await self.embed_with_usage(texts)
        return result.vectors

    async def embed_with_usage(self, texts: list[str]) -> EmbeddingResult:
        model = self.settings.embedding_model
        if not texts:
            return EmbeddingResult([], {}, model)
        vectors: list[list[float]] = []
        usage: dict[str, Any] = {}
        for start in range(0, len(texts), 16):
            batch = texts[start:start + 16]
            try:
                batch_vectors, batch_usage = await self._embed_batch(batch)
            except _ProviderError as exc:
                if exc.status_code == 400 and len(batch) > 1:
                    logger.warning("Embedding batch failed with 400; retrying one by one")
                    batch_vectors = []
                    batch_usage = {}
                    for item in batch:
                        one_vectors, one_usage = await self._embed_batch([item])
                        batch_vectors.extend(one_vectors)
                        _merge_usage(batch_usage, one_usage)
                else:
                    logger.warning("Embedding provider HTTP failure status=%s", exc.status_code)
                    raise ModelError() from exc
            vectors.extend(batch_vectors)
            _merge_usage(usage, batch_usage)
        return EmbeddingResult(vectors, usage, model)

    async def embed_one(self, text: str) -> list[float]:
        result = await self.embed_with_usage([text])
        if not result.vectors:
            raise ModelError()
        return result.vectors[0]

    async def embed_one_with_usage(self, text: str) -> EmbeddingResult:
        result = await self.embed_with_usage([text])
        if not result.vectors:
            raise ModelError()
        return EmbeddingResult([result.vectors[0]], result.usage, result.model)

    async def _embed_batch(self, texts: list[str]) -> tuple[list[list[float]], dict[str, Any]]:
        payload = {
            "model": self.settings.embedding_model,
            "input": texts,
        }
        body = await self._post_json(
            f"{self.settings.embedding_base_url}/embeddings",
            self.settings.embedding_api_key,
            payload,
            self.settings.embedding_timeout_seconds,
        )
        items = body.get("data") if isinstance(body, dict) else None
        if not isinstance(items, list) or len(items) != len(texts):
            raise ModelError()
        ordered = sorted(items, key=lambda item: item.get("index", 0))
        vectors: list[list[float]] = []
        for item in ordered:
            vector = item.get("embedding") if isinstance(item, dict) else None
            if not isinstance(vector, list):
                raise ModelError()
            if len(vector) != self.settings.embedding_dim:
                logger.error(
                    "Embedding dimension mismatch: expected={}, got={}",
                    self.settings.embedding_dim,
                    len(vector),
                )
                raise ModelError("Embedding 维度与 Milvus collection 不一致，请联系管理员")
            vectors.append(vector)
        usage = body.get("usage") if isinstance(body, dict) else None
        return vectors, usage if isinstance(usage, dict) else {}

    async def rerank(self, query: str, documents: list[str], top_n: int) -> list[RerankItem]:
        result = await self.rerank_with_usage(query, documents, top_n)
        return result.items

    async def rerank_with_usage(
        self,
        query: str,
        documents: list[str],
        top_n: int,
    ) -> RerankResult:
        if not documents:
            return RerankResult([], {}, self.settings.rerank_model)
        if not self.settings.rerank_base_url or not self.settings.rerank_api_key or not self.settings.rerank_model:
            raise ModelError("Rerank 服务未配置")
        count = min(max(1, top_n), len(documents))
        payload = {
            "model": self.settings.rerank_model,
            "query": query,
            "documents": [doc[:8000] for doc in documents],
            "top_n": count,
        }
        try:
            body = await self._post_json(
                f"{self.settings.rerank_base_url}/rerank",
                self.settings.rerank_api_key,
                payload,
                self.settings.rerank_timeout_seconds,
            )
        except _ProviderError as exc:
            logger.warning("Rerank provider HTTP failure status=%s", exc.status_code)
            raise ModelError() from exc

        raw = None
        if isinstance(body, dict):
            for key in ("results", "data", "rerank_results"):
                if isinstance(body.get(key), list):
                    raw = body[key]
                    break
        if not isinstance(raw, list):
            raise ModelError()
        items: list[RerankItem] = []
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            index = entry.get("index")
            score = entry.get("relevance_score", entry.get("score"))
            if isinstance(index, int) and isinstance(score, (int, float)):
                items.append(RerankItem(index=index, score=float(score)))
        items.sort(key=lambda item: item.score, reverse=True)
        usage = body.get("usage") if isinstance(body, dict) else None
        if not isinstance(usage, dict) or not usage:
            # SiliconFlow's rerank endpoint reports tokens under meta.tokens.
            meta = body.get("meta") if isinstance(body, dict) else None
            tokens = meta.get("tokens") if isinstance(meta, dict) else None
            if isinstance(tokens, dict):
                prompt = int(tokens.get("input_tokens") or 0)
                completion = int(tokens.get("output_tokens") or 0)
                usage = {
                    "prompt_tokens": prompt,
                    "completion_tokens": completion,
                    "total_tokens": prompt + completion,
                }
        return RerankResult(
            items[:count],
            usage if isinstance(usage, dict) else {},
            self.settings.rerank_model,
        )

    async def _post_json(
        self,
        url: str,
        api_key: str,
        payload: dict[str, Any],
        timeout_seconds: int,
        retries: int = 2,
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(float(timeout_seconds), connect=15.0),
                ) as client:
                    response = await client.post(url, headers=headers, json=payload)
                if response.status_code == 200:
                    data = response.json()
                    if isinstance(data, dict):
                        return data
                    raise _ProviderError(422)
                last_error = _ProviderError(response.status_code)
                if response.status_code in {408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524} and attempt < retries:
                    await asyncio.sleep(1.5 * (2 ** attempt))
                    continue
                raise last_error
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt < retries:
                    await asyncio.sleep(1.5 * (2 ** attempt))
                    continue
                raise _ProviderError(503) from exc
        raise _ProviderError(503) from last_error
