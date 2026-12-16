from typing import Annotated

from fastapi import BackgroundTasks, Depends

from src.core.ports import TaskSchedulerPort
from src.services.task_scheduler.fastapi_adapter import FastApiTaskScheduler


def get_task_scheduler(bg_tasks: BackgroundTasks) -> TaskSchedulerPort:
    return FastApiTaskScheduler(bg_tasks)


TaskSchedulerDep = Annotated[TaskSchedulerPort, Depends(get_task_scheduler)]
