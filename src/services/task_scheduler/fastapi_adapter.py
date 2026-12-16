from collections.abc import Callable
from typing import Any

from fastapi import BackgroundTasks


class FastApiTaskScheduler:
    def __init__(self, bg_tasks: BackgroundTasks) -> None:
        self._bg_tasks = bg_tasks

    def schedule(
        self,
        func: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> None:
        self._bg_tasks.add_task(func, *args, **kwargs)
