"""One retry for provider calls (NFR-05: retried once, then shown as error)."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


class ProviderCallError(RuntimeError):
    pass


def call_with_retry(description: str, fn: Callable[[], T]) -> T:
    last_error: Exception | None = None
    for _attempt in range(2):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001  # provider boundary
            last_error = exc
    raise ProviderCallError(f"{description} failed after one retry: {last_error}") from last_error
