from dataclasses import dataclass
from typing import Protocol


@dataclass
class LLMResult:
    content: str
    model: str
    latency_seconds: float
    input_tokens: int | None
    output_tokens: int | None
    done_reason: str | None = None


class LLMProvider(Protocol):
    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict,
    ) -> LLMResult:
        ...
