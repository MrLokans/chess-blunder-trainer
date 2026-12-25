from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

import sentry_sdk
from sentry_sdk.traces import Span as _SentrySpan

from blunder_tutor.observability import sentry_init


class Span:
    __slots__ = ("_inner",)

    def __init__(self, inner: _SentrySpan | None) -> None:
        self._inner = inner

    def set_tag(self, key: str, value: Any) -> None:
        if self._inner is not None:
            self._inner.set_attribute(key, value)

    def set_data(self, key: str, value: Any) -> None:
        if self._inner is not None:
            self._inner.set_attribute(key, value)


@contextmanager
def start_span(name: str, op: str | None = None) -> Generator[Span]:
    if not sentry_init.active:
        yield Span(None)
        return
    attributes = {"sentry.op": op} if op else None
    with sentry_sdk.start_span(name=name, attributes=attributes) as inner:
        yield Span(inner)
