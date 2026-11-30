"""SQLite migration runner for BELLAMY."""
from pathlib import Path
import sqlite3

try:
    from .models import SCHEMA, INDEXES
except ImportError:  # allows running directly from the database directory
    from models import SCHEMA, INDEXES


def migrate(db_path=None):
    """Create/update schema. Safe to run repeatedly (idempotent)."""
    if db_path is None:
        try:
            import config
            db_path = config.DB_PATH
        except ImportError:
            db_path = "bellamy.db"
    Path(db_path).parent.mkdir(parents=True, exist_ok=True) if str(Path(db_path).parent) not in (".", "") else None
    conn = sqlite3.connect(db_path, timeout=30)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        # Initial schema migration
        version = 1
        already = conn.execute("SELECT 1 FROM schema_migrations WHERE version=?", (version,)).fetchone()
        if not already:
            for sql in SCHEMA.values():
                conn.execute(sql)
            for sql in INDEXES:
                conn.execute(sql)
            conn.execute("INSERT INTO schema_migrations(version) VALUES (?)", (version,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
    print("BELLAMY database migrations applied.")
