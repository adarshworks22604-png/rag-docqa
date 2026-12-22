"""Generation step: send the question + retrieved passages to an LLM and return a verified, structured answer.

Uses the `openai` SDK, which also talks to Groq, Gemini, OpenRouter, Together, Mistral and
local Ollama through their OpenAI-compatible endpoints. Switch providers by editing
LLM_BASE_URL, LLM_API_KEY and LLM_MODEL in backend/.env; the model must support JSON schema output.
"""
from functools import lru_cache

import openai
from openai import OpenAI
from pydantic import ValidationError

from ..config import settings
from ..schemas import GroundedAnswer
from .grounding import refusal, verify
from .prompts import SYSTEM_PROMPT, build_user_prompt

REWRITE_PROMPT = (
    "Rewrite the last user message as a standalone question, using the chat history to resolve "
    "words like 'that' or 'it'. If it is already standalone, return it unchanged. "
    "Do not answer it. Return only the question."
)


@lru_cache(maxsize=1)
def _client() -> OpenAI:
    # Local servers such as Ollama ignore the key but the SDK insists on a non-empty one.
    return OpenAI(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key or "not-needed",
        timeout=60.0,
        max_retries=2,
    )


def rewrite_question(question: str, history: list[dict]) -> str:
    """Turn a follow-up into a standalone question. Falls back if the model call is rejected."""
    if not history:
        return question
    chat = "\n".join(f"{m['role']}: {m['content'][:500]}" for m in history)
    try:
        response = _client().chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": REWRITE_PROMPT},
                {"role": "user", "content": f"Chat history:\n{chat}\n\nLast user message: {question}"},
            ],
            temperature=0,
        )
    except openai.BadRequestError:
        # Use the previous user question as context instead.
        previous = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
        return f"{previous} {question}".strip()
    return (response.choices[0].message.content or "").strip() or question


def generate_answer(question: str, hits: list, history: list[dict]) -> GroundedAnswer:
    """One non-streaming call with a JSON schema, then verify the quotes."""
    response = _client().chat.completions.create(
        model=settings.llm_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            *history,
            {"role": "user", "content": build_user_prompt(question, hits)},
        ],
        temperature=settings.llm_temperature,
        response_format={
            "type": "json_schema",
            "json_schema": {"name": "grounded_answer", "strict": True, "schema": GroundedAnswer.model_json_schema()},
        },
    )
    try:
        result = GroundedAnswer.model_validate_json(response.choices[0].message.content or "")
    except ValidationError:
        return refusal()
    return verify(result, hits)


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