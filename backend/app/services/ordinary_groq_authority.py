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
# New authority is NOT interchangeable with the old public catalog or R1's
# proposed open topics. Its only payload remains the exact signed help pair.
PROFESSIONAL_HELP_SCHEMA = "groq-ordinary-professional-public-help-v2"
PROFESSIONAL_HELP_GATE = "SMARTCAMPUS_GROQ_PROFESSIONAL_PUBLIC_HELP_GATE"
PROFESSIONAL_HELP_MODE = "reviewed-adult-nonconsumer-help-v2"
PROFESSIONAL_RECIPIENT = "groq-professional-inference-public-help-v2"
PROFESSIONAL_NOTICE = "ordinary-groq-professional-public-help-v2"
PROFESSIONAL_CLASSES = frozenset(("institutional_education","professional_qa"))
PROFESSIONAL_DISCLOSURE = {
    "en": ("Optional GroqCloud public help (Groq LLC), only for independently verified adult institutional "
           "or professional users. SmartCampus sends only the approved short public help question and its "
           "reviewed public excerpt. No private documents, personal data or chat history. Inference zero "
           "data retention is required; usage metadata may be retained and the automatic volatile prefix "
           "cache expires after two hours of inactivity. You can decline or withdraw and continue local chat."),
    "ru": ("Необязательная справка GroqCloud (Groq LLC), только для независимо подтверждённых "
           "совершеннолетних участников институционального или профессионального контура. Передаются только "
           "проверенный короткий публичный вопрос справки и утверждённая публичная выдержка. Личные данные, "
           "приватные документы и история чата не передаются. Требуется ZDR для inference; метаданные "
           "использования могут сохраняться, автоматический временный кеш префикса истекает после двух "
           "часов бездействия. Можно отказаться или отозвать согласие, сохранив локальный чат."),
    "kk": ("GroqCloud (Groq LLC) ашық анықтамасы міндетті емес, тек кәмелетке толғаны тәуелсіз "
           "расталған институционалдық немесе кәсіби пайдаланушыларға арналған. Тек тексерілген қысқа "
           "ашық анықтама сұрағы мен расталған ашық үзінді жіберіледі. Жеке деректер, құпия құжаттар "
           "мен чат тарихы жіберілмейді. Inference үшін ZDR қажет; пайдалану метадеректері сақталуы "
           "мүмкін, автоматты уақытша префикс кэші екі сағат әрекетсіздіктен кейін жойылады. "
           "Келісімнен бас тартып немесе оны қайтарып алып, жергілікті чатты пайдалануға болады."),
}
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
# An owner must actually establish the accepted contract, territorial
# contracting party and permitted institutional use; a hash or a flag alone
# is not evidence. Only this named receiver/version can use this candidate.
PROFESSIONAL_FIXED = {
    **FIXED, "schema": PROFESSIONAL_HELP_SCHEMA, "operator": "Groq LLC",
    "recipient": PROFESSIONAL_RECIPIENT, "notice": PROFESSIONAL_NOTICE,
    "agreement_version": "2026-06-22", "adult_and_nonconsumer_required": True,
    "eligibility_policy": "reviewed-adult-nonconsumer-epoch-v1",
}
_HEX64 = re.compile(r"[a-f0-9]{64}\Z")
_ACCOUNT = re.compile(r"[a-z0-9][a-z0-9_-]{7,63}\Z")


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",",":"), allow_nan=False)


NOTICE_SHA256 = sha256(canonical(DISCLOSURE).encode("ascii")).hexdigest()
PROFESSIONAL_NOTICE_SHA256 = sha256(canonical(PROFESSIONAL_DISCLOSURE).encode("ascii")).hexdigest()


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
    professional_use_class: str | None = field(default=None, repr=False)
    agreement_evidence_sha256: str | None = field(default=None, repr=False)
    standing_base: object | None = field(default=None, repr=False)


def verify_recipient_row(row, *, expected, public_keys, writer_account, writer_key, standing=None):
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
        professional = manifest.get("schema") == PROFESSIONAL_HELP_SCHEMA
        wants_catalog = professional or manifest.get("schema") == PUBLIC_HELP_SCHEMA
        proof = PROFESSIONAL_FIXED if professional else ({**FIXED,"schema":PUBLIC_HELP_SCHEMA} if wants_catalog else FIXED)
        notice = PROFESSIONAL_NOTICE if professional else NOTICE
        notice_sha = PROFESSIONAL_NOTICE_SHA256 if professional else NOTICE_SHA256
        if wants_catalog:
            extras.add("public_catalog_sha256")
        if professional:
            extras.update(("professional_use_class","agreement_evidence_sha256"))
        if standing is not None:
            from .ordinary_groq_standing import GroqStandingBase
            if (type(standing) is not GroqStandingBase or not standing.valid(expected) or not professional
                    or manifest.get("canonical_standing")!=standing.native()
                    or type(manifest.get("canonical_expires_epoch")) is not int
                    or manifest["canonical_expires_epoch"]!=grant.expires_at):
                raise CapsuleNotVerified()
            extras.update(("canonical_standing","canonical_expires_epoch"))
        catalog_sha = manifest.get("public_catalog_sha256")
        use_class = manifest.get("professional_use_class")
        agreement_sha = manifest.get("agreement_evidence_sha256")
        if (manifest.keys()!=proof.keys()|extras
                or any(type(manifest[k]) is not type(v) or manifest[k]!=v for k,v in proof.items())
                or (wants_catalog and (manifest["proof_class"]!="approved_public_nonpersonal"
                    or type(catalog_sha) is not str or not _HEX64.fullmatch(catalog_sha) or catalog_sha=="0"*64))
                or (professional and (use_class not in PROFESSIONAL_CLASSES
                    or type(agreement_sha) is not str or not _HEX64.fullmatch(agreement_sha) or agreement_sha=="0"*64))
                or manifest["notice_sha256"]!=notice_sha or manifest["proof_class"] not in CLASSES
                or not _HEX64.fullmatch(manifest["evidence_sha256"]) or not _HEX64.fullmatch(manifest["key_sha256"])
                or (professional and (manifest["evidence_sha256"]=="0"*64 or manifest["key_sha256"]=="0"*64))
                or not _ACCOUNT.fullmatch(manifest["account_tag"])
                or manifest["account_tag"]!=writer_account or manifest["key_sha256"]!=writer_key
                or grant.attestation_sha256!=digest):
            raise CapsuleNotVerified()
        return OrdinaryGroqGrant(expected.vercel_deployment_id,grant.sequence,grant.expires_at,
            notice,notice_sha,manifest["proof_class"],sha256(row["capsule"].encode("ascii")).hexdigest(),
            digest,manifest["evidence_sha256"],manifest["account_tag"],manifest["key_sha256"],catalog_sha,
            use_class,agreement_sha,standing)
    except (AttributeError,TypeError,KeyError,ValueError,UnicodeError,RecursionError):
        raise CapsuleNotVerified() from None
