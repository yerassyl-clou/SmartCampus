"""One-shot PDF decoder. Only stdin and stdout carry document data.

Run in its own process because PDFium is not thread-safe. The parent enforces
a wall-clock deadline, even if a native decoder cannot be interrupted.
"""
import json
import math
import re
import sys
import time
from contextlib import ExitStack, closing
from io import BytesIO

MAX_PAGES = 500
MAX_CHARACTERS = 1_000_000
MAX_SCANS = 16
MAX_PIXELS = 6_000_000
MAX_SIDE = 4096
SCALE = 3  # 216 dpi for ordinary pages
# Optional production-only metadata may never consume the decoding budget.
PROOF_EXTRA_SECONDS = 1.0
PROOF_ABANDON_AFTER = 45.0
PROOF_OBJECTS_PER_PAGE = 4096


class Rejected(Exception):
    pass


def normalize_trailer(data):
    # Some scanners emit a sequence of indirect /Info references, including
    # stale metadata. Never repair objects, cross references, /Root, /Encrypt
    # or incremental updates. Only accept this flat final trailer grammar.
    offset = data.rfind(b"trailer", -4096)
    if offset < 0:
        return data
    trailer = data[offset:]
    match = re.fullmatch(
        rb"trailer\s*<<\s*/Size\s+(\d{1,9})\s*/Root\s+(\d{1,9})\s+\d{1,5}\s+R"
        rb"(?:\s*/Info\s+\d{1,9}\s+\d{1,5}\s+R){2,32}\s*>>\s*"
        rb"startxref\s+(\d{1,9})\s+%%EOF\s*", trailer)
    if not match:
        return data
    size, root, xref = map(int, match.groups())
    if not 0 < xref < offset or not data.startswith(b"xref", xref):
        return data
    info = list(re.finditer(rb"/Info\s+(\d+)\s+\d+\s+R", trailer))
    if any(not 0 < int(m[1]) < size or int(m[1]) == root for m in info):
        return data
    # Keep the final reference and preserve all byte offsets. The parent
    # always hashes the original input, never this in-memory view.
    start, end = info[0].start(), info[-1].start()
    return data[:offset + start] + b" " * (end - start) + trailer[end:]


def render(page):
    width, height = page.get_size()
    if not all(math.isfinite(n) and 0 < n <= 14_400 for n in (width, height)):
        raise Rejected("document_too_complex")
    scale = min(SCALE, (MAX_SIDE - 1) / max(width, height),
                math.sqrt((MAX_PIXELS - 2 * MAX_SIDE) / (width * height)))
    if min(width, height) * scale < 24:
        raise Rejected("document_too_complex")
    with closing(page.render(scale=scale, grayscale=True)) as bitmap:
        return bitmap.to_pil().copy()


def native_units(page, text, locator, *, layout=None):
    # PDFium reassembles columns that some producers encode one word at a
    # time. Keep the strict reader's text if a crop box hides any large part.
    if layout is None:
        with closing(page.get_textpage()) as layer:
            layout = layer.get_text_bounded()
    length = len("".join(text.split()))
    if length and length * .97 <= len("".join(layout.split())) <= length * 1.05:
        text = layout
    text = re.sub(r"(@[\w-]+)[ \t]*\r?\n([a-zA-Z-]+\.[a-zA-Z]{2,})\b", r"\1\2", text)
    block = []
    for index, line in enumerate(text.splitlines(), 1):
        if re.search(r"\s\d+(?:[.,]\d+)?\s*%\s*$", line) and len(line) < 160:
            if block:
                yield locator, "\n".join(block)
                block = []
            yield f"{locator},row:{index}", line
        else:
            block.append(line)
    if block:
        yield locator, "\n".join(block)


def needs_ocr(page, native, image_type):
    if not native.strip() or re.fullmatch(r"\s*\d{1,4}\s*", native):
        return True
    # A searchable page counter or running header can sit above a scan.
    # Ignore small decorative images on text pages.
    if len(native.strip()) > 220:
        return False
    width, height = page.get_size()
    for image in page.get_objects(filter=[image_type]):
        left, bottom, right, top = image.get_bounds()
        coverage = max(0, min(right, width) - max(0, left)) * max(0, min(top, height) - max(0, bottom))
        if coverage >= width * height * .35:
            return True
    return False


def low_resolution_scan(page, image_type):
    """Check the page-size source raster, not the upsampled OCR rendering.

    A digit lost in the source cannot be recovered by upscaling. Ignore icons;
    metadata-only operations avoid decoding a second bitmap.
    """
    width, height = page.get_size()
    for obj in page.get_objects(filter=[image_type]):
        left, bottom, right, top = obj.get_bounds()
        area = max(0, min(right, width) - max(0, left)) * max(0, min(top, height) - max(0, bottom))
        if area < width * height * .35:
            continue
        px, py = obj.get_px_size()
        m = obj.get_matrix()
        x, y = math.hypot(m.a, m.b), math.hypot(m.c, m.d)
        if x and y and min(72 * px / x, 72 * py / y) < 110:
            return True
    return False


