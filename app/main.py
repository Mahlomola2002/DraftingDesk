"""FastAPI application entry point.

Run with:  uvicorn app.main:app --reload
Also patches the generated OpenAPI schema so file-upload fields use `format: binary`; without
that, the bundled Swagger UI renders upload fields as plain text boxes instead of file pickers.
Builds the ADK agent graph and runtime once at startup (lifespan), stores it on `app.state`,
enables CORS for the web app, and mounts the template and proposal routers. `GET /health`
is a liveness probe. Interactive API docs are at /docs.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from litellm.exceptions import APIConnectionError, NotFoundError, ServiceUnavailableError, Timeout

from app.agents.factory import build_root_agent
from app.api import routes_proposals, routes_templates
from app.config import get_settings
from app.core.errors import AgentOutputError
from app.core.runtime import AgentRuntime


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.runtime = AgentRuntime(build_root_agent())
    yield


def _use_binary_format(node) -> None:
    """Make file-upload fields render as file pickers in Swagger UI.

    1. OpenAPI 3.1 `contentMediaType: application/octet-stream` -> `format: binary`.
    2. "file or empty string" unions (we tolerate empty form entries) -> plain binary.
    Children are fixed first so the union check sees already-converted members.
    """
    if isinstance(node, dict):
        for value in node.values():
            _use_binary_format(value)
        if node.get("type") == "string" and node.get("contentMediaType") == "application/octet-stream":
            node.pop("contentMediaType")
            node["format"] = "binary"
        any_of = node.get("anyOf")
        if isinstance(any_of, list) and {"type": "string", "format": "binary"} in any_of and all(
            isinstance(a, dict) and a.get("type") == "string" for a in any_of
        ):
            node.pop("anyOf")
            node.update({"type": "string", "format": "binary"})
    elif isinstance(node, list):
        for value in node:
            _use_binary_format(value)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
        allow_methods=["*"], allow_headers=["*"],
    )
    app.include_router(routes_templates.router)
    app.include_router(routes_proposals.router)

    @app.exception_handler(AgentOutputError)
    async def agent_output_error(_request, exc: AgentOutputError):
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    async def ollama_unavailable(_request, exc: Exception):
        return JSONResponse(status_code=503, content={"detail": (
            f"Could not get a response from Ollama at {settings.ollama_api_base} "
            f"({type(exc).__name__}). Make sure Ollama is running and the model is pulled "
            f"(`ollama list`); run `python scripts/check_ollama.py` to diagnose.")})

    for exc_type in (APIConnectionError, ServiceUnavailableError, Timeout, NotFoundError):
        app.add_exception_handler(exc_type, ollama_unavailable)

    original_openapi = app.openapi

    def openapi_with_file_pickers():
        schema = original_openapi()
        _use_binary_format(schema)  # idempotent; schema is cached by FastAPI
        return schema

    app.openapi = openapi_with_file_pickers

    @app.get("/health", tags=["meta"])
    async def health():
        return {"status": "ok"}

    return app


app = create_app()
