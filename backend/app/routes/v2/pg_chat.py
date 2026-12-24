"""Course chat and human-reviewed dates for the workspace service."""
from dataclasses import dataclass, field
from hashlib import sha256
from itertools import groupby
import json
import os
import re
from time import monotonic, time
from typing import Literal
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.responses import JSONResponse
from httpx import Client as HttpClient, SyncByteStream
from pydantic import Field, StrictBool, model_validator
from psycopg import Error as DatabaseError

from .chat import Question
from .workspace import Key, Payload, page, require_actor, response
from ...data.activity import record
from ...data.assistant_release_pg import ReleaseSequencePin, lock_release_pin
from ...services.ordinary_groq_standing import (GroqStandingPin, MODE as GROQ_STANDING_MODE,
    GATE as GROQ_STANDING_GATE, VERSION as GROQ_STANDING_VERSION, resolve_groq_standing_authority)
from ...data.workspace_pg import mutate, owned_deadline, transaction
from ...services.assistant.contracts import PERSONAL_MARK_MIN_REMAINING_SECONDS
from ...services.chat_v2 import answer, groq_request_logging_safe, groq_selector, GROQ_CHAT_URL, LEAD
from ...services.deadline_candidates import extract_candidates
from ...services.ordinary_groq_authority import (
    DISCLOSURE as GROQ_DISCLOSURE, NOTICE as GROQ_NOTICE, NOTICE_SHA256 as GROQ_NOTICE_SHA256,
    OrdinaryGroqGrant, RECIPIENT as GROQ_RECIPIENT, PUBLIC_HELP_GATE, PUBLIC_HELP_MODE,
    PROFESSIONAL_HELP_GATE, PROFESSIONAL_HELP_MODE, PROFESSIONAL_CLASSES, PROFESSIONAL_RECIPIENT,
    PROFESSIONAL_NOTICE, PROFESSIONAL_NOTICE_SHA256, PROFESSIONAL_DISCLOSURE,
)
from ...services.ordinary_groq_public_help import PUBLIC_HELP
from ...services import ordinary_groq_local_recovery as recovery
from ...services.ordinary_groq_limits import log_groq_limits
from ...services.ordinary_groq_transport import GroqWireRejected, OrdinaryGroqTLSTransport
from ...services.syllabus_answers import plan, state_answer, structured_answer

router = APIRouter()


class OrdinaryQuestion(Question):
    # Explicit, first-party only; never authorizes more access or provider IO.
    local_only: StrictBool = False
    local_document_id: UUID | None = None

    @model_validator(mode="after")
    def local_selection(self):
        if "local_document_id" in self.model_fields_set and (self.local_document_id is None or self.local_only is not True):
            raise ValueError("local document requires local-only mode and exact UUID")
        return self


def required(row):
    if not row:
        raise HTTPException(404, "resource_missing")
    return row


def course(db, actor, ident):
    return required(db.execute("""
        SELECT id FROM courses WHERE owner_key=%s AND id=%s AND deleted_at IS NULL
        FOR SHARE""", (actor, ident)).fetchone())


def thread(db, actor, ident):
    return required(db.execute("""
        SELECT t.id::text, t.course_id::text, c.title AS course_title FROM threads t
        JOIN courses c ON c.owner_key=t.owner_key AND c.id=t.course_id
        WHERE t.owner_key=%s AND t.id=%s AND t.deleted_at IS NULL AND c.deleted_at IS NULL
        FOR SHARE OF c,t""", (actor, ident)).fetchone())


@router.post("/courses/{ident}/threads", status_code=201)
def new_thread(request: Request, ident: UUID, key: Key, actor=Depends(require_actor)):
    with transaction(actor, consent=True) as db:
        course(db, actor, ident)

        def save():
            total = db.execute("""
                SELECT count(*) AS n FROM threads WHERE owner_key=%s AND deleted_at IS NULL
                """, (actor,)).fetchone()["n"]
            if total >= 30:
                raise HTTPException(429, "thread_limit")
            return db.execute("""
                INSERT INTO threads(owner_key,course_id,title) VALUES (%s,%s,'Chat')
                RETURNING id::text,course_id::text""", (actor, ident)).fetchone()

        return response(request, mutate(db, request, actor, key, {}, save))


@router.get("/courses/{ident}/threads")
def threads(request: Request, ident: UUID, cursor: UUID | None = None,
            limit: int = Query(20, ge=1, le=50), actor=Depends(require_actor)):
    with transaction(actor, consent=True) as db:
        course(db, actor, ident)
        rows = db.execute("""
            WITH owned AS (
                SELECT t.id, t.course_id, nullif(t.title, 'Chat') AS title,
                       (SELECT left(m.content, 100) FROM messages m
                        WHERE m.owner_key=t.owner_key AND m.thread_id=t.id
                          AND m.deleted_at IS NULL AND m.role='user'
                        ORDER BY m.chat_seq LIMIT 1) AS preview,
                       (SELECT max(m.chat_seq) FROM messages m
                        WHERE m.owner_key=t.owner_key AND m.thread_id=t.id
                          AND m.deleted_at IS NULL) AS last_turn
                FROM threads t
                WHERE t.owner_key=%s AND t.course_id=%s AND t.deleted_at IS NULL
            ), ranked AS (
                SELECT id, course_id, title, preview,
                       dense_rank() OVER (ORDER BY last_turn DESC NULLS LAST) AS activity_rank
                FROM owned
            )
            SELECT r.id::text, r.course_id::text, title, preview, activity_rank FROM ranked r
            WHERE r.id>%s ORDER BY r.id LIMIT %s""", (actor, ident, cursor or UUID(int=0), limit+1))
        return response(request, page(rows.fetchall(), limit))


SOURCE_SELECT = """
    SELECT d.course_id::text, d.id::text AS document_id, x.id::text AS chunk_id,
           x.locator AS page_or_section, x.excerpt AS quote"""
SOURCE_FROM = """
    FROM document_chunks x JOIN documents d ON d.owner_key=x.owner_key AND d.id=x.document_id
    JOIN courses c ON c.owner_key=d.owner_key AND c.id=d.course_id
    WHERE x.owner_key=%s AND c.deleted_at IS NULL AND x.deleted_at IS NULL
      AND d.deleted_at IS NULL AND d.ingestion_status='ready'
"""

SOURCES = SOURCE_SELECT + SOURCE_FROM
STRUCTURED_SOURCES = SOURCE_SELECT + ", d.is_syllabus" + SOURCE_FROM


@router.get("/documents/{ident}/source")
def source_excerpt(request: Request, ident: UUID, chunk_id: UUID | None = None,
                   actor=Depends(require_actor)):
    with transaction(actor, consent=True) as db:
        row = required(db.execute(SOURCES + """
            AND d.id=%s AND (%s::uuid IS NULL OR x.id=%s)
            ORDER BY x.chunk_index LIMIT 1""", (actor, ident, chunk_id, chunk_id)).fetchone())
        row.pop("course_id")
        return response(request, row)


def digest(locator, text):
    return sha256((locator + "\0" + text).encode()).hexdigest()


def history_metadata(db, actor, thread_id, message_ids, *, allowed):
    # Capability is sampled in this page's selected-message query. The
    # additive table is never referenced here when absent or ungranted.
    if not message_ids or not allowed:
        return {}
    rows = db.execute("""
        SELECT a.message_id::text AS id, a.provider, a.model, a.outcome, (d.id IS NOT NULL) AS source_live
        FROM smartcampus_private.assistant_message_metadata a
        JOIN public.threads t ON (t.owner_key,t.id)=(a.owner_key,a.thread_id) AND t.deleted_at IS NULL
        JOIN public.courses c ON (c.owner_key,c.id)=(t.owner_key,t.course_id) AND c.deleted_at IS NULL
        LEFT JOIN public.documents d ON (d.owner_key,d.course_id,d.id)=(c.owner_key,c.id,a.document_id)
          AND d.deleted_at IS NULL AND d.ingestion_status='ready'
        WHERE a.owner_key=%s AND a.thread_id=%s AND a.message_id=ANY(%s::uuid[])
        """, (actor, thread_id, message_ids)).fetchall()
    return {row["id"]: row for row in rows}


def restore_message(rows, metadata=None):
    row = rows[0]
    item = {k: row[k] for k in ("id", "role", "text")}
    if row["role"] != "assistant":
        return item
    locale = row["locale"] or "en"
    item.update(locale=locale, kind=row["answer_kind"] or "insufficient", citations=[])
    # Never project an AI label or hidden document association after source
    # removal. Non-AI rows retain their exact existing envelope.
    if metadata and not metadata["source_live"]:
        item.update(kind="insufficient", text="[Source removed]")
        return item
    details = {k: metadata[k] for k in ("provider", "model", "outcome")} if metadata else {}
    prefix = LEAD[locale] + ": «"
    legacy = row["answer_kind"] is None and row["text"].startswith(prefix)
    if not legacy and item["kind"] != "grounded":
        item.update(details)
        return item

    expected = 1 if legacy else row["citation_count"]
    citations = []
    for ordinal, source in enumerate(rows, 1):
        if not source["chunk_id"]:
            break
        if legacy:
            quote = row["text"][len(prefix):-1]
        else:
            if ordinal != source["ordinal"]:
                break
            quote = source["excerpt"][source["quote_start"]:source["quote_end"]]
            if digest(source["locator"], quote) != source["quote_hash"]:
                break
        if not quote or quote not in source["excerpt"]:
            break
        citations.append(dict(document_id=source["document_id"], chunk_id=source["chunk_id"],
                              page_or_section=source["locator"], quote=quote))
    if not expected or len(citations) != expected or len(rows) != expected:
        item.update(kind="insufficient", text="[Source removed]")
    else:
        item.update(kind="grounded", citations=citations, **details)
    return item


def _history_receipt_key(value):
    # Preserve the old UUID::text equality exactly. In particular uppercase,
    # unhyphenated, malformed and whitespace-padded keys never acknowledged
    # a receipt. Bind a canonical UUID so the existing composite PK is usable.
    if not value:
        return None
    try:
        key = UUID(value)
    except (ValueError, AttributeError, TypeError):
        return None
    return key if str(key) == value else None


