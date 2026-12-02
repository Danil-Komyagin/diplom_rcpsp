"""
Хранилище проектов для Web-сервера.

Это внутренняя граница: сервер вызывает репозиторий напрямую (обычный
вызов Python), а не по сети. Контракт API от способа хранения не зависит,
поэтому в MVP используется хранилище в памяти; позже его заменит
реализация поверх подсистемы хранения (Storage module) без изменения API.
"""
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional

from core.models import Project


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class ProjectRecord:
    id: int
    project: Project
    created_at: str
    updated_at: str

    def to_summary(self) -> dict:
        return {
            "id": self.id,
            "name": self.project.name,
            "task_count": self.project.task_count,
            "updated_at": self.updated_at,
        }

    def to_dict(self) -> dict:
        data = self.project.to_dict()
        data.update({
            "id": self.id,
            "task_count": self.project.task_count,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        })
        return data


class InMemoryProjectRepository:
    """Потокобезопасное хранилище проектов в памяти процесса."""

    def __init__(self):
        self._items: Dict[int, ProjectRecord] = {}
        self._next_id = 1
        self._lock = threading.Lock()

    def list(self) -> List[ProjectRecord]:
        with self._lock:
            return sorted(self._items.values(),
                          key=lambda r: (r.updated_at, r.id), reverse=True)

    def get(self, project_id: int) -> Optional[ProjectRecord]:
        with self._lock:
            return self._items.get(project_id)

    def create(self, project: Project) -> ProjectRecord:
        with self._lock:
            now = _now()
            record = ProjectRecord(self._next_id, project, now, now)
            self._items[record.id] = record
            self._next_id += 1
            return record

    def replace(self, project_id: int, project: Project) -> Optional[ProjectRecord]:
        with self._lock:
            record = self._items.get(project_id)
            if record is None:
                return None
            record.project = project
            record.updated_at = _now()
            return record

    def delete(self, project_id: int) -> bool:
        with self._lock:
            return self._items.pop(project_id, None) is not None
