"""Regression: migrations leave the database readable by its owner only.

yoyo is not installed in CI, so it is replaced with a stub.
"""
from __future__ import annotations

import importlib.util
import stat
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

MIGRATE = Path(__file__).resolve().parent.parent / "bot" / "migrate.py"


def load_migrate() -> types.ModuleType:
    yoyo = types.ModuleType("yoyo")
    yoyo.read_migrations = lambda path: ["0001"]
    yoyo.get_backend = lambda url: mock.MagicMock()
    spec = importlib.util.spec_from_file_location("migrate_bot_db", MIGRATE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {"yoyo": yoyo}):
        spec.loader.exec_module(module)
    return module


class DbIsPrivateAfterMigration(unittest.TestCase):
    def test_db_and_wal_files_are_owner_only(self) -> None:
        migrate = load_migrate()
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "bot.db"
            files = [db, Path(f"{db}-wal"), Path(f"{db}-shm")]
            for path in files:
                path.touch()
                path.chmod(0o666)
            with mock.patch.object(migrate, "DB_FILE", str(db)):
                migrate.apply_migrations()
            modes = [stat.S_IMODE(path.stat().st_mode) for path in files]
        self.assertEqual(modes, [0o600] * 3)


if __name__ == "__main__":
    unittest.main()
