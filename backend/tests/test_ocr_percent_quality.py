"""Only synthetic scans. Verify upload outcome, not a guessed correction."""
import json
import os
from io import BytesIO
from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont
import pytest

WORKER = Path(__file__).resolve().parents[1] / "app/services/pdf_worker.py"


def assessment_scan(dpi, *, faint=False, value="64%"):
    sheet = Image.new("L", (round(6 * dpi), round(3 * dpi)), 255)
    pen = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=round(dpi * .21))
    x, y = dpi // 3, dpi // 2
    pen.text((x, y), "Course assessment", font=font, fill=0)
    y += dpi // 2
    label = "Final exam: "
    pen.text((x, y), label, font=font, fill=0)
    x += round(pen.textlength(label, font=font))
    if faint:
        # Original intended mark is 64%; the tens digit is nearly washed out.
        pen.text((x, y), value[0], font=font, fill=246)
        x += round(pen.textlength(value[0], font=font))
        value = value[1:]
    pen.text((x, y), value, font=font, fill=0)
    f = BytesIO()
    sheet.convert("RGB").save(f, format="PDF", resolution=dpi)
    return f.getvalue()


def decode(pdf):
    result = subprocess.run(
        [sys.executable, "-B", str(WORKER)], input=pdf, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=True, timeout=80,
        env={**os.environ, "OMP_THREAD_LIMIT": "1", "OPENBLAS_NUM_THREADS": "1"},
    )
    return json.loads(result.stdout)


def test_poor_scan_with_missing_tens_digit_fails_instead_of_ready():
    assert decode(assessment_scan(72, faint=True)) == "document_ocr_uncertain"


@pytest.mark.parametrize("value", ["64%", "4%"])
def test_clear_scan_keeps_verified_percentage_without_guessing(value):
    pages, chunks = decode(assessment_scan(216, value=value))
    assert pages == 1
    assert value in " ".join(text for loc, text in chunks if loc == "page:1")


def test_uncertain_page_discards_earlier_good_chunks():
    from pypdf import PdfReader, PdfWriter
    doc = PdfWriter()
    for data in [assessment_scan(216), assessment_scan(72, faint=True)]:
        doc.add_page(PdfReader(BytesIO(data)).pages[0])
    out = BytesIO()
    doc.write(out)
    assert decode(out.getvalue()) == "document_ocr_uncertain"

def test_low_resolution_without_percentages_uses_existing_ocr():
    pages, chunks = decode(assessment_scan(96, value="Pass"))
    assert pages == 1
    assert any("Pass" in text for _, text in chunks)


def test_readable_native_pdf_does_not_require_ocr():
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    pdf = PdfWriter()
    page = pdf.add_blank_page(width=400, height=300)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): pdf._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 30 200 Td (Final exam: 4%) Tj ET")
    page[NameObject("/Contents")] = pdf._add_object(stream)
    out = BytesIO()
    pdf.write(out)
    pages, chunks = decode(out.getvalue())
    assert pages == 1 and chunks == [["page:1,row:1", "Final exam: 4%"]]
