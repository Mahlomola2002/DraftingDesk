"""Plain-text extraction from uploaded files.

Supports .txt/.md, .pdf (pypdf) and .docx (python-docx). Used for two things: parsing
uploaded template documents during ingestion, and parsing uploaded adviser notes at draft
time. Returns plain text only; structure detection (sections) happens in the template
chunker.
"""

import io
from pathlib import Path


class UnsupportedFileType(ValueError):
    pass


def parse_document(filename: str, data: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in {".txt", ".md"}:
        return data.decode("utf-8", errors="replace")
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if suffix == ".docx":
        from docx import Document

        doc = Document(io.BytesIO(data))
        lines = []
        for para in doc.paragraphs:
            style = (para.style.name or "").lower()
            prefix = "# " if style.startswith("heading") else ""
            lines.append(prefix + para.text)
        return "\n".join(lines)
    raise UnsupportedFileType(f"Unsupported file type: {suffix or filename}")
