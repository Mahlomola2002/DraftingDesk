"""Template service: upload, list and delete company templates.

Runs the ingestion pipeline (parse -> chunk by section -> sanitise -> embed -> store) for each
uploaded file and manages indexed documents. Embedding calls are blocking, so the API calls
these functions via a threadpool.
"""

from typing import Optional

from app.services.document_parser import parse_document
from app.templates_store.ingest import chunk_by_sections, sanitise
from app.templates_store.store import get_template_store


def ingest_template(filename: str, data: bytes, client_type: Optional[str],
                    mandate_type: Optional[str], currency: Optional[str],
                    client_names: Optional[list[str]] = None) -> dict:
    text = parse_document(filename, data)
    chunks = chunk_by_sections(text)
    for chunk in chunks:
        chunk.text = sanitise(chunk.text, client_names)
    doc_id = get_template_store().add_document(
        filename, chunks,
        {"clientType": client_type, "mandateType": mandate_type, "currency": currency},
    )
    return {"doc_id": doc_id, "filename": filename, "chunks": len(chunks)}


def list_templates() -> list[dict]:
    return get_template_store().list_documents()


def delete_template(doc_id: str) -> None:
    get_template_store().delete_document(doc_id)
