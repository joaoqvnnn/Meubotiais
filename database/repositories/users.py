"""Operacoes de persistencia dos usuarios do BELLAMY."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

try:
    import config
    DEFAULT_DB_PATH = config.DB_PATH
except (ImportError, AttributeError):
    DEFAULT_DB_PATH = "bellamy.db"


def _connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = str(db_path or DEFAULT_DB_PATH)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def get_user(user_id: int, db_path: str | Path | None = None) -> Optional[dict[str, Any]]:
    """Retorna o usuario pelo Telegram ID, ou None se nao existir."""
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (int(user_id),)).fetchone()
        return dict(row) if row else None


def create_user(
    user_id: int,
    username: str | None = None,
    full_name: str = "",
    referrer: int | None = None,
    wallet_id: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Cria usuario se ainda nao existir; nao duplica nem sobrescreve saldo."""
    now = datetime.now(timezone.utc).isoformat()
    uid = int(user_id)
    with _connect(db_path) as conn:
        existing = conn.execute("SELECT 1 FROM users WHERE user_id = ?", (uid,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE users SET username = ?, full_name = ? WHERE user_id = ?",
                (username or "", full_name or "", uid),
            )
        else:
            valid_referrer = None
            if referrer is not None and int(referrer) != uid:
                found = conn.execute("SELECT 1 FROM users WHERE user_id = ?", (int(referrer),)).fetchone()
                if found:
                    valid_referrer = int(referrer)
            conn.execute(
                """INSERT INTO users
                   (user_id, username, full_name, referrer, wallet_id, joined_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (uid, username or "", full_name or "", valid_referrer, wallet_id, now),
            )
            if valid_referrer is not None:
                conn.execute(
                    """INSERT OR IGNORE INTO referrals
                       (referrer_id, referred_id, created_at, reward_points)
                       VALUES (?, ?, ?, 0)""",
                    (valid_referrer, uid, now),
                )
                conn.execute(
                    "UPDATE users SET referral_count = referral_count + 1 WHERE user_id = ?",
                    (valid_referrer,),
                )
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        return dict(row)


def update_user_profile(
    user_id: int,
    username: str | None,
    full_name: str,
    db_path: str | Path | None = None,
) -> bool:
    with _connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE users SET username = ?, full_name = ? WHERE user_id = ?",
            (username or "", full_name or "", int(user_id)),
        )
        return cur.rowcount > 0


def set_user_blocked(user_id: int, blocked: bool, db_path: str | Path | None = None) -> bool:
    with _connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE users SET blocked = ? WHERE user_id = ?",
            (1 if blocked else 0, int(user_id)),
        )
        return cur.rowcount > 0


def change_balance(
    user_id: int,
    amount: float,
    description: str = "Ajuste de saldo",
    reference: str | None = None,
    db_path: str | Path | None = None,
) -> float:
    """Altera saldo atomicamente e registra a movimentacao no extrato."""
    amount = round(float(amount), 2)
    if amount == 0:
        raise ValueError("O valor da alteracao nao pode ser zero.")
    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (int(user_id),)).fetchone()
        if row is None:
            raise ValueError("Usuario nao encontrado.")
        new_balance = round(float(row["balance"]) + amount, 2)
        if new_balance < 0:
            raise ValueError("Saldo insuficiente para essa operacao.")
        conn.execute("UPDATE users SET balance = ? WHERE user_id = ?", (new_balance, int(user_id)))
        conn.execute(
            """INSERT INTO transactions (user_id, type, amount, description, created_at, reference)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (int(user_id), "credit" if amount > 0 else "debit", amount, description, now, reference),
        )
        return new_balance


def add_points(user_id: int, points: int, db_path: str | Path | None = None) -> int:
    points = int(points)
    if points <= 0:
        raise ValueError("A quantidade de pontos deve ser positiva.")
    with _connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE users SET points = points + ? WHERE user_id = ?",
            (points, int(user_id)),
        )
        if cur.rowcount == 0:
            raise ValueError("Usuario nao encontrado.")
        row = conn.execute("SELECT points FROM users WHERE user_id = ?", (int(user_id),)).fetchone()
        return int(row["points"])


def list_top_users(
    metric: str = "referral_count", limit: int = 10, db_path: str | Path | None = None
) -> list[dict[str, Any]]:
    """Lista ranking por metrica permitida, sem aceitar SQL arbitrario."""
    allowed = {"purchases", "deposited", "referral_count", "points", "balance"}
    if metric not in allowed:
        raise ValueError("Metrica de ranking invalida.")
    limit = max(1, min(int(limit), 100))
    with _connect(db_path) as conn:
        rows = conn.execute(
            f"SELECT user_id, username, full_name, {metric} AS score FROM users ORDER BY {metric} DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
