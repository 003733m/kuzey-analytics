import os
import time

from ollama import Client

from src.providers.base import LLMResult


DEFAULT_MODEL = "qwen3:8b"


class OllamaProvider:
    def __init__(self, model: str | None = None):
        self.model = model or os.getenv(
            "OLLAMA_MODEL", DEFAULT_MODEL
        )

        self.client = Client(
            host=os.getenv(
                "OLLAMA_HOST", "http://127.0.0.1:11434"
            ),
            timeout=120.0,
        )

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict,
    ) -> LLMResult:
        start = time.perf_counter()

        response = self.client.chat(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": user_prompt,
                },
            ],
            format=response_schema,
            stream=False,
            think=False,
            options={
                "temperature": 0,
                "num_ctx": 4096,
                "num_predict": 1536,
            },
        )

        return LLMResult(
            content=response.message.content or "",
            model=self.model,
            latency_seconds=time.perf_counter() - start,
            input_tokens=response.prompt_eval_count,
            output_tokens=response.eval_count,
            done_reason=getattr(response, 'done_reason', None),
        )
