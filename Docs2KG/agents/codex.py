"""Docs2KG agent backed by the Codex CLI app-server."""

from typing import Any

from Docs2KG.agents.base import BaseAgent
from Docs2KG.agents.codex_client import CodexClient


class CodexAgent(BaseAgent):
    def __init__(self, name: str, *, codex_path=None, timeout=None):
        super().__init__(name)
        from Docs2KG.utils.config import PROJECT_CONFIG

        config = PROJECT_CONFIG.codex
        self.timeout = config.timeout if timeout is None else timeout
        self.client = CodexClient(name, codex_path or config.codex_path)

    def process(self, input_data: Any) -> dict:
        response = self.client.complete(str(input_data), self.timeout)
        return {
            "model": self.name,
            "input": input_data,
            "status": "processed",
            "response": response,
            "usage": None,  # App-server does not expose OpenAI SDK usage objects.
        }
