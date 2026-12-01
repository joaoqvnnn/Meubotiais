"""Repositorio de indicacoes e recompensas do BELLAMY."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any
from .users import _connect


def get_referral_summary(user_id: int, db_path=None) -> dict[str, Any]:
    with _connect(db_path) as conn:
        user = conn.execute("SELECT referral_count, points FROM users WHERE user_id=?",
                            (int(user_id),)).fetchone()
        if user is None:
            raise ValueError("Usuario nao encontrado.")
        rows = conn.execute("""SELECT r.referred_id, r.created_at, r.reward_points,
            u.username, u.full_name FROM referrals r
            LEFT JOIN users u ON u.user_id=r.referred_id
            WHERE r.referrer_id=? ORDER BY r.id DESC""", (int(user_id),)).fetchall()
        return {"referral_count": int(user["referral_count"]),
                "points": int(user["points"]), "referrals": [dict(row) for row in rows]}


def register_referral(referrer_id: int, referred_id: int, reward_points: int = 0,
                      db_path=None) -> bool:
    referrer_id, referred_id = int(referrer_id), int(referred_id)
    reward_points = int(reward_points)
    if referrer_id == referred_id:
        return False
    if reward_points < 0:
        raise ValueError("A recompensa nao pode ser negativa.")
    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        referrer = conn.execute("SELECT 1 FROM users WHERE user_id=?", (referrer_id,)).fetchone()
        referred = conn.execute("SELECT referrer FROM users WHERE user_id=?", (referred_id,)).fetchone()
        if referrer is None or referred is None:
            raise ValueError("Usuario indicador ou indicado nao encontrado.")
        if referred["referrer"] not in (None, referrer_id):
            return False
        existing = conn.execute("SELECT 1 FROM referrals WHERE referred_id=?", (referred_id,)).fetchone()
        if existing:
            return False
        conn.execute("INSERT INTO referrals(referrer_id,referred_id,created_at,reward_points) VALUES(?,?,?,?)",
                     (referrer_id, referred_id, now, reward_points))
        conn.execute("UPDATE users SET referrer=?, referral_count=referral_count+1 WHERE user_id=?",
                     (referrer_id, referred_id))
        if reward_points:
            conn.execute("UPDATE users SET points=points+? WHERE user_id=?", (reward_points, referrer_id))
            conn.execute("INSERT INTO transactions(user_id,type,amount,description,created_at,reference) VALUES(?,?,?,?,?,?)",
                         (referrer_id, "referral_points", reward_points,
                          f"Pontos por indicacao do usuario {referred_id}", now, f"referral:{referred_id}"))
        return True


def list_referrals(referrer_id: int, limit: int = 50, offset: int = 0,
                   db_path=None) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 200)); offset = max(0, int(offset))
    with _connect(db_path) as conn:
        rows = conn.execute("""SELECT r.*, u.username, u.full_name
            FROM referrals r LEFT JOIN users u ON u.user_id=r.referred_id
            WHERE r.referrer_id=? ORDER BY r.id DESC LIMIT ? OFFSET ?""",
            (int(referrer_id), limit, offset)).fetchall()
        return [dict(row) for row in rows]
