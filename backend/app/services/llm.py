"""Generation step: send the question + retrieved passages to an LLM and stream the answer.

Uses the `openai` SDK, which also talks to Groq, Gemini, OpenRouter, Together, Mistral and
local Ollama through their OpenAI-compatible endpoints. Switch providers by editing
LLM_BASE_URL, LLM_API_KEY and LLM_MODEL in backend/.env; no code changes needed.
"""
from functools import lru_cache
from typing import Iterator

import openai
from openai import OpenAI

from ..config import settings
from .prompts import SYSTEM_PROMPT, build_user_prompt


@lru_cache(maxsize=1)
def _client() -> OpenAI:
    # Local servers such as Ollama ignore the key but the SDK insists on a non-empty one.
    return OpenAI(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key or "not-needed",
        timeout=60.0,
        max_retries=2,
    )


def stream_answer(question: str, hits: list, history: list[dict]) -> Iterator[str]:
    """Yield the answer piece by piece as the model produces it."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *history,
        {"role": "user", "content": build_user_prompt(question, hits)},
    ]
    stream = _client().chat.completions.create(
        model=settings.llm_model,
        messages=messages,
        temperature=settings.llm_temperature,
        stream=True,
    )
    for event in stream:
        if event.choices and event.choices[0].delta.content:
            yield event.choices[0].delta.content


def friendly_error(exc: Exception) -> str:
    """Turn provider exceptions into something the user can act on."""
    if isinstance(exc, openai.AuthenticationError):
        return "The language model rejected the API key. Check LLM_API_KEY and LLM_BASE_URL in backend/.env."
    if isinstance(exc, openai.NotFoundError):
        return f"The model '{settings.llm_model}' was not found. Check LLM_MODEL in backend/.env."
    if isinstance(exc, openai.RateLimitError):
        return "The language model is rate limited right now. Wait a moment and try again."
    if isinstance(exc, openai.APIConnectionError):
        return f"Could not reach the language model at {settings.llm_base_url}. Check LLM_BASE_URL and your connection."
    return "Something went wrong while generating the answer. Check the server log."
