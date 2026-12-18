"""Small explicit adapter for Supabase PostgREST RPC clients."""

from __future__ import annotations

from typing import Any, Dict, Protocol


class RpcClient(Protocol):
    def rpc(self, function_name: str, params: Dict[str, Any]) -> Any: ...


class DataOperationError(RuntimeError):
    """A stable failure raised when a data-operation RPC cannot complete."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def call_rpc(client: RpcClient, function_name: str, params: Dict[str, Any]) -> Any:
    response = client.rpc(function_name, params).execute()
    error = getattr(response, "error", None)
    if error is not None:
        raise DataOperationError("data_operation_unavailable")
    return response.data
