"""What the adapters share: one error type, and one HTTP call with timeouts and retries."""

import time
from typing import Literal

import httpx

# Replaced in tests, so provider failures can be simulated without a network.
transport: httpx.BaseTransport | None = None

BACKOFF_SECONDS = 0.3


class ProviderError(Exception):
    def __init__(self, kind: Literal["error", "timeout", "unavailable"], code: str, message: str, attempts: int = 1):
        super().__init__(message)
        self.kind = kind
        self.code = code
        self.message = message
        self.attempts = attempts


def send(
    method: str,
    url: str,
    *,
    name: str,
    code_prefix: str,
    read_timeout: float,
    retries: int = 2,
    retry_server_errors: bool = False,
    **options: object,
) -> tuple[httpx.Response, int]:
    """Return the response and the number of attempts. Only failures that are safe to repeat are retried."""
    timeout = httpx.Timeout(read_timeout, connect=2)
    # trust_env=False: a proxy variable must never carry document text off this computer.
    with httpx.Client(timeout=timeout, transport=transport, trust_env=False) as client:
        for attempt in range(1, retries + 2):
            if attempt > 1:
                time.sleep(BACKOFF_SECONDS * 2 ** (attempt - 2))
            last = attempt == retries + 1
            try:
                response = client.request(method, url, **options)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if last:
                    raise ProviderError(
                        "unavailable", f"{code_prefix}_UNAVAILABLE", f"{name} is not running", attempt
                    ) from None
                continue
            except httpx.TimeoutException:
                raise ProviderError("timeout", f"{code_prefix}_TIMEOUT", f"{name} took too long", attempt) from None
            except httpx.HTTPError:
                raise ProviderError("error", f"{code_prefix}_FAILED", f"{name} closed the connection", attempt) from None
            if response.status_code in (401, 403):
                raise ProviderError(
                    "error", f"{code_prefix}_CREDENTIALS_REJECTED", f"{name} rejected our credentials", attempt
                )
            if response.status_code >= 500 and retry_server_errors and not last:
                continue
            if response.is_error:
                raise ProviderError(
                    "error", f"{code_prefix}_FAILED", f"{name} answered with status {response.status_code}", attempt
                )
            return response, attempt
    raise AssertionError("unreachable")
