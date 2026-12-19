"""Provider-agnostic model configuration.

Nothing here names a vendor: a base URL, a model name and a key come from the
environment, so the same graph runs against a local llama.cpp server today and
against a hosted OpenAI-compatible endpoint later without a code change.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelConfig:
    base_url: str = "http://127.0.0.1:8080/v1"
    model: str = "qwen2.5-7b-instruct"
    api_key: str = "local"
    temperature: float = 0.0
    timeout_s: float = 90.0
    max_tokens: int = 900

    @classmethod
    def from_env(cls) -> "ModelConfig":
        return cls(
            base_url=os.getenv("WAPSI_LLM_BASE_URL", cls.base_url),
            model=os.getenv("WAPSI_LLM_MODEL", cls.model),
            api_key=os.getenv("WAPSI_LLM_API_KEY", cls.api_key),
            temperature=float(os.getenv("WAPSI_LLM_TEMPERATURE", cls.temperature)),
            timeout_s=float(os.getenv("WAPSI_LLM_TIMEOUT_S", cls.timeout_s)),
            max_tokens=int(os.getenv("WAPSI_LLM_MAX_TOKENS", cls.max_tokens)),
        )

    def chat(self):
        """Return a LangChain chat model for this configuration."""
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            base_url=self.base_url,
            model=self.model,
            api_key=self.api_key,
            temperature=self.temperature,
            timeout=self.timeout_s,
            max_tokens=self.max_tokens,
            # llama.cpp only injects the tool template when tool_choice is sent
            # explicitly; without it the model answers prose and never calls a
            # tool. Harmless against a hosted OpenAI-compatible endpoint.
            extra_body={"tool_choice": "auto"},
        )
