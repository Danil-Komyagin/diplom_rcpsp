"""
Проверки самой спецификации openapi.yaml: структура, ссылки, коды ответов,
REST-стиль адресов и корректность примеров.
"""
import re

import pytest
from jsonschema import Draft7Validator

from api.spec import load_spec

HTTP_METHODS = ("get", "post", "put", "delete", "patch")

EXPECTED_OPERATIONS = {
    ("get", "/projects"): "listProjects",
    ("post", "/projects"): "createProject",
    ("get", "/projects/{projectId}"): "getProject",
    ("put", "/projects/{projectId}"): "updateProject",
    ("delete", "/projects/{projectId}"): "deleteProject",
    ("post", "/projects/{projectId}/schedules"): "createSchedule",
}


@pytest.fixture(scope="module")
def spec():
    return load_spec()


def _operations(spec):
    for path, item in spec["paths"].items():
        for method in HTTP_METHODS:
            if method in item:
                yield method, path, item[method]


def _resolve(spec, ref):
    assert ref.startswith("#/"), f"Внешние ссылки не используются: {ref}"
    node = spec
    for part in ref[2:].split("/"):
        node = node[part]
    return node


def _all_refs(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref":
                yield value
            else:
                yield from _all_refs(value)
    elif isinstance(node, list):
        for value in node:
            yield from _all_refs(value)


def _schema_validator(spec, schema):
    return Draft7Validator(dict(schema, components=spec["components"]))


def test_spec_header(spec):
    assert spec["openapi"].startswith("3.0.")
    assert spec["info"]["title"]
    assert spec["info"]["version"] == "1.0.0"


def test_api_is_versioned(spec):
    assert all(s["url"].endswith("/v1") for s in spec["servers"])


def test_spec_contains_exactly_mvp_operations(spec):
    found = {(m, p): op["operationId"] for m, p, op in _operations(spec)}
    assert found == EXPECTED_OPERATIONS


def test_operation_ids_are_unique(spec):
    ids = [op["operationId"] for _, _, op in _operations(spec)]
    assert len(ids) == len(set(ids))


def test_all_refs_resolve(spec):
    refs = list(_all_refs(spec))
    assert refs, "Спецификация должна использовать ссылки на компоненты"
    for ref in refs:
        _resolve(spec, ref)


def test_paths_are_nouns_not_verbs(spec):
    verbs = re.compile(r"(get|create|update|delete|add|remove|run|make|set)", re.I)
    for path in spec["paths"]:
        for segment in path.strip("/").split("/"):
            if segment.startswith("{"):
                continue
            assert not verbs.search(segment), f"Глагол в адресе: {path}"


def test_every_operation_has_success_and_error_responses(spec):
    for method, path, op in _operations(spec):
        codes = set(op["responses"])
        assert any(c.startswith("2") for c in codes), (method, path)
        assert any(c.startswith(("4", "5")) for c in codes), (method, path)
        assert "500" in codes, (method, path)


def test_operations_with_id_document_404(spec):
    for method, path, op in _operations(spec):
        if "{projectId}" in path:
            assert "404" in op["responses"], (method, path)


def test_operations_with_body_document_400(spec):
    for method, path, op in _operations(spec):
        if "requestBody" in op:
            assert "400" in op["responses"], (method, path)


def test_all_error_responses_use_error_schema(spec):
    for method, path, op in _operations(spec):
        for code, resp in op["responses"].items():
            if not code.startswith(("4", "5")):
                continue
            if "$ref" in resp:
                resp = _resolve(spec, resp["$ref"])
            schema = resp["content"]["application/json"]["schema"]
            assert schema == {"$ref": "#/components/schemas/Error"}, (method, path, code)


def test_error_schema_has_code_and_message(spec):
    error = spec["components"]["schemas"]["Error"]
    assert set(error["required"]) == {"error", "message"}


def test_examples_match_their_schemas(spec):
    """Все примеры в спецификации обязаны соответствовать своим схемам —
    на них работает заглушка, по ним пишет код клиент."""
    checked = 0
    for method, path, op in _operations(spec):
        bodies = []
        if "requestBody" in op:
            bodies.append(op["requestBody"]["content"]["application/json"])
        for resp in op["responses"].values():
            if "$ref" in resp:
                resp = _resolve(spec, resp["$ref"])
            if "content" in resp:
                bodies.append(resp["content"]["application/json"])
        for media in bodies:
            if "example" in media:
                errors = list(_schema_validator(spec, media["schema"])
                              .iter_errors(media["example"]))
                assert not errors, (method, path, [e.message for e in errors])
                checked += 1
    assert checked >= 10


def test_schedule_request_enums_match_core(spec):
    from core.schedulers import PRIORITY_RULES

    props = spec["components"]["schemas"]["ScheduleRequest"]["properties"]
    assert set(props["rule"]["enum"]) == set(PRIORITY_RULES)
    assert set(props["method"]["enum"]) == {"serial", "parallel", "genetic", "bnb"}


def test_task_schema_matches_core_model(spec):
    from core.models import Task

    task_props = set(spec["components"]["schemas"]["Task"]["properties"])
    assert task_props == set(Task(1, "t", 1).to_dict())
