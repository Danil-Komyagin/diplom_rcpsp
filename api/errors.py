"""
Ошибки API в едином формате схемы Error из openapi.yaml:

    {"error": "<код>", "message": "<текст для человека>", "details": [...]}
"""
from typing import List, Optional


class ApiError(Exception):
    """Исключение, которое сервер превращает в ответ с кодом статуса и телом Error."""

    def __init__(self, status: int, code: str, message: str,
                 details: Optional[List[str]] = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or []

    def to_dict(self) -> dict:
        body = {"error": self.code, "message": self.message}
        if self.details:
            body["details"] = list(self.details)
        return body


def bad_request(message: str, details: Optional[List[str]] = None) -> ApiError:
    return ApiError(400, "validation_failed", message, details)


def invalid_project(details: List[str]) -> ApiError:
    return ApiError(422, "invalid_project",
                    "Проект содержит ошибки и не может быть сохранён", details)


def project_not_found(project_id: int) -> ApiError:
    return ApiError(404, "project_not_found", f"Проект с ID {project_id} не найден")


def internal_error() -> ApiError:
    return ApiError(500, "internal_error",
                    "Внутренняя ошибка сервера, попробуйте повторить запрос позже")
