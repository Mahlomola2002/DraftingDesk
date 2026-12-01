"""ADK runtime wrapper: Runner + session service.

Owns the ADK `Runner` and the session service and exposes a tiny async API used by the
service layer: create a session (seeded with state), patch state, read state, and run one
agent turn. Sessions double as workflow checkpoints: the proposal id is the ADK session id,
so a run paused in `awaiting_user` resumes later (even after a restart when `SESSION_DB_URL`
is set, because sessions are then persisted in SQL).

Note: concurrent requests for the same proposal are not locked here; add a per-session lock
if the UI can fire parallel actions.
"""

from typing import Any, AsyncGenerator, Optional

from google.adk.agents import BaseAgent
from google.adk.apps import App
from google.adk.events import Event, EventActions
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from app.config import get_settings

APP_NAME = "proposal_agent"


def build_session_service():
    url = get_settings().session_db_url
    if not url:
        return InMemorySessionService()
    from pathlib import Path

    from google.adk.sessions import DatabaseSessionService  # needs sqlalchemy[asyncio]
    from sqlalchemy.engine import make_url

    # SQLite creates the file but not its folder; create it so a fresh checkout just works.
    database = make_url(url).database
    if database and database != ":memory:":
        Path(database).parent.mkdir(parents=True, exist_ok=True)
    return DatabaseSessionService(db_url=url)


class AgentRuntime:
    def __init__(self, agent: BaseAgent, session_service=None) -> None:
        self.session_service = session_service or build_session_service()
        # Wrapping in App pins the app name (otherwise ADK infers it from the module path).
        self.runner = Runner(app=App(name=APP_NAME, root_agent=agent),
                             session_service=self.session_service)

    async def create_session(self, user_id: str, session_id: str, state: dict[str, Any]) -> None:
        await self.session_service.create_session(
            app_name=APP_NAME, user_id=user_id, session_id=session_id, state=state)

    async def get_state(self, user_id: str, session_id: str) -> Optional[dict[str, Any]]:
        session = await self.session_service.get_session(
            app_name=APP_NAME, user_id=user_id, session_id=session_id)
        return dict(session.state) if session else None

    async def patch_state(self, user_id: str, session_id: str, delta: dict[str, Any]) -> None:
        session = await self.session_service.get_session(
            app_name=APP_NAME, user_id=user_id, session_id=session_id)
        if session is None:
            raise KeyError(session_id)
        await self.session_service.append_event(
            session, Event(author="system", actions=EventActions(state_delta=delta)))

    async def run(self, user_id: str, session_id: str, trigger: str = "run") -> None:
        """Run the root agent once. Results are read back from session state."""
        async for _ in self.run_stream(user_id, session_id, trigger):
            pass

    async def run_stream(self, user_id: str, session_id: str,
                         trigger: str = "run") -> AsyncGenerator[Event, None]:
        """Yield ADK events while one agent turn is running."""
        message = types.Content(role="user", parts=[types.Part(text=trigger)])
        async for event in self.runner.run_async(
            user_id=user_id, session_id=session_id, new_message=message
        ):
            yield event
