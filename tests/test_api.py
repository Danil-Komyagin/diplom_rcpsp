"""
Тесты Web-сервера: поведение операций и соответствие ответов контракту
openapi.yaml (каждое тело ответа проверяется по схеме из спецификации).
"""
import copy

import pytest

from api.server import create_app
from api.spec import load_spec, schema_errors

PROJECT = {
    "name": "Разработка ERP",
    "resource_limits": {"developers": 2, "testers": 1},
    "tasks": [
        {"id": 1, "name": "Проектирование", "duration": 3, "resources": {"developers": 1}},
        {"id": 2, "name": "Реализация", "duration": 5, "resources": {"developers": 2}},
        {"id": 3, "name": "Тестирование", "duration": 2, "resources": {"testers": 1}},
    ],
    "dependencies": {"2": [1], "3": [2]},
}


@pytest.fixture
def client():
    return create_app().test_client()


@pytest.fixture
def project_id(client):
    resp = client.post("/v1/projects", json=PROJECT)
    assert resp.status_code == 201
    return resp.get_json()["id"]


def assert_matches(schema_name, data):
    assert schema_errors(schema_name, data) == []


def assert_error(resp, status, code):
    assert resp.status_code == status
    body = resp.get_json()
    assert_matches("Error", body)
    assert body["error"] == code
    assert body["message"]
    return body


def project_with(**changes):
    data = copy.deepcopy(PROJECT)
    data.update(changes)
    return data


# ------------------------------------------------------------------ /projects
def test_list_is_empty_initially(client):
    resp = client.get("/v1/projects")
    assert resp.status_code == 200
    assert resp.get_json() == []


def test_create_project_returns_201_location_and_body(client):
    resp = client.post("/v1/projects", json=PROJECT)

    assert resp.status_code == 201
    body = resp.get_json()
    assert_matches("Project", body)
    assert resp.headers["Location"] == f"/v1/projects/{body['id']}"
    assert body["name"] == PROJECT["name"]
    assert body["tasks"] == PROJECT["tasks"]
    assert body["dependencies"] == PROJECT["dependencies"]
    assert body["task_count"] == 3


def test_create_project_without_tasks_is_allowed(client):
    resp = client.post("/v1/projects",
                       json={"name": "Пустой", "resource_limits": {"developers": 1}})
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["tasks"] == [] and body["dependencies"] == {}


def test_list_contains_created_projects(client, project_id):
    resp = client.get("/v1/projects")
    assert resp.status_code == 200
    items = resp.get_json()
    for item in items:
        assert_matches("ProjectSummary", item)
    assert [i["id"] for i in items] == [project_id]
    assert items[0]["task_count"] == 3


@pytest.mark.parametrize("payload, fragment", [
    ({"resource_limits": {"a": 1}}, "name"),
    ({"name": "x"}, "resource_limits"),
    ({"name": "", "resource_limits": {"a": 1}}, "name"),
    ({"name": "   ", "resource_limits": {"a": 1}}, "name"),
    ({"name": "x", "resource_limits": {}}, "resource_limits"),
    ({"name": "x", "resource_limits": {"a": 0}}, "resource_limits.a"),
    ({"name": "x", "resource_limits": {"a": 1},
      "tasks": [{"id": 1, "name": "t", "duration": 0}]}, "tasks[0].duration"),
    ({"name": "x", "resource_limits": {"a": 1},
      "tasks": [{"id": 1, "name": "t"}]}, "duration"),
    ({"name": "x", "resource_limits": {"a": 1},
      "tasks": [{"id": "один", "name": "t", "duration": 1}]}, "tasks[0].id"),
    ({"name": "x", "resource_limits": {"a": 1},
      "dependencies": {"abc": [1]}}, "dependencies.abc"),
])
def test_create_rejects_schema_violations_with_400(client, payload, fragment):
    body = assert_error(client.post("/v1/projects", json=payload), 400, "validation_failed")
    assert any(fragment in d for d in body["details"]), body


def test_create_rejects_malformed_json(client):
    resp = client.post("/v1/projects", data="{name: ",
                       content_type="application/json")
    assert_error(resp, 400, "validation_failed")


def test_create_rejects_empty_body(client):
    assert_error(client.post("/v1/projects"), 400, "validation_failed")


def test_create_rejects_unknown_dependency_with_422(client):
    payload = project_with(dependencies={"3": [7]})
    body = assert_error(client.post("/v1/projects", json=payload), 422, "invalid_project")
    assert any("несуществующей ID=7" in d for d in body["details"])


