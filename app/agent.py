"""ADK entry module exposing `root_agent`.

Lets you run the agent graph in ADK's developer UI (`adk web` / `adk run`) for debugging,
independent of the FastAPI app. In dev UI sessions you must seed state (notes, mode) yourself;
the production path is the API -> services -> Runner.
"""

from app.agents.factory import build_root_agent

root_agent = build_root_agent()
