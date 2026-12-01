"""Repositorio de cobrancas PIX e creditos confirmados do BELLAMY.

A confirmacao deve ser chamada somente depois de validar o pagamento no provedor
(webhook autenticado ou consulta server-to-server). Nunca confiar em callback do usuario.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any
from .users import _connect


def create_payment(user_id: int, external_id: str, amount: float, bonus: float = 0,
                   status: str = 'pending', expires_at: str | None = None, db_path=None) -> int:
    amount, bonus = round(float(amount), 2), round(float(bonus), 2)
    if amount <= 0 or bonus < 0 or not external_id:
        raise ValueError('Dados da cobranca invalidos.')
    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        cur = conn.execute('''INSERT INTO payments
            (user_id,external_id,amount,bonus,status,created_at,expires_at)
            VALUES (?,?,?,?,?,?,?)''',
            (int(user_id), str(external_id), amount, bonus, status, now, expires_at))
        return int(cur.lastrowid)


def get_payment(payment_id: int | None = None, external_id: str | None = None, db_path=None):
    if payment_id is None and external_id is None:
        raise ValueError('Informe payment_id ou external_id.')
    with _connect(db_path) as conn:
        if payment_id is not None:
            row = conn.execute('SELECT * FROM payments WHERE id=?', (int(payment_id),)).fetchone()
        else:
            row = conn.execute('SELECT * FROM payments WHERE external_id=?', (str(external_id),)).fetchone()
        return dict(row) if row else None


def list_payments(user_id: int | None = None, status: str | None = None,
                  limit: int = 50, offset: int = 0, db_path=None) -> list[dict[str, Any]]:
    clauses, params = [], []
    if user_id is not None:
        clauses.append('user_id=?'); params.append(int(user_id))
    if status:
        clauses.append('status=?'); params.append(status)
    sql = 'SELECT * FROM payments'
    if clauses:
        sql += ' WHERE ' + ' AND '.join(clauses)
    sql += ' ORDER BY id DESC LIMIT ? OFFSET ?'
    params += [max(1, min(int(limit), 200)), max(0, int(offset))]
    with _connect(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def update_payment_status(external_id: str, status: str, db_path=None) -> bool:
    allowed = {'pending', 'approved', 'rejected', 'cancelled', 'expired', 'refunded'}
    if status not in allowed:
        raise ValueError('Status de pagamento invalido.')
    with _connect(db_path) as conn:
        cur = conn.execute('UPDATE payments SET status=? WHERE external_id=?', (status, str(external_id)))
        return cur.rowcount > 0


def confirm_and_credit(external_id: str, db_path=None) -> dict[str, Any]:
    """Credita uma cobranca aprovada uma unica vez (idempotente)."""
    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        conn.execute('BEGIN IMMEDIATE')
        payment = conn.execute('SELECT * FROM payments WHERE external_id=?', (str(external_id),)).fetchone()
        if payment is None:
            raise ValueError('Cobranca nao encontrada.')
        if payment['status'] == 'approved':
            user = conn.execute('SELECT balance FROM users WHERE user_id=?', (payment['user_id'],)).fetchone()
            return {'credited': False, 'already_processed': True,
                    'balance': float(user['balance']) if user else None, 'payment_id': payment['id']}
        if payment['status'] not in {'pending'}:
            raise ValueError('Cobranca nao esta pendente.')
        user = conn.execute('SELECT balance FROM users WHERE user_id=?', (payment['user_id'],)).fetchone()
        if user is None:
            raise ValueError('Usuario da cobranca nao encontrado.')
        credit = round(float(payment['amount']) + float(payment['bonus']), 2)
        new_balance = round(float(user['balance']) + credit, 2)
        conn.execute('UPDATE users SET balance=?, deposited=deposited+? WHERE user_id=?',
                     (new_balance, float(payment['amount']), payment['user_id']))
        conn.execute('UPDATE payments SET status=? WHERE id=?', ('approved', payment['id']))
        conn.execute('''INSERT INTO transactions
            (user_id,type,amount,description,created_at,reference) VALUES (?,?,?,?,?,?)''',
            (payment['user_id'], 'recharge', credit,
             f"Recarga PIX {payment['external_id']} (bonus {payment['bonus']})", now, str(external_id)))
        return {'credited': True, 'already_processed': False, 'balance': new_balance,
                'credited_amount': credit, 'payment_id': payment['id']}
