"""Portable ownership and quota guards shared with the V2 data contract."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


class RepositoryError(ValueError):
    """A stable, user-safe repository contract violation."""


@dataclass(frozen=True)
class WorkspaceRecord:
    id: UUID
    owner_key: UUID


class SchemaRepository:
    MAX_COURSES_PER_OWNER = 10
    MAX_DOCUMENTS_PER_COURSE = 5

    def verify_owner(self, owner_key: UUID, record_owner: UUID) -> None:
        if owner_key != record_owner:
            raise RepositoryError("cross_owner_denied")

    def verify_verified_consent(self, verified_consent: bool) -> None:
        if not verified_consent:
            raise RepositoryError("verified_consent_required")

    def verify_document_cap(self, current_documents_in_course: int) -> None:
        if current_documents_in_course < 0:
            raise RepositoryError("invalid_document_count")
        if current_documents_in_course >= self.MAX_DOCUMENTS_PER_COURSE:
            raise RepositoryError("document_cap_reached")

    def verify_course_cap(self, current_courses_for_owner: int) -> None:
        if current_courses_for_owner < 0:
            raise RepositoryError("invalid_course_count")
        if current_courses_for_owner >= self.MAX_COURSES_PER_OWNER:
            raise RepositoryError("course_cap_reached")
