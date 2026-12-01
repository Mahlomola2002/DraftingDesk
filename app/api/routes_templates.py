"""Template management endpoints.

  POST   /api/templates        upload one or more template files (+ optional metadata)
  GET    /api/templates        list indexed templates
  DELETE /api/templates/{id}   remove a template and its chunks
Ingestion (parse, chunk, sanitise, embed) runs in a threadpool so it does not block the event loop.
"""

from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.api.schemas import TemplateInfo
from app.services import template_service
from app.services.document_parser import UnsupportedFileType

router = APIRouter(prefix="/api/templates", tags=["templates"])


@router.post("", response_model=list[TemplateInfo])
async def upload_templates(
    files: list[UploadFile] = File(...),
    client_type: Optional[str] = Form(None),
    mandate_type: Optional[str] = Form(None),
    currency: Optional[str] = Form(None),
    client_names: Optional[str] = Form(None, description="Comma-separated names to mask."),
):
    names = [n.strip() for n in client_names.split(",")] if client_names else None
    results = []
    for file in files:
        data = await file.read()
        try:
            info = await run_in_threadpool(
                template_service.ingest_template, file.filename or "template",
                data, client_type, mandate_type, currency, names)
        except UnsupportedFileType as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        results.append(info)
    return results


@router.get("", response_model=list[TemplateInfo])
async def list_templates():
    return await run_in_threadpool(template_service.list_templates)


@router.delete("/{doc_id}", status_code=204)
async def delete_template(doc_id: str):
    await run_in_threadpool(template_service.delete_template, doc_id)
