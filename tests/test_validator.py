"""
Тесты независимого валидатора расписания (core/validator.py).
"""
import pytest

from core.models import Project, Task
from core.schedulers import create_scheduler
from core.utils import create_test_project
from core.validator import resource_usage_by_day, validate_schedule


@pytest.fixture
def project():
    return Project(
        tasks=[
            Task(1, "Design", 2, {"developer": 1}),
            Task(2, "Build", 3, {"developer": 2}),
            Task(3, "Test", 1, {"tester": 1}),
        ],
        dependencies={2: [1], 3: [2]},
        resource_limits={"developer": 2, "tester": 1},
    )


def test_valid_schedule_has_no_errors(project):
    assert validate_schedule(project, {1: (0, 2), 2: (2, 5), 3: (5, 6)}) == []


def test_detects_missing_task(project):
    errors = validate_schedule(project, {1: (0, 2), 2: (2, 5)})
    assert any("отсутствуют" in e and "3" in e for e in errors)


def test_detects_unknown_task(project):
    errors = validate_schedule(project, {1: (0, 2), 2: (2, 5), 3: (5, 6), 9: (0, 1)})
    assert any("нет в проекте" in e for e in errors)


def test_detects_wrong_duration(project):
    errors = validate_schedule(project, {1: (0, 1), 2: (2, 5), 3: (5, 6)})
    assert any("длительность" in e for e in errors)


def test_detects_negative_start(project):
    errors = validate_schedule(project, {1: (-1, 1), 2: (2, 5), 3: (5, 6)})
    assert any("раньше дня 0" in e for e in errors)


def test_detects_precedence_violation(project):
    errors = validate_schedule(project, {1: (0, 2), 2: (1, 4), 3: (5, 6)})
    assert any("предшественника ID=1" in e for e in errors)


def test_detects_resource_overload():
    project = Project(
        tasks=[Task(1, "A", 2, {"developer": 1}), Task(2, "B", 2, {"developer": 1})],
        resource_limits={"developer": 1},
    )
    errors = validate_schedule(project, {1: (0, 2), 2: (1, 3)})
    assert any("День 1" in e and "developer" in e for e in errors)


@pytest.mark.parametrize("method", ["serial", "parallel", "genetic"])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_schedulers_produce_valid_schedules(method, seed):
    project = create_test_project(n_tasks=12, n_resources=3, seed=seed)
    schedule, _ = create_scheduler(method, project, "LPT").schedule()
    assert validate_schedule(project, schedule) == []


def test_resource_usage_by_day(project):
    usage = resource_usage_by_day(project, {1: (0, 2), 2: (2, 5), 3: (5, 6)})
    assert usage == {"developer": [1, 1, 2, 2, 2, 0], "tester": [0, 0, 0, 0, 0, 1]}


def test_resource_usage_of_empty_schedule():
    project = Project(resource_limits={"developer": 1})
    assert resource_usage_by_day(project, {}) == {"developer": []}