def _proves_native_text(source, page, native, parts, text_type, layout, *, deadline=None):
    """Narrowly attest simple native pages, never visual/OCR completeness.

    Both readers agree on every non-whitespace codepoint in order. Treat
    any non-text visual object, annotation, blank or extraction anomaly as
    opaque. This check must never prevent normal legacy ingestion.
    """
    try:
        if source.get("/Annots") or "\x00" in native or "\ufffd" in native:
            return False
        compact = "".join(native.split())
        if not compact or compact != "".join("".join(text.split()) for _, text in parts):
            return False
        seen_object = False
        if deadline is not None and time.monotonic() >= deadline:
            return False
        for number, obj in enumerate(page.get_objects(), 1):
            seen_object = True
            if obj.type != text_type:
                return False
            if deadline is not None and (number > PROOF_OBJECTS_PER_PAGE or time.monotonic() >= deadline):
                return False
        # Reuse the *same* independent PDFium text already required by
        # ordinary native_units. No second native text extraction.
        return seen_object and compact == "".join(layout.split()) and (
            deadline is None or time.monotonic() < deadline)
    except Exception:
        return False


def decode(data, *, source_proof=False, bounded_source_proof=False):
    from pypdf import PdfReader
    import pypdfium2 as pdfium
    started = time.monotonic()
    remaining_proof = PROOF_EXTRA_SECONDS

    data = normalize_trailer(data)
    reader = PdfReader(BytesIO(data), strict=True)
    if reader.is_encrypted:
        raise Rejected("encrypted_document")
    count = len(reader.pages)
    if count > MAX_PAGES:
        raise Rejected("document_too_complex")
    if not count:
        return (0, [], None) if source_proof else (0, [])
    units = []
    native_proof = source_proof is True
    scans = characters = 0
    recognizer = None
    with ExitStack() as stack:
        pdf = stack.enter_context(closing(pdfium.PdfDocument(data)))
        if len(pdf) != count:
            raise Rejected("malformed_document")
        for n, source in enumerate(reader.pages, 1):
            locator = f"page:{n}"
            native = source.extract_text() or ""
            if len(native) > MAX_CHARACTERS - characters:
                raise Rejected("document_too_complex")
            with closing(pdf[n - 1]) as page:
                if not needs_ocr(page, native, pdfium.raw.FPDF_PAGEOBJ_IMAGE):
                    if native_proof and bounded_source_proof and (
                            remaining_proof <= 0 or time.monotonic() >= started + PROOF_ABANDON_AFTER):
                        native_proof = False
                    if native_proof:
                        with closing(page.get_textpage()) as layer:
                            layout = layer.get_text_bounded()
                        parts = list(native_units(page, native, locator, layout=layout))
                        before = time.monotonic()
                        deadline = min(before + remaining_proof, started + PROOF_ABANDON_AFTER) if bounded_source_proof else None
                        native_proof = _proves_native_text(source, page, native, parts,
                                                         pdfium.raw.FPDF_PAGEOBJ_TEXT, layout, deadline=deadline)
                        if bounded_source_proof:
                            remaining_proof -= time.monotonic() - before
                            if remaining_proof <= 0:
                                native_proof = False
                    else:
                        parts = native_units(page, native, locator)
                else:
                    # Current OCR confidence is not complete-source evidence.
                    # Even a correct number or a nonempty page is insufficient.
                    native_proof = False
                    scans += 1
                    if scans > MAX_SCANS:
                        raise Rejected("document_too_complex")
                    from scan_ocr import Recognizer, UncertainPercentage
                    if recognizer is None:
                        recognizer = Recognizer(stack)
                    try:
                        parts = list(recognizer.read(render(page), locator, low_resolution=
                                     low_resolution_scan(page, pdfium.raw.FPDF_PAGEOBJ_IMAGE)))
                    except UncertainPercentage:
                        raise Rejected("document_ocr_uncertain") from None
                    if (native.strip() and not native.strip().isdigit()
                            and native.strip() not in "\n".join(t for _, t in parts)):
                        parts.insert(0, (locator, native))
                for address, value in parts:
                    characters += len(value)
                    if characters > MAX_CHARACTERS:
                        raise Rejected("document_too_complex")
                    units.append((address, value.replace("\0", "")))
    if source_proof:
        return count, units, ["native_text"] * count if native_proof else None
    return count, units


def offline(event, args):
    if event.startswith(("socket.", "subprocess.")) or event in ("os.system", "os.posix_spawn", "os.exec"):
        raise PermissionError("offline PDF decoder")


def limit_process():
    if sys.platform != "win32":
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_CPU, (75, 76))
        if sys.platform == "linux":
            cap = 960 * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (cap, cap))


if __name__ == "__main__":
    limit_process()
    sys.addaudithook(offline)
    try:
        mode = sys.argv[1:]
        result = decode(sys.stdin.buffer.read(10_000_001),
                        source_proof=mode in (["--source-proof-v1"], ["--source-proof-v1-bounded"]),
                        bounded_source_proof=mode == ["--source-proof-v1-bounded"])
    except Rejected as exc:
        result = str(exc)
    except (MemoryError, OverflowError, RecursionError):
        result = "document_too_complex"
    except (ImportError, OSError, RuntimeError):
        result = "document_processing_failed"
    except Exception:
        result = "malformed_document"
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))