def test_create_rejects_cycle_with_422(client):
    payload = project_with(dependencies={"1": [3], "2": [1], "3": [2]})
    body = assert_error(client.post("/v1/projects", json=payload), 422, "invalid_project")
    assert any("цикл" in d.lower() for d in body["details"])


def test_create_rejects_resource_over_limit_with_422(client):
    tasks = copy.deepcopy(PROJECT["tasks"])
    tasks[1]["resources"] = {"developers": 3}
    body = assert_error(client.post("/v1/projects", json=project_with(tasks=tasks)),
                        422, "invalid_project")
    assert any("превышает лимит" in d for d in body["details"])


def test_create_rejects_unknown_resource_with_422(client):
    tasks = copy.deepcopy(PROJECT["tasks"])
    tasks[0]["resources"] = {"designers": 1}
    body = assert_error(client.post("/v1/projects", json=project_with(tasks=tasks)),
                        422, "invalid_project")
    assert any("designers" in d for d in body["details"])


def test_create_rejects_duplicate_task_ids_with_422(client):
    tasks = copy.deepcopy(PROJECT["tasks"])
    tasks[2]["id"] = 1
    assert_error(client.post("/v1/projects", json=project_with(tasks=tasks, dependencies={})),
                 422, "invalid_project")


# ------------------------------------------------------------ /projects/{id}
def test_get_project(client, project_id):
    resp = client.get(f"/v1/projects/{project_id}")
    assert resp.status_code == 200
    assert_matches("Project", resp.get_json())
    assert resp.get_json()["id"] == project_id


def test_get_missing_project_returns_404(client):
    body = assert_error(client.get("/v1/projects/42"), 404, "project_not_found")
    assert "42" in body["message"]


@pytest.mark.parametrize("raw", ["abc", "0", "-1"])
def test_bad_project_id_returns_400(client, raw):
    assert_error(client.get(f"/v1/projects/{raw}"), 400, "validation_failed")


def test_update_project_replaces_content(client, project_id):
    tasks = PROJECT["tasks"] + [
        {"id": 4, "name": "Документация", "duration": 2, "resources": {"developers": 1}}
    ]
    payload = project_with(name="ERP v2", tasks=tasks,
                           dependencies={"2": [1], "3": [2], "4": [1]})
    resp = client.put(f"/v1/projects/{project_id}", json=payload)

    assert resp.status_code == 200
    body = resp.get_json()
    assert_matches("Project", body)
    assert body["name"] == "ERP v2"
    assert body["task_count"] == 4
    assert client.get(f"/v1/projects/{project_id}").get_json() == body


def test_update_missing_project_returns_404(client):
    assert_error(client.put("/v1/projects/42", json=PROJECT), 404, "project_not_found")


def test_update_with_invalid_project_returns_422_and_keeps_old(client, project_id):
    payload = project_with(dependencies={"1": [2], "2": [1]})
    assert_error(client.put(f"/v1/projects/{project_id}", json=payload),
                 422, "invalid_project")
    assert client.get(f"/v1/projects/{project_id}").get_json()["dependencies"] == \
        PROJECT["dependencies"]


def test_update_with_bad_body_returns_400(client, project_id):
    assert_error(client.put(f"/v1/projects/{project_id}", json={"name": "x"}),
                 400, "validation_failed")


def test_delete_project(client, project_id):
    resp = client.delete(f"/v1/projects/{project_id}")
    assert resp.status_code == 204
    assert resp.data == b""
    assert_error(client.get(f"/v1/projects/{project_id}"), 404, "project_not_found")


def test_delete_missing_project_returns_404(client):
    assert_error(client.delete("/v1/projects/42"), 404, "project_not_found")


# ------------------------------------------------- /projects/{id}/schedules
def test_schedule_matches_contract_example(client, project_id):
    """Ответ сервера совпадает с примером из спецификации — значит,
    клиент, написанный на заглушке, будет работать и с сервером."""
    spec = load_spec()
    op = spec["paths"]["/projects/{projectId}/schedules"]["post"]
    request_example = op["requestBody"]["content"]["application/json"]["example"]
    response_example = op["responses"]["200"]["content"]["application/json"]["example"]

    resp = client.post(f"/v1/projects/{project_id}/schedules", json=request_example)

    assert resp.status_code == 200
    assert_matches("ScheduleResult", resp.get_json())
    assert resp.get_json() == dict(response_example, project_id=project_id)


def test_schedule_without_body_uses_defaults(client, project_id):
    resp = client.post(f"/v1/projects/{project_id}/schedules")
    assert resp.status_code == 200
    body = resp.get_json()
    assert (body["method"], body["rule"]) == ("parallel", "LPT")


