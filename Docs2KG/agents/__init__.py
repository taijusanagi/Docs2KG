"""Agent backends, loaded only when requested."""

from importlib import import_module

_EXPORTS = {
    "AgentManager": "manager",
    "CloudAgent": "cloud",
    "QuantizationAgent": "quantization",
    "HuggingFaceAgent": "hf",
    "CodexAgent": "codex",
}
__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f"{__name__}.{_EXPORTS[name]}"), name)
    globals()[name] = value
    return value
