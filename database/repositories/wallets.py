"""Operacoes de carteira e extrato do BELLAMY (SQLite)."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any
from .users import _connect


def get_wallet(user_id: int, db_path=None) -> dict[str, Any] | None:
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT user_id, wallet_id, balance, points, deposited, purchases FROM users WHERE user_id=?",
            (int(user_id),),
        ).fetchone()
        return dict(row) if row else None


def get_balance(user_id: int, db_path=None) -> float:
    wallet = get_wallet(user_id, db_path)
    if wallet is None:
        raise ValueError("Usuario nao encontrado.")
    return round(float(wallet["balance"]), 2)


def add_transaction(user_id: int, amount: float, transaction_type: str,
                    description: str = "", reference: str | None = None,
                    db_path=None) -> dict[str, Any]:
    """Registra ajuste de carteira e extrato na mesma transacao atomica.

    Use amount positivo para credito e negativo para debito. Para compras,
    prefira o fluxo de pedidos para atualizar tambem estoque e pedido.
    """
    amount = round(float(amount), 2)
    if amount == 0:
        raise ValueError("O valor da movimentacao nao pode ser zero.")
    if not transaction_type or len(transaction_type) > 40:
        raise ValueError("Tipo de movimentacao invalido.")
    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        user = conn.execute("SELECT balance FROM users WHERE user_id=?", (int(user_id),)).fetchone()
        if user is None:
            raise ValueError("Usuario nao encontrado.")
        before = round(float(user["balance"]), 2)
        after = round(before + amount, 2)
        if after < 0:
            raise ValueError("Saldo insuficiente.")
        conn.execute("UPDATE users SET balance=? WHERE user_id=?", (after, int(user_id)))
        cur = conn.execute(
            "INSERT INTO transactions (user_id,type,amount,description,created_at,reference) VALUES (?,?,?,?,?,?)",
            (int(user_id), transaction_type, amount, description or "", now, reference),
        )
        return {"transaction_id": int(cur.lastrowid), "balance_before": before,
                "balance_after": after, "amount": amount}


def list_transactions(user_id: int, limit: int = 30, offset: int = 0,
                      db_path=None) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM transactions WHERE user_id=? ORDER BY id DESC LIMIT ? OFFSET ?",
            (int(user_id), limit, offset),
        ).fetchall()
        return [dict(row) for row in rows]


def credit(user_id: int, amount: float, description: str = "Credito manual",
           reference: str | None = None, db_path=None) -> dict[str, Any]:
    if float(amount) <= 0:
        raise ValueError("O credito deve ser maior que zero.")
    return add_transaction(user_id, abs(float(amount)), "credit", description, reference, db_path)


def debit(user_id: int, amount: float, description: str = "Debito manual",
          reference: str | None = None, db_path=None) -> dict[str, Any]:
    if float(amount) <= 0:
        raise ValueError("O debito deve ser maior que zero.")
    return add_transaction(user_id, -abs(float(amount)), "debit", description, reference, db_path)
