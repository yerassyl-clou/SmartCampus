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


def _root_in_flat_xref(data, xref, trailer, size, root, generation):
    """Recognize only a bounded, contiguous classic table for catalog aliases."""
    if trailer - xref > 1024 * 1024:
        return False
    lines = data[xref:trailer].rstrip(b" \t\r\n").splitlines()
    if len(lines) != size + 2 or lines[0].rstrip(b" \t") != b"xref":
        return False
    header = re.fullmatch(rb"0[ \t]+([0-9]{1,9})[ \t]*", lines[1])
    if header is None or int(header[1]) != size:
        return False
    for i, line in enumerate(lines[2:]):
        entry = re.fullmatch(rb"([0-9]{10}) ([0-9]{5}) ([nf])[ \t]*", line)
        if entry is None:
            return False
        position, gen = int(entry[1]), int(entry[2])
        live = entry[3] == b"n"
        if i == 0 and (live or gen != 65_535):
            return False
        if i == root and (not live or gen != generation):
            return False
        if live:
            # pypdf's strict reader can still repair malformed offsets. Before
            # allowing metadata-only recovery require every live xref entry
            # to map to its own exact object header, not another object or an
            # offset in the middle of a token.
            if (not 0 < position < xref or gen > 65_534
                    or data[position - 1:position] not in b" \t\r\n\x00\x0c"):
                return False
            obj = re.match(rb"([0-9]{1,9})[ \t\r\n]+([0-9]{1,5})[ \t\r\n]+obj(?=[\s()<>{}/%\[\]])",
                           data[position:min(position + 48, xref)])
            if obj is None or tuple(map(int, obj.groups())) != (i, gen):
                return False
        elif position >= size or gen > 65_535:
            # Free entries contain a next-free object number, not an offset.
            # Their object number and generation must be in PDF bounds too.
            return False
    return True


def _trailer_view(data):
    # Some scanners emit a sequence of indirect /Info references, including
    # stale metadata. Never repair objects, cross references, /Root, /Encrypt
    # or incremental updates. Only accept this flat final trailer grammar.
    offset = data.rfind(b"trailer", -4096)
    if offset < 0:
        return data, False
    trailer = data[offset:]
    match = re.fullmatch(
        rb"trailer\s*<<\s*/Size\s+(\d{1,9})\s*/Root\s+(\d{1,9})\s+(\d{1,5})\s+R"
        rb"(?:\s*/Info\s+\d{1,9}\s+\d{1,5}\s+R){2,32}\s*>>\s*"
        rb"startxref\s+(\d{1,9})\s+%%EOF\s*", trailer)
    if not match:
        return data, False
    size, root, generation, xref = map(int, match.groups())
    if (not 0 < xref < offset or not data.startswith(b"xref", xref)
            or not 0 < root < size or generation > 65_534):
        return data, False
    info = list(re.finditer(rb"/Info\s+(\d+)\s+(\d+)\s+R", trailer))
    if any(not 0 < int(m[1]) < size or int(m[2]) > 65_534 for m in info):
        return data, False
    aliases = [m for m in info if int(m[1]) == root]
    if aliases:
        if (any(int(m[2]) != generation for m in aliases)
                or not _root_in_flat_xref(data, xref, offset, size, root, generation)):
            return data, False
        # A catalog is never a metadata dictionary. With this exact malformed
        # scanner trailer, omit the optional metadata altogether. Preserve
        # every offset and independently decode the original bytes in PDFium.
        end = info[-1].end()
    else:
        # Retain the previously supported case: keep the last metadata ref.
        end = info[-1].start()
    start = info[0].start()
    view = data[:offset + start] + b" " * (end - start) + trailer[end:]
    return view, bool(aliases)


def normalize_trailer(data):
    """Return only the metadata-normalized view, preserving all offsets."""
    return _trailer_view(data)[0]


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


def decode(data, *, source_proof=False, bounded_source_proof=False, partial_ocr=False):
    from pypdf import PdfReader
    import pypdfium2 as pdfium
    started = time.monotonic()
    remaining_proof = PROOF_EXTRA_SECONDS

    view, catalog_alias = _trailer_view(data)
    reader = PdfReader(BytesIO(view), strict=True)
    if reader.is_encrypted:
        raise Rejected("encrypted_document")
    count = len(reader.pages)
    if count > MAX_PAGES:
        raise Rejected("document_too_complex")
    if not count:
        result = (0, [], None) if source_proof else (0, [])
        return (*result, []) if partial_ocr else result
    units = []
    missing = []
    # Recovery is ordinary ingestion, never a complete-original proof.
    native_proof = source_proof is True and not catalog_alias
    scans = characters = 0
    recognizer = None
    with ExitStack() as stack:
        pdf = stack.enter_context(closing(pdfium.PdfDocument(data if catalog_alias else view)))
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
                        if not partial_ocr:
                            raise Rejected("document_too_complex")
                        # The OCR budget is exhausted. Omit this whole page,
                        # including any searchable overlay, but retain later
                        # native pages without attempting additional OCR.
                        missing.append(n)
                        continue
                    from scan_ocr import Recognizer, UncertainPercentage
                    if recognizer is None:
                        recognizer = Recognizer(stack)
                    image = render(page)
                    try:
                        parts = list(recognizer.read(image, locator, low_resolution=
                                     low_resolution_scan(page, pdfium.raw.FPDF_PAGEOBJ_IMAGE)))
                    except UncertainPercentage:
                        if not partial_ocr:
                            raise Rejected("document_ocr_uncertain") from None
                        # A doubtful page (including a searchable overlay) is
                        # omitted in full. Never keep a plausible-looking row.
                        missing.append(n)
                        continue
                    # A genuinely blank rendered page did not make legacy
                    # processing fail. Only visible pages with no OCR are
                    # newly routed to partial instead of silently complete.
                    if (partial_ocr and image.getextrema()[0] < 245
                            and not any(value.replace("\0", "").strip() for _, value in parts)):
                        missing.append(n)
                        continue
                    if (native.strip() and not native.strip().isdigit()
                            and native.strip() not in "\n".join(t for _, t in parts)):
                        parts.insert(0, (locator, native))
                for address, value in parts:
                    characters += len(value)
                    if characters > MAX_CHARACTERS:
                        raise Rejected("document_too_complex")
                    units.append((address, value.replace("\0", "")))
    result = (count, units, ["native_text"] * count if native_proof else None) if source_proof else (count, units)
    if not partial_ocr:
        return result
    if missing and not any(value.strip() for _, value in units):
        raise Rejected("document_ocr_uncertain")
    return (*result, missing)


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
        partial_ocr = mode[-1:] == ["--partial-ocr-v1"]
        if partial_ocr:
            mode = mode[:-1]
        result = decode(sys.stdin.buffer.read(10_000_001),
                        source_proof=mode in (["--source-proof-v1"], ["--source-proof-v1-bounded"]),
                        bounded_source_proof=mode == ["--source-proof-v1-bounded"],
                        partial_ocr=partial_ocr)
    except Rejected as exc:
        result = str(exc)
    except (MemoryError, OverflowError, RecursionError):
        result = "document_too_complex"
    except (ImportError, OSError, RuntimeError):
        result = "document_processing_failed"
    except Exception:
        result = "malformed_document"
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))
