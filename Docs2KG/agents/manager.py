from importlib import import_module
from typing import Any, Dict

from loguru import logger

from Docs2KG.agents.base import BaseAgent
from Docs2KG.agents.exceptions import InvalidAgentType


class AgentManager:
    def __init__(self, agent_name: str, agent_type: str, **kwargs):
        """
        Initialize AgentManager with a specific agent.

        Args:
            agent_name: Name for the agent (e.g., 'gpt-4', 'gpt-4-turbo')
            agent_type: Type of agent ('cloud', 'quantization', 'hf', 'ollama', or 'codex')
        """
        self.agent_types = {
            "cloud": ("cloud", "CloudAgent"),
            "codex": ("codex", "CodexAgent"),
            "quantization": ("quantization", "QuantizationAgent"),
            "ollama": ("ollama", "OllamaAgent"),
            "hf": ("hf", "HuggingFaceAgent"),
        }
        self.agent_type = agent_type.lower()

        self.agent = self._init_agent(agent_name, agent_type, **kwargs)

    def _init_agent(self, agent_name: str, agent_type: str, **kwargs) -> BaseAgent:
        agent_type = agent_type.lower()
        if agent_type not in self.agent_types:
            raise InvalidAgentType(
                f"Invalid agent type. Must be one of: {', '.join(self.agent_types.keys())}"
            )

        module, class_name = self.agent_types[agent_type]
        agent_class = getattr(
            import_module(f"Docs2KG.agents.{module}"), class_name
        )
        return agent_class(agent_name, **kwargs)

    def process_input(self, input_data: Any, reset_session: bool = False) -> Any:
        if self.agent_type == "ollama":
            return self.agent.process(input_data, reset_session)
        return self.agent.process(input_data)

    def get_agent_info(self) -> Dict[str, str]:
        return {
            "name": self.agent.name,
            "type": type(self.agent).__name__,
            "config": getattr(self.agent, "model", None),
        }


if __name__ == "__main__":
    # Example usage
    agent_manager = AgentManager(agent_name="gpt-4o", agent_type="cloud")
    output = agent_manager.process_input("Hello, how are you?")
    logger.info(f"Output: {output}")
    agent_manager = AgentManager(agent_name="phi3.5", agent_type="ollama")
    output = agent_manager.process_input("Hello, how are you?")
    logger.info(f"Output: {output}")

    agent_manager = AgentManager(agent_name="openai-community/gpt2", agent_type="hf")
    output = agent_manager.process_input("Hello, how are you?")
    logger.info(f"Output: {output}")

    # agent_name can be the model path
    agent_manager = AgentManager(agent_name=None, agent_type="quantization")
    output = agent_manager.process_input("Hello, how are you?")
    logger.info(f"Output: {output}")
