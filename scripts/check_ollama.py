"""Diagnose the local Ollama setup, step by step.

Run from the project root:   python scripts/check_ollama.py
Optionally pass a notes file: python scripts/check_ollama.py path\\to\\notes.txt

Checks, in order (stops early with a clear message when a step fails):
  1. Ollama is reachable and the chat + embedding models are pulled.
  2. The embedding model returns vectors.
  3. The chat model answers a structured-output request with thinking OFF (raw Ollama call);
     also reports whether it returned its answer in `content` or only in `thinking`.
  4. The real extraction agent (ADK + LiteLLM, same code path as the API) extracts fields
     from sample notes.
Exit code 0 = all passed. Nothing here writes to your database or templates.
"""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ollama  # noqa: E402

from app.config import get_settings  # noqa: E402

SAMPLE = ("Met Peter Mokoena, 63, recently retired. Has R3.5m to invest and wants about R20,000 "
          "a month. Cautious, hates losing capital. ZAR. Moderately Conservative.")
SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"},
                                           "word": {"type": "string"}}, "required": ["ok", "word"]}


def step(n: int, title: str) -> None:
    print(f"\n[{n}] {title}")


def ok(msg: str) -> None:
    print(f"    OK    {msg}")


def fail(msg: str, hint: str = "") -> None:
    print(f"    FAIL  {msg}")
    if hint:
        print(f"          -> {hint}")


def has_model(installed: list[str], wanted: str) -> bool:
    return any(m == wanted or m == f"{wanted}:latest" or m.split(":")[0] == wanted for m in installed)


async def main() -> int:
    s = get_settings()
    notes = Path(sys.argv[1]).read_text(encoding="utf-8") if len(sys.argv) > 1 else SAMPLE
    print(f"Ollama: {s.ollama_api_base} | chat model: {s.llm_model} | "
          f"embedding model: {s.embedding_model} | think: {s.llm_think}")
    client = ollama.AsyncClient(host=s.ollama_api_base)

    step(1, "Ollama reachable and models pulled")
    try:
        installed = [m.model for m in (await client.list()).models]
    except Exception as exc:
        fail(f"cannot reach Ollama ({type(exc).__name__}: {exc})",
             "start Ollama, and check OLLAMA_API_BASE in .env")
        return 1
    ok(f"reachable; {len(installed)} model(s) installed")
    for wanted in (s.llm_model, s.embedding_model):
        if has_model(installed, wanted):
            ok(f"'{wanted}' is installed")
        else:
            fail(f"'{wanted}' is NOT installed", f"run: ollama pull {wanted}")
            return 1

    step(2, "Embedding model returns vectors")
    try:
        emb = await client.embed(model=s.embedding_model, input=["hello"])
        ok(f"vector of {len(emb['embeddings'][0])} dimensions")
    except Exception as exc:
        fail(f"embedding call failed ({exc})")
        return 1

    step(3, "Chat model: structured output with thinking OFF (raw Ollama call)")
    try:
        resp = await client.chat(
            model=s.llm_model, think=False, format=SCHEMA, options={"temperature": 0},
            messages=[{"role": "user", "content": 'Reply with JSON: ok true and word "hello".'}])
        content = (resp["message"]["content"] or "").strip()
        thinking = (resp["message"].get("thinking") or "").strip()
        if not content:
            fail("empty `content`" + (" (answer is only in `thinking`)" if thinking else ""),
                 "this is what breaks extraction; update Ollama, or try a different model/tag")
            return 1
        json.loads(content)
        ok(f"valid JSON in content: {content[:80]}")
        if thinking:
            print("    NOTE  model still produced thinking text although think=False")
    except json.JSONDecodeError:
        fail(f"content is not valid JSON: {content[:120]!r}",
             "the model is not following the JSON schema; try a larger model")
        return 1
    except Exception as exc:
        fail(f"chat call failed ({exc})")
        return 1

    step(4, "Extraction agent (ADK + LiteLLM, same path as the API)")
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types

    from app.agents.extractor import build_extractor
    from app.domain.assembly import fields_from_extraction
    from app.domain.jsonutil import parse_model
    from app.domain.models import ExtractionResult

    svc = InMemorySessionService()
    runner = Runner(agent=build_extractor(), app_name="check", session_service=svc)
    await svc.create_session(app_name="check", user_id="u", session_id="s", state={
        "notes": notes, "query": "", "notes_addendum": ""})
    try:
        async for _ in runner.run_async(user_id="u", session_id="s", new_message=types.Content(
                role="user", parts=[types.Part(text="go")])):
            pass
    except Exception as exc:
        fail(f"agent run failed ({type(exc).__name__}: {exc})")
        return 1
    state = (await svc.get_session(app_name="check", user_id="u", session_id="s")).state
    if not state.get("extraction_raw"):
        fail("agent saved NO output (empty model reply)",
             "set LLM_THINK=false in .env, restart, and re-run; if it persists, see step 3 notes")
        return 1
    result = fields_from_extraction(parse_model(ExtractionResult, state["extraction_raw"], "extractor"))
    ok(f"extracted {len(result.fields)} field(s):")
    for path, value in result.fields.items():
        print(f"            {path} = {value!r}")
    for issue in result.issues:
        print(f"    NOTE  {issue.field}: {issue.message}")
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
