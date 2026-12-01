"""Consultas de ranking do BELLAMY, calculadas a partir de dados reais."""
from __future__ import annotations

from typing import Any
from .users import _connect


def _period_filter(days: int | None, column: str) -> tuple[str, list[Any]]:
    if days is None:
        return "", []
    days = int(days)
    if days < 1:
        raise ValueError("O período deve ser de pelo menos um dia.")
    # Datas armazenadas em ISO-8601 UTC nos repositórios.
    return f" AND {column} >= datetime('now', ?) ", [f"-{days} days"]


def top_products(limit: int = 10, days: int | None = 30, db_path=None) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    period_sql, period_params = _period_filter(days, "o.created_at")
    sql = """SELECT p.id AS product_id, p.name, COALESCE(SUM(o.qty),0) AS units_sold,
                    COUNT(o.id) AS order_count, ROUND(COALESCE(SUM(o.total),0),2) AS revenue
             FROM products p LEFT JOIN orders o ON o.product_id=p.id
                  AND o.status='completed'""" + period_sql + """
             GROUP BY p.id, p.name HAVING COUNT(o.id)>0
             ORDER BY units_sold DESC, revenue DESC, p.id ASC LIMIT ?"""
    with _connect(db_path) as conn:
        rows = conn.execute(sql, [*period_params, limit]).fetchall()
        return [dict(row) for row in rows]


def top_buyers(limit: int = 10, days: int | None = 30, db_path=None) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    period_sql, period_params = _period_filter(days, "o.created_at")
    sql = """SELECT u.user_id, u.username, u.full_name,
                    COUNT(o.id) AS order_count, ROUND(COALESCE(SUM(o.total),0),2) AS total_spent
             FROM users u JOIN orders o ON o.user_id=u.user_id
             WHERE o.status='completed'""" + period_sql + """
             GROUP BY u.user_id, u.username, u.full_name
             ORDER BY total_spent DESC, order_count DESC LIMIT ?"""
    with _connect(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, [*period_params, limit]).fetchall()]


def top_depositors(limit: int = 10, days: int | None = 30, db_path=None) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    period_sql, period_params = _period_filter(days, "t.created_at")
    sql = """SELECT u.user_id, u.username, u.full_name,
                    ROUND(SUM(t.amount),2) AS total_deposited, COUNT(t.id) AS deposit_count
             FROM transactions t JOIN users u ON u.user_id=t.user_id
             WHERE t.type IN ('recharge','pix_recharge','credit') AND t.amount>0""" + period_sql + """
             GROUP BY u.user_id, u.username, u.full_name
             ORDER BY total_deposited DESC LIMIT ?"""
    with _connect(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, [*period_params, limit]).fetchall()]


def top_referrers(limit: int = 10, days: int | None = None, db_path=None) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    period_sql, period_params = _period_filter(days, "r.created_at")
    sql = """SELECT u.user_id, u.username, u.full_name,
                    COUNT(r.id) AS referral_count, COALESCE(SUM(r.reward_points),0) AS points_awarded
             FROM users u JOIN referrals r ON r.referrer_id=u.user_id
             WHERE 1=1""" + period_sql + """
             GROUP BY u.user_id, u.username, u.full_name
             ORDER BY referral_count DESC, points_awarded DESC LIMIT ?"""
    with _connect(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, [*period_params, limit]).fetchall()]


def top_rechargers(limit: int = 10, days: int | None = 30, db_path=None) -> list[dict[str, Any]]:
    """Alias explícito para o ranking de maiores recargas confirmadas."""
    return top_depositors(limit=limit, days=days, db_path=db_path)
