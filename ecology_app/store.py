"""Документное хранилище инвентаризации и истории метрик.

TinyDB — локальный документный аналог MongoDB: каждая карточка объекта
и каждый снимок индекса лежат отдельным документом, без схемы таблиц.
"""

from __future__ import annotations

from pathlib import Path

from tinydb import Query, TinyDB


class DocumentStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._db = TinyDB(path, encoding="utf-8", ensure_ascii=False)
        self.objects = self._db.table("objects")
        self.snapshots = self._db.table("snapshots")

    def close(self) -> None:
        self._db.close()

    def insert_object(self, document: dict) -> None:
        self.objects.insert(document)

    def replace_object(self, object_id: str, document: dict) -> None:
        self.objects.update(document, Query().id == object_id)

    def get_object(self, object_id: str) -> dict | None:
        found = self.objects.search(Query().id == object_id)
        return found[0] if found else None

    def all_objects(self) -> list[dict]:
        return self.objects.all()

    def add_snapshot(self, document: dict) -> None:
        self.snapshots.insert(document)

    def snapshots_all(self) -> list[dict]:
        return self.snapshots.all()
