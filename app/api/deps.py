"""FastAPI dependencies.

Provides the shared `AgentRuntime` (created once at startup and stored on `app.state`) and the
caller's user id. Authentication is out of scope for this template: the user id comes from the
`X-User-Id` header (default "default"); replace `get_user_id` with real auth when integrating.
"""

from fastapi import Header, Request

from app.core.runtime import AgentRuntime


def get_runtime(request: Request) -> AgentRuntime:
    return request.app.state.runtime


def get_user_id(x_user_id: str = Header(default="default")) -> str:
    return x_user_id
