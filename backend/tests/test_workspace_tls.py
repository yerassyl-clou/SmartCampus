"""Hosted workspaces connect only with the bundled Supabase CA and a verified server name."""
import hashlib
import json
import ssl
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
import psycopg
import pytest

from backend.app.data import workspace_pg as pg
from backend.app.routes.session import verified_claims

POOLER = "aws-0-eu-central-1.pooler.supabase.com"
DSN = f"host={POOLER} port=6543 dbname=postgres sslmode=verify-full sslrootcert=system"


def test_pooler_ca_is_bundled_and_valid():
    config = Path(__file__).resolve().parents[1] / "vercel.json"
    path = json.loads(config.read_text())["functions"]["app/main.py"]["includeFiles"]
    assert path.startswith("app/{") and path.endswith("}")
    patterns = path[len("app/{"):-1].split(",")
    files = {file.resolve() for pattern in patterns for file in (config.parent / "app").glob(pattern)}
    assert pg.POOLER_CA in files
    services = config.parent / "app" / "services"
    assert {services / name for name in ("pdf_worker.py", "scan_ocr.py")} <= files
    for language, sha in [
        ("eng", "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"),
        ("rus", "e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225"),
    ]:
        model = services / "tessdata" / f"{language}.traineddata"
        assert model in files and hashlib.sha256(model.read_bytes()).hexdigest() == sha
    pinned = "807025ad50d4ed219d2c9c7d299c004f824eb00cf7f65afef607d07b72e6cafa"
    pem = pg.POOLER_CA.read_text(encoding="ascii").strip()
    assert pem.count("-----BEGIN CERTIFICATE-----") == pem.count("-----END CERTIFICATE-----") == 1
    assert hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest() == pinned
    # Some runners preload their own roots even in a fresh SSLContext. The
    # checked-in bundle must add no trust anchor other than the pinned CA.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    before = set(context.get_ca_certs(binary_form=True))
    context.load_verify_locations(cafile=str(pg.POOLER_CA))
    after = set(context.get_ca_certs(binary_form=True))
    assert pinned in {hashlib.sha256(cert).hexdigest() for cert in after}
    assert {hashlib.sha256(cert).hexdigest() for cert in after - before} <= {pinned}


def test_preview_uses_verified_pooler_and_sanitizes_failures(monkeypatch, caplog):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "s" * 20)
    monkeypatch.setenv("SMARTCAMPUS_SUPABASE_URL", "https://" + "s" * 20 + ".supabase.co")
    dsn = DSN + " user=fixture." + "s" * 20
    monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL", dsn)
    calls = []

    def fake_connection(dsn, **kw):
        calls.append(kw)
        raise psycopg.OperationalError("certificate rejected. Synthetic marker NOT_FOR_LOGS")

    actor = str(uuid4())
    token = verified_claims.set({"sub": actor})
    monkeypatch.setattr(psycopg, "connect", fake_connection)
    try:
        with pytest.raises(HTTPException) as exc:
            with pg.transaction(actor):
                pytest.fail("connection must fail")
        assert exc.value.status_code == 503
    finally:
        verified_claims.reset(token)
    assert len(calls) == 1
    assert calls[0]["sslmode"] == "verify-full"
    assert calls[0]["sslrootcert"] == str(pg.POOLER_CA)
    assert calls[0]["prepare_threshold"] is None
    assert "category=tls" in caplog.text
    assert "NOT_FOR_LOGS" not in caplog.text and POOLER not in caplog.text


def test_missing_ca_and_unexpected_targets_cannot_fall_back(monkeypatch, tmp_path):
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "s" * 20)
    monkeypatch.setenv("SMARTCAMPUS_SUPABASE_URL", "https://" + "s" * 20 + ".supabase.co")
    dsn = DSN + " user=fixture." + "s" * 20
    monkeypatch.setenv("VERCEL", "1")
    for value in (DSN, dsn.replace("s" * 20, "p" * 20), dsn + " hostaddr=127.0.0.1", "host=/tmp", "host=127.0.0.1",
                  dsn.replace(POOLER, POOLER + ".invalid"), dsn.replace(POOLER, "example.invalid," + POOLER)):
        with pytest.raises(HTTPException) as error:
            pg.hosted_tls(value)
        assert error.value.status_code == 503
    assert pg.hosted_tls(dsn.replace("verify-full", "require"))["sslmode"] == "verify-full"
    monkeypatch.setattr(pg, "POOLER_CA", tmp_path / "missing.crt")
    with pytest.raises(HTTPException):
        pg.hosted_tls(dsn)
    monkeypatch.delenv("VERCEL")
    assert pg.hosted_tls("host=/private/tmp/synthetic") == {}


def test_production_requires_verified_dns_and_matching_pooler_tenant(monkeypatch, tmp_path):
    project = "p" * 20
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("SMARTCAMPUS_PRODUCTION_SUPABASE_REF", project)
    monkeypatch.setenv("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "s" * 20)
    monkeypatch.setenv("SMARTCAMPUS_SUPABASE_URL", f"https://{project}.supabase.co")
    dsn = DSN + f" user=fixture.{project}"
    assert pg.hosted_tls(dsn.replace("verify-full", "disable")) == {
        "sslmode": "verify-full", "sslrootcert": str(pg.POOLER_CA), "gssencmode": "disable",
    }
    for invalid in (DSN, dsn.replace(project, "s" * 20), dsn + " hostaddr=127.0.0.1",
                    dsn + " service=fixture", dsn.replace(POOLER, POOLER + ".invalid")):
        with pytest.raises(HTTPException) as error:
            pg.hosted_tls(invalid)
        assert error.value.status_code == 503
    monkeypatch.setattr(pg, "POOLER_CA", tmp_path / "missing.crt")
    with pytest.raises(HTTPException):
        pg.hosted_tls(dsn)
