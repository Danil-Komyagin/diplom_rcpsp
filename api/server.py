"""
Web-сервер RCPSP: реализация контракта openapi.yaml (версия /v1).

Запуск из корня репозитория:

    python -m api.server              # http://localhost:8000/v1/projects

Спецификация доступна по адресу http://localhost:8000/openapi.yaml.
"""
import logging
import os

from flask import Blueprint, Flask, Response, jsonify, request, send_file

from . import service
from .errors import ApiError, bad_request, internal_error, project_not_found
from .repository import InMemoryProjectRepository
from .spec import API_PREFIX, SPEC_PATH

log = logging.getLogger(__name__)

_NO_BODY = object()


def _parse_id(raw: str) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 0
    if value < 1:
        raise bad_request("Некорректный идентификатор проекта",
                          [f"projectId: ожидается целое число не меньше 1, получено '{raw}'"])
    return value


def _json_body(required: bool = True):
    """Тело запроса как JSON. Пустое тело допустимо, только если required=False."""
    if not request.get_data():
        if required:
            raise bad_request("Тело запроса обязательно и должно быть JSON-объектом")
        return _NO_BODY
    data = request.get_json(silent=True)
    if data is None:
        raise bad_request("Тело запроса не является корректным JSON")
    return data


def create_app(repository=None) -> Flask:
    """Фабрика приложения. Репозиторий можно подменить (например, в тестах)."""
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.json.sort_keys = False
    repo = repository if repository is not None else InMemoryProjectRepository()
    app.config["REPOSITORY"] = repo

    api = Blueprint("api_v1", __name__, url_prefix=API_PREFIX)

    def _get_record(project_id: int):
        record = repo.get(project_id)
        if record is None:
            raise project_not_found(project_id)
        return record

    # ---------------------------------------------------------- /projects
    @api.get("/projects")
    def list_projects():
        return jsonify([r.to_summary() for r in repo.list()])

    @api.post("/projects")
    def create_project():
        project = service.project_from_payload(_json_body())
        record = repo.create(project)
        resp = jsonify(record.to_dict())
        resp.status_code = 201
        resp.headers["Location"] = f"{API_PREFIX}/projects/{record.id}"
        return resp

    # ---------------------------------------------------------- /projects/{id}
    @api.get("/projects/<raw_id>")
    def get_project(raw_id):
        return jsonify(_get_record(_parse_id(raw_id)).to_dict())

    @api.put("/projects/<raw_id>")
    def update_project(raw_id):
        project_id = _parse_id(raw_id)
        _get_record(project_id)
        project = service.project_from_payload(_json_body())
        record = repo.replace(project_id, project)
        return jsonify(record.to_dict())

    @api.delete("/projects/<raw_id>")
    def delete_project(raw_id):
        project_id = _parse_id(raw_id)
        if not repo.delete(project_id):
            raise project_not_found(project_id)
        return Response(status=204)

    # ---------------------------------------------------------- /schedules
    @api.post("/projects/<raw_id>/schedules")
    def create_schedule(raw_id):
        project_id = _parse_id(raw_id)
        record = _get_record(project_id)
        body = _json_body(required=False)
        payload = {} if body is _NO_BODY else body
        return jsonify(service.build_schedule(project_id, record.project, payload))

    app.register_blueprint(api)

    # ---------------------------------------------------------- документация
    @app.get("/openapi.yaml")
    def openapi_spec():
        return send_file(SPEC_PATH, mimetype="application/yaml")

    # ---------------------------------------------------------- ошибки
    @app.errorhandler(ApiError)
    def handle_api_error(err: ApiError):
        resp = jsonify(err.to_dict())
        resp.status_code = err.status
        return resp

    @app.errorhandler(Exception)
    def handle_unexpected(err: Exception):
        # NFR-02: сбой не роняет сервер, клиент получает понятное тело ошибки,
        # а подробности (стек) остаются в журнале сервера.
        from werkzeug.exceptions import HTTPException
        if isinstance(err, HTTPException):
            return err
        log.exception("Необработанная ошибка: %s", err)
        e = internal_error()
        resp = jsonify(e.to_dict())
        resp.status_code = e.status
        return resp

    return app


def main():
    logging.basicConfig(level=logging.INFO)
    host = os.getenv("RCPSP_API_HOST", "127.0.0.1")
    port = int(os.getenv("RCPSP_API_PORT", "8000"))
    create_app().run(host=host, port=port)


if __name__ == "__main__":
    main()
