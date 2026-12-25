from __future__ import annotations

import abc
from typing import Any


class BaseJob(abc.ABC):
    @abc.abstractmethod
    async def execute(self, job_id: str, **kwargs: Any) -> dict[str, Any] | None: ...
