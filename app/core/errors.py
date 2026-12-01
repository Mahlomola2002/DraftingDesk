"""Application-specific exceptions.

`AgentOutputError` is raised when an LLM agent produces no usable output (empty reply, or
output that cannot be parsed into the expected structure) even after a retry. The API maps it
to HTTP 502 with an actionable message instead of a raw 500 stack trace.
"""


class AgentOutputError(RuntimeError):
    def __init__(self, agent_name: str, detail: str, model: str | None = None) -> None:
        hint = (f" Check that Ollama is running, the model '{model}' is listed by "
                "`ollama list`, and that LLM_THINK=false."
                if model else " Check that Ollama is running and `ollama list` shows the configured model.")
        super().__init__(f"The AI model returned no usable output for '{agent_name}': {detail}.{hint}")
        self.agent_name = agent_name
