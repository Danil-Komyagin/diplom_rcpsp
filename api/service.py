"""
Прикладная логика Web-сервера: перевод JSON контракта в объекты ядра
и обратно.

Всё, что ниже HTTP-слоя, — внутренние вызовы Python: модели и валидация
проекта (Edit module), планировщики (портфель решателей), независимый
валидатор расписания. По сети эти модули не общаются.
"""
import logging
from typing import Any, Dict

from core.bnb import BranchAndBoundScheduler
from core.genetic import GeneticScheduler
from core.models import Project, Task
from core.schedulers import ParallelScheduler, SerialScheduler
from core.validator import resource_usage_by_day, validate_schedule

from .errors import ApiError, bad_request, internal_error, invalid_project
from .spec import schema_errors

log = logging.getLogger(__name__)

# Метод ветвей и границ без ограничения по времени может работать очень долго,
# поэтому на сервере он всегда запускается с таймаутом.
BNB_TIME_LIMIT_SECONDS = 10.0

DEFAULT_METHOD = "parallel"
DEFAULT_RULE = "LPT"


def project_from_payload(payload: Any) -> Project:
    """
    Проверяет тело запроса по схеме ProjectInput и собирает Project.
    400 — нарушена схема, 422 — проект противоречив (Project.validate()).
    """
    errors = schema_errors("ProjectInput", payload)
    if errors:
        raise bad_request("Тело запроса не соответствует схеме", errors)

    if not payload["name"].strip():
        raise bad_request("Тело запроса не соответствует схеме",
                          ["name: строка не может быть пустой"])

    deps: Dict[int, list] = {}
    for key, value in (payload.get("dependencies") or {}).items():
        try:
            task_id = int(key)
        except (TypeError, ValueError):
            raise bad_request(
                "Тело запроса не соответствует схеме",
                [f"dependencies.{key}: ключ должен быть ID задачи (целым числом)"],
            )
        deps[task_id] = list(value)

    try:
        project = Project(
            tasks=[Task.from_dict(t) for t in payload.get("tasks", [])],
            dependencies=deps,
            resource_limits=payload["resource_limits"],
            name=payload["name"].strip(),
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise bad_request("Тело запроса не соответствует схеме", [str(exc)])

    problems = project.validate()
    if problems:
        raise invalid_project(problems)
    return project


def _make_scheduler(project: Project, method: str, rule: str, seed):
    if method == "serial":
        return SerialScheduler(project, rule)
    if method == "parallel":
        return ParallelScheduler(project, rule)
    if method == "genetic":
        return GeneticScheduler(project, rule, seed=seed)
    if method == "bnb":
        return BranchAndBoundScheduler(project, rule, time_limit=BNB_TIME_LIMIT_SECONDS)
    raise bad_request(f"Неизвестный метод планирования: {method}")


def build_schedule(project_id: int, project: Project, payload: Any) -> dict:
    """Запускает планирование и возвращает тело ScheduleResult."""
    payload = {} if payload is None else payload
    errors = schema_errors("ScheduleRequest", payload)
    if errors:
        raise bad_request("Параметры планирования не соответствуют схеме", errors)

    method = payload.get("method", DEFAULT_METHOD)
    rule = payload.get("rule", DEFAULT_RULE)
    seed = payload.get("seed")

    if not project.tasks:
        raise ApiError(422, "empty_project", "В проекте нет задач — нечего планировать")

    scheduler = _make_scheduler(project, method, rule, seed)
    try:
        schedule, makespan = scheduler.schedule()
    except (RuntimeError, ValueError) as exc:
        raise ApiError(422, "schedule_failed",
                       "Не удалось построить расписание для этого проекта", [str(exc)])

    # NFR-07: результат выдаётся только после независимой проверки.
    violations = validate_schedule(project, schedule)
    if violations:
        log.error("Метод %s/%s построил некорректное расписание: %s",
                  method, rule, violations)
        raise internal_error()

    names = {t.id: t.name for t in project.tasks}
    usage = resource_usage_by_day(project, schedule)
    return {
        "project_id": project_id,
        "method": method,
        "rule": rule,
        "makespan": makespan,
        "tasks": [
            {"task_id": tid, "name": names[tid], "start": start, "end": end}
            for tid, (start, end) in sorted(schedule.items(),
                                            key=lambda kv: (kv[1][0], kv[0]))
        ],
        "resource_usage": [
            {"resource": rname,
             "limit": project.resource_limits.get(rname, 0),
             "usage": row}
            for rname, row in usage.items()
        ],
    }
