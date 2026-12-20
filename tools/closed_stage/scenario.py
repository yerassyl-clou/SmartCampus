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
        assert db.execute("SELECT count(*) FROM auth.users WHERE email LIKE '%@example.test'").fetchone() == (3,)
        if command == "profile-fixtures":
            db.execute("""UPDATE auth.identities i SET identity_data = i.identity_data ||
                          jsonb_build_object('full_name',u.raw_user_meta_data->>'name')
                          FROM auth.users u WHERE i.user_id=u.id AND i.provider='google'""")
        elif command == "evidence":
            import json
            row = db.execute("""
                SELECT (SELECT min(run_id) FROM smartcampus_private.launch_participants),
                  (SELECT count(*) FROM smartcampus_private.launch_participants WHERE active AND run_id IS NOT NULL),
                  (SELECT count(*) FROM smartcampus_private.upload_parts),
                  (SELECT count(*) FROM storage.objects),
                  (SELECT count(*) FROM smartcampus_private.text_uploads),
                  (SELECT count(*) FROM public.document_chunks WHERE deleted_at IS NULL),
                  (SELECT count(*) FROM public.documents WHERE ingestion_status='ready' AND deleted_at IS NULL)
            """).fetchone()
            assert row[0] and row[1:4] == (3,0,0) and row[5] >= row[6], row
            print(json.dumps(dict(zip(('run_id','participants','temporary_parts','objects','text_uploads','chunks','ready'),row))))
        elif command == "rollover":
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
