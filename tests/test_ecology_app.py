"""Проверки индекса, копий и разграничения ролей."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from ecology_app import create_app
from ecology_app.services import ecology_report, file_hashes, forecast_without_waste, restore_backup, verify_backup, write_backup
from ecology_app.vault import decrypt, encrypt, key_from_secret


class MetricTests(unittest.TestCase):
    def test_duplicate_and_dark_data_lower_the_index(self) -> None:
        now = datetime(2026, 11, 19)
        objects = [
            _object("a", "h1", 100, "2026-11-01T00:00:00"),
            _object("b", "h1", 100, "2026-11-01T00:00:00"),
            _object("c", "h2", 50, "2024-01-01T00:00:00"),
        ]
        report = ecology_report(objects, quality=0.8, dark_days=365, now=now)
        self.assertEqual(report["extra_bytes"], 100)
        self.assertEqual(report["dark_bytes"], 50)
        self.assertLess(report["index"], 0.8)
        self.assertGreater(forecast_without_waste(report), report["index"])

    def test_same_plaintext_encrypts_the_same_way(self) -> None:
        key = key_from_secret("ecology-coursework-demo")
        first = encrypt("клиенты".encode(), key)
        second = encrypt("клиенты".encode(), key)
        self.assertEqual(first, second)
        self.assertEqual(decrypt(first, key), "клиенты".encode())
        self.assertNotEqual(first, "клиенты".encode())

    def test_backup_roundtrip_checks_checksums(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            storage = root / "storage"
            storage.mkdir()
            (storage / "a.txt").write_text("страхование", encoding="utf-8")
            documents = root / "documents.json"
            documents.write_text('{"_default": {}}', encoding="utf-8")
            archive = root / "full.zip"
            meta = write_backup("full", storage, documents, archive, None)
            self.assertTrue(verify_backup(archive, meta["sha256"]))
            (storage / "a.txt").write_text("повреждено", encoding="utf-8")
            restored = restore_backup(archive, storage, documents)
            self.assertEqual(restored, 1)
            self.assertEqual((storage / "a.txt").read_text(encoding="utf-8"), "страхование")
            digest, _md5 = file_hashes(storage / "a.txt")
            self.assertEqual(len(digest), 64)


class AccessTests(unittest.TestCase):
    def test_guest_is_rejected_and_auditor_cannot_change_data(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            app = _app(Path(temporary))
            client = app.test_client()
            denied = client.get("/dashboard")
            self.assertEqual(denied.status_code, 401)
            self._login(client, "auditor", "auditor")
            page = client.get("/login")
            token = _token(page.get_data(as_text=True))
            blocked = client.post("/objects", data={"csrf": token, "name": "x", "category": "прочее"})
            self.assertEqual(blocked.status_code, 403)

    def test_owner_can_open_dashboard(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            app = _app(Path(temporary))
            client = app.test_client()
            self._login(client, "voronina", "owner")
            page = client.get("/dashboard")
            self.assertEqual(page.status_code, 200)
            self.assertIn("Индекс экологичности", page.get_data(as_text=True))

    def _login(self, client, username: str, password: str) -> None:
        page = client.get("/login")
        token = _token(page.get_data(as_text=True))
        response = client.post("/login", data={"csrf": token, "username": username, "password": password})
        self.assertEqual(response.status_code, 302)


def _app(root: Path):
    source = root / "empty-source"
    source.mkdir()
    return create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{root / 'app.db'}",
        "STORAGE": str(root / "storage"),
        "DOCUMENTS": str(root / "documents.json"),
        "BACKUPS": str(root / "backups"),
        "SOURCE": str(source),
        "SEED": True,
    })


def _token(html: str) -> str:
    marker = 'name="csrf" value="'
    start = html.find(marker) + len(marker)
    return html[start:html.find('"', start)]


def _object(name: str, digest: str, size: int, accessed: str) -> dict:
    return {
        "id": name,
        "name": name,
        "category": "клиенты",
        "size": size,
        "sha256": digest,
        "status": "active",
        "last_access": accessed,
    }


if __name__ == "__main__":
    unittest.main()
