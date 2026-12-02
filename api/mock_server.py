"""
Заглушка сервера (mock) для разработки Web-клиента.

Отвечает на все операции из openapi.yaml примерами (`example`) из самой
спецификации, поэтому клиент можно писать и проверять, пока настоящий
сервер ещё не готов. Тела запросов проверяются по тем же схемам, что и
на настоящем сервере: некорректный запрос получает 400 с телом Error.

Запуск из корня репозитория:

    python -m api.mock_server         # http://localhost:8001/v1/projects
"""
import os
import re
from typing import Any, Dict, Optional, Tuple

from flask import Flask, Response, jsonify, request

from .spec import API_PREFIX, load_spec, schema_errors

HTTP_METHODS = ("get", "post", "put", "delete", "patch")


def _success_response(operation: Dict[str, Any]) -> Tuple[int, Optional[Any]]:
    """Первый успешный (2xx) ответ операции и его пример."""
    for code, resp in sorted(operation["responses"].items()):
        if str(code).startswith("2"):
            content = (resp.get("content") or {}).get("application/json")
            return int(code), (content or {}).get("example")
    raise ValueError(f"У операции {operation.get('operationId')} нет ответа 2xx")


def _request_schema_name(operation: Dict[str, Any]) -> Optional[str]:
    body = operation.get("requestBody")
    if not body:
        return None
    ref = body["content"]["application/json"]["schema"].get("$ref", "")
    return ref.rsplit("/", 1)[-1] or None


def _flask_rule(path: str) -> str:
    return API_PREFIX + re.sub(r"\{(\w+)\}", r"<\1>", path)


def create_mock_app() -> Flask:
    spec = load_spec()
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    for path, item in spec["paths"].items():
        for method in HTTP_METHODS:
            operation = item.get(method)
            if not operation:
                continue
            status, example = _success_response(operation)
            schema_name = _request_schema_name(operation)

            def view(_status=status, _example=example, _schema=schema_name, **_):
                if _schema and request.get_data():
                    data = request.get_json(silent=True)
                    errors = (["Тело запроса не является корректным JSON"]
                              if data is None else schema_errors(_schema, data))
                    if errors:
                        resp = jsonify({"error": "validation_failed",
                                        "message": "Тело запроса не соответствует схеме",
                                        "details": errors})
                        resp.status_code = 400
                        return resp
                if _example is None:
                    return Response(status=_status)
                resp = jsonify(_example)
                resp.status_code = _status
                return resp

            app.add_url_rule(_flask_rule(path), endpoint=operation["operationId"],
                             view_func=view, methods=[method.upper()])

    @app.after_request
    def allow_cors(resp):
        # Клиент во время разработки открывается с другого порта
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        return resp

    return app


def main():
    port = int(os.getenv("RCPSP_MOCK_PORT", "8001"))
    create_mock_app().run(host="127.0.0.1", port=port)


if __name__ == "__main__":
    main()
