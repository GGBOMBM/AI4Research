from __future__ import annotations

from dataclasses import dataclass

from ..config import Settings
from .artifact_store import ArtifactStore
from .model_gateway import ModelGateway
from .pdf_text import PdfTextService
from .search import SearchService
from .vector_store import VectorStore


@dataclass
class AgentContext:
    settings: Settings
    model: ModelGateway
    search: SearchService
    vectors: VectorStore
    artifacts: ArtifactStore
    pdf: PdfTextService
    model_configured: bool = True

    @classmethod
    def create(cls, settings: Settings) -> "AgentContext":
        return cls(
            settings=settings,
            model=ModelGateway(settings),
            search=SearchService(settings),
            vectors=VectorStore(settings),
            artifacts=ArtifactStore(settings),
            pdf=PdfTextService(settings),
        )
