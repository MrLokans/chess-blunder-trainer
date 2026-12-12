from __future__ import annotations

from starlette.datastructures import State


def read_slot[T](state: State, name: str, kind: type[T]) -> T | None:
    """Starlette's `State` is untyped; each slot's owner reads it through here so the
    type is checked in one place. None means the writer has not run for this request."""
    value = getattr(state, name, None)
    if value is None or isinstance(value, kind):
        return value
    raise TypeError(f"state.{name} holds {type(value).__name__}, not {kind.__name__}")
