from pathlib import Path
from uuid import uuid4

import pytest

from backend.app.data.repository import RepositoryError, SchemaRepository


ROOT = Path(__file__).resolve().parents[2]


def test_schema_migrations_define_composite_ownership_and_consented_rls():
    sql = (ROOT / "database/supabase/migrations/001_workspace.sql").read_text()
    assert "references auth.users(id)" in sql
    assert "create table if not exists public.consent_policy" in sql
    assert "consent_version_not_current" in sql
    assert "profile.consent_version = policy.current_version" in sql
    assert "foreign key (owner_key, course_id)" in sql
    assert "foreign key (owner_key, course_id, source_document_id)" in sql
    assert "foreign key (owner_key, document_id)" in sql
    assert "current_user_has_active_consent()" in sql
    assert "enforce_active_lifecycle_parent()" in sql
    assert "active_source_document_required" in sql
    assert "auth_profile_owner_read" in sql
    assert "enable row level security" in sql
    assert "create policy auth_profile_owner_read" in sql
    assert "admin.owner_key = auth.uid()" not in sql


def test_grants_are_scoped_and_protected_profile_fields_are_not_writable():
    sql = (ROOT / "database/supabase/migrations/002_grants.sql").read_text()
    assert "revoke all on all tables" not in sql
    assert "revoke all on table public.auth_profiles" in sql
    assert "grant select (" in sql
    assert "grant insert (owner_key, document_id, chunk_index, locator, excerpt)" in sql
    assert "grant insert (owner_key, thread_id, role, content)" in sql
    assert "grant insert (owner_key, course_id, title, due_on, origin, source_document_id, source_locator)" in sql
    assert "grant update (owner_key, document_id" not in sql
    assert "grant update (owner_key, thread_id" not in sql
    assert "grant execute on function public.accept_current_user_consent(text)" in sql
    assert "grant execute on function public.create_owned_course(text)" in sql
    assert "grant execute on function public.create_owned_document(uuid, text)" in sql
    assert "grant execute on function public.delete_owned_deadline(uuid)" in sql
    assert "grant insert, update on public.auth_profiles" not in sql


def test_course_and_per_course_document_limits_use_correct_boundaries():
    repo = SchemaRepository()
    assert repo.MAX_COURSES_PER_OWNER == 10
    assert repo.MAX_DOCUMENTS_PER_COURSE == 5
    repo.verify_course_cap(9)
    repo.verify_document_cap(4)
    with pytest.raises(RepositoryError, match="course_cap_reached"):
        repo.verify_course_cap(10)
    with pytest.raises(RepositoryError, match="document_cap_reached"):
        repo.verify_document_cap(5)


def test_owner_and_consent_guards():
    repo = SchemaRepository()
    owner = uuid4()
    repo.verify_owner(owner, owner)
    repo.verify_verified_consent(True)
    with pytest.raises(RepositoryError, match="cross_owner_denied"):
        repo.verify_owner(owner, uuid4())
    with pytest.raises(RepositoryError, match="verified_consent_required"):
        repo.verify_verified_consent(False)


@pytest.mark.parametrize(
    ("guard", "code"),
    [
        ("verify_course_cap", "invalid_course_count"),
        ("verify_document_cap", "invalid_document_count"),
    ],
)
def test_quota_guards_reject_invalid_negative_counts(guard, code):
    with pytest.raises(RepositoryError, match=code):
        getattr(SchemaRepository(), guard)(-1)
