"""Strict separate Groq scope/disclosure verifier. No signing or network I/O."""
from dataclasses import dataclass, field
from hashlib import sha256
import json
import re

from .assistant.release_capsule import CapsuleNotVerified, _unique_pairs, verify_release_capsule

PURPOSE = "groq-ordinary"
PUBLIC_HELP_SCHEMA = "groq-ordinary-short-public-help-v1"
PUBLIC_HELP_GATE = "SMARTCAMPUS_ORDINARY_GROQ_PUBLIC_HELP_GATE"
PUBLIC_HELP_MODE = "reviewed-public-help-v1"
RECIPIENT = "groq-personal-inference-short-v1"
NOTICE = "ordinary-groq-nonpersonal-v1"
DISCLOSURE = {
    "en": ("Optional Groq chat: SmartCampus may send Groq, Inc. only an individually reviewed synthetic or public "
            "nonpersonal short question and one short quote. No private files, history or personal data. The GPT-OSS "
            "20B route requires verified zero data retention. Its automatic volatile prompt prefix cache "
            "expires after two hours of inactivity. Groq may retain usage metadata. You can decline or withdraw "
            "without losing local chat."),
    "ru": ("Необязательный чат Groq: SmartCampus может отправить Groq, Inc. только отдельно проверенный короткий "
            "вопрос и одну короткую цитату из синтетических или публичных неперсональных материалов. Приватные файлы, "
            "история и персональные данные не передаются. Для подключения GPT-OSS 20B проверяется нулевое хранение данных "
            "для inference, но автоматический временный кеш префикса истекает после двух часов бездействия. Groq может "
            "хранить метаданные использования. Можно отказаться или отозвать согласие, сохранив локальный чат."),
    "kk": ("Groq чаты міндетті емес. SmartCampus Groq, Inc. компаниясына тек жеке тексерілген синтетикалық немесе "
            "жалпыға қолжетімді дербес емес қысқа сұрақты және бір қысқа дәйексөзді жібере алады. Құпия файлдар, "
            "чат тарихы және дербес деректер жіберілмейді. GPT-OSS 20B Inference API үшін деректерді сақтамау режимі "
            "тексеріледі, бірақ сұрау префиксінің уақытша кэші екі сағат әрекетсіздіктен кейін жойылады. Groq пайдалану "
            "метадеректерін сақтауы мүмкін. Келісімді кері алғаннан кейін жергілікті чат қала береді."),
}
CLASSES = frozenset(("synthetic_nonpersonal","approved_public_nonpersonal"))
FIXED = {
    "schema":"groq-ordinary-short-v1", "provider":"groq", "recipient":RECIPIENT, "operator":"Groq, Inc.",
    "model":"openai/gpt-oss-20b", "url":"https://api.groq.com/openai/v1/chat/completions",
    "service_tier":"on_demand", "free_no_paid":True, "inference_zdr":True,
    "prefix_cache":"volatile_2h_idle_automatic", "source_limit_bytes":600,
    "max_input_tokens":1200, "max_output_tokens":300, "notice": NOTICE,
}
_HEX64 = re.compile(r"[a-f0-9]{64}\Z")
_ACCOUNT = re.compile(r"[a-z0-9][a-z0-9_-]{7,63}\Z")


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",",":"), allow_nan=False)


NOTICE_SHA256 = sha256(canonical(DISCLOSURE).encode("ascii")).hexdigest()


@dataclass(frozen=True, slots=True)
class OrdinaryGroqGrant:
    deployment_id: str
    sequence: int
    expires_at: int
    notice: str
    notice_sha256: str
    proof_class: str
    capsule_sha256: str = field(repr=False)
    manifest_sha256: str = field(repr=False)
    evidence_sha256: str = field(repr=False)
    account_tag: str = field(repr=False)
    key_sha256: str = field(repr=False)
    public_catalog_sha256: str | None = field(default=None, repr=False)


def verify_recipient_row(row, *, expected, public_keys, writer_account, writer_key):
    """A shared Cloudflare issue capsule, alternate operator/model or wrong key cannot authorize ordinary Groq."""
    if (not isinstance(row, dict) or set(row)!={"sequence","disabled","capsule","manifest"}
            or row["disabled"] is not False or type(row["manifest"]) is not str
            or not row["manifest"].isascii() or not 0 < len(row["manifest"]) <= 4096):
        raise CapsuleNotVerified()
    grant=verify_release_capsule(row["capsule"],purpose=PURPOSE,expected=expected,
                                 sequence=row["sequence"],public_keys=public_keys)
    try:
        raw=row["manifest"]
        digest=sha256(raw.encode("ascii")).hexdigest()
        manifest=json.loads(raw,object_pairs_hook=_unique_pairs,parse_constant=lambda _:None)
        if type(manifest) is not dict or canonical(manifest)!=raw:
            raise CapsuleNotVerified()
        extras = {"notice_sha256","proof_class","evidence_sha256","account_tag","key_sha256"}
        wants_catalog = manifest.get("schema") == PUBLIC_HELP_SCHEMA
        proof = {**FIXED,"schema":PUBLIC_HELP_SCHEMA} if wants_catalog else FIXED
        if wants_catalog:
            extras.add("public_catalog_sha256")
        catalog_sha = manifest.get("public_catalog_sha256")
        if (manifest.keys()!=FIXED.keys()|extras
                or any(type(manifest[k]) is not type(v) or manifest[k]!=v for k,v in proof.items())
                or (wants_catalog and (manifest["proof_class"]!="approved_public_nonpersonal"
                    or type(catalog_sha) is not str or not _HEX64.fullmatch(catalog_sha) or catalog_sha=="0"*64))
                or manifest["notice_sha256"]!=NOTICE_SHA256 or manifest["proof_class"] not in CLASSES
                or not _HEX64.fullmatch(manifest["evidence_sha256"]) or not _HEX64.fullmatch(manifest["key_sha256"])
                or not _ACCOUNT.fullmatch(manifest["account_tag"])
                or manifest["account_tag"]!=writer_account or manifest["key_sha256"]!=writer_key
                or grant.attestation_sha256!=digest):
            raise CapsuleNotVerified()
        return OrdinaryGroqGrant(expected.vercel_deployment_id,grant.sequence,grant.expires_at,
            NOTICE,NOTICE_SHA256,manifest["proof_class"],sha256(row["capsule"].encode("ascii")).hexdigest(),
            digest,manifest["evidence_sha256"],manifest["account_tag"],manifest["key_sha256"],catalog_sha)
    except (AttributeError,TypeError,KeyError,ValueError,UnicodeError,RecursionError):
        raise CapsuleNotVerified() from None