@pytest.mark.parametrize("method", ["serial", "parallel", "genetic", "bnb"])
@pytest.mark.parametrize("rule", ["LPT", "SPT", "MTS", "GRPW", "MS"])
def test_schedule_all_methods_and_rules(client, project_id, method, rule):
    resp = client.post(f"/v1/projects/{project_id}/schedules",
                       json={"method": method, "rule": rule, "seed": 1})
    assert resp.status_code == 200
    body = resp.get_json()
    assert_matches("ScheduleResult", body)
    assert body["makespan"] == 10  # цепочка 3 + 5 + 2, оптимум
    assert {t["task_id"] for t in body["tasks"]} == {1, 2, 3}


def test_schedule_respects_dependencies_and_limits(client):
    payload = {
        "name": "Параллельные задачи",
        "resource_limits": {"developers": 1},
        "tasks": [
            {"id": 1, "name": "A", "duration": 2, "resources": {"developers": 1}},
            {"id": 2, "name": "B", "duration": 2, "resources": {"developers": 1}},
            {"id": 3, "name": "C", "duration": 1},
        ],
        "dependencies": {"3": [1]},
    }
    pid = client.post("/v1/projects", json=payload).get_json()["id"]
    body = client.post(f"/v1/projects/{pid}/schedules", json={"method": "serial"}).get_json()

    by_id = {t["task_id"]: t for t in body["tasks"]}
    assert by_id[3]["start"] >= by_id[1]["end"]
    usage = {u["resource"]: u for u in body["resource_usage"]}
    assert max(usage["developers"]["usage"]) <= usage["developers"]["limit"] == 1
    assert len(usage["developers"]["usage"]) == body["makespan"] == 4


def test_genetic_with_seed_is_reproducible(client, project_id):
    url = f"/v1/projects/{project_id}/schedules"
    first = client.post(url, json={"method": "genetic", "seed": 7}).get_json()
    second = client.post(url, json={"method": "genetic", "seed": 7}).get_json()
    assert first == second


@pytest.mark.parametrize("payload", [
    {"method": "magic"},
    {"rule": "FIFO"},
    {"seed": -1},
    {"method": 5},
])
def test_schedule_rejects_bad_parameters_with_400(client, project_id, payload):
    assert_error(client.post(f"/v1/projects/{project_id}/schedules", json=payload),
                 400, "validation_failed")


def test_schedule_for_missing_project_returns_404(client):
    assert_error(client.post("/v1/projects/42/schedules", json={}),
                 404, "project_not_found")


def test_schedule_for_empty_project_returns_422(client):
    pid = client.post("/v1/projects",
                      json={"name": "Пустой", "resource_limits": {"a": 1}}).get_json()["id"]
    assert_error(client.post(f"/v1/projects/{pid}/schedules"), 422, "empty_project")


def test_invalid_schedule_is_never_returned(client, project_id, monkeypatch):
    """NFR-07: если метод построил некорректное расписание, клиент его не получит."""
    from api import service

    class BrokenScheduler:
        def schedule(self):
            return {1: (0, 3), 2: (0, 5), 3: (0, 2)}, 5  # нарушены зависимости

    monkeypatch.setattr(service, "_make_scheduler", lambda *a, **k: BrokenScheduler())
    assert_error(client.post(f"/v1/projects/{project_id}/schedules"),
                 500, "internal_error")


def test_scheduler_failure_returns_422(client, project_id, monkeypatch):
    from api import service

    class FailingScheduler:
        def schedule(self):
            raise RuntimeError("Не удалось разместить задачу")

    monkeypatch.setattr(service, "_make_scheduler", lambda *a, **k: FailingScheduler())
    body = assert_error(client.post(f"/v1/projects/{project_id}/schedules"),
                        422, "schedule_failed")
    assert body["details"] == ["Не удалось разместить задачу"]


def test_unexpected_exception_returns_500_error_body(client, project_id, monkeypatch):
    """NFR-02: внутренний сбой не роняет сервер и даёт понятное тело ошибки."""
    from api import service

    def boom(*args, **kwargs):
        raise ZeroDivisionError("секретная внутренняя деталь")

    monkeypatch.setattr(service, "build_schedule", boom)
    body = assert_error(client.post(f"/v1/projects/{project_id}/schedules"),
                        500, "internal_error")
    assert "секретная" not in body["message"]


def test_openapi_document_is_served(client):
    resp = client.get("/openapi.yaml")
    assert resp.status_code == 200
    assert b"openapi: 3.0.3" in resp.data