def messages(db, actor, ident, cursor=0, limit=1, message_id=None, *, receipt_key=None):
    # Paginate turns before joining citations. A multi-row answer is one
    # message and cannot straddle a page boundary. The optional read-only
    # receipt lookup and fresh metadata capability share this round trip.
    receipt_column = "NULL::text AS history_receipt_id"
    params = (actor, ident, cursor, message_id, message_id, limit+1)
    if receipt_key is not None:
        receipt_column = """
            (SELECT r.result->>'id' FROM smartcampus_private.workspace_requests r
             WHERE r.owner_key=%s AND r.operation_id=%s) AS history_receipt_id
        """
        params += (actor, receipt_key)
    rows = db.execute("""
        WITH selected AS (
          SELECT m.* FROM messages m
          WHERE m.owner_key=%s AND m.thread_id=%s AND m.deleted_at IS NULL
            AND m.chat_seq>%s AND (%s::uuid IS NULL OR m.id=%s)
          ORDER BY m.chat_seq LIMIT %s
        )
        SELECT m.id::text,m.role,m.content AS text,m.locale,m.chat_seq,m.answer_kind,m.citation_count,
               mc.ordinal,mc.quote_start,mc.quote_end,mc.quote_hash,
               x.id::text AS chunk_id,x.document_id::text,x.locator,x.excerpt,
               CASE WHEN m.role='assistant' THEN (SELECT pg_catalog.has_table_privilege(
                 pg_catalog.to_regclass('smartcampus_private.assistant_message_metadata'), 'SELECT'))
               ELSE false END AS history_metadata_allowed,
               """ + receipt_column + """
        FROM selected m
        LEFT JOIN message_citations mc ON mc.owner_key=m.owner_key AND mc.message_id=m.id
        LEFT JOIN documents d ON d.owner_key=mc.owner_key AND d.id=mc.document_id
             AND d.deleted_at IS NULL AND d.ingestion_status='ready'
        LEFT JOIN document_chunks x ON x.owner_key=d.owner_key AND x.document_id=d.id
             AND x.id=mc.chunk_id AND x.deleted_at IS NULL
        ORDER BY m.chat_seq,mc.ordinal""", params)
    groups = [(seq, list(group)) for seq, group in groupby(rows, lambda item: item["chat_seq"])]
    groups_page = groups[:limit]
    assistants = [group[0] for _, group in groups_page if group[0]["role"] == "assistant"]
    metadata = history_metadata(db, actor, ident, [row["id"] for row in assistants],
        allowed=any(row["history_metadata_allowed"] for row in assistants))
    items = [restore_message(group, metadata.get(group[0]["id"])) for _, group in groups_page]
    data = {"items": items, "next_cursor": str(groups[limit-1][0]) if len(groups)>limit else None}
    # The receipt can only acknowledge an assistant row on this owner's
    # actual visible page, never a sentinel, sibling thread or user row.
    if receipt_key is not None and groups_page:
        receipt = groups_page[0][1][0]["history_receipt_id"]
        if receipt and any(item["role"] == "assistant" and item["id"] == receipt for item in items):
            data["acknowledged_id"] = receipt
    return data


