"""Synthetic ingestion fixtures and independent, source-authored expectations.

No network, providers, existing students, documents or databases are used.
"""

from datetime import datetime, timezone
from io import BytesIO

from docx import Document
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
import pytest

from backend.app.services.document_ingestion import ingest_document


PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# Independently authored reference records, never derived from the parser.
COURSE_A = (
    ("IT Project Management", "Objective: manage risks."),
    ("Labs 20%", "Project 40%"),
    ("Final 40%", "Deadline: 18 May 2027."),
)
COURSE_B = (
    ("Network Systems", "Objective: understand routing."),
    ("Labs 30%", "Project 20%"),
    ("Final 50%", "Deadline: 20 June 2027."),
)
ORDERED_WORD_PARAGRAPHS = (
    "План курса: управление проектными рисками.",
    "Промежуточная контрольная: 2027-04-14.",
    "Соңғы тапсыру күні: 2027-05-18.",
)
ORDERED_WORD_ROWS = (("Бағалау және тапсырмалар",), ("Зертхана", "20%"), ("Project", "40%"))


def _as_bytes(writer):
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def native_pdf(pages=COURSE_A):
    """Create small native PDF pages with explicit vertical line ordering."""
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    }))
    for lines in pages:
        page = writer.add_blank_page(width=432, height=216)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        commands = []
        for row, line in enumerate(lines):
            quoted = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            commands.append(f"BT /F1 14 Tf 30 {168 - 32 * row} Td ({quoted}) Tj ET")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(commands).encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    return _as_bytes(writer)


def scan_pdf(lines=("Weekly assessment", "Final exam: 64%"), *, dpi=216):
    """Create an image-only scan using Pillow's bundled font."""
    image = Image.new("RGB", (6 * dpi, 3 * dpi), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=round(dpi * .21))
    for row, line in enumerate(lines):
        draw.text((dpi // 3, dpi // 2 + row * dpi // 2), line, font=font, fill="black")
    file = BytesIO()
    image.save(file, format="PDF", resolution=dpi, creationDate="D:20261222000000Z")
    return file.getvalue()


def mixed_pdf():
    """Wrap a scan between unrelated native pages, not a shared text layer."""
    writer = PdfWriter()
    documents = (
        native_pdf((COURSE_A[0],)), scan_pdf(), native_pdf((COURSE_A[2],)),
    )
    for data in documents:
        writer.add_page(PdfReader(BytesIO(data)).pages[0])
    return _as_bytes(writer)


def mixed_word_table():
    """Interleave paragraphs and horizontal merges, preserving Unicode."""
    doc = Document()
    # Make the fixtures fixed-input and independent of execution timestamps.
    doc.core_properties.created = doc.core_properties.modified = datetime(2026, 12, 22, tzinfo=timezone.utc)
    doc.add_paragraph(ORDERED_WORD_PARAGRAPHS[0])
    table = doc.add_table(rows=3, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1)).text = ORDERED_WORD_ROWS[0][0]
    for row, (label, value) in enumerate(ORDERED_WORD_ROWS[1:], start=1):
        table.cell(row, 0).text = label
        table.cell(row, 1).text = value
    doc.add_paragraph(ORDERED_WORD_PARAGRAPHS[1])
    doc.add_paragraph(ORDERED_WORD_PARAGRAPHS[2])
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


def ordered_text(document):
    return "\n".join(value for _, value in document.chunks)


@pytest.mark.parametrize("pages", [COURSE_A, COURSE_B])
def test_native_pdf_preserves_all_rows_and_page_order(pages):
    result = ingest_document(native_pdf(pages), "native.pdf", PDF)
    assert result.page_count == 3
    assert ordered_text(result) == "\n".join(line for page in pages for line in page)
    assert [locator.split(",")[0] for locator, _ in result.chunks] == [
        "page:1", "page:2", "page:2", "page:3", "page:3",
    ]


def test_scan_is_image_only_before_ocr_and_has_correct_grade():
    data = scan_pdf()
    assert not PdfReader(BytesIO(data)).pages[0].extract_text().strip()
    result = ingest_document(data, "scan.pdf", PDF)
    assert result.page_count == 1
    assert all(locator.split(",")[0] == "page:1" for locator, _ in result.chunks)
    assert "Final exam: 64%" in ordered_text(result)


def test_mixed_pdf_keeps_scan_in_the_middle_between_native_pages():
    result = ingest_document(mixed_pdf(), "mixed.pdf", PDF)
    assert result.page_count == 3
    expected = (
        *COURSE_A[0], "Weekly assessment", "Final exam: 64%", *COURSE_A[2],
    )
    assert ordered_text(result) == "\n".join(expected)
    assert [locator.split(",")[0] for locator, _ in result.chunks] == [
        "page:1", "page:2", "page:3", "page:3",
    ]


def test_docx_keeps_exact_merged_values_in_body_order_and_kazakh_characters():
    result = ingest_document(mixed_word_table(), "assessment.docx", DOCX)
    assert result.page_count is None
    assert result.chunks == (
        ("paragraph:1", ORDERED_WORD_PARAGRAPHS[0]),
        ("table:1,row:1,cell:1", "Бағалау және тапсырмалар"),
        ("table:1,row:2", "Зертхана | 20%"),
        ("table:1,row:3", "Project | 40%"),
        ("paragraph:2", ORDERED_WORD_PARAGRAPHS[1]),
        ("paragraph:3", ORDERED_WORD_PARAGRAPHS[2]),
    )
