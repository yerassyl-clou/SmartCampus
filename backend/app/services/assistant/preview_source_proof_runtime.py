"""Explicit protected Preview upload-proof boot seam. No default caller."""
from collections.abc import Mapping
from dataclasses import dataclass, field
import re
import time
from uuid import UUID

from .preview_binding import _protected_preview

_DEPLOYMENT = re.compile(r"dpl_[A-Za-z0-9]{5,64}\Z", re.ASCII)
_REF = re.compile(r"[a-z0-9]{20}\Z", re.ASCII)
_SHA = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_GIT = re.compile(r"[0-9a-f]{40}\Z", re.ASCII)


@dataclass(frozen=True, slots=True)
class PreviewPdfFixture:
    owner_key: UUID = field(repr=False)
    course_id: UUID = field(repr=False)
    original_sha256: str = field(repr=False)

    def __post_init__(self):
        if (type(self.owner_key) is not UUID or type(self.course_id) is not UUID
                or type(self.original_sha256) is not str or not _SHA.fullmatch(self.original_sha256)):
            raise ValueError("invalid_fixture_binding")


@dataclass(frozen=True, slots=True)
class PreviewSourceProofRuntime:
    """Only reviewed bootstrap code supplies this typed control-plane record.

    Runtime env values mirror the pre-pinned target; they cannot create or
    select one. Confirm deployment protection and the exact fixture records
    out-of-band before instantiating. No headers, OAuth tokens, database URLs,
    document contents, or global feature flag are used by this object.
    """

    deployment_id: str
    commit_sha: str
    preview_project_ref: str
    verified_at: int
    valid_until: int
    fixtures: tuple[PreviewPdfFixture, ...] = field(repr=False)

    def __post_init__(self):
        if (type(self.deployment_id) is not str or not _DEPLOYMENT.fullmatch(self.deployment_id)
                or type(self.commit_sha) is not str or not _GIT.fullmatch(self.commit_sha)
                or type(self.preview_project_ref) is not str or not _REF.fullmatch(self.preview_project_ref)
                or type(self.verified_at) is not int or type(self.valid_until) is not int
                or not 0 < self.verified_at < self.valid_until <= self.verified_at + 86_400
                or type(self.fixtures) is not tuple or not 1 <= len(self.fixtures) <= 4
                or any(type(row) is not PreviewPdfFixture for row in self.fixtures)
                or len(set(self.fixtures)) != len(self.fixtures)):
            raise ValueError("invalid_preview_proof_binding")

    def host_matches(self, env: Mapping[str, str], *, now=None):
        now = time.time() if now is None else now
        return (self.verified_at <= now < self.valid_until
                and _protected_preview(env) and env.get("SMARTCAMPUS_WORKSPACE_AUTH") == "1"
                and env.get("VERCEL_TARGET_ENV") == "preview"
                and env.get("VERCEL_DEPLOYMENT_ID") == self.deployment_id
                and env.get("VERCEL_GIT_COMMIT_SHA") == self.commit_sha
                and env.get("SMARTCAMPUS_PREVIEW_SUPABASE_REF") == self.preview_project_ref)

    def allows(self, *, actor, course, original_sha256, mime, env):
        if (mime != "application/pdf" or type(original_sha256) is not str or not _SHA.fullmatch(original_sha256)
                or not self.host_matches(env)):
            return False
        return any(str(r.owner_key) == str(actor) and str(r.course_id) == str(course)
                   and r.original_sha256 == original_sha256 for r in self.fixtures)
