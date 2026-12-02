"""
Независимый валидатор расписания (FR-05, NFR-07).

Проверяет готовое расписание {task_id: (start, end)} на соответствие
всем ограничениям проекта, не полагаясь на то, каким алгоритмом оно
построено:

1. полнота — каждая задача проекта есть в расписании, лишних нет;
2. длительности — end - start == duration, start >= 0;
3. предшествование — задача начинается не раньше окончания всех
   её предшественников;
4. ресурсы — ни в один день суммарное потребление не превышает лимит.

Возвращает список ошибок (пустой список — расписание корректно).
"""
from typing import Dict, List

from .models import Project
from .schedulers import Schedule


def validate_schedule(project: Project, schedule: Schedule) -> List[str]:
    """Проверяет расписание и возвращает список найденных нарушений."""
    errors: List[str] = []
    tasks_by_id = {t.id: t for t in project.tasks}

    # 1. Полнота
    missing = sorted(set(tasks_by_id) - set(schedule))
    extra = sorted(set(schedule) - set(tasks_by_id))
    if missing:
        errors.append(f"В расписании отсутствуют задачи: {missing}")
    if extra:
        errors.append(f"В расписании есть задачи, которых нет в проекте: {extra}")

    # 2. Длительности и неотрицательное начало
    for tid, (start, end) in schedule.items():
        task = tasks_by_id.get(tid)
        if task is None:
            continue
        if start < 0:
            errors.append(f"Задача ID={tid} начинается раньше дня 0")
        if end - start != task.duration:
            errors.append(
                f"Задача ID={tid}: длительность в расписании {end - start}, "
                f"ожидалось {task.duration}"
            )

    # 3. Предшествование
    for tid, preds in project.get_predecessors().items():
        if tid not in schedule:
            continue
        start = schedule[tid][0]
        for dep in preds:
            if dep in schedule and schedule[dep][1] > start:
                errors.append(
                    f"Задача ID={tid} начинается в день {start}, "
                    f"раньше окончания предшественника ID={dep} (день {schedule[dep][1]})"
                )

    # 4. Ресурсы
    makespan = max((e for _, e in schedule.values()), default=0)
    for day in range(makespan):
        usage: Dict[str, int] = {}
        for tid, (start, end) in schedule.items():
            if start <= day < end and tid in tasks_by_id:
                for rname, amount in tasks_by_id[tid].resources.items():
                    usage[rname] = usage.get(rname, 0) + amount
        for rname, used in usage.items():
            limit = project.resource_limits.get(rname, 0)
            if used > limit:
                errors.append(
                    f"День {day}: ресурс '{rname}' занят на {used} при лимите {limit}"
                )

    return errors


def resource_usage_by_day(project: Project, schedule: Schedule) -> Dict[str, List[int]]:
    """
    Загрузка каждого ресурса проекта по дням 0 … makespan-1.
    Используется для графика загрузки ресурсов (Story 4).
    """
    tasks_by_id = {t.id: t for t in project.tasks}
    makespan = max((e for _, e in schedule.values()), default=0)
    usage = {rname: [0] * makespan for rname in project.resource_limits}
    for tid, (start, end) in schedule.items():
        task = tasks_by_id.get(tid)
        if task is None:
            continue
        for rname, amount in task.resources.items():
            row = usage.setdefault(rname, [0] * makespan)
            for day in range(max(start, 0), min(end, makespan)):
                row[day] += amount
    return usage
