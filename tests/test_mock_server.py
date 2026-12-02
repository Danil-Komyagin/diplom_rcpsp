"""
Тесты заглушки: она отвечает на все операции контракта примерами из
openapi.yaml и проверяет тела запросов по тем же схемам.
"""
import pytest

from api.mock_server import create_mock_app
from api.spec import schema_errors

VALID_PROJECT = {"name": "Проект", "resource_limits": {"developers": 1}}


@pytest.fixture
def client():
    return create_mock_app().test_client()


@pytest.mark.parametrize("method, url, body, status, schema", [
    ("get", "/v1/projects", None, 200, None),
    ("post", "/v1/projects", VALID_PROJECT, 201, "Project"),
    ("get", "/v1/projects/1", None, 200, "Project"),
    ("put", "/v1/projects/1", VALID_PROJECT, 200, "Project"),
    ("delete", "/v1/projects/1", None, 204, None),
    ("post", "/v1/projects/1/schedules", {"method": "serial"}, 200, "ScheduleResult"),
])
def test_mock_answers_every_operation(client, method, url, body, status, schema):
    resp = getattr(client, method)(url, json=body) if body else getattr(client, method)(url)
    assert resp.status_code == status
    if schema:
        assert schema_errors(schema, resp.get_json()) == []


def test_mock_list_items_match_summary_schema(client):
    items = client.get("/v1/projects").get_json()
    assert items
    for item in items:
        assert schema_errors("ProjectSummary", item) == []


def test_mock_validates_request_body(client):
    resp = client.post("/v1/projects", json={"name": "Без ресурсов"})
    assert resp.status_code == 400
    body = resp.get_json()
    assert schema_errors("Error", body) == []
    assert body["error"] == "validation_failed"


def test_mock_allows_cross_origin_requests(client):
    resp = client.get("/v1/projects")
    assert resp.headers["Access-Control-Allow-Origin"] == "*"
