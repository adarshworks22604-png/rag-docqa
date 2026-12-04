"""Test your LLM settings without starting the app.

Run from the backend/ folder (with the virtualenv active):

    python check_llm.py

It shows what the app would actually use (the key is masked), looks for common mistakes, then
sends one tiny request to the provider and explains the result.
"""
import os
import sys
import time
from pathlib import Path


def dotenv_value(name: str):
    """What backend/.env says for `name` (the last line wins, like the real loader)."""
    path = Path(".env")
    if not path.exists():
        return None
    found = None
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text.startswith("#") or "=" not in text:
            continue
        key, _, value = text.partition("=")
        if key.strip() == name:
            found = value.strip().strip("\"'")
    return found


def mask(key: str) -> str:
    return "(empty)" if not key else f"{key[:4]}... ({len(key)} characters)"


def main() -> int:
    if not Path(".env").exists():
        print("No .env file here. Run this from the backend/ folder, and copy .env.example to .env first.")
        return 1

    from app.config import settings

    key = settings.llm_api_key
    print("Settings the app will use")
    print(f"  LLM_BASE_URL : {settings.llm_base_url}")
    print(f"  LLM_MODEL    : {settings.llm_model}")
    print(f"  LLM_API_KEY  : {mask(key)}")

    problems = []
    file_key = dotenv_value("LLM_API_KEY")
    if "LLM_API_KEY" in os.environ and os.environ["LLM_API_KEY"] != (file_key or ""):
        problems.append(
            "A Windows/OS environment variable named LLM_API_KEY is set and it OVERRIDES your .env file. "
            "Remove it (Start menu > 'Edit environment variables') or open a fresh terminal."
        )
    if key != key.strip() or any(ch in key for ch in " \t\"'"):
        problems.append("The key contains spaces or quote characters. Paste it with nothing around it.")
    if not key and "localhost" not in settings.llm_base_url and "127.0.0.1" not in settings.llm_base_url:
        problems.append("LLM_API_KEY is empty, but this provider needs one.")
    if "groq.com" in settings.llm_base_url and key and not key.startswith("gsk_"):
        problems.append("Groq keys start with gsk_ but this one does not. Is it a key from another provider?")
    if "api.openai.com" in settings.llm_base_url and key.startswith("gsk_"):
        problems.append("This looks like a Groq key (gsk_) but LLM_BASE_URL points at OpenAI.")
    for problem in problems:
        print(f"\n  ! {problem}")

    from openai import (
        APIConnectionError,
        AuthenticationError,
        BadRequestError,
        NotFoundError,
        OpenAI,
        PermissionDeniedError,
        RateLimitError,
    )

    client = OpenAI(base_url=settings.llm_base_url, api_key=key or "not-needed", max_retries=0, timeout=30)
    print("\nSending a test request...")
    started = time.perf_counter()
    try:
        reply = client.chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": "Reply with the single word: ok"}],
            max_tokens=300,  # reasoning models spend some of this thinking before they answer
        )
    except AuthenticationError:
        print("\nFAILED: the provider rejected the API key (401).")
        print("  1. Did you edit .env while the backend was running? Stop it with Ctrl+C and start it again.")
        print("     (uvicorn --reload only restarts when .py files change, not .env.)")
        print("  2. Create a NEW key in your provider's console and paste it after LLM_API_KEY= with no quotes.")
        print("     Keys can be revoked, expire, or get cut off when copied.")
        print("  3. The key and LLM_BASE_URL must belong to the same provider.")
        return 1
    except PermissionDeniedError:
        print("\nFAILED: the key is valid but not allowed to use this model or endpoint (403). Try another LLM_MODEL.")
        return 1
    except NotFoundError:
        print(f"\nFAILED: the provider does not know the model '{settings.llm_model}' (404). Check LLM_MODEL in .env.")
        return 1
    except RateLimitError:
        print("\nThe key works, but you are rate limited right now (429). Wait a minute and try again.")
        return 0
    except BadRequestError as exc:
        print(f"\nFAILED: the provider rejected the request (400): {exc}")
        return 1
    except APIConnectionError:
        print(f"\nFAILED: could not reach {settings.llm_base_url}. Check LLM_BASE_URL and your internet connection.")
        return 1

    seconds = time.perf_counter() - started
    text = (reply.choices[0].message.content or "").strip()
    print(f"\nOK in {seconds:.1f}s. Model replied: {text!r}" if text else f"\nOK in {seconds:.1f}s (empty text; a reasoning model used its tokens thinking).")
    print("Your LLM settings work. Restart the backend so it picks up the current .env, then try the chat again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())