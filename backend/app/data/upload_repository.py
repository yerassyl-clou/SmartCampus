"""Upload reservation contracts shared by the API and ingestion worker."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import List, Optional, Protocol, Tuple
from uuid import UUID

from .repository import RepositoryError


MAX_UPLOAD_BYTES = 10_000_000
MAX_INGESTION_CHUNKS = 500
MAX_CHUNK_CHARACTERS = 1_200
PRIVATE_DOCUMENTS_BUCKET = "smartcampus-documents"
SUPPORTED_MEDIA_TYPES = {
    "application/pdf": ("pdf", ".pdf"),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (
        "docx",
        ".docx",
    ),
}


class UploadStatus(str, Enum):
    RESERVED = "reserved"
    UPLOADING = "uploading"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"
    EXPIRED = "expired"


@dataclass(frozen=True)
class UploadIntent:
    id: UUID
    operation_id: UUID
    owner_key: UUID
    course_id: UUID
    document_id: UUID
    bucket_id: str
    object_key: str
    original_filename: str
    media_type: str
    reserved_bytes: int
    status: UploadStatus
    expires_at: datetime
    lease_token: Optional[UUID] = None
    lease_expires_at: Optional[datetime] = None


class UploadRepository(Protocol):
    """Persistence boundary; production adapters call the scoped SQL RPCs."""

    def reserve(
        self,
        *,
        owner_key: UUID,
        course_id: UUID,
        document_id: UUID,
        operation_id: UUID,
        filename: str,
        media_type: str,
        reserved_bytes: int,
    ) -> UploadIntent: ...

    def claim(self, *, intent_id: UUID, owner_key: UUID, lease_token: UUID) -> UploadIntent: ...

    def complete(
        self,
        *,
        intent: UploadIntent,
        lease_token: UUID,
        actual_bytes: int,
        sha256: str,
        file_format: str,
        page_count: Optional[int],
        chunks: List[Tuple[str, str]],
    ) -> UploadIntent: ...

    def fail(self, *, intent: UploadIntent, lease_token: UUID, error_code: str) -> None: ...


class PrivateObjectStore(Protocol):
    """Private Storage adapter must scope reads to the verified owner and key."""

    def read_object(self, *, owner_key: UUID, bucket_id: str, object_key: str) -> bytes: ...


def validate_upload_request(filename: str, media_type: str, reserved_bytes: int) -> str:
    normalized_type = media_type.partition(";")[0].strip().lower()
    media = SUPPORTED_MEDIA_TYPES.get(normalized_type)
    if media is None:
        raise RepositoryError("unsupported_file_type")
    if (
        not filename
        or len(filename) > 255
        or "/" in filename
        or "\\" in filename
        or any(ord(character) < 32 or ord(character) == 127 for character in filename)
        or not filename.lower().endswith(media[1])
    ):
        raise RepositoryError("invalid_filename")
    if isinstance(reserved_bytes, bool) or not 1 <= reserved_bytes <= MAX_UPLOAD_BYTES:
        raise RepositoryError("upload_size_limit_exceeded")
    return normalized_type
