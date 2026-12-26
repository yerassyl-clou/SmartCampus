"""Offline smoke for opt-in Preview Grafana report. No network/real records."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
OPS = ROOT / "database/supabase/operations/provider_budget_observability_preview.sql"
DASH = ROOT / "docs/operations/grafana/smartcampus-ai-provider-budget-preview.json"
VIEWS = {"limit_status","assistant_local_brakes","dispatch_24h","assistant_local_throttles_24h","upstream_429"}
FIXTURE = """
CREATE ROLE anon NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
CREATE ROLE service_role NOLOGIN;
CREATE ROLE sc_assistant_preview_login NOLOGIN;
CREATE ROLE smartcampus_provider_budget_preview_reader LOGIN NOINHERIT;
CREATE SCHEMA smartcampus_private;
CREATE TABLE smartcampus_private.assistant_provider_policy (
 provider text PRIMARY KEY, approved bool, verified_free bool, privacy_verified bool,
 account_verified bool, valid_until timestamptz, synthetic_only bool, requests_minute int,
 requests_day int, input_tokens_minute int, units_day bigint);
CREATE TABLE smartcampus_private.assistant_config(config_key smallint,rollout text);
CREATE TABLE smartcampus_private.assistant_usage_daily (
 provider text, resource text,window_start timestamptz,reserved_units bigint);
CREATE TABLE smartcampus_private.assistant_operations (
 id uuid,state text,error_class text,created_at timestamptz,first_sent_at timestamptz);
CREATE TABLE smartcampus_private.assistant_attempts (
 provider text,status text,input_tokens int,output_tokens int,error_class text,
 dispatch_marked_at timestamptz,groq_operation_id uuid);
CREATE TABLE public.ai_usage_ledger (
 operation_id uuid,send_started_at timestamptz,charged_tokens int,
 state text,outcome_code text,actor_class text);
INSERT INTO smartcampus_private.assistant_config VALUES(1,'allowlist');
INSERT INTO smartcampus_private.assistant_provider_policy VALUES
 ('cloudflare',true,true,true,true,now()+interval '1h',true,1,4,NULL,9000),
 ('openrouter',false,true,true,true,now()+interval '1h',true,NULL,NULL,NULL,NULL);
INSERT INTO smartcampus_private.assistant_usage_daily VALUES
 ('cloudflare','neurons',date_trunc('day',now(),'UTC'),1085),
 ('cloudflare','requests',date_trunc('day',now(),'UTC'),3);
INSERT INTO smartcampus_private.assistant_operations VALUES
 ('10000000-0000-0000-0000-000000000001','failed','provider_daily_limit',now()-interval '1m',NULL),
 ('10000000-0000-0000-0000-000000000002','failed','provider_daily_limit',now()-interval '1m',now()-interval '2m');
INSERT INTO smartcampus_private.assistant_attempts VALUES
 ('cloudflare','succeeded',11972,75,NULL,now()-interval '1m',NULL),
 ('cloudflare','rejected',NULL,NULL,'rate_limit',now()-interval '2m',NULL),
 ('cloudflare','rejected',NULL,NULL,'not_dispatched',NULL,NULL),
 ('groq','succeeded',111,12,NULL,now()-interval '1m','10000000-0000-0000-0000-000000000003');
INSERT INTO public.ai_usage_ledger VALUES
 ('10000000-0000-0000-0000-000000000001',now()-interval '1m',444,'settled','groq','registered'),
 ('10000000-0000-0000-0000-000000000002',now()-interval '1m',1500,'uncertain','provider_error','registered'),
 ('10000000-0000-0000-0000-000000000003',now()-interval '1m',123,'settled','groq','registered'),
 ('10000000-0000-0000-0000-000000000004',now()-interval '1m',0,'settled','local_extractive','registered');
"""
RECEIPTS = """
INSERT INTO sc_provider_budget_preview.observed_limits (
 provider,scope,dimension,observed_at,usable_until,hard_zero_cost,consumption_known,limit_units,remaining_units
) VALUES
 ('groq','provider_account','rpd',now()-interval '1min',now()+interval '4min',true,true,100,85),
 ('groq','provider_account','rpm',now()-interval '20min',now()-interval '15min',true,true,10,9),
 ('groq','provider_account','tpm',now()-interval '1min',now()+interval '4min',true,false,8000,NULL),
 ('groq','provider_account','tpd',now()-interval '1min',now()+interval '4min',false,true,200000,183000);