def save_turn(db, actor, ident, body, result, sources, *, include_user_id=False):
    user_write = db.execute("""
        INSERT INTO messages(owner_key,thread_id,role,content,locale)
        VALUES (%s,%s,'user',%s,%s)""" + (" RETURNING id::text" if include_user_id else ""),
        (actor, ident, body.question, body.locale))
    user = user_write.fetchone() if include_user_id else None
    row = db.execute("""
        INSERT INTO messages(owner_key,thread_id,role,content,locale,answer_kind,citation_count)
        VALUES (%s,%s,'assistant',%s,%s,%s,%s) RETURNING id::text""",
        (actor, ident, result["text"], result["locale"], result["kind"], len(result["citations"]))).fetchone()
    authorized = {source["chunk_id"]: source for source in sources}
    for ordinal, citation in enumerate(result["citations"], 1):
        source = authorized[citation["chunk_id"]]
        quote = citation["quote"]
        start = source["quote"].index(quote)
        db.execute("""
            INSERT INTO message_citations(owner_key,message_id,document_id,chunk_id,
                                          ordinal,quote_start,quote_end,quote_hash)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", (
            actor, row["id"], source["document_id"], source["chunk_id"], ordinal,
            start, start + len(quote), digest(source["page_or_section"], quote)))
    return {**row, "user_id": user["id"]} if include_user_id else row


@router.get("/threads/{ident}/messages")
def history(request: Request, ident: UUID, cursor: int = Query(0, ge=0),
            limit: int = Query(20, ge=1, le=50), actor=Depends(require_actor)):
    with transaction(actor, consent=True) as db:
        thread(db, actor, ident)
        # A lost POST can be reconciled without replaying it. The canonical
        # key is scoped to this actor and only the selected visible page.
        key = _history_receipt_key(request.headers.get("Idempotency-Key"))
        data = messages(db, actor, ident, cursor, limit, receipt_key=key)
        return response(request, data)


STOP = set("the is are do does did a an on for to of my in and what when where how who which "
           "can you me tell about this that please course material materials "
           "как когда что это где мне по на для из мен не қашан қай".split())


def search_query(question):
    terms = [word for word in re.findall(r"\w{2,}", question) if word.lower() not in STOP]
    return " ".join(terms) or question


GENERIC = set("due deadline deadlines date dates assignment assignments submit submission "
              "срок сроки сдачи дата задание задания тапсыру мерзімі күні".split())


def extract_answer(body, rows, selector=None):
    terms = set(re.findall(r"\w{2,}", body.question.lower())) - STOP
    subject = terms - GENERIC
    best, score = None, 0
    for row in rows:
        # Rank the actual excerpt. A deadline word elsewhere in a chunk is
        # insufficient evidence for a named assignment.
        for part in re.split(r"(?<=[.!?])\s+|[\r\n]+", row["quote"]):
            hits = [m for m in re.finditer(r"\w+", part) if m.group().lower() in subject]
            if not hits:
                continue
            raw = part.encode()
            for hit in hits:
                offset = max(0, len(part[:hit.start()].encode()) - 160) if len(raw) > 600 else 0
                quote = raw[offset:offset+600].decode(errors="ignore")
                words = set(re.findall(r"\w+", quote.lower()))
                if not subject.issubset(words):
                    continue
                matched = len(terms & words)
                if matched > score:
                    best, score = dict(row, quote=quote), matched
                break
    return answer(body.question, body.locale, [best] if best else [],
                  selector or (lambda q, locale, sources: sources[0]["chunk_id"]))


def _ordinary_context(db, course_id, question):
    return db.execute("""
        SELECT chunk_id::text, document_id::text, locator AS page_or_section, excerpt AS quote
        FROM public.read_context(%s,%s,4)""", (course_id,search_query(question))).fetchall()


# A filename is a source selector, not a content-search term. Do not let a
# structured answer silently ignore a named document. Accept exact visible
# single-token filenames, or an explicitly quoted name including spaces.
_FILE_SUFFIX = re.compile(r"\.(?:pdf|docx)(?!\w|\.[\w])", re.I)
_TITLE_REFERENCE = re.compile(r'(?<![\w])(?:document|file|документ\w*|файл\w*|құжат\w*)\s*:?\s*(?:"([^"\r\n]+)"|«([^»\r\n]+)»)', re.I)
_FILE_REFERENCE = re.compile(r'"([^"\r\n]+\.(?:pdf|docx))"|«([^»\r\n]+\.(?:pdf|docx))»|(?<![\w./\\-])([\w.-]+\.(?:pdf|docx))(?!\w|\.[\w])', re.I)
# Unquoted filenames require a syntactic source boundary, not simply a
# suffix of arbitrary preceding words in the question. Unknown multiword
# names must be quoted or chosen explicitly.
_SOURCE_CUE = re.compile(r"(?<![\w])(?:in|from|of|for|file|document|в|из|по|файл(?:е|а|у|ом)?|документ(?:е|а|у|ом)?|құжат(?:та|тан|тың|қа|ты)?)$", re.I)
_LOCAL_SCOPE_TEXT = {
    "en": "Choose one ready course document, or name its exact filename in quotes. I cannot verify a single source for this question.",
    "ru": "Выберите один готовый документ курса или укажите его точное имя файла в кавычках. Не удалось однозначно определить источник для этого вопроса.",
    "kk": "Курстың бір дайын құжатын таңдаңыз немесе файлдың нақты атауын тырнақшаға алыңыз. Бұл сұрақ үшін бір дереккөзді нақты анықтай алмадым.",
}


def _reference_spans(question):
    # A quoted filename can also be introduced by a document label. Count
    # only its enclosing source designation, not two separate requests.
    titles = list(_TITLE_REFERENCE.finditer(question))
    refs = list(_FILE_REFERENCE.finditer(question))
    suffixes = list(_FILE_SUFFIX.finditer(question))
    if len(refs) != len(suffixes):
        return None
    return sorted(titles + [r for r in refs if not any(t.start() <= r.start() and r.end() <= t.end() for t in titles)],
                  key=lambda r:r.start())


def _file_references(question, known_labels=None):
    # For unquoted tokens consider the longest exact existing filename
    # ending at that suffix. Never silently pick QA12.docx when the actual
    # question identifies New QA12.docx. If the full alias boundary is
    # malformed or overlapping, clarify instead. No fuzzy name matching.
    spans = _reference_spans(question)
    if spans is None:
        return None, question
    names, parts = [], []
    previous = 0
    for ref in spans:
        label = next(g for g in ref.groups() if g is not None).casefold()
        start, end = ref.span()
        if ref.re is _FILE_REFERENCE and ref.lastindex==3:
            prefix = question[:end].casefold()
            longer = {name for name in (known_labels or ()) if len(name)>len(label)
                      and name.endswith(label) and prefix.endswith(name)}
            if longer:
                # Exact case-folded name matches only at a real preceding
                # boundary, with no path/token prefix. Duplicate aliases
                # are rejected later across all current documents.
                longest = max(longer,key=len)
                candidates = [i for i in range(start) if question[i:end].casefold()==longest]
                if len(candidates)!=1:
                    return None, question
                start = candidates[0]
                if start and (question[start-1].isalnum() or question[start-1] in '_.-/\\'):
                    return None, question
                label = longest
            # The preliminary plan is extracted before ownership is loaded;
            # the actual source chooser alone accepts exact known labels.
            # After longest-name resolution, require a reliable left cue.
            if known_labels is not None:
                before = question[:start].rstrip()
                if before and before[-1] not in '(:,;[' and not _SOURCE_CUE.search(before):
                    return None, question
        if start < previous:
            return None, question
        parts.append(question[previous:start]); parts.append(' ')
        names.append(label); previous=end
    parts.append(question[previous:])
    return names, ''.join(parts).strip() or question


def _local_source(db, actor, course_id, question, selected):
    """Resolve one current owned ready source; no cross-course answer fallback."""
    refs, clean = _file_references(question)
    if refs is None:
        return None, question
    docs = db.execute("""
        SELECT d.id::text AS document_id,d.title,d.ingestion_status
        FROM documents d JOIN courses c ON c.owner_key=d.owner_key AND c.id=d.course_id
        WHERE d.owner_key=%s AND d.course_id=%s AND d.deleted_at IS NULL AND c.deleted_at IS NULL
        ORDER BY d.id FOR SHARE OF c,d""", (actor, course_id)).fetchall()
    ready = {row['document_id'] for row in docs if row['ingestion_status']=='ready'}
    if selected is not None and str(selected) not in ready:
        return None, question
    if refs:
        names = {row['document_id']:{row['title'].casefold()} for row in docs}
        uploads = db.execute("""
            SELECT i.document_id::text,i.original_filename FROM public.upload_intents i
            JOIN documents d ON d.owner_key=i.owner_key AND d.id=i.document_id AND d.course_id=i.course_id
            WHERE i.owner_key=%s AND i.course_id=%s AND i.status='ready' AND d.deleted_at IS NULL
            FOR SHARE OF i,d""", (actor, course_id)).fetchall()
        for row in uploads:
            if row['document_id'] in names:
                names[row['document_id']].add(row['original_filename'].casefold())
        refs, clean = _file_references(question, {label for aliases in names.values() for label in aliases})
        if not refs:
            return None, question
        matches = [{ident for ident, labels in names.items() if ref in labels} for ref in refs]
        if any(len(found)!=1 for found in matches):
            return None, question
        exact = set().union(*matches)
        if len(exact)!=1 or not exact <= ready or (selected is not None and str(selected) not in exact):
            return None, question
        return next(iter(exact)), clean
    if selected is not None:
        return str(selected), question
    return (next(iter(ready)), question) if len(ready)==1 else (None, question)


def search_slot(db, thread_id, *, local):
    if not local:
        return db.execute("""SELECT pg_try_advisory_xact_lock(73119,1)
                              OR pg_try_advisory_xact_lock(73119,2) AS ok""").fetchone()["ok"]

    from psycopg.errors import LockNotAvailable

    # Two local searches at a time. Queue bursts by server-generated thread
    # UUID. A savepoint lets us persist a terminal 429 on the 3s lock timeout.
    try:
        with db.transaction():
            db.execute("SELECT pg_advisory_xact_lock(73120,%s)", (thread_id.int % 2,))
        return True
    except LockNotAvailable:
        return False


@dataclass(frozen=True)
class _GroqWriter:
    tag: str
    deployment_id: str
    git_sha: str
    production_ref: str
    key_digest: str = field(repr=False)
    secret: str = field(repr=False)


def _ordinary_groq_writer():
    # Preview/local always use local extraction. Never read their key.
    if (os.getenv("VERCEL") != "1" or os.getenv("VERCEL_ENV") != "production"
            or os.getenv("VERCEL_TARGET_ENV") != "production"
            or os.getenv("SMARTCAMPUS_RELEASE_MODE") != "workspace"
            or os.getenv("SMARTCAMPUS_WORKSPACE_SERVICE") != "1"
            or os.getenv("SMARTCAMPUS_WORKSPACE_AUTH") != "1"
            or os.getenv("SMARTCAMPUS_AI_MODE") != "groq"
            or os.getenv("SMARTCAMPUS_ORDINARY_GROQ_FREE_GATE") != "prod-shared-personal-v1"
            or not groq_request_logging_safe()):
        return None
    if (os.getenv("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE")==GROQ_STANDING_MODE
            and (os.getenv(GROQ_STANDING_GATE)!=GROQ_STANDING_VERSION
                 or os.getenv(PROFESSIONAL_HELP_GATE)!=PROFESSIONAL_HELP_MODE)):
        return None  # Independent withdrawal does not need to load any key.
    deployment = os.getenv("VERCEL_DEPLOYMENT_ID", "")
    git_sha = os.getenv("VERCEL_GIT_COMMIT_SHA", "")
    project = os.getenv("SMARTCAMPUS_PRODUCTION_SUPABASE_REF", "")
    distinct_preview = os.getenv("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "")
    tag = os.getenv("SMARTCAMPUS_ORDINARY_GROQ_ACCOUNT_TAG", "")
    if (not re.fullmatch(r"dpl_[A-Za-z0-9]{8,64}", deployment)
            or not re.fullmatch(r"[a-f0-9]{40}", git_sha)
            or not re.fullmatch(r"[a-z0-9]{20}", project)
            or not re.fullmatch(r"[a-z0-9]{20}", distinct_preview)
            or distinct_preview == project
            or os.getenv("SMARTCAMPUS_SUPABASE_URL") != f"https://{project}.supabase.co"
            or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{7,63}", tag)):
        return None
    # The legacy key is intentionally never read or used by this pinned writer.
    secret = os.getenv("SMARTCAMPUS_GROQ_PRODUCTION_KEY", "")
    if not re.fullmatch(r"gsk_[!-~]{16,252}", secret, re.ASCII):
        return None
    return _GroqWriter(tag, deployment, git_sha, project, sha256(secret.encode("ascii")).hexdigest(), secret)


@dataclass(frozen=True, slots=True)
class _GroqPayloadPin:
    document_id: UUID
    chunk_id: UUID
    locale: str
    question_sha256: str = field(repr=False)
    quote_sha256: str = field(repr=False)


def _ordinary_payload_pin(question, locale, sources):
    # Match the exact bytes fed to the short selector. No byte rewriting,
    # heuristic redaction or apparent lack of PII qualifies an input.
    if (type(question) is not str or locale not in ("en","ru","kk")
            or type(sources) is not list or len(sources) != 1):
        return None
    try:
        s = sources[0]
        q = question.encode("utf-8")
        excerpt = s["quote"].encode("utf-8")
        document, chunk = UUID(s["document_id"]), UUID(s["chunk_id"])
        if not (0 < len(q) <= 600 and 0 < len(excerpt) <= 600):
            return None
    except (AttributeError, KeyError, TypeError, ValueError, UnicodeError):
        return None
    return _GroqPayloadPin(document, chunk, locale,
                           sha256(q).hexdigest(), sha256(excerpt).hexdigest())


def _ordinary_payload_is_eligible(db, writer, pin, approved):
    if type(approved) is not _GroqPayloadPin:
        return False
    try:
        if not db.execute("""SELECT to_regprocedure(
            'smartcampus_private.ordinary_groq_payload_eligible(uuid,uuid,text,text,text)') IS NOT NULL AS ok
            """).fetchone()["ok"]:
            return False
        _bind_ordinary_marker_context(db, writer, pin)
        row = db.execute("""SELECT smartcampus_private.ordinary_groq_payload_eligible(
            %s,%s,%s,%s,%s) AS allowed""",
            (approved.document_id,approved.chunk_id,approved.locale,
             approved.question_sha256,approved.quote_sha256)).fetchone()
        return bool(row and row["allowed"] is True)
    except (KeyError, TypeError, ValueError):
        return False


def _ordinary_standing_pair(actor,writer):
    if writer is None or os.getenv(GROQ_STANDING_GATE)!=GROQ_STANDING_VERSION:
        return None
    try:
        from ...services.assistant.production_bootstrap import resolve_production
        resolver=resolve_production(os.environ,actor,ordinary_only=True)
        pair=resolve_groq_standing_authority(resolver,actor,writer.tag,writer.key_digest)
        if pair is None:return None
        pin,grant=pair
        if not (_ordinary_release_pin_matches(writer,pin) and _professional_grant(grant)
                and _ordinary_recipient_matches(writer,grant) and pin.accepts(grant)):
            return None
        return pair
    except Exception:
        return None


def _ordinary_release_pin(actor, writer):
    # Must run outside the writer transaction: the verifier reads through
    # its own scoped connection and the workspace profile lock is exclusive.
    if writer is None:
        return None
    try:
        from ...services.assistant.production_bootstrap import resolve_production
        resolver = resolve_production(os.environ, actor, ordinary_only=True)
        if os.getenv('SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE')==GROQ_STANDING_MODE:
            paired=resolve_groq_standing_authority(resolver,actor,writer.tag,writer.key_digest)
            pin=paired[0] if paired is not None else None
        else:
            pin = resolver.personal_marker_pin(actor) if resolver is not None else None
    except Exception:
        return None  # No raw signing, DB or platform diagnostics in ordinary chat.
    return pin if _ordinary_release_pin_matches(writer, pin) else None


def _ordinary_recipient_grant(actor,writer):
    if writer is None or os.getenv(PROFESSIONAL_HELP_GATE)!=PROFESSIONAL_HELP_MODE:
        return None
    try:
        from ...services.assistant.production_bootstrap import resolve_production
        resolver=resolve_production(os.environ,actor,ordinary_only=True)
        if os.getenv('SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE')==GROQ_STANDING_MODE:
            paired=resolve_groq_standing_authority(resolver,actor,writer.tag,writer.key_digest)
            grant=paired[1] if paired is not None else None
        else:
            grant=resolver.ordinary_recipient_pin(actor,writer.tag,writer.key_digest) if resolver is not None else None
    except Exception:
        return None
    # All real production calls now require the separately named, signed
    # professional authority. Never use the legacy catalog or manual pilot.
    return grant if _professional_grant(grant) and _ordinary_recipient_matches(writer,grant) else None


def _professional_grant(grant):
    return (type(grant) is OrdinaryGroqGrant and grant.professional_use_class in PROFESSIONAL_CLASSES
            and grant.proof_class == "approved_public_nonpersonal"
            and grant.notice == PROFESSIONAL_NOTICE and grant.notice_sha256 == PROFESSIONAL_NOTICE_SHA256
            and type(grant.public_catalog_sha256) is str and re.fullmatch(r"[a-f0-9]{64}",grant.public_catalog_sha256)
            and grant.public_catalog_sha256 != "0"*64
            and type(grant.agreement_evidence_sha256) is str
            and re.fullmatch(r"[a-f0-9]{64}",grant.agreement_evidence_sha256)
            and grant.agreement_evidence_sha256 != "0"*64)


def _ordinary_recipient_matches(writer,grant):
    standing=os.getenv('SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE')==GROQ_STANDING_MODE
    if type(grant) is not OrdinaryGroqGrant or standing!=(grant.standing_base is not None):return False
    return (writer is not None and type(grant) is OrdinaryGroqGrant
            and grant.deployment_id==writer.deployment_id and grant.account_tag==writer.tag
            and grant.key_sha256==writer.key_digest and time()<grant.expires_at
            and ((_professional_grant(grant) and os.getenv(PROFESSIONAL_HELP_GATE)==PROFESSIONAL_HELP_MODE)
                 or (grant.professional_use_class is None and
                     (grant.public_catalog_sha256 is None or os.getenv(PUBLIC_HELP_GATE)==PUBLIC_HELP_MODE))))


def _set_recipient_credentials(db,grant):
    db.execute("""SELECT set_config('smartcampus.groq_recipient_seq',%s,true),
       set_config('smartcampus.groq_capsule_sha256',%s,true),set_config('smartcampus.groq_manifest_sha256',%s,true),
       set_config('smartcampus.groq_recipient_expires',%s,true),set_config('smartcampus.groq_notice_version',%s,true),
       set_config('smartcampus.groq_notice_sha256',%s,true),set_config('smartcampus.groq_proof_class',%s,true),
       set_config('smartcampus.groq_evidence_sha256',%s,true),
       set_config('smartcampus.groq_public_catalog_sha256',%s,true),
       set_config('smartcampus.groq_professional_use_class',%s,true),
       set_config('smartcampus.groq_agreement_evidence_sha256',%s,true)""",
       (str(grant.sequence),grant.capsule_sha256,grant.manifest_sha256,str(grant.expires_at),
        grant.notice,grant.notice_sha256,grant.proof_class,grant.evidence_sha256,grant.public_catalog_sha256 or "",
        grant.professional_use_class or "",grant.agreement_evidence_sha256 or ""))


def _bind_recipient_credentials(db,grant):
    _set_recipient_credentials(db,grant)
    if grant.professional_use_class is not None:
        if not _professional_grant(grant):
            raise HTTPException(503,"provider_unavailable")
        # An old native catalog cannot admit R2 even when every other flag
        # is on; independently verify the current institutional epoch.
        installed=db.execute("""SELECT to_regprocedure(
              'smartcampus_private.ordinary_groq_professional_help_epoch(text,text)') IS NOT NULL AS ok""").fetchone()
        if not installed or installed["ok"] is not True:
            raise HTTPException(503,"provider_unavailable")
        ready=db.execute("""SELECT smartcampus_private.ordinary_groq_professional_help_epoch(%s,%s) AS epoch""",
                         (grant.public_catalog_sha256,grant.professional_use_class)).fetchone()
        if not ready or type(ready["epoch"]) is not UUID:
            raise HTTPException(503,"provider_unavailable")
        return
    if grant.public_catalog_sha256 is not None:
        # An old/partial deployment cannot interpret the catalog-only grant.
        # Never let R5's manual permit authorize it after setting a new GUC.
        installed=db.execute("""SELECT to_regprocedure(
          'smartcampus_private.ordinary_groq_public_help_grant(text)') IS NOT NULL AS ok""").fetchone()
        if not installed or installed["ok"] is not True:
            raise HTTPException(503,"provider_unavailable")
        ready=db.execute("""SELECT smartcampus_private.ordinary_groq_public_help_grant(%s) AS ok""",
                         (grant.public_catalog_sha256,)).fetchone()
        if not ready or ready["ok"] is not True:
            raise HTTPException(503,"provider_unavailable")


def _is_catalog_help_pair(grant,payload):
    if grant.public_catalog_sha256 is None:
        return True
    item=next((row for row in PUBLIC_HELP if row[0]=="withdraw-groq-consent"),None)
    return (type(payload) is _GroqPayloadPin and item is not None and payload.locale=="en"
            and payload.question_sha256==sha256(item[1].encode("ascii")).hexdigest()
            and payload.quote_sha256==sha256(item[2].encode("ascii")).hexdigest())


def _find_recipient_epoch(db,writer,pin,grant,payload):
    if (type(payload) is not _GroqPayloadPin or not _ordinary_recipient_matches(writer,grant)
            or not _is_catalog_help_pair(grant,payload)):
        return None
    if not db.execute("""SELECT to_regprocedure(
      'smartcampus_private.ordinary_groq_find_consent(uuid,uuid,text,text,text)') IS NOT NULL AS ok""").fetchone()["ok"]:
        return None
    _bind_ordinary_marker_context(db,writer,pin)
    try:
        _bind_recipient_credentials(db,grant)
    except HTTPException:
        return None
    row=db.execute("""SELECT smartcampus_private.ordinary_groq_find_consent(%s,%s,%s,%s,%s) AS epoch""",
       (payload.document_id,payload.chunk_id,payload.locale,payload.question_sha256,payload.quote_sha256)).fetchone()
    return row["epoch"] if row and type(row["epoch"]) is UUID else None


def _bind_recipient_receipt(db,operation,grant,epoch,payload):
    if not _is_catalog_help_pair(grant,payload):
        raise HTTPException(503,"provider_unavailable")
    _bind_recipient_credentials(db,grant)
    row=db.execute("""SELECT smartcampus_private.ordinary_groq_bind_recipient(%s,%s,%s,%s,%s,%s,%s) AS ok""",
       (operation,epoch,payload.document_id,payload.chunk_id,payload.locale,
        payload.question_sha256,payload.quote_sha256)).fetchone()
    if not row or row["ok"] is not True:
        raise HTTPException(503,"provider_unavailable")


def _recipient_live(db,operation,writer,pin,grant):
    if not _ordinary_recipient_matches(writer,grant):
        return False
    _bind_ordinary_marker_context(db,writer,pin)
    try:
        _bind_recipient_credentials(db,grant)
    except HTTPException:
        return False
    row=db.execute("""SELECT smartcampus_private.ordinary_groq_recipient_live(%s) AS ok""",(operation,)).fetchone()
    return bool(row and row["ok"] is True)


def _ordinary_release_pin_matches(writer, pin):
    if os.getenv('SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE')==GROQ_STANDING_MODE:
        return (os.getenv(GROQ_STANDING_GATE)==GROQ_STANDING_VERSION and type(pin) is GroqStandingPin and pin.matches(writer) and pin.identity_current())
    return (writer is not None and type(pin) is ReleaseSequencePin and pin.standing_generation is None
            and pin.deployment_id == writer.deployment_id and time() < pin.expires_at)


def _lock_ordinary_release(db,pin,grant):
    if type(pin) is GroqStandingPin:
        from psycopg.types.json import Jsonb
        if not pin.accepts(grant):
            raise HTTPException(503,"provider_unavailable")
        row=db.execute("SELECT smartcampus_private.ordinary_groq_standing_base(%s) AS allowed",
                       (Jsonb(pin.native()),)).fetchone()
        if row!={"allowed":True}:raise HTTPException(503,"provider_unavailable")
    else:
        lock_release_pin(db,pin)


def _ordinary_release_still_live(actor, operation, writer, pin, grant):
    if not _ordinary_release_pin_matches(writer, pin) or writer != _ordinary_groq_writer():
        return False
    try:
        # The exact signed pair and static host were cryptographically
        # verified before mark; each physical boundary revalidates local
        # platform identity and both current signed native heads, key state,
        # exact immutable pinned recipient, consent and short launch lease.
        # Do not consume the five-second launch window with duplicate
        # remote signature-resolution transactions before each TLS write.
        with transaction(actor) as db:
            _bind_ordinary_marker_context(db, writer, pin)
            if type(pin) is GroqStandingPin:
                if not pin.accepts(grant) or not pin.identity_current():return False
                _set_recipient_credentials(db,grant)
                row=db.execute("""SELECT smartcampus_private.ordinary_check_personal_launch(%s)
                       AND smartcampus_private.ordinary_groq_recipient_live(%s) AS allowed""",
                       (operation,operation)).fetchone()
                return bool(row and row["allowed"] is True and pin.identity_current()
                            and _ordinary_release_pin_matches(writer,pin))
            _lock_ordinary_release(db,pin,grant)
            row = db.execute("""SELECT smartcampus_private.ordinary_check_personal_launch(%s)
                               AS allowed""", (operation,)).fetchone()
            if not row or row["allowed"] is not True or not _recipient_live(db,operation,writer,pin,grant):
                return False
    except Exception:
        return False
    return _ordinary_release_pin_matches(writer, pin)


def _bind_ordinary_marker_context(db, writer, pin):
    if type(pin) is GroqStandingPin:
        from ...services.ordinary_groq_authority import canonical
        db.execute("SELECT set_config('smartcampus.groq_standing_pin',%s,true)",(canonical(pin.native()),))
    db.execute("""SELECT pg_catalog.set_config('smartcampus.groq_account_tag',%s,true),
        pg_catalog.set_config('smartcampus.groq_deployment_id',%s,true),
        pg_catalog.set_config('smartcampus.groq_git_sha',%s,true),
        pg_catalog.set_config('smartcampus.groq_production_ref',%s,true),
        pg_catalog.set_config('smartcampus.groq_key_sha256',%s,true),
        pg_catalog.set_config('smartcampus.personal_issue_seq',%s,true),
        pg_catalog.set_config('smartcampus.personal_revoke_seq',%s,true),
        pg_catalog.set_config('smartcampus.personal_expires_epoch',%s,true)""",
        (writer.tag, writer.deployment_id, writer.git_sha, writer.production_ref, writer.key_digest,
         str(pin.issue_sequence), str(pin.revoke_sequence), str(pin.expires_at)))


def admit(db, actor, operation, budget, writer, pin):
    from psycopg.errors import RaiseException

    if not _ordinary_release_pin_matches(writer, pin) or writer != _ordinary_groq_writer():
        raise HTTPException(503, "provider_unavailable")
    # An older deployment/schema or the local disposable trial is not a
    # canonical meter. Both native wrappers must be present before reserving.
    if not db.execute("""SELECT to_regprocedure(
            'smartcampus_private.ordinary_groq_writer_ready(smartcampus_private.ordinary_groq_policy)') IS NOT NULL
        AND to_regprocedure('smartcampus_private.ordinary_begin_with_personal(uuid)') IS NOT NULL
        AND to_regprocedure('smartcampus_private.ordinary_settle_with_personal(uuid,text)') IS NOT NULL
        AND to_regprocedure('smartcampus_private.ordinary_check_personal_launch(uuid)') IS NOT NULL
        AS ok""").fetchone()["ok"]:
        raise HTTPException(503, "provider_unavailable")
    _bind_ordinary_marker_context(db, writer, pin)
    try:
        reservation = db.execute("SELECT * FROM smartcampus_private.reserve_ai(%s,'registered',%s,%s)",
                                 (operation, actor, budget)).fetchone()
        if not reservation["created"]:
            raise HTTPException(409, "operation_conflict")
        # The wrapper performs the existing vendor mark and the exact same
        # actor/operation canonical mark in this one savepoint. Convert the
        # database lease without depending on clocks agreeing between hosts.
        started = monotonic()
        mark = db.execute("""SELECT m.result, CASE WHEN m.launch_not_after IS NOT NULL THEN
            floor(extract(epoch FROM (least(m.launch_not_after,to_timestamp(%s)) -
                clock_timestamp())) * 1000)::integer END AS remaining_ms
            FROM smartcampus_private.ordinary_begin_with_personal(%s) m""",
            (pin.expires_at,operation)).fetchone()
        result = mark["result"] if mark else None
        if result in ("assistant_daily_limit", "assistant_rate_limit", "personal_window_refresh"):
            raise HTTPException(429, "chat_limit")
        if result in ("already_marked", "operation_conflict"):
            raise HTTPException(409, "operation_conflict")
        if result != "newly_marked" or type(mark["remaining_ms"]) is not int or not 0 < mark["remaining_ms"] <= 5000:
            raise HTTPException(503, "provider_unavailable")
        deadline = started + mark["remaining_ms"] / 1000
        if deadline - monotonic() < PERSONAL_MARK_MIN_REMAINING_SECONDS:
            raise HTTPException(429, "chat_limit")
        return deadline
    except RaiseException as exc:
        if exc.diag.message_primary in ("ai_quota_reached", "ai_in_flight_limit_reached"):
            raise HTTPException(429, "chat_limit") from None
        if exc.diag.message_primary == "groq_capacity_unverified":
            raise HTTPException(503, "provider_unavailable") from None
        raise


def _prepare_ordinary_mark(db, actor, operation, writer, pin, grant, epoch, approved, fence_deadline):
    # Keep the marker savepoint open through the caller's immediate COMMIT.
    # Releasing it here adds a SQL round trip after the last deadline check.
    db.execute("SAVEPOINT ordinary_groq_precommit")
    try:
        if type(pin) is GroqStandingPin:
            _bind_ordinary_marker_context(db,writer,pin)
            _lock_ordinary_release(db,pin,grant)
        if grant.public_catalog_sha256 is not None:
            if not _is_catalog_help_pair(grant,approved):
                raise HTTPException(503,"provider_unavailable")
            _bind_recipient_credentials(db,grant)
        canonical_deadline = admit(db, actor, operation, 1500, writer, pin)
        _bind_recipient_receipt(db,operation,grant,epoch,approved)
        recipient_deadline = monotonic() + (grant.expires_at - time())
        deadline = min(fence_deadline, canonical_deadline, recipient_deadline)
        if deadline - monotonic() < PERSONAL_MARK_MIN_REMAINING_SECONDS:
            raise HTTPException(429, "chat_limit")
        return deadline
    except Exception:
        db.execute("ROLLBACK TO SAVEPOINT ordinary_groq_precommit")
        db.execute("RELEASE SAVEPOINT ordinary_groq_precommit")
        raise


def settle(db, operation, tokens, outcome):
    db.execute("SELECT * FROM smartcampus_private.settle_ai(%s,%s,%s,%s)",
               (operation, tokens or 0, outcome, tokens is None))
    # Keep the vendor ledger as sole owner of token units. Do not release
    # the personal unit or reopen a Groq attempt even on upstream 429.
    settled = db.execute("""SELECT smartcampus_private.ordinary_settle_with_personal(%s,%s) AS status""",
        (operation, "uncertain" if tokens is None else "terminal")).fetchone()
    if not settled or settled["status"] not in ("settled", "already_settled"):
        # Atomic paired settlement failure leaves the prior gross mark and
        # pending receipt, never a published unsafe answer or a new send.
        raise HTTPException(503, "provider_unavailable")


def _settle_recipient_only(db,operation,tokens,outcome):
    row=db.execute("""SELECT smartcampus_private.ordinary_groq_settle_owned(%s,%s,%s) AS state""",
                   (operation,tokens,outcome)).fetchone()
    if not row or row["state"] not in ("settled","already_settled"):
        raise HTTPException(503,"provider_unavailable")


class OrdinaryGroqConsent(Payload):
    accepted: StrictBool
    notice_version: str | None = Field(default=None,min_length=1,max_length=64)
    notice_sha256: str | None = Field(default=None,pattern=r"^[a-f0-9]{64}$")
    expected_revision: int | None = Field(default=None,strict=True,ge=0,le=9007199254740990)


def _groq_consent_authority(actor):
    writer = _ordinary_groq_writer()
    if os.getenv('SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE')==GROQ_STANDING_MODE:
        pair=_ordinary_standing_pair(actor,writer)
        return (writer,*pair) if pair is not None else (None,None,None)
    pin = _ordinary_release_pin(actor, writer)
    grant = _ordinary_recipient_grant(actor, writer) if pin is not None else None
    return writer, pin, grant


def _groq_consent_available(db, authority):
    writer,pin,grant = authority
    if (not _ordinary_release_pin_matches(writer,pin) or not _ordinary_recipient_matches(writer,grant)
            or (type(pin) is GroqStandingPin and not pin.accepts(grant)) or writer != _ordinary_groq_writer()):
        return False
    try:
        with db.transaction():
            marker=db.execute("""SELECT to_regprocedure(
                'smartcampus_private.ordinary_groq_consent_available()') IS NOT NULL AS ok""").fetchone()
            if not marker or marker["ok"] is not True:
                return False
            _bind_ordinary_marker_context(db,writer,pin)
            _bind_recipient_credentials(db,grant)
            row=db.execute("""SELECT smartcampus_private.ordinary_groq_consent_available() AS ok""").fetchone()
            return bool(row and row["ok"] is True)
    except Exception:
        return False


def _ordinary_groq_privacy(db,authority):
    closed={"configured":False,"available":False,"accepted":False,"withdrawable":False}
    marker=db.execute("""SELECT to_regprocedure('smartcampus_private.ordinary_groq_notice_status()')
                      IS NOT NULL AS ok""").fetchone()
    if not marker or marker["ok"] is not True:
        return closed
    row=db.execute("SELECT * FROM smartcampus_private.ordinary_groq_notice_status()").fetchone()
    if not row:
        return closed
    # Mixed schema may still express an existing opt-in under R5. It can
    # withdraw that record but must not advertise availability before SQL R6.
    withdrawable=row.get("withdrawable",row["accepted"]) is True
    version,digest=row["version"],row["notice_sha256"]
    professional=(version,digest)==(PROFESSIONAL_NOTICE,PROFESSIONAL_NOTICE_SHA256)
    legacy=(version,digest)==(GROQ_NOTICE,GROQ_NOTICE_SHA256)
    writer,pin,grant=authority
    exact=(professional and _professional_grant(grant)) or (legacy and grant is not None and grant.professional_use_class is None)
    available=exact and _groq_consent_available(db,authority)
    link_available=professional and available
    if (professional and _professional_grant(grant) and not available
            and _ordinary_release_pin_matches(writer,pin) and _ordinary_recipient_matches(writer,grant)):
        # The exact reviewed artifact may be linked BEFORE new opt-in, but
        # only for the independently authorized cohort and signed writer.
        try:
            with db.transaction():
                _bind_ordinary_marker_context(db,writer,pin)
                _bind_recipient_credentials(db,grant)
                link_available=True
        except Exception:
            pass
    if not available and not withdrawable and not link_available:
        return closed
    # Unrecognised old notice must never be presented as a positive offer.
    result={"configured":True,"available":available,"accepted":available and row["accepted"] is True,
            "withdrawable":withdrawable,"recipient":PROFESSIONAL_RECIPIENT if professional else GROQ_RECIPIENT,
            "notice_version":PROFESSIONAL_NOTICE if professional else GROQ_NOTICE,
            "notice_sha256":PROFESSIONAL_NOTICE_SHA256 if professional else GROQ_NOTICE_SHA256,
            "disclosure":PROFESSIONAL_DISCLOSURE if professional else GROQ_DISCLOSURE}
    if professional:
        result["link_available"]=link_available
    # A current signed positive offer must also have ordered native consent.
    if os.getenv('SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE')==GROQ_STANDING_MODE:
        marker=db.execute("SELECT to_regprocedure('smartcampus_private.ordinary_groq_consent_revision()') IS NOT NULL AS ok").fetchone()
        revision=db.execute("SELECT smartcampus_private.ordinary_groq_consent_revision() AS revision").fetchone() if marker and marker["ok"] is True else None
        value=revision["revision"] if revision else None
        if type(value) is int and 0<=value<=9007199254740991:
            result["consent_revision"]=value
        else:
            result.update(available=False,accepted=False,link_available=False)
            if not withdrawable:return closed
    return result


@router.get("/courses/{ident}/chat/groq-questions")
def ordinary_groq_public_questions(request:Request,ident:UUID,actor=Depends(require_actor)):
    """Public draft hints only, never an admission or an external request."""
    if request.url.query:
        raise HTTPException(422,"invalid_request")
    authority = _groq_consent_authority(actor)
    writer,pin,grant = authority
    questions = []
    with transaction(actor) as db:
        course(db,actor,ident)
        if grant is None or grant.proof_class!="approved_public_nonpersonal":
            return response(request,{"locale":"en","questions":questions})
        try:
            with db.transaction():
                db.execute("SELECT set_config('statement_timeout','1500ms',true)")
                # The first check includes the active combined Groq lane;
                # each candidate separately requires current recipient consent
                # and the native exact actor/source/question permit.
                if not _groq_consent_available(db,authority):
                    return response(request,{"locale":"en","questions":questions})
                for key,question,quote in PUBLIC_HELP:
                    if _professional_grant(grant) and key!="withdraw-groq-consent":
                        continue
                    if plan(question,"en").fields:
                        continue
                    rows = _ordinary_context(db,ident,question)
                    chosen = extract_answer(Question(question=question,locale="en"),rows)
                    citations = chosen["citations"]
                    if chosen["kind"]!="grounded" or len(citations)!=1 or citations[0]["quote"]!=quote:
                        continue
                    approved = _ordinary_payload_pin(question,"en",citations)
                    if approved is None:
                        continue
                    # A sub-quote within a private upload is never a hint.
                    # Only its exact full public help paragraph in this
                    # course, as selected by the normal route, is eligible.
                    source = db.execute(SOURCES + """
                       AND d.course_id=%s AND d.id=%s AND x.id=%s
                       AND NOT d.is_syllabus AND x.excerpt=%s
                       FOR SHARE OF c,d,x""",
                       (actor,ident,approved.document_id,approved.chunk_id,quote)).fetchone()
                    if source is not None and _find_recipient_epoch(db,writer,pin,grant,approved) is not None:
                        questions.append({"id":key,"question":question})
        except DatabaseError:
            questions = []  # Mixed schema/timeout: leave the local composer usable.
    return response(request,{"locale":"en","questions":questions})


class PublicGroqHelpInstall(Payload):
    edition: Literal["smartcampus-public-groq-help-v1"]


@router.post("/courses/{ident}/chat/groq-public-help")
def install_ordinary_groq_public_help(request:Request,ident:UUID,body:PublicGroqHelpInstall,key:Key,
                                      actor=Depends(require_actor)):
    """Explicit link of a normal Ready upload, not an inference or consent action."""
    if request.url.query:
        raise HTTPException(422,"invalid_request")
    if (os.getenv(PROFESSIONAL_HELP_GATE)!=PROFESSIONAL_HELP_MODE
            and os.getenv(PUBLIC_HELP_GATE)!=PUBLIC_HELP_MODE):
        raise HTTPException(404,"resource_missing")
    writer,pin,grant=_groq_consent_authority(actor)
    if (not _ordinary_release_pin_matches(writer,pin) or not _ordinary_recipient_matches(writer,grant)
            or grant.public_catalog_sha256 is None):
        raise HTTPException(404,"resource_missing")
    with transaction(actor) as db:
        course(db,actor,ident)
        if not db.execute("""SELECT to_regprocedure(
          'smartcampus_private.ordinary_groq_attach_public_help(uuid)') IS NOT NULL AS ok""").fetchone()["ok"]:
            raise HTTPException(404,"resource_missing")
        def attach():
            _bind_ordinary_marker_context(db,writer,pin)
            _bind_recipient_credentials(db,grant)
            row=db.execute("SELECT smartcampus_private.ordinary_groq_attach_public_help(%s) AS result",
                           (ident,)).fetchone()
            if not row or row["result"] not in ("linked","already_linked"):
                raise HTTPException(404,"resource_missing")
            return {"attachment_recorded":True}
        # This receipt records an attachment only; it never claims live permit,
        # current Groq consent or availability, including on idempotent replay.
        return response(request,mutate(db,request,actor,key,body.model_dump(),attach))


@router.get("/chat/privacy/groq")
def ordinary_groq_privacy(request:Request,actor=Depends(require_actor)):
    authority=_groq_consent_authority(actor)
    with transaction(actor,consent=False) as db:
        return response(request,_ordinary_groq_privacy(db,authority))


@router.post("/chat/privacy/groq")
def write_ordinary_groq_privacy(request:Request,body:OrdinaryGroqConsent,key:Key,actor=Depends(require_actor)):
    authority=_groq_consent_authority(actor)
    with transaction(actor,consent=False) as db:
        def write():
            marker=db.execute("""SELECT to_regprocedure(
                'smartcampus_private.ordinary_groq_write_consent(boolean,text,text)') IS NOT NULL AS ok""").fetchone()
            if not marker or marker["ok"] is not True:
                # An older/dormant schema already has no Groq consent to withdraw.
                if not body.accepted:
                    return {"updated":True}
                raise HTTPException(503,"provider_unavailable")
            standing=os.getenv('SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE')==GROQ_STANDING_MODE
            if standing:
                ordered=db.execute("SELECT to_regprocedure('smartcampus_private.ordinary_groq_write_consent_revision(boolean,text,text,bigint,uuid)') IS NOT NULL AS ok").fetchone()
                if body.accepted and (not ordered or ordered["ok"] is not True or body.expected_revision is None):
                    raise HTTPException(503,"provider_unavailable")
            if body.accepted and not _groq_consent_available(db,authority):
                raise HTTPException(503,"provider_unavailable")
            if standing and ordered and ordered["ok"] is True and body.expected_revision is not None:
                row=db.execute("SELECT smartcampus_private.ordinary_groq_write_consent_revision(%s,%s,%s,%s,%s) AS result",
                    (body.accepted,body.notice_version if body.accepted else None,
                     body.notice_sha256 if body.accepted else None,body.expected_revision,key)).fetchone()
            else:
                row=db.execute("SELECT smartcampus_private.ordinary_groq_write_consent(%s,%s,%s) AS result",
                    (body.accepted,body.notice_version,body.notice_sha256)).fetchone()
            if row and row["result"]=="unavailable":
                raise HTTPException(503,"provider_unavailable")
            if row and row["result"]=="operation_conflict":
                raise HTTPException(409,"operation_conflict")
            if row is None or row["result"] not in ("accepted","revoked","replayed"):
                raise HTTPException(409,"notice_changed")
            return {"updated":True}
        mutate(db,request,actor,key,body.model_dump(),write)
        # Replay an old acceptance receipt without reinstating old consent.
        return response(request,_ordinary_groq_privacy(db,authority))


# Cap fresh commit-to-egress age from before the SQL mark. The provider
# ledger reserves a wider 20s dispatch lag horizon independently.
_GROQ_MARK_LEASE_SECONDS = 5


class _GroqBodyFence(SyncByteStream):
    def __init__(self, stream, remaining):
        self._stream = stream
        self._remaining = remaining

    def __iter__(self):
        # HTTP/1.1 consumes this stream after DNS/connect/TLS, immediately
        # before the network write. No user payload is yielded after expiry.
        for data in self._stream:
            self._remaining()
            yield data

    def close(self):
        self._stream.close()


class _GroqWireFence:
    def __init__(self, commit_mark, release_live=None, *, canonical_precommit=False):
        self._commit_mark = commit_mark
        self._release_live = release_live
        self._canonical_precommit = canonical_precommit
        self._deadline = None
        self._committed = False
        self._used = False
        self.expired = False

    def mark(self):
        if self._deadline is not None:
            raise HTTPException(503, "provider_unavailable")
        # Anchor before reserving/marking, never grant a fresh five seconds
        # to a receipt whose transaction was delayed.
        self._deadline = monotonic() + _GROQ_MARK_LEASE_SECONDS
        canonical_deadline = (self._commit_mark(self._deadline) if self._canonical_precommit
                              else self._commit_mark())
        self._committed = True
        if canonical_deadline is not None:
            self._deadline = min(self._deadline, canonical_deadline)

    def _time_remaining(self):
        if not self._committed or not groq_request_logging_safe():
            raise HTTPException(503, "provider_unavailable")
        remaining = self._deadline - monotonic()
        if not 0 < remaining <= _GROQ_MARK_LEASE_SECONDS:
            self.expired = True
            raise HTTPException(503, "provider_dispatch_expired")
        return remaining

    def _remaining(self):
        remaining = self._time_remaining()
        if self._release_live is not None:
            if not self._release_live():
                raise HTTPException(503, "provider_unavailable")
            # Approval/consent DB waits are never outside the launch window.
            remaining = self._time_remaining()
        return remaining

    def request(self, request):
        if self._used or request.method != "POST" or str(request.url) != GROQ_CHAT_URL:
            raise HTTPException(503, "provider_unavailable")
        remaining = self._remaining()
        self._used = True
        # No connection, write, or pool wait gets a new independent budget.
        timeouts = dict(request.extensions["timeout"])
        for name in ("connect", "write", "pool"):
            timeouts[name] = min(remaining, timeouts[name])
        request.extensions["timeout"] = timeouts
        request.stream = _GroqBodyFence(request.stream, self._remaining)


def select_answer(body, rows, secret, before_send, observe_usage=None, *,
                  release_live=None, eligible=None, canonical_precommit=False):
    if not secret or before_send is None or not groq_request_logging_safe():
        raise HTTPException(503, "provider_unavailable")
    tokens = 0  # Zero if no eligible excerpt or the prompt is too large.
    fence = _GroqWireFence(before_send, release_live, canonical_precommit=canonical_precommit)

    def usage(count):
        nonlocal tokens
        tokens = count if type(count) is int and 0 < count <= 1500 else None
        if observe_usage is not None:
            observe_usage(tokens)

    # Pinned HTTPS, cert verification and guarded physical writes, with
    # no HTTP headers or payload after an expired/unproven TLS handshake.
    try:
        transport = OrdinaryGroqTLSTransport(GROQ_CHAT_URL,fence._remaining,fence._time_remaining)
    except GroqWireRejected:
        raise HTTPException(503,"provider_unavailable") from None
    with HttpClient(follow_redirects=False, trust_env=False, timeout=8, http2=False,
                    transport=transport,event_hooks={"request":[fence.request]}) as http_client:
        report_limits = (log_groq_limits if os.getenv("SMARTCAMPUS_GROQ_RATE_LIMIT_OBSERVATIONS") == "1"
                         else None)
        try:
            choose = groq_selector(http_client, usage, fence.mark, report_limits, secret=secret)

            def approved_selector(question, locale, sources):
                if eligible is not None and not eligible(question,locale,sources):
                    raise HTTPException(503,"provider_unavailable")
                return choose(question,locale,sources)

            result = extract_answer(body, rows, approved_selector)
        except HTTPException:
            # Normalize any transport-local request/body expiration.
            if fence.expired:
                raise HTTPException(503, "provider_dispatch_expired") from None
            raise
    return result, tokens


@router.get("/chat/usage")
def chat_usage(request: Request, actor=Depends(require_actor)):
    with transaction(actor) as db:
        if os.getenv("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE")==GROQ_STANDING_MODE:
            # The shared ledger remains authoritative after CF day expiry or
            # a global pause. Never display the ordinary-only legacy counter
            # on a standing deployment, even with a mixed/missing schema.
            target=(os.getenv("VERCEL_DEPLOYMENT_ID"),os.getenv("VERCEL_GIT_COMMIT_SHA"),
                    os.getenv("SMARTCAMPUS_PRODUCTION_SUPABASE_REF"))
            if (os.getenv("VERCEL_ENV")!="production" or os.getenv("VERCEL_TARGET_ENV")!="production"
                    or any(not value for value in target)):
                raise HTTPException(503,"usage_unavailable")
            try:
                marker=db.execute("SELECT to_regprocedure('smartcampus_private.ordinary_standing_personal_usage(text,text,text)') IS NOT NULL AS ok").fetchone()
                common=(db.execute("""SELECT daily_used AS used,daily_limit,resets_at,
                     statement_timestamp() AS server_time
                     FROM smartcampus_private.ordinary_standing_personal_usage(%s,%s,%s)""",target).fetchone()
                        if marker and marker["ok"] is True else None)
            except DatabaseError:
                raise HTTPException(503,"usage_unavailable") from None
            if common is None or type(common.get("used")) is not int or common["used"]<0 or common.get("daily_limit")!=15:
                raise HTTPException(503,"usage_unavailable")
            return response(request,common)

        # Keep the same public envelope. When the signed combined meter is
        # active report the person's actual shared total, not vendor usage.
        installed = db.execute("""SELECT to_regprocedure('smartcampus_private.personal_usage()')
                              IS NOT NULL AS ok""").fetchone()
        if installed and installed["ok"] is True:
            common = db.execute("""SELECT daily_used AS used,daily_limit,resets_at,
                 statement_timestamp() AS server_time FROM smartcampus_private.personal_usage()""").fetchone()
            if common is not None:
                return response(request, common)
        return response(request, required(db.execute(
            "SELECT * FROM smartcampus_private.chat_usage()").fetchone()))


def finish(db, request, actor, ident, key, body, result, rows, error=None):
    if error:
        receipt = {"status": error.status_code, "error": error.detail}
    else:
        receipt = save_turn(db, actor, ident, body, result, rows)
        record(db, actor, key, "user_messages")
        record(db, actor, key, "assistant_messages")
        if result["citations"]:
            record(db, actor, receipt["id"], "grounded_chat")
    db.execute("""
        UPDATE smartcampus_private.workspace_requests SET result=%s::jsonb
        WHERE owner_key=%s AND operation_id=%s
    """, (json.dumps(receipt), actor, key))
    if not error:
        items = messages(db, actor, ident, message_id=receipt["id"])["items"]
        return response(request, required(items)[0])


def _recovery_source(db, operation, ident, key, fp):
    ready=db.execute("""SELECT to_regprocedure(
      'smartcampus_private.ordinary_groq_local_recovery_source(uuid,uuid,uuid,text)') IS NOT NULL AS ok""").fetchone()
    if not ready or ready["ok"] is not True:
        return None
    return db.execute("""SELECT * FROM smartcampus_private.ordinary_groq_local_recovery_source(%s,%s,%s,%s)""",
                         (operation,ident,key,fp)).fetchone()


def _temporary_recovery(request, actor, operation, ident, key, fp):
    # Actor/session is rechecked in a fresh read transaction. Do not reuse a
    # possibly lost commit connection or turn this readback into publication.
    try:
        with transaction(actor) as db:
            excerpt=recovery.temporary(_recovery_source(db,operation,ident,key,fp))
        if excerpt is not None:
            return JSONResponse(response(request,excerpt),headers={"Cache-Control":"private, no-store"})
    except Exception:
        pass
    return None


@router.get("/threads/{ident}/chat/groq-local-excerpt")
def ordinary_groq_local_excerpt(request:Request,ident:UUID,key:Key,actor=Depends(require_actor)):
    # Exact public help, own pending request, no retry, no user-provided source.
    if request.url.query or not request.url.path.endswith("/chat/groq-local-excerpt"):
        raise HTTPException(404,"resource_missing")
    operation=uuid5(NAMESPACE_URL,f"smartcampus/chat/{actor}/{key}")
    path=request.url.path.removesuffix("/chat/groq-local-excerpt")+"/messages"
    fp=recovery.fingerprint(path,{"question":recovery.QUESTION,"locale":"en"})
    result=_temporary_recovery(request,actor,operation,ident,key,fp)
    if result is None:
        raise HTTPException(404,"resource_missing")
    return result


@router.post("/threads/{ident}/messages")
def send(request: Request, ident: UUID, body: OrdinaryQuestion, key: Key, actor=Depends(require_actor)):
    if not body.question.strip() or "\x00" in body.question:
        raise HTTPException(422, "invalid_request")
    operation = uuid5(NAMESPACE_URL, f"smartcampus/chat/{actor}/{key}")
    # The same server-side predicate selects both the bounded first-party
    # workload lane and the hard exclusion of every external writer.
    local_only = getattr(body, "local_only", False) is True
    selected = getattr(body, "local_document_id", None)
    # Even legacy ordinary messages naming a document must not silently
    # select a different source or send the filename to a provider.
    source_bound = local_only or bool(_FILE_SUFFIX.search(body.question) or _TITLE_REFERENCE.search(body.question))
    _, plan_question = _file_references(body.question) if source_bound else ([],body.question)
    request_plan = plan(plan_question, body.locale)
    guaranteed_local = source_bound or bool(request_plan.fields)
    # Legacy ordinary request keys must retain their exact fingerprints.
    omit = set() if local_only else {"local_only"}
    if selected is None:
        omit.add("local_document_id")
    fingerprint_body = body.model_dump(mode="json", exclude=omit)
    exact_professional_help=recovery.exact_question(body)
    recovery_fp=recovery.fingerprint(request.url.path,fingerprint_body) if exact_professional_help else None
    started = False
    with transaction(actor) as db:
        thread(db, actor, ident)

        def start():
            nonlocal started
            admission = ("SELECT smartcampus_private.start_syllabus_chat() AS ok"
                         if guaranteed_local else "SELECT smartcampus_private.start_chat() AS ok")
            started = db.execute(admission).fetchone()["ok"]
            if not started:
                raise HTTPException(429, "chat_rate_limit")
            return {"pending": True}

        receipt = mutate(db, request, actor, key, fingerprint_body, start)
        if not started:
            if "id" not in receipt:
                if recovery_fp and receipt=={"pending":True}:
                    # The same operation can be observed, never dispatched
                    # twice. A local excerpt has no history message ID.
                    try:
                        with db.transaction():
                            excerpt=recovery.temporary(_recovery_source(db,operation,ident,key,recovery_fp))
                        if excerpt is not None:
                            return JSONResponse(response(request,excerpt),headers={"Cache-Control":"private, no-store"})
                    except Exception:
                        pass
                raise HTTPException(receipt.get("status", 409), receipt.get("error", "send_pending"))
            items = messages(db, actor, ident, message_id=receipt["id"])["items"]
            return response(request, required(items)[0])

    # Resolve only the exact production identity/capsules; Preview never
    # loads a key or asks the production resolver. Do not nest approval
    # reads inside the exclusively locked source/business transaction.
    # Real production may resolve ONLY its exact closed public pair. The
    # legacy compatibility contract is solely exercised in offline tests.
    writer = None if guaranteed_local or not exact_professional_help else _ordinary_groq_writer()
    if os.getenv('SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE')==GROQ_STANDING_MODE:
        paired=_ordinary_standing_pair(actor,writer)
        pin,grant=paired if paired is not None else (None,None)
    else:
        pin = _ordinary_release_pin(actor, writer) if writer is not None else None
        grant = _ordinary_recipient_grant(actor,writer) if pin is not None else None
    if (pin is None or grant is None or (type(pin) is GroqStandingPin and not pin.accepts(grant)) or (_professional_grant(grant)
            and (body.locale!="en" or body.question!=PUBLIC_HELP[0][1]))):
        writer = None

    commit_attempted = False
    dispatched = False
    error = None
    result = None
    with transaction(actor) as db:
        active = thread(db, actor, ident)
        course_id = active["course_id"]
        if not search_slot(db, ident, local=guaranteed_local):
            error = HTTPException(429, "chat_rate_limit")
            finish(db, request, actor, ident, key, body, None, [], error)
            db.commit()
            raise error
        db.execute("SELECT smartcampus_private.api_sweep()")
        rows, tokens = [], 0
        syllabus_ids = set()
        extraction_body = body
        if source_bound:
            exact_doc, clean_question = _local_source(db, actor, course_id, body.question, selected)
            states = {"ready"} if exact_doc else set()
            if exact_doc is None or plan(clean_question, body.locale) != request_plan:
                # A resolved multiword filename may alter the preliminary
                # plan. Never run another intent under an already-claimed
                # rate lane; ask for a quoted name or explicit selector.
                result = {"kind":"insufficient", "text":_LOCAL_SCOPE_TEXT[body.locale],
                          "citations":[], "locale":body.locale}
            else:
                extraction_body = body.model_copy(update={"question":clean_question})
                # Both structured facts and verbatim extractive answers read
                # exclusively the same locked document, never course-wide.
                rows = db.execute(STRUCTURED_SOURCES + """
                    AND d.course_id=%s AND d.id=%s ORDER BY x.chunk_index
                    LIMIT 500 FOR SHARE OF c,d,x""", (actor, course_id, exact_doc)).fetchall()
                syllabus_ids = {r["document_id"] for r in rows if r.pop("is_syllabus")}
                result = None
        else:
            states = {r["ingestion_status"] for r in db.execute("""
                SELECT ingestion_status FROM documents
                WHERE owner_key=%s AND course_id=%s AND deleted_at IS NULL""", (actor, course_id))}
            result = state_answer(states, request_plan.locale)
        if not source_bound and not result and request_plan.fields:
            # At most five live documents, 500 bounded chunks each. Preserve
            # adjacency for legacy cells. Do not use a whole-question AND
            # search, which discards independent sections and translations.
            rows = db.execute(STRUCTURED_SOURCES + """
                AND d.course_id=%s ORDER BY d.is_syllabus DESC,d.created_at DESC,d.id,x.chunk_index
                LIMIT 2500 FOR SHARE OF c,d,x""", (actor, course_id)).fetchall()
            # Do not misinterpret supplemental worksheets as course metadata.
            syllabus_ids = {r["document_id"] for r in rows if r.pop("is_syllabus")}
        elif not source_bound and not result:
            rows = _ordinary_context(db,course_id,body.question)

        def before_send(fence_deadline):
            nonlocal commit_attempted, dispatched
            canonical_deadline = _prepare_ordinary_mark(db, actor, operation, writer, pin, grant,
                                                        epoch, approved, fence_deadline)
            # No I/O until both marks are durable and both leases still hold.
            # Mark intent *before* the driver call: a lost ACK can mean either
            # durable marks or rollback. It never licenses a fallback/retry.
            commit_attempted = True
            db.commit()
            dispatched = True
            return canonical_deadline

        approved = None
        epoch = None

        def qualify(question, locale, sources):
            nonlocal approved,epoch
            approved = _ordinary_payload_pin(question,locale,sources)
            epoch = _find_recipient_epoch(db,writer,pin,grant,approved)
            return epoch is not None

        def remember_usage(known):
            # Independently metered even when the selection protocol rejects
            # a paid-in-tokens response and no answer is published.
            nonlocal tokens
            tokens = known

        try:
            if not result and request_plan.fields:
                result = structured_answer(request_plan, rows, states, course_title=active["course_title"],
                                           syllabus_ids=syllabus_ids)
            elif not result:
                if writer is None:
                    result = extract_answer(extraction_body, rows)
                else:
                    try:
                        result, tokens = select_answer(
                            body, rows, writer.secret, before_send, remember_usage,
                            release_live=lambda:_ordinary_release_still_live(actor,operation,writer,pin,grant),
                            eligible=qualify, canonical_precommit=True)
                    except HTTPException as denied:
                        # Local fallback only follows a definite pre-commit
                        # denial. An unresolved commit is not a local turn.
                        if (commit_attempted or
                                denied.detail not in ("provider_unavailable", "chat_limit")):
                            raise
                        result = extract_answer(body, rows)
        except Exception as exc:
            if commit_attempted and not dispatched:
                # Never reuse this connection or overwrite the original
                # pending receipt without a positive commit acknowledgement.
                # Closing also prevents a successful context-exit commit.
                try:
                    db.close()
                except Exception:
                    pass
                if recovery_fp and _professional_grant(grant):
                    temporary=_temporary_recovery(request,actor,operation,ident,key,recovery_fp)
                    if temporary is not None:
                        return temporary
                raise HTTPException(409, "send_pending") from None
            error = exc if isinstance(exc, HTTPException) else HTTPException(503, "provider_unavailable")
        if not dispatched:
            reply = finish(db, request, actor, ident, key, body, result, rows, error)

    if dispatched:
        outcome = {"provider_rate_limit":"provider_rate_limit",
                   "provider_invalid_response":"provider_protocol_rejected",
                   "provider_dispatch_expired":"provider_dispatch_expired"}.get(
                       error.detail,"provider_error") if error else "groq"
        charged = (tokens or None) if not error or outcome=="provider_protocol_rejected" else None

        # Billing uses an owned receipt, not publishing authorization. A
        # separate idempotent writer transaction survives any publication
        # failure or user's consent withdrawal during the upstream request.
        try:
            with transaction(actor,consent=False) as accounting:
                _settle_recipient_only(accounting,operation,charged,outcome)
        except Exception:
            if recovery_fp and _professional_grant(grant):
                temporary=_temporary_recovery(request,actor,operation,ident,key,recovery_fp)
                if temporary is not None:
                    return temporary
            raise

        with transaction(actor,consent=False) as db:
            if not error:
                try:
                    with db.transaction():
                        # The exact signed provider row, current epoch, permit
                        # evidence and full live chunk hash remain locked until
                        # the complete user/assistant turn is published.
                        if (not _ordinary_release_pin_matches(writer,pin) or writer!=_ordinary_groq_writer()
                                or not _recipient_live(db,operation,writer,pin,grant)):
                            raise HTTPException(409,"provider_privacy_revoked")
                        _lock_ordinary_release(db,pin,grant)
                        # Thread/document may have disappeared independently.
                        thread(db,actor,ident)
                        for citation in result["citations"]:
                            live = required(db.execute(SOURCES + """
                                AND d.course_id=%s AND x.id=%s FOR SHARE OF c,d,x""",
                                (actor,course_id,citation["chunk_id"])).fetchone())
                            if (citation["quote"] not in live["quote"] or
                                    citation["page_or_section"]!=live["page_or_section"]):
                                raise HTTPException(404,"resource_missing")
                            rows = [live]
                        reply=finish(db,request,actor,ident,key,body,result,rows)
                except HTTPException as exc:
                    error=exc
                except Exception:
                    error=HTTPException(409,"provider_privacy_revoked")
            if error:
                if recovery_fp and _professional_grant(grant):
                    try:
                        with db.transaction():
                            source=_recovery_source(db,operation,ident,key,recovery_fp)
                            local=recovery.known_local(source)
                            if local is not None:
                                # A confirmed settled receipt can publish one
                                # deterministic local answer (no AI metadata).
                                reply=finish(db,request,actor,ident,key,body,local,local["citations"])
                                error=None
                            else:
                                excerpt=recovery.temporary(source)
                                if excerpt is not None:
                                    # Unknown delivery stays an honest volatile
                                    # view. Do not replace the pending receipt.
                                    return JSONResponse(response(request,excerpt),
                                                        headers={"Cache-Control":"private, no-store"})
                    except Exception:
                        # In an ambiguous local publication failure, preserve
                        # the original pending receipt and never dispatch.
                        raise HTTPException(409,"send_pending") from None
                if error:
                    reply=finish(db,request,actor,ident,key,body,None,[],error)
    if error:
        raise error
    return reply


def available(db, actor, course_id=None):
    reviewed = {r["candidate_id"] for r in db.execute(
        "SELECT candidate_id FROM candidate_decisions WHERE owner_key=%s", (actor,))}
    rows = db.execute(SOURCES + """
        AND (%s::uuid IS NULL OR d.course_id=%s)
        ORDER BY d.id,x.chunk_index FOR SHARE OF c,d,x""", (actor, course_id, course_id))
    for row in rows:
        course_id = row.pop("course_id")
        for index, entry in enumerate(extract_candidates(row["quote"])):
            ident = uuid5(NAMESPACE_URL, f'{row["chunk_id"]}/{index}/{entry["literal"]}')
            if ident not in reviewed:
                yield dict(id=str(ident), course_id=course_id, title=entry["quote"].strip()[:80],
                           date=entry["date"], literal=entry["literal"], source=row)


@router.get("/courses/{ident}/candidates")
def candidates(request: Request, ident: UUID, actor=Depends(require_actor)):
    with transaction(actor, consent=True) as db:
        course(db, actor, ident)
        return response(request, {"items": list(available(db, actor, ident)), "next_cursor": None})


def decide(ident, request, actor, key, confirming):
    with transaction(actor, consent=True) as db:
        def save():
            item = required(next((i for i in available(db, actor) if i["id"] == str(ident)), None))
            if confirming and not item["date"]:
                raise HTTPException(422, "explicit_date_required")
            source = item["source"]
            required(db.execute("""
                INSERT INTO candidate_decisions(owner_key,candidate_id,document_id,chunk_id,confirmed)
                VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING candidate_id""",
                (actor, ident, source["document_id"], source["chunk_id"], confirming)).fetchone())
            if not confirming:
                return {"status": "rejected"}
            saved = db.execute("""
                INSERT INTO deadlines(owner_key,course_id,title,due_on,origin,source_document_id,source_locator)
                VALUES (%s,%s,%s,%s,'extracted',%s,%s) RETURNING id::text""",
                (actor, item["course_id"], item["title"], item["date"],
                 source["document_id"], source["page_or_section"])).fetchone()
            record(db, actor, saved["id"], "deadline_saved")
            return saved

        receipt = mutate(db, request, actor, key, {}, save)
        return response(request, owned_deadline(db, actor, receipt["id"]) if confirming else receipt)


@router.post("/candidates/{ident}/confirm", status_code=201)
def confirm(request: Request, ident: UUID, key: Key, actor=Depends(require_actor)):
    return decide(ident, request, actor, key, True)


@router.post("/candidates/{ident}/reject")
def reject(request: Request, ident: UUID, key: Key, actor=Depends(require_actor)):
    return decide(ident, request, actor, key, False)
