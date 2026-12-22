"""The local language model. Everything that depends on the provider is in this file.

The model gets text and must answer with JSON that matches a schema. It has no tools: nothing it
writes can run a command, open a file or change a document.
"""

import json

from ..settings import get_settings
from .provider import ProviderError, send


def _headers() -> dict[str, str]:
    key = get_settings().ai_api_key.get_secret_value()
    return {"Authorization": f"Bearer {key}"} if key else {}


def _name() -> str:
    return "Ollama" if get_settings().ai_provider == "ollama" else "LM Studio"


# TODO: P3 the Ollama path has only met simulated answers. Done when it is run once for real, or the report says it was not.
def chat(system: str, user: str, schema: dict) -> tuple[str, int]:
    """Return the raw JSON text of the answer and the number of attempts. The caller validates it."""
    settings = get_settings()
    if settings.ai_provider == "ollama":
        path = "/api/chat"
        body = {
            "model": settings.ai_model, "stream": False, "think": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "format": schema, "options": {"temperature": 0.2, "num_predict": 2048},
        }
    else:
        # LM Studio's own endpoint: the OpenAI-style one cannot turn thinking off, which made answers three times
        # slower. It does not enforce a schema, so the schema goes in the prompt. The caller validates either way.
        path = "/api/v1/chat"
        body = {
            "model": settings.ai_model, "input": user, "store": False, "reasoning": "off",
            "system_prompt": f"{system}\nJSON schema:\n{json.dumps(schema)}",
            "temperature": 0.2, "max_output_tokens": 2048,
        }
    # Only a refused connection is retried: a slow generation must not be started twice.
    response, attempts = send(
        "POST", f"{settings.ai_url}{path}",
        name=_name(), code_prefix="AI", read_timeout=settings.ai_timeout_seconds, headers=_headers(), json=body,
    )
    try:
        answer = response.json()
        message = answer["message"] if settings.ai_provider == "ollama" else answer["output"][-1]
        return str(message["content"]), attempts
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        raise ProviderError("error", "AI_INVALID_ANSWER", f"{_name()} returned an unreadable answer", attempts) from None


def ensure_up() -> None:
    """Fail in two seconds instead of accepting a job that cannot run."""
    path = "/api/version" if get_settings().ai_provider == "ollama" else "/v1/models"
    send(
        "GET", f"{get_settings().ai_url}{path}",
        name=_name(), code_prefix="AI", read_timeout=2, retries=0, headers=_headers(),
    )


def is_up() -> bool:
    try:
        ensure_up()
    except ProviderError:
        return False
    return True
