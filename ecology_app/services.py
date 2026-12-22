"""Инвентаризация, индекс экологичности, жизненный цикл и резервные копии."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ecology_app.config import WEIGHTS

GB = 1024 ** 3


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def file_hashes(path: Path) -> tuple[str, str]:
    sha = hashlib.sha256()
    md5 = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(chunk)
            md5.update(chunk)
    return sha.hexdigest(), md5.hexdigest()


def ecology_report(
    objects: list[dict],
    quality: float,
    dark_days: int,
    now: datetime | None = None,
    retention_rules: list[dict] | None = None,
) -> dict:
    """Четыре группы метрик и интегральный индекс. Чем выше индекс, тем ниже токсичность."""
    now = now or utcnow()
    active = [item for item in objects if item.get("status") == "active"]
    total = sum(int(item["size"]) for item in active)
    base = total or 1
    seen: dict[str, dict] = {}
    extra_bytes = 0
    duplicate_count = 0
    groups: dict[str, list[dict]] = {}
    for item in active:
        groups.setdefault(item["sha256"], []).append(item)
        if item["sha256"] in seen:
            extra_bytes += int(item["size"])
            duplicate_count += 1
        else:
            seen[item["sha256"]] = item
    dark = []
    for item in active:
        accessed = datetime.fromisoformat(item["last_access"])
        if (now - accessed).days >= dark_days:
            dark.append(item)
    dark_ids = {item["id"] for item in dark}
    dark_bytes = sum(int(item["size"]) for item in dark)
    useful = 0
    for item in active:
        first = seen[item["sha256"]]["id"] == item["id"]
        if first and item["id"] not in dark_ids:
            useful += int(item["size"])
    scores = {
        "quality": _clamp(quality),
        "redundancy": _clamp(1 - extra_bytes / base),
        "freshness": _clamp(1 - dark_bytes / base),
        "volume": _clamp(useful / base),
    }
    index = sum(WEIGHTS[name] * value for name, value in scores.items())
    by_category: dict[str, int] = {}
    by_type: dict[str, int] = {}
    by_owner: dict[str, int] = {}
    ages: list[int] = []
    for item in active:
        size = int(item["size"])
        by_category[item.get("category") or "без категории"] = by_category.get(item.get("category") or "без категории", 0) + size
        media = item.get("media_type") or "не указан"
        by_type[media] = by_type.get(media, 0) + size
        owner = item.get("owner") or "не указан"
        by_owner[owner] = by_owner.get(owner, 0) + size
        created = _moment(item.get("created_at") or item["last_access"])
        ages.append(max((now - created).days, 0))
    versions: dict[str, list[dict]] = {}
    for item in active:
        versions.setdefault(item.get("name") or "", []).append(item)
    version_groups = [
        rows for rows in versions.values()
        if len({row["sha256"] for row in rows}) > 1
    ]
    overdue_bytes = 0
    for rule in retention_rules or []:
        limit = int(rule["days"])
        category = rule["category"]
        for item in active:
            if item.get("category") != category:
                continue
            if (now - _moment(item["last_access"])).days >= limit:
                overdue_bytes += int(item["size"])
    duplicate_groups = [rows for rows in groups.values() if len(rows) > 1]
    return {
        "total_bytes": total,
        "object_count": len(active),
        "extra_bytes": extra_bytes,
        "duplicate_count": duplicate_count,
        "duplicate_groups": duplicate_groups,
        "dark": dark,
        "dark_bytes": dark_bytes,
        "useful_bytes": useful,
        "by_category": by_category,
        "by_type": by_type,
        "by_owner": by_owner,
        "mean_age_days": (sum(ages) / len(ages)) if ages else 0,
        "max_age_days": max(ages) if ages else 0,
        "version_groups": version_groups,
        "overdue_bytes": overdue_bytes,
        "scores": scores,
        "weights": WEIGHTS,
        "index": index,
        "dark_days": dark_days,
    }


def money_and_energy(report: dict, rub_per_gb_year: float, kwh_per_gb_year: float) -> dict:
    total_gb = report["total_bytes"] / GB
    waste_bytes = report["extra_bytes"] + report["dark_bytes"]
    # Один и тот же файл может быть и копией, и тёмным. Второе списание не делаем.
    overlap = 0
    dark_ids = {item["id"] for item in report["dark"]}
    counted = set()
    for group in report["duplicate_groups"]:
        for item in group[1:]:
            if item["id"] in dark_ids:
                overlap += int(item["size"])
                counted.add(item["id"])
    waste_bytes -= overlap
    waste_bytes = max(waste_bytes, 0)
    waste_gb = waste_bytes / GB
    total_bytes = report["total_bytes"] or 1
    waste_share = waste_bytes / total_bytes
    # Учебные файлы занимают доли мегабайта, поэтому рядом даётся тот же профиль на 1 ТБ.
    terabyte_gb = 1024
    return {
        "total_cost": total_gb * rub_per_gb_year,
        "waste_cost": waste_gb * rub_per_gb_year,
        "total_kwh": total_gb * kwh_per_gb_year,
        "waste_kwh": waste_gb * kwh_per_gb_year,
        "freed_bytes": waste_bytes,
        "projection_cost": waste_share * terabyte_gb * rub_per_gb_year,
        "projection_kwh": waste_share * terabyte_gb * kwh_per_gb_year,
        "rub_per_gb_year": rub_per_gb_year,
        "kwh_per_gb_year": kwh_per_gb_year,
    }


def recommendations(report: dict, effect: dict, release_allowed: bool = True) -> list[dict]:
    items = []
    if report["extra_bytes"]:
        items.append({
            "title": "Удалить лишние копии",
            "text": "Полные дубликаты совпадают по SHA-256. Оставить одну копию и удалить остальные после подтверждения.",
            "bytes": report["extra_bytes"],
        })
    if report["dark_bytes"]:
        items.append({
            "title": "Архивировать тёмные данные",
            "text": f"К объектам не обращались {report['dark_days']} суток и более. Перевести их в архив по правилу хранения.",
            "bytes": report["dark_bytes"],
        })
    if report["scores"]["quality"] < 0.95 or not release_allowed:
        items.append({
            "title": "Разобрать нарушения качества витрин",
            "text": "Высокого индекса качества недостаточно, если критические правила не прошли шлюз допуска. Исправлять строки в источнике, а не подменой файлов в каталоге.",
            "bytes": 0,
        })
    if not items:
        items.append({
            "title": "Каталог в пределах сценария",
            "text": "Дубликатов и тёмных данных нет, качество не ниже 0,95. Повторить расчёт на следующей выгрузке.",
            "bytes": 0,
        })
    items.append({
        "title": "Прогноз эффекта",
        "text": (
            f"Снятие лишних копий и тёмных данных высвобождает {_mb(effect['freed_bytes'])} МБ, "
            f"около {effect['waste_cost']:.4f} руб./год и {effect['waste_kwh']:.6f} кВт·ч/год на этом наборе. "
            f"Тот же профиль на 1 ТБ даёт {effect['projection_cost']:.0f} руб./год и {effect['projection_kwh']:.1f} кВт·ч/год."
        ),
        "bytes": effect["freed_bytes"],
    })
    return items


def compressibility(chunks: list[bytes]) -> dict:
    """Доля объёма, которую снимает сжатие zlib. 0 — файл уже плотный."""
    import zlib

    raw = sum(len(chunk) for chunk in chunks)
    packed = sum(len(zlib.compress(chunk, 9)) for chunk in chunks)
    return {
        "plain_bytes": raw,
        "compressed_bytes": packed,
        "saved_share": (1 - packed / raw) if raw else 0.0,
    }


def apply_retention(objects: list[dict], rules: list[dict], now: datetime | None = None) -> list[tuple[str, dict]]:
    """Архив по правилу выполняется сразу. Удаление только ставится в очередь подтверждения."""
    now = now or utcnow()
    changes: list[tuple[str, dict]] = []
    for rule in rules:
        limit = int(rule["days"])
        action = rule["action"]
        if action not in ("archive", "delete"):
            continue
        for item in objects:
            if item.get("status") != "active" or item.get("category") != rule["category"]:
                continue
            if (now - _moment(item["last_access"])).days < limit:
                continue
            if action == "archive":
                item["status"] = "archived"
            changes.append((action, item))
    return changes


def forecast_without_waste(report: dict) -> float:
    """Индекс, если лишние копии удалены, а тёмные данные выведены из активного контура."""
    scores = dict(report["scores"])
    scores["redundancy"] = 1.0
    scores["freshness"] = 1.0
    scores["volume"] = 1.0
    return sum(WEIGHTS[name] * value for name, value in scores.items())


def write_backup(kind: str, storage: Path, document_path: Path, destination: Path, since_hashes: set[str] | None) -> dict:
    destination.parent.mkdir(parents=True, exist_ok=True)
    manifest = []
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(document_path, "documents.json")
        for path in sorted(storage.rglob("*")):
            if not path.is_file():
                continue
            digest, _md5 = file_hashes(path)
            if since_hashes is not None and digest in since_hashes:
                continue
            relative = path.relative_to(storage).as_posix()
            archive.write(path, f"files/{relative}")
            manifest.append({"path": relative, "sha256": digest, "size": path.stat().st_size})
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
    payload = buffer.getvalue()
    destination.write_bytes(payload)
    return {
        "sha256": hashlib.sha256(payload).hexdigest(),
        "file_count": len(manifest),
        "kind": kind,
    }


def verify_backup(path: Path, expected_sha256: str) -> bool:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest == expected_sha256


def restore_backup(archive_path: Path, storage: Path, document_path: Path) -> int:
    if not verify_backup(archive_path, hashlib.sha256(archive_path.read_bytes()).hexdigest()):
        raise ValueError("Архив копии не читается")
    restored = 0
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        if "documents.json" not in names or "manifest.json" not in names:
            raise ValueError("В копии нет манифеста или документной базы")
        document_path.write_bytes(archive.read("documents.json"))
        for name in names:
            if not name.startswith("files/") or name.endswith("/"):
                continue
            target = storage / name.removeprefix("files/")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(name))
            restored += 1
        manifest = json.loads(archive.read("manifest.json"))
    for item in manifest:
        file_path = storage / item["path"]
        digest, _md5 = file_hashes(file_path)
        if digest != item["sha256"]:
            raise ValueError(f"Контрольная сумма не сошлась: {item['path']}")
    return restored


def manifest_hashes(archive_path: Path) -> set[str]:
    with zipfile.ZipFile(archive_path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    return {item["sha256"] for item in manifest}


def parse_when(value: str) -> datetime:
    return datetime.fromisoformat(value)


def shift_days(moment: datetime, days: int) -> datetime:
    return moment - timedelta(days=days)


def copy_source_file(source: Path, storage: Path, name: str) -> Path:
    storage.mkdir(parents=True, exist_ok=True)
    target = storage / name
    if source.resolve() != target.resolve():
        shutil.copy2(source, target)
    return target


def _moment(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def _mb(size: int) -> str:
    return f"{size / (1024 * 1024):.2f}"
