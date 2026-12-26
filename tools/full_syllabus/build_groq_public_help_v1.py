"""Build/review the single static public Help v1 DOCX. No I/O except optional artifact."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZipInfo, ZIP_STORED

NAME = "smartcampus-public-groq-help-v1.docx"
QUESTION = "How do I withdraw Groq consent?"
QUOTE = "To withdraw Groq consent, open Groq privacy in ordinary course chat and choose Withdraw Groq consent."
MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

def build():
    parts = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>'+escape(QUOTE)+'</w:t></w:r></w:p></w:body></w:document>',
    }
    blob = BytesIO()
    with ZipFile(blob,"w",compression=ZIP_STORED) as doc:
        for name, body in sorted(parts.items()):
            entry = ZipInfo(name,date_time=(2026,12,23,0,0,0))
            entry.create_system = 0
            entry.external_attr = 0o600 << 16
            doc.writestr(entry,body.encode("ascii"))
    return blob.getvalue()

if __name__ == "__main__":
    from backend.app.services.document_ingestion import ingest_document
    p=ArgumentParser()
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    data=build()
    result=ingest_document(data,NAME,MIME)
    assert result.chunks==(("paragraph:1",QUOTE),) and result.file_format=="docx"
    assert result.sha256==sha256(data).hexdigest()
    print("bytes",len(data),"original",result.sha256)
    print("question",sha256(QUESTION.encode("ascii")).hexdigest())
    print("complete chunk and quote",sha256(QUOTE.encode("ascii")).hexdigest())
    if args.out:
        args.out.write_bytes(data)
