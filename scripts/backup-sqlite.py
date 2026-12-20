"""Create a private consistent SQLite snapshot without modifying the source."""

from datetime import datetime
import os
from pathlib import Path
import sqlite3


root = Path(__file__).resolve().parents[1]
source = root / "db.sqlite3"
backup_dir = root / ".compose-backups"
backup_dir.mkdir(mode=0o700, exist_ok=True)
os.chmod(backup_dir, 0o700)
snapshot = backup_dir / f"source-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite3"
os.close(os.open(snapshot, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))

try:
    with sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True) as original:
        with sqlite3.connect(snapshot) as target:
            original.backup(target)
            if target.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("SQLite backup integrity check failed")
except BaseException:
    snapshot.unlink()
    raise

print(snapshot)
