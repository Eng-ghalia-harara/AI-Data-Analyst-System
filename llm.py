
from __future__ import annotations

import os
from pathlib import Path

from errors import LLMConfigurationError, LLMRequestError

try:
    from config import base_url, model_name
except ImportError:
    # Fallback for tests and for a project where config.py has not been created yet.
    base_url = "https://api.groq.com/openai/v1"
    model_name = "openai/gpt-oss-120b"

_ENV_PATH = Path(__file__).resolve().parent / ".env"
_CLIENT = None


def get_client():
    """Create the client only when needed, so importing the app does not require a key."""
    global _CLIENT
    try:
        from dotenv import load_dotenv
        from openai import OpenAI
    except ImportError as exc:
        raise LLMRequestError(
            "LLM dependencies are missing. Install openai and python-dotenv from the requirements file."
        ) from exc

    load_dotenv(dotenv_path=_ENV_PATH, override=False)
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise LLMConfigurationError(
            "GROQ_API_KEY is missing. Add it to the project's .env file."
        )
    if _CLIENT is None:
        _CLIENT = OpenAI(api_key=api_key, base_url=base_url, timeout=45.0, max_retries=1)
    return _CLIENT


def _request_error_message(exc: Exception) -> str:
    # Use class names to keep the module importable without the provider SDK installed.
    error_type = exc.__class__.__name__
    if error_type == "AuthenticationError":
        return "Groq rejected the API key. Check GROQ_API_KEY in .env."
    if error_type == "RateLimitError":
        return "Groq rate limit or usage quota reached. Check your Groq account and try again later."
    if error_type in {"APIConnectionError", "APITimeoutError", "TimeoutError"}:
        return "Could not connect to Groq. Check your internet connection and try again."
    if error_type == "BadRequestError":
        return (
            "Groq rejected the request. Check that the configured model supports tool calling "
            "and that the tool schemas are valid."
        )
    status_code = getattr(exc, "status_code", None)
    if status_code is not None:
        return f"Groq returned an API error (HTTP {status_code})."
    return "The LLM request failed. Check the model configuration and provider status."


def ask_llm(system_prompt: str, user_prompt: str) -> str:
    """Send a normal chat request. Kept for existing code that uses this function."""
    try:
        response = get_client().chat.completions.create(
            model=model_name,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
        )
        return response.choices[0].message.content or ""
    except (LLMConfigurationError, LLMRequestError):
        raise
    except Exception as exc:
        raise LLMRequestError(_request_error_message(exc)) from exc


def ask_llm_with_tools(system_prompt: str, user_prompt: str, tools: list[dict]):
    """Ask the model to choose a tool and return the raw completion response."""
    try:
        return get_client().chat.completions.create(
            model=model_name,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            tools=tools,
            tool_choice="required",
            temperature=0,
        )
    except (LLMConfigurationError, LLMRequestError):
        raise
    except Exception as exc:
        raise LLMRequestError(_request_error_message(exc)) from exc