INSERT INTO sc_provider_budget_preview.http_429_hourly
SELECT 'groq','ordinary_chat',date_trunc('hour',now(),'UTC')-i*interval '1 hour',
       CASE WHEN i=4 THEN 2 ELSE 0 END, true
FROM generate_series(1,24) i;
INSERT INTO sc_provider_budget_preview.http_429_hourly VALUES
 ('cloudflare','full_syllabus',date_trunc('hour',now(),'UTC')-interval '1 hour',5,true);
"""
CHECKS = """
DO $acl$
BEGIN
  IF has_table_privilege('smartcampus_provider_budget_preview_reader','sc_provider_budget_preview.observed_limits','SELECT')
     OR has_table_privilege('smartcampus_provider_budget_preview_reader','sc_provider_budget_preview.http_429_hourly','SELECT')
     OR has_table_privilege('smartcampus_provider_budget_preview_reader','smartcampus_private.assistant_attempts','SELECT')
     OR has_table_privilege('smartcampus_provider_budget_preview_reader','public.ai_usage_ledger','SELECT')
     OR has_table_privilege('smartcampus_provider_budget_preview_reader','sc_provider_budget_preview.limit_status','INSERT') THEN
    RAISE EXCEPTION 'too much reader access';
  END IF;
END
$acl$;
SET ROLE smartcampus_provider_budget_preview_reader;
DO $checks$
BEGIN
  IF NOT EXISTS(SELECT FROM sc_provider_budget_preview.limit_status WHERE provider='groq'
    AND scope='provider_account' AND dimension='rpd' AND remaining_units=85 AND evidence='observed')
    OR NOT EXISTS(SELECT FROM sc_provider_budget_preview.limit_status WHERE provider='groq'
    AND scope='provider_account' AND dimension='rpm' AND remaining_units IS NULL AND evidence='stale')
    OR NOT EXISTS(SELECT FROM sc_provider_budget_preview.limit_status WHERE provider='groq'
    AND scope='provider_account' AND dimension='tpm' AND remaining_units IS NULL AND evidence='remaining_unknown')
    OR NOT EXISTS(SELECT FROM sc_provider_budget_preview.limit_status WHERE provider='groq'
    AND scope='provider_account' AND dimension='tpd' AND remaining_units IS NULL AND evidence='no_free_hard_stop')
    OR NOT EXISTS(SELECT FROM sc_provider_budget_preview.limit_status WHERE provider='axforge'
    AND scope='provider_account' AND dimension='grant_tokens' AND remaining_units IS NULL AND evidence='unverified') THEN
    RAISE EXCEPTION 'incorrect evidence normalization';
  END IF;
  IF EXISTS(SELECT FROM sc_provider_budget_preview.assistant_local_brakes WHERE provider='openrouter')
    OR NOT EXISTS(SELECT FROM sc_provider_budget_preview.assistant_local_brakes WHERE provider='cloudflare'
    AND dimension='neurons_per_day' AND local_cap=9000 AND held_units=1085 AND local_headroom=7915)
    OR NOT EXISTS(SELECT FROM sc_provider_budget_preview.assistant_local_brakes WHERE provider='cloudflare'
    AND dimension='rpd' AND local_cap=4 AND held_units=3 AND local_headroom=1) THEN
    RAISE EXCEPTION 'invalid Assistant reporting reserve';
  END IF;
  IF NOT EXISTS(SELECT FROM sc_provider_budget_preview.dispatch_24h WHERE provider='cloudflare'
    AND lane='full_syllabus' AND marked_dispatches=2 AND known_429_minimum=1 AND known_total=12047)
    OR NOT EXISTS(SELECT FROM sc_provider_budget_preview.dispatch_24h WHERE provider='groq'
    AND lane='ordinary_chat' AND marked_dispatches=2 AND known_total=444 AND known_429_minimum IS NULL)
    OR NOT EXISTS(SELECT FROM sc_provider_budget_preview.dispatch_24h WHERE provider='groq'
    AND lane='full_syllabus' AND marked_dispatches=1 AND known_total=123) THEN
    RAISE EXCEPTION 'incorrect dispatch totals';
  END IF;
  IF NOT EXISTS(SELECT FROM sc_provider_budget_preview.upstream_429 WHERE provider='groq'
    AND lane='ordinary_chat' AND exact_http_429=2 AND covered_hours=24)
    OR NOT EXISTS(SELECT FROM sc_provider_budget_preview.upstream_429 WHERE provider='cloudflare'
    AND lane='full_syllabus' AND exact_http_429 IS NULL AND covered_hours=1)
    OR NOT EXISTS(SELECT FROM sc_provider_budget_preview.upstream_429 WHERE provider='axforge'
    AND lane='full_syllabus' AND exact_http_429 IS NULL AND covered_hours=0)
    OR NOT EXISTS(SELECT FROM sc_provider_budget_preview.assistant_local_throttles_24h WHERE
    reason='provider_daily_limit' AND recorded_local_throttles=1) THEN
    RAISE EXCEPTION 'incorrect HTTP 429 evidence/lanes';
  END IF;
END
$checks$;
RESET ROLE;
"""


def verify_dashboard():
    dash = json.loads(DASH.read_text())
    datasource = "${DS_SMARTCAMPUS_PREVIEW_PG}"
    assert dash["uid"] == "smartcampus-ai-provider-budget-preview"
    assert "preview" in dash["tags"] and "production" not in dash["tags"]
    assert [x["name"] for x in dash["__inputs"]] == ["DS_SMARTCAMPUS_PREVIEW_PG"]
    assert "fg80w82atb7k0e" not in DASH.read_text()
    used = set()
    for panel in dash["panels"]:
        for query in panel.get("targets", []):
            raw = query["rawSql"].lower()
            assert query["datasource"]["uid"] == datasource
            assert panel["datasource"]["uid"] == datasource
            assert raw.strip().startswith("select ") and ";" not in raw
            assert "smartcampus_private" not in raw and "public." not in raw
            assert re.search(r"\bowner_key\b|\boperation_id\b|\bsubject_key\b|\bquota_scope\b",raw) is None
            matches = re.findall(r"from\s+sc_provider_budget_preview\.(\w+)",raw)
            assert len(matches) == 1
            used.add(matches[0])
    assert used == VIEWS


def verify_postgres(postgres_bin):
    bin_dir = postgres_bin.resolve(strict=True)
    clean = {"PATH":"/usr/bin:/bin", "LC_ALL":"C"}
    with tempfile.TemporaryDirectory(prefix="sc-provider-grafana-") as temp:
        db = Path(temp) / "data"
        subprocess.run([bin_dir / "initdb", "-D", str(db), "-U", "postgres", "-E", "UTF8",
                        "--auth-local=trust", "--auth-host=reject", "--no-sync"],
                       env=clean, check=True, stdout=subprocess.DEVNULL)

        def psql(sql, *, expected_error=None):
            # -j uses a blank line after the command; preserve comments and
            # dollar quotes, remove intermediate empty lines without splitting
            # on semicolons, and end once with two newlines.
            command = "\n".join(line for line in sql.splitlines() if line.strip())
            out = subprocess.run([bin_dir / "postgres", "--single", "-j", "-D", str(db), "postgres"],
                                 env=clean, text=True, input=command+"\n\n",
                                 capture_output=True)
            if expected_error:
                assert expected_error in out.stderr, out.stderr
            elif out.returncode or re.search(r"\b(?:ERROR|FATAL|PANIC):",out.stderr):
                raise RuntimeError(out.stderr)

        psql(FIXTURE)
        # Keep BEGIN/COMMIT and the compound DO statements as authored.
        ops = OPS.read_text()
        psql(ops, expected_error="Expected the independently verified SmartCampus Preview database")
        psql("SET smartcampus.ops_analytics_target='isolated_preview';\n"+ops)
        psql(RECEIPTS + CHECKS)
        for panel in json.loads(DASH.read_text())["panels"]:
            for query in panel.get("targets",[]):
                psql("SET ROLE smartcampus_provider_budget_preview_reader;\n"+query["rawSql"]+";")


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--postgres-bin",type=Path)
    args=p.parse_args()
    verify_dashboard()
    print("Grafana JSON and aggregate-query contract PASS")
    if args.postgres_bin:
        verify_postgres(args.postgres_bin)
        print("Isolated PostgreSQL aggregate and role checks PASS")
    else:
        print("Native PostgreSQL skipped: no --postgres-bin argument")
