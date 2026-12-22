#!/usr/bin/env python3
"""Build deterministic, synthetic SmartCampus long-context DOCX fixtures offline.

Uses the local repository's document extractor and prompt/Cloudflare adapter to
verify each payload; does not read credentials, start a server, upload, or infer.
Optional --tokenizer-dir uses an already-downloaded upstream Z.ai snapshot.
Requires the same Python environment as the SmartCampus backend (python-docx,
httpx); local tokenizer assets also require tokenizers and Jinja2.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import re
from pathlib import Path
import sys
from uuid import UUID
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Inches, Pt


QUESTION = "What does the final line say about the capstone?"
NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SPECS = {
    12000: ("synthetic-cloudflare-12k.docx", "Fictional Watershed Methods",
            "Final line: The capstone is a two-page illustrated water-budget memo submitted in Week 14.", 1),
    23000: ("synthetic-cloudflare-23k.docx", "Fictional Estuary Mapping",
            "Final line: The capstone is a four-panel paper map of a fictional estuary submitted in Week 15.", 2),
}
GROUPS = (
    "Set up the sampling grid", "Compare two trial plots", "Estimate seasonal variation",
    "Check whether a reading drifts", "Review the observation log",
    "Separate rain and runoff", "Record a repeat measurement", "Inspect the simulated transect",
    "Compare the upstream and downstream plots", "Group readings by observation period",
    "Explain one unusual value", "Summarize an uncertainty range",
)


def check(ok, why):
    if not ok:
        raise RuntimeError(why)


def digest(data):
    return sha256(data).hexdigest()


def size(text):
    return len(text.encode("utf-8"))


def syllabus(target, records):
    _, title, ending, sequence = SPECS[target]
    rows = [
        ("Title", title),
        ("Normal", "Synthetic SmartCampus quality-assurance fixture. This is not a real class."),
        ("Heading 1", "Course purpose"),
        ("Normal", "This practice course teaches measurement, source checking, and written interpretation."),
        ("Normal", "Course credit: 4 ECTS. Delivery: one discussion and one field simulation each week."),
        ("Heading 1", "Assessment and deadlines"),
        ("Normal", "Observation notes: 20%; project portfolio: 35%; final exam: 45%."),
        ("Normal", "Observation notes are due in Week 6. The project portfolio is due in Week 12."),
        ("Normal", "The final exam is held in Week 15 and lasts 75 minutes."),
        ("Heading 1", "Weekly plan"),
    ]
    for week, topic in enumerate(GROUPS, 1):
        rows.append(("Normal", f"Week {week:02}: {topic}."))
    rows.extend((
        ("Normal", "Weeks 13 and 14 focus on evidence review, revision and communication."),
        ("Heading 1", "Numbered synthetic field records"),
        ("Normal", "Each record contains invented instrument deviations in unitless simulation steps."),
    ))
    for number in range(1, records + 1):
        # Numbered, deterministic, compact records; no random library state or real data.
        sample = ",".join(str((sequence * 41 + number * 71 + (number + 9) * i * 37
                               + i * i * 17) % 241 - 120) for i in range(44))
        topic = GROUPS[(number - 1) % len(GROUPS)]
        week = 1 + (number - 1) % 14
        rows.append(("Normal", f"Record {number:03}. Week {week:02}. {topic}. Deviations: {sample}."))
    rows.extend((("Heading 1", "Closing requirement"), ("Normal", ending)))
    return rows


def render_docx(rows):
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    sec.top_margin = sec.bottom_margin = sec.left_margin = sec.right_margin = Inches(1)
    for label in ("Normal", "Title", "Heading 1"):
        style = doc.styles[label]
        style.font.name = "Times New Roman"
        style.font.size = Pt({"Normal": 12, "Title": 18, "Heading 1": 15}[label])
        style.font.color.rgb = bytes_to_rgb(b"\x00\x00\x00")
        fonts = style.element.xpath("./w:rPr/w:rFonts")[0]
        for attr in ("asciiTheme", "eastAsiaTheme", "hAnsiTheme", "csTheme"):
            if qn(f"w:{attr}") in fonts.attrib:
                del fonts.attrib[qn(f"w:{attr}")]
        for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
            fonts.set(qn(f"w:{attr}"), "Times New Roman")
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.line_spacing = 1.1
        style.paragraph_format.keep_together = True
    for border in doc.styles["Title"].element.xpath("./w:pPr/w:pBdr/w:bottom"):
        border.set(qn("w:val"), "nil")
    for style, text in rows:
        doc.add_paragraph(text, style=style)
    props = doc.core_properties
    props.author = props.last_modified_by = "SmartCampus synthetic QA"
    props.title, props.subject = rows[0][1], "Synthetic full-syllabus test fixture"
    props.keywords = "synthetic, QA"
    props.comments = "Contains no student, instructor, institutional, or other real data."
    props.created = props.modified = NOW
    props.revision = 1
    raw = BytesIO()
    doc.save(raw)
    final = BytesIO()
    # Repack using fixed timestamps, order and uncompressed entries.
    with ZipFile(raw) as source, ZipFile(final, "w", compression=ZIP_STORED) as out:
        for name in sorted(source.namelist()):
            entry = ZipInfo(name, date_time=(2026, 12, 22, 12, 0, 0))
            entry.create_system = 0
            entry.external_attr = 0o600 << 16
            out.writestr(entry, source.read(name))
    return final.getvalue()


def bytes_to_rgb(value):
    from docx.shared import RGBColor
    return RGBColor(*value)


def count_tokens(local_dir):
    if local_dir is None:
        # Provisional; numeric runs and punctuation are handled separately so
        # digit-heavy fixtures are not incorrectly estimated with bytes/4.
        def estimate(system, user):
            tokens = re.findall(r"[A-Za-z]+|[0-9]{1,3}|[^\w\s]+", system + "\n" + user)
            return 16 + sum(max(1, (len(t) + 4) // 6) if t.isalpha()
                            else 1 if t.isnumeric() else max(1, (len(t) + 1) // 2) for t in tokens)
        return estimate, {"kind": "initial_ascii_pretoken_estimate_not_provider_usage"}

    from jinja2.sandbox import ImmutableSandboxedEnvironment
    from tokenizers import Tokenizer

    config = local_dir / "tokenizer_config.json"
    tokenizer_file = local_dir / "tokenizer.json"
    template_file = local_dir / "chat_template.jinja"
    check(all(path.is_file() for path in (config, tokenizer_file, template_file)), "tokenizer_snapshot_incomplete")
    metadata = json.loads(config.read_text(encoding="utf-8"))
    check(metadata.get("tokenizer_class") == "PreTrainedTokenizer", "unexpected_tokenizer_class")
    tokenizer = Tokenizer.from_file(str(tokenizer_file))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    template = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True).from_string(
        template_file.read_text(encoding="utf-8")
    )

    def official(system, user):
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        rendered = template.render(messages=messages, tools=None, add_generation_prompt=True,
                                   enable_thinking=True, clear_thinking=True)
        check(system in rendered and user in rendered, "tokenizer_template_dropped_messages")
        return len(tokenizer.encode(rendered, add_special_tokens=False).ids)

    return official, {"kind": "local_upstream_chat_template_not_provider_usage",
                      "tokenizer_sha256": digest(tokenizer_file.read_bytes()),
                      "tokenizer_config_sha256": digest(config.read_bytes()),
                      "chat_template_sha256": digest(template_file.read_bytes())}


def generate(args):
    sys.path.insert(0, str(args.repo.resolve()))
    import httpx
    from backend.app.services.assistant.context import assemble_context
    from backend.app.services.assistant.prompt import render, SYSTEM_VERSION
    from backend.app.services.assistant.contracts import PromptEnvelope, RoutePolicy
    from backend.app.services.assistant.preview_binding import _preview_bound, _FIXTURE_QUESTIONS
    from backend.app.services.assistant.providers.cloudflare import (
        build_request, MODEL, MAX_CONTEXT_TOKENS, neuron_reservation,
    )
    from backend.app.services.assistant.validate import validate_answer
    from backend.app.services.document_ingestion import ingest_document

    check(QUESTION in _FIXTURE_QUESTIONS, "preview_fixture_question_contract_changed")
    count, counter = count_tokens(args.tokenizer_dir)
    check(1 <= args.output_tokens <= 2_000, "invalid_output_reservation")
    check(1 <= args.input_bound <= MAX_CONTEXT_TOKENS - args.output_tokens,
          "invalid_local_input_bound")
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = {"schema": 1, "synthetic_only": True, "external_inference_calls": 0,
              "prompt_version": SYSTEM_VERSION, "model": MODEL, "question": QUESTION,
              "upstream_revision_documented_by_caller": args.tokenizer_revision,
              "counting": counter, "input_bound_local_placeholder_not_hosted_policy": args.input_bound,
              "provider_reported_prompt_tokens": None, "provider_model_context_tokens": MAX_CONTEXT_TOKENS,
              "fixtures": []}

    for target in sorted(SPECS):
        name, _, oracle, _ = SPECS[target]
        def prompt(rows):
            return render(full_text="\n".join(text for _, text in rows), question=QUESTION, locale="en", now=NOW)

        lo, hi = 1, 450
        while lo < hi:
            mid = (lo + hi) // 2
            if count(*prompt(syllabus(target, mid))) < target:
                lo = mid + 1
            else:
                hi = mid
        n = min((max(1, lo - 1), lo), key=lambda x: (abs(count(*prompt(syllabus(target, x))) - target), x))
        rows = syllabus(target, n)
        document = render_docx(rows)
        expected = "\n".join(text for _, text in rows)
        extracted = ingest_document(document, name, MIME)
        keys = tuple(f"paragraph:{i}" for i in range(1, len(rows) + 1))
        check(tuple(k for k, _ in extracted.chunks) == keys, "extractor_paragraph_order_or_count_changed")
        check(tuple(s for _, s in extracted.chunks) == tuple(text for _, text in rows),
              "extractor_dropped_or_reordered_text")
        actual = "\n".join(s for _, s in extracted.chunks)
        record_ids = [int(x) for x in re.findall(r"(?m)^Record ([0-9]{3})\.", actual)]
        check(record_ids == list(range(1, n + 1)), "missing_or_duplicate_numbered_record")
        check(actual == expected and actual.endswith("\n" + oracle)
              and actual.count(oracle) == 1 and actual.casefold().count("capstone") == 1,
              "tail_oracle_missing_or_ambiguous")
        context = assemble_context(
            UUID(int=1),
            [{"id": UUID(int=i + 10), "chunk_index": i, "locator": k, "excerpt": s}
             for i, (k, s) in enumerate(extracted.chunks)],
            source_sha256=extracted.sha256, expected_chunk_count=len(rows),
            expected_text_sha256=digest(expected.encode("utf-8")),
        )
        check(context.full_text == actual and context.coverage == "manifest_verified", "assembly_mismatch")
        check(context.spans[-1].locator == keys[-1] and context.spans[-1].excerpt == oracle,
              "wrong_last_source_span")

        # This validates only the fixture oracle, not a provider answer.
        answer = f"The capstone is{oracle.split('The capstone is', 1)[1]}"
        validation = validate_answer(json.dumps({"status": "grounded", "claims": [
            {"text": answer, "quotes": [oracle]}
        ], "note": ""}), context, locale="en", question=QUESTION)
        check(len(validation.citations) == 1, "unexpected_citation_count")
        cite = validation.citations[0]
        check(cite.locator == keys[-1] and context.spans[-1].excerpt[cite.quote_start:cite.quote_end] == oracle,
              "oracle_citation_did_not_bind")

        system, user = render(full_text=context.full_text, question=QUESTION, locale="en", now=NOW)
        estimate = count(system, user)
        check(abs(estimate - target) <= 220, "token_estimate_not_near_target")
        workload = _preview_bound(system, user)
        check(workload <= args.input_bound and workload + args.output_tokens <= MAX_CONTEXT_TOKENS,
              "fixture_exceeds_conservative_local_gate")
        envelope = PromptEnvelope(system, user, workload, args.output_tokens)
        policy = RoutePolicy("cloudflare", MODEL, "local-fixture-only", True, True, True,
                             args.input_bound, MAX_CONTEXT_TOKENS, args.output_tokens, int(NOW.timestamp()) + 1)
        # Compiles only. Credentials are deliberately fake and discarded.
        wire = build_request(envelope, policy, secret="fixture-not-a-secret", account_id="0" * 32,
                             now=NOW.timestamp())
        exact_bytes = len(httpx.Request("POST", "https://example.test", json=wire.payload).content)
        outer_guard_bytes = size(json.dumps(wire.payload, ensure_ascii=False, allow_nan=False))
        check(max(exact_bytes, outer_guard_bytes) <= 4_194_304, "transport_json_limit")
        check(json.loads(wire.payload["messages"][1]["content"])["syllabus_text"] == actual
              and not wire.payload["store"] and wire.payload["n"] == 1
              and not wire.payload["stream"], "wire_text_or_controls_changed")

        (output / name).write_bytes(document)
        report["fixtures"].append({
            "file": name, "source_file_sha256": extracted.sha256, "extracted_text_sha256": digest(actual.encode()),
            "docx_bytes": len(document), "numbered_records_verified": n, "chunk_count": len(rows),
            "last_source_locator": keys[-1], "expected_exact_citation": oracle,
            "target_input_tokens": target, "initial_input_count_not_hosted_usage": estimate,
            "full_text_utf8_bytes": size(actual), "system_utf8_bytes": size(system), "user_utf8_bytes": size(user),
            "system_sha256": digest(system.encode()), "user_json_sha256": digest(user.encode()),
            "conservative_preview_input_bound": workload, "output_reservation": args.output_tokens,
            "local_peak_context_reservation": workload + args.output_tokens,
            "local_neuron_reservation": neuron_reservation(workload, args.output_tokens),
            "httpx_json_body_bytes": exact_bytes, "transport_guard_json_bytes": outer_guard_bytes,
        })
    (output / "cloudflare_fixture_evidence.json").write_text(
        json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, sort_keys=True, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True, help="SmartCampus checkout")
    parser.add_argument("--out", type=Path, required=True, help="Local output directory")
    parser.add_argument("--tokenizer-dir", type=Path, help="Optional local GLM-4.7-Flash tokenizer snapshot")
    parser.add_argument("--tokenizer-revision", help="Provenance label for the local snapshot")
    parser.add_argument("--input-bound", type=int, default=120_000, help="Local admission placeholder, not a hosted limit")
    parser.add_argument("--output-tokens", type=int, default=2_000)
    generate(parser.parse_args())


if __name__ == "__main__":
    main()
