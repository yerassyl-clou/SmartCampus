"""Optional proof persistence for future protected Preview composition.

No upload route mounts this helper by default. The existing completion RPC
is untouched. No source proof is created when the worker or DB guard is absent.
"""
import json

from ..services.document_ingestion import IngestedDocument


class SourceProofUnavailable(RuntimeError):
    pass


def complete_ingested_document(db, *, upload, lease, result: IngestedDocument,
                               allow_source_proof: bool = False, require_source_proof: bool = False) -> None:
    """Persist an exact worker result using the existing owner transaction."""
    if type(result) is not IngestedDocument:
        raise ValueError("invalid_ingestion_metadata")
    values = (upload, lease, result.actual_bytes, result.sha256, result.file_format,
              result.page_count, json.dumps([{"locator": locator, "excerpt": text}
                                             for locator, text in result.chunks]))
    if allow_source_proof is True and result.source_proof is not None:
        support = db.execute("""
            SELECT coalesce(has_function_privilege(
                to_regprocedure('smartcampus_private.complete_document_upload_with_source_proof(uuid,uuid,bigint,text,text,integer,jsonb,jsonb)'),
                'EXECUTE'),false) AS ready
            """).fetchone()
        if support and support["ready"] is True:
            db.execute("""
                SELECT smartcampus_private.complete_document_upload_with_source_proof(%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)
                """, (*values, json.dumps(result.source_proof)))
            return  # A typed write rejection is never retried through a weaker path.
    if require_source_proof is True:
        raise SourceProofUnavailable()
    db.execute("SELECT smartcampus_private.complete_document_upload(%s,%s,%s,%s,%s,%s,%s::jsonb)", values)
