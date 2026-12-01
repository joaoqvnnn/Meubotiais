"""Repositorio de assinaturas do BELLAMY."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .users import _connect


def create_subscription(
    user_id: int,
    product_id: int | None = None,
    order_id: int | None = None,
    duration_days: int | None = None,
    starts_at: str | None = None,
    expires_at: str | None = None,
    db_path=None,
) -> dict[str, Any]:
    """Cria assinatura ativa. Informe expires_at ou duration_days (ou nenhum para sem prazo)."""
    uid = int(user_id)
    now = datetime.now(timezone.utc)
    start_value = starts_at or now.isoformat()
    if expires_at is None and duration_days is not None:
        days = int(duration_days)
        if days < 1:
            raise ValueError("A duração deve ser de pelo menos um dia.")
        expires_at = (now + timedelta(days=days)).isoformat()
    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM users WHERE user_id=?", (uid,)).fetchone() is None:
            raise ValueError("Usuário não encontrado.")
        if product_id is not None and conn.execute(
            "SELECT 1 FROM products WHERE id=?", (int(product_id),)
        ).fetchone() is None:
            raise ValueError("Produto não encontrado.")
        if order_id is not None and conn.execute(
            "SELECT 1 FROM orders WHERE id=? AND user_id=?", (int(order_id), uid)
        ).fetchone() is None:
            raise ValueError("Pedido não encontrado para este usuário.")
        cur = conn.execute(
            """INSERT INTO subscriptions
               (user_id, product_id, order_id, starts_at, expires_at, status)
               VALUES (?, ?, ?, ?, ?, 'active')""",
            (uid, int(product_id) if product_id is not None else None,
             int(order_id) if order_id is not None else None,
             start_value, expires_at),
        )
        row = conn.execute("SELECT * FROM subscriptions WHERE id=?", (cur.lastrowid,)).fetchone()
        return dict(row)


def get_subscription(subscription_id: int, user_id: int | None = None, db_path=None) -> dict[str, Any] | None:
    sql = "SELECT * FROM subscriptions WHERE id=?"
    params: list[Any] = [int(subscription_id)]
    if user_id is not None:
        sql += " AND user_id=?"
        params.append(int(user_id))
    with _connect(db_path) as conn:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None


def list_user_subscriptions(
    user_id: int, status: str | None = None, limit: int = 50, offset: int = 0, db_path=None
) -> list[dict[str, Any]]:
    limit, offset = max(1, min(int(limit), 200)), max(0, int(offset))
    sql = """SELECT s.*, p.name AS product_name FROM subscriptions s
             LEFT JOIN products p ON p.id=s.product_id WHERE s.user_id=?"""
    params: list[Any] = [int(user_id)]
    if status:
        sql += " AND s.status=?"
        params.append(status)
    sql += " ORDER BY s.id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    with _connect(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]


def set_subscription_status(subscription_id: int, status: str, user_id: int | None = None, db_path=None) -> bool:
    allowed = {"active", "expired", "cancelled", "pending"}
    if status not in allowed:
        raise ValueError(f"Status inválido. Use: {', '.join(sorted(allowed))}.")
    sql = "UPDATE subscriptions SET status=? WHERE id=?"
    params: list[Any] = [status, int(subscription_id)]
    if user_id is not None:
        sql += " AND user_id=?"
        params.append(int(user_id))
    with _connect(db_path) as conn:
        cur = conn.execute(sql, params)
        return cur.rowcount > 0


def expire_subscriptions(db_path=None) -> int:
    """Marca como expiradas as assinaturas ativas cujo prazo já terminou."""
    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        cur = conn.execute(
            """UPDATE subscriptions SET status='expired'
               WHERE status='active' AND expires_at IS NOT NULL AND expires_at <= ?""",
            (now,),
        )
        return cur.rowcount


def count_subscriptions(status: str | None = None, db_path=None) -> int:
    with _connect(db_path) as conn:
        if status:
            return int(conn.execute("SELECT COUNT(*) FROM subscriptions WHERE status=?", (status,)).fetchone()[0])
        return int(conn.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0])
