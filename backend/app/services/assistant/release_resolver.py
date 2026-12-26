"""Explicit deployment approval resolver. Nothing here mounts itself.

The caller, not request fields/env, supplies a DeploymentIdentity established
from verified platform identity and trusted control-plane Git/tenant evidence.
The current private Postgres row is independently authorized by the owner JWS.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field
from hashlib import sha256
import time
from uuid import UUID

from fastapi import HTTPException
from psycopg import Error as DatabaseError

from ...data.assistant_release_pg import ReleaseSequencePin
from ...data.workspace_pg import transaction
from ...routes.v2.assistant import AssistantFailure, AssistantQuestion, AssistantStatus, DisabledAssistant
from .production_binding import (
    ProductionAuthorization, ProductionRevocationAuthorization, ProductionRevocationAssistant,
    _ready_host, production_assistant, production_revoke_only_assistant,
)
from .release_capsule import (
    CapsuleNotVerified, DeploymentIdentity, VerifiedCapsule, _expected_identity, verify_release_capsule,
)


@dataclass(frozen=True)
class _CurrentApproval:
    capsule: VerifiedCapsule
    fingerprint: str = field(repr=False)


def read_latest_release_approval(*, actor, deployment_id, purpose):
    """The narrow SQL reader sees only the current row in a fresh transaction."""
    if purpose not in ("issue", "revoke"):
        return None
    with transaction(actor, consent=False, repeatable=False) as db:
        db.execute("SELECT set_config('statement_timeout','1500ms',true)")
        return db.execute("""
            SELECT sequence,disabled,capsule
            FROM smartcampus_private.assistant_read_release_approval(%s,%s)
            """, (deployment_id, purpose)).fetchone()


def _actor_only(actor):
    try:
        return type(actor) is str and bool(UUID(actor).int) and str(UUID(actor)) == actor
    except (TypeError, ValueError, AttributeError):
        return False


class ProductionApprovalResolver:
    """Resolve each operation anew, without any startup binding or refresh cache."""

    def __init__(self, env: Mapping[str, str], *, verified_deployment: DeploymentIdentity | None,
                 public_keys, token_bounds,
                 read_approval=read_latest_release_approval, approved_attestation=None, read_attestation=None):
        self._env, self._expected = env, verified_deployment
        self._keyring = dict(public_keys)
        self._token_bounds = dict(token_bounds)
        self._read_approval = read_approval
        # Optional reviewed proof record for a cold build; exact signed digest
        # still applies. None keeps legacy factory's env proof as candidate bytes.
        self._attestation = approved_attestation
        self._read_attestation = read_attestation

    def _verified_host(self):
        target, env = self._expected, self._env
        if not _expected_identity(target) or not isinstance(env, Mapping):
            return None
        system_pin = {
            "VERCEL_TARGET_ENV": "production",
            "VERCEL_PROJECT_ID": target.vercel_project_id,
            "VERCEL_DEPLOYMENT_ID": target.vercel_deployment_id,
            "VERCEL_GIT_PROVIDER": "github",
            "VERCEL_GIT_REPO_ID": target.git_repo_id,
            "VERCEL_GIT_REPO_OWNER": "yerassyl-clou",
            "VERCEL_GIT_REPO_SLUG": "SmartCampus",
        }
        if any(not value or env.get(key) != value for key, value in system_pin.items()):
            return None
        fields = dict(
            deployment_sha=target.git_sha, branch=target.git_branch, backend_hostname=target.backend_hostname,
            origin="https://smartcampus.live", production_ref=target.production_supabase_ref,
            isolated_preview_ref=target.preview_supabase_ref, metrics_workspace_id=target.metrics_workspace_id,
            metrics_release_id=target.metrics_release_id,
        )
        # A value used solely to check secure host settings is not authorization
        # to call either factory. Their distinct grants are created only below.
        return fields if _ready_host(env, ProductionRevocationAuthorization(**fields)) else None

    def _current(self, actor, purpose):
        if not _actor_only(actor) or self._verified_host() is None:
            return None
        try:
            row = self._read_approval(actor=actor, deployment_id=self._expected.vercel_deployment_id, purpose=purpose)
            if (not isinstance(row, Mapping) or set(row) != {"sequence", "disabled", "capsule"}
                    or row["disabled"] is not False or type(row["sequence"]) is not int
                    or not 0 < row["sequence"] < 2**63 or type(row["capsule"]) is not str):
                return None
            capsule = row["capsule"]
            proof = verify_release_capsule(
                capsule, purpose=purpose, expected=self._expected, sequence=row["sequence"],
                public_keys=self._keyring,
            )
            return _CurrentApproval(proof, sha256(capsule.encode("ascii")).hexdigest())
        except (AssistantFailure, HTTPException, DatabaseError, CapsuleNotVerified, TypeError, ValueError, KeyError):
            # Do not disclose or log database state, failing claims, or raw JWS.
            # There is no search of historical rows for any failure.
            return None

    def _revoke(self, actor, current=None):
        current = self._current(actor, "revoke") if current is None else current
        fields = self._verified_host()
        if current is None or fields is None:
            return None
        proof = current.capsule
        if proof.purpose != "revoke" or proof.attestation_sha256 is not None:
            return None
        return production_revoke_only_assistant(
            self._env, authorization=ProductionRevocationAuthorization(**fields),
        )

    def ordinary_recipient_pin(self, actor, writer_account, writer_key):
        if not _actor_only(actor) or self._verified_host() is None:
            return None
        from ..ordinary_groq_authority import verify_recipient_row
        try:
            with transaction(actor,consent=True,repeatable=False) as db:
                row=db.execute("""SELECT * FROM smartcampus_private.ordinary_groq_read_authorization(%s)""",
                               (self._expected.vercel_deployment_id,)).fetchone()
            return verify_recipient_row(row,expected=self._expected,public_keys=self._keyring,
                                        writer_account=writer_account,writer_key=writer_key)
        except (AssistantFailure,HTTPException,DatabaseError,CapsuleNotVerified,TypeError,ValueError,KeyError):
            return None

    def personal_marker_pin(self, actor):
        """Issue exactly the shared-meter host seal, not provider permission."""
        issue = self._current(actor, "issue")
        revoke = self._current(actor, "revoke")
        if (self._verified_host() is None or issue is None or revoke is None
                or issue.capsule.purpose != "issue" or revoke.capsule.purpose != "revoke"
                or issue.capsule.attestation_sha256 is None or revoke.capsule.attestation_sha256 is not None):
            return None
        deadline = min(issue.capsule.expires_at, revoke.capsule.expires_at)
        if time.time() >= deadline:
            return None
        return ReleaseSequencePin(self._expected.vercel_deployment_id, issue.capsule.sequence,
                                  revoke.capsule.sequence, deadline)

    def _issue(self, actor):
        issue = self._current(actor, "issue")
        if issue is None or issue.capsule.purpose != "issue" or issue.capsule.attestation_sha256 is None:
            return None
        revoke = self._current(actor, "revoke")
        if revoke is None or self._revoke(actor, revoke) is None:
            return None  # Do not invite/accept new consent without a valid exit.
        fields = self._verified_host()
        if fields is None:
            return None

        def current():
            # Read issue last, closest to the provider action. Both approvals
            # must still be within their verified validity when reads finish.
            return (self._current(actor, "revoke") == revoke
                    and self._current(actor, "issue") == issue
                    and time.time() < min(issue.capsule.expires_at, revoke.capsule.expires_at))

        attestation = self._attestation
        if self._read_attestation is not None:
            try:
                attestation = self._read_attestation(actor=actor, deployment_id=self._expected.vercel_deployment_id)
            except Exception:
                return None  # A failed issue proof must leave revocation available.
            if type(attestation) is not str or not 0 < len(attestation) <= 12_000:
                return None  # No environment fallback on a missing or invalid proof.

        return production_assistant(
            self._env, authorization=ProductionAuthorization(**fields,
                attestation_sha256=issue.capsule.attestation_sha256),
            token_bounds=self._token_bounds, approval_alive=current,
            approved_attestation=attestation,
            release_pin=ReleaseSequencePin(self._expected.vercel_deployment_id, issue.capsule.sequence,
                                           revoke.capsule.sequence,
                                           min(issue.capsule.expires_at, revoke.capsule.expires_at)),
        )

    def status(self, *, actor):
        issue = self._issue(actor)
        if issue is not None:
            status = issue.status(actor=actor)
            if status.available is True:
                return status
        revoke = self._revoke(actor)
        if revoke is not None:
            return revoke.status(actor=actor)
        return DisabledAssistant().status(actor=actor)

    def consent(self, *, actor, key, payload):
        if payload.accepted is False:
            revoke = self._revoke(actor)
            if revoke is None:
                raise AssistantFailure("assistant_unavailable")
            return revoke.consent(actor=actor, key=key, payload=payload)
        if payload.accepted is True:
            issue = self._issue(actor)
            if issue is not None:
                return issue.consent(actor=actor, key=key, payload=payload)
        raise AssistantFailure("assistant_disabled")

    def ask(self, *, actor, key, thread_id, payload):
        issue = self._issue(actor)
        if issue is None:
            # This is the only known pre-dispatch denial here: no issue was
            # composed, and no provider or operation was touched. A valid
            # revocation-only reader can confirm prior unrevoked consent and
            # the primary workspace agreement. The existing local fallback
            # route must independently verify the source and same-key receipt.
            # Never translate a failure from issue.ask() after any dispatch.
            known_local = False
            if type(payload) is AssistantQuestion:
                try:
                    revoke = self._revoke(actor)
                    if type(revoke) is ProductionRevocationAssistant:
                        status = revoke.status(actor=actor)
                        known_local = (type(status) is AssistantStatus and status.available is False
                                       and status.used is not None and status.consent.has_unrevoked is True)
                except (AssistantFailure, HTTPException, DatabaseError, TypeError, ValueError):
                    pass
            raise AssistantFailure("assistant_unavailable" if known_local else "assistant_disabled")
        return issue.ask(actor=actor, key=key, thread_id=thread_id, payload=payload)
