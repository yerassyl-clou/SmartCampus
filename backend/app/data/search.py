"""Owner-scoped source retrieval through the accepted PostgreSQL RPC."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import List, Optional
from uuid import UUID

from .rpc import RpcClient, call_rpc


@dataclass(frozen=True)
class ContextChunk:
    chunk_id: UUID
    document_id: UUID
    course_id: UUID
    document_title: str
    locator: str
    excerpt: str
    rank: float


class SearchRepository:
    MAX_QUERY_CHARACTERS = 600
    MAX_CONTEXT_CHUNKS = 4

    def __init__(self, client: RpcClient):
        self._client = client

    def read_context(
        self,
        course_id: UUID,
        query: str,
        limit: int = MAX_CONTEXT_CHUNKS,
    ) -> List[ContextChunk]:
        normalized_query = unicodedata.normalize("NFKC", query).strip()
        if not normalized_query or len(normalized_query) > self.MAX_QUERY_CHARACTERS:
            return []
        if not 1 <= limit <= self.MAX_CONTEXT_CHUNKS:
            raise ValueError("invalid_context_limit")
        rows = call_rpc(
            self._client,
            "read_context",
            {
                "p_course_id": str(course_id),
                "p_query": normalized_query,
                "p_limit": limit,
            },
        )
        return [
            ContextChunk(
                chunk_id=UUID(row["chunk_id"]),
                document_id=UUID(row["document_id"]),
                course_id=UUID(row["course_id"]),
                document_title=row["document_title"],
                locator=row["locator"],
                excerpt=row["excerpt"],
                rank=float(row["rank"]),
            )
            for row in (rows or [])
        ]
