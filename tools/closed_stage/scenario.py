"""Controlled synthetic transitions for the loopback browser suite only."""
import sys
from io import BytesIO
from docx import Document
from stage import DSN, psycopg


def main(command):
    if command == "docx":
        doc = Document()
        doc.add_paragraph("Welcome to the field study.")
        doc.add_paragraph("Orchid fieldwork is due on 2027-02-18.")
        result = BytesIO()
        doc.save(result)
        sys.stdout.buffer.write(result.getvalue())
        return
    with psycopg.connect(DSN) as db:
        assert db.execute("SELECT count(*) FROM auth.users WHERE email LIKE '%@example.test'").fetchone() == (2,)
        if command == "rollover":
            db.execute("UPDATE public.consent_policy SET current_version='privacy-' || gen_random_uuid()::text")
        elif command == "expire":
            db.execute("UPDATE public.operator_acl SET expires_at=now()-interval '1 second'")
        elif command == "verify-expiry":
            # A historical snapshot is insufficient evidence of a current grant.
            with db.transaction(force_rollback=True):
                try:
                    with db.transaction():
                        result = db.execute("""
                            INSERT INTO public.metric_report_snapshots
                              (workspace_id, release_id, window_from, window_until, cutoff, observed_from,
                               eligibility_coverage_status, eligibility_limitation, created_by)
                            SELECT workspace_id, release_id, window_from, window_until, cutoff, observed_from,
                                   'unavailable', 'synthetic ACL regression', created_by
                            FROM public.metric_report_snapshots LIMIT 1
                        """)
                except psycopg.errors.InsufficientPrivilege as exc:
                    assert exc.diag.message_primary == "operator_required"
                else:
                    raise RuntimeError("Expected current operator guard to reject an expired grant")
        elif command == "renew":
            db.execute("UPDATE public.operator_acl SET expires_at=null")
        elif command == "count":
            print(db.execute("SELECT count(*) FROM public.metric_report_snapshots").fetchone()[0])
        else:
            raise ValueError(command)


if __name__ == "__main__":
    main(sys.argv[1])
