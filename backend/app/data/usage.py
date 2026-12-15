"""Durable quota reservation, settlement, signup admission, and metrics RPCs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from .rpc import RpcClient, call_rpc


@dataclass(frozen=True)
class UsageReservation:
    operation_id: UUID
    state: str
    reserved_tokens: int
    charged_tokens: int
    created: bool

    @property
    def may_start_provider_call(self) -> bool:
        return self.created and self.state == "reserved"


@dataclass(frozen=True)
class SignupAdmission:
    admitted: bool
    created: bool
    retry_after_seconds: Optional[int]


class UsageRepository:
    MAX_RESERVED_TOKENS = 1500

    def __init__(self, service_client: RpcClient, user_client: Optional[RpcClient] = None):
        self._service_client = service_client
        self._user_client = user_client or service_client

    def reserve_ai(
        self,
        operation_id: UUID,
        actor_class: str,
        subject_key: UUID,
        reserved_tokens: int,
    ) -> UsageReservation:
        if not 1 <= reserved_tokens <= self.MAX_RESERVED_TOKENS:
            raise ValueError("invalid_ai_reservation")
        rows = call_rpc(
            self._service_client,
            "reserve_ai",
            {
                "p_operation_id": str(operation_id),
                "p_actor_class": actor_class,
                "p_subject_key": str(subject_key),
                "p_reserved_tokens": reserved_tokens,
            },
        )
        row = rows[0]
        return UsageReservation(
            operation_id=UUID(row["operation_id"]),
            state=row["state"],
            reserved_tokens=int(row["reserved_tokens"]),
            charged_tokens=int(row["charged_tokens"]),
            created=bool(row["created"]),
        )

    def begin_ai_send(self, operation_id: UUID) -> bool:
        return bool(
            call_rpc(
                self._service_client,
                "begin_ai_send",
                {"p_operation_id": str(operation_id)},
            )
        )

    def settle_ai(
        self,
        operation_id: UUID,
        consumed_tokens: int,
        outcome_code: Optional[str] = None,
        uncertain: bool = False,
    ) -> Dict[str, Any]:
        rows = call_rpc(
            self._service_client,
            "settle_ai",
            {
                "p_operation_id": str(operation_id),
                "p_consumed_tokens": consumed_tokens,
                "p_outcome_code": outcome_code,
                "p_uncertain": uncertain,
            },
        )
        return rows[0]

    def reconcile_ai_overage(
        self,
        operation_id: UUID,
        reconciliation_code: str,
    ) -> Dict[str, Any]:
        if not reconciliation_code or len(reconciliation_code) > 80:
            raise ValueError("invalid_overage_reconciliation")
        rows = call_rpc(
            self._service_client,
            "reconcile_ai_overage",
            {
                "p_operation_id": str(operation_id),
                "p_reconciliation_code": reconciliation_code,
            },
        )
        return rows[0]

    def reserve_signup(self, operation_id: UUID, identity_key: UUID) -> SignupAdmission:
        rows = call_rpc(
            self._service_client,
            "reserve_signup",
            {
                "p_operation_id": str(operation_id),
                "p_identity_key": str(identity_key),
            },
        )
        row = rows[0]
        return SignupAdmission(
            admitted=bool(row["admitted"]),
            created=bool(row["created"]),
            retry_after_seconds=row.get("retry_after_seconds"),
        )

    def append_event(
        self,
        operation_id: UUID,
        event_type: str,
        *,
        owner_key: Optional[UUID] = None,
        actor_class: Optional[str] = None,
        release_id: Optional[str] = None,
        mode: str = "live",
        outcome_code: Optional[str] = None,
        activity_id: Optional[UUID] = None,
    ) -> UUID:
        result = call_rpc(
            self._service_client,
            "append_event",
            {
                "p_operation_id": str(operation_id),
                "p_event_type": event_type,
                "p_owner_key": str(owner_key) if owner_key else None,
                "p_actor_class": actor_class,
                "p_release_id": release_id,
                "p_mode": mode,
                "p_outcome_code": outcome_code,
                "p_activity_id": str(activity_id) if activity_id else None,
            },
        )
        return UUID(result)

    def record_metric_coverage(
        self,
        metric: str,
        mode: str,
        window_from: datetime,
        window_until: datetime,
        coverage_status: str,
        coverage_percent: Optional[float],
        source_version: Optional[str],
        *,
        release_id: Optional[str] = None,
        limitation: Optional[str] = None,
        as_of: Optional[datetime] = None,
    ) -> None:
        call_rpc(
            self._service_client,
            "record_metric_coverage",
            {
                "p_metric": metric,
                "p_release_id": release_id,
                "p_mode": mode,
                "p_window_from": window_from.isoformat(),
                "p_window_until": window_until.isoformat(),
                "p_coverage_status": coverage_status,
                "p_coverage_percent": coverage_percent,
                "p_source_version": source_version,
                "p_limitation": limitation,
                "p_as_of": as_of.isoformat() if as_of else None,
            },
        )

    def summarize(
        self,
        window_from: datetime,
        window_until: datetime,
        release_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        return call_rpc(
            self._user_client,
            "summarize",
            {
                "p_from": window_from.isoformat(),
                "p_until": window_until.isoformat(),
                "p_release_id": release_id,
            },
        )
