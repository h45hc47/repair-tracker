"""Консистентная копия SQLite через backup API (работает и при включённом WAL).

Запуск: python -m app.core.backup. Каталог копий и число хранимых задаются
переменными BACKUP_DIR (по умолчанию /backups) и BACKUP_KEEP (по умолчанию 14).
"""
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

from app.core import clock
from app.core.config import get_settings


def db_path(url: str) -> Path:
    if not url.startswith("sqlite") or ":///" not in url:
        raise ValueError(f"Бэкап поддерживает только SQLite, получено: {url}")
    return Path(url.split(":///", 1)[1])


def make_backup(src: Path, dest_dir: Path, keep: int, now: datetime | None = None) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or clock.now()).strftime("%Y%m%d-%H%M%S")
    final = dest_dir / f"app-{stamp}.db"
    part = final.with_suffix(".db.part")
    with closing(sqlite3.connect(src)) as source, closing(sqlite3.connect(part)) as target:
        source.backup(target)
        result = target.execute("PRAGMA integrity_check").fetchone()[0]
    if result != "ok":
        part.unlink(missing_ok=True)
        raise RuntimeError(f"Копия не прошла проверку целостности: {result}")
    part.rename(final)
    for old in sorted(dest_dir.glob("app-*.db"))[:-keep]:
        old.unlink()
    return final


def main() -> int:
    src = db_path(get_settings().database_url)
    if not src.exists():
        print(f"Файл БД не найден: {src}", file=sys.stderr)
        return 1
    dest = make_backup(src, Path(os.environ.get("BACKUP_DIR", "/backups")),
                       int(os.environ.get("BACKUP_KEEP", "14")))
    print(f"Бэкап создан: {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
