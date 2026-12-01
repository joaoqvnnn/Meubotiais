"""Repositorio de pedidos do BELLAMY. Valores monetarios em reais."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any
from .users import _connect


def create_order(user_id: int, product_id: int, quantity: int, unit_price: float,
                 delivery: str = '', status: str = 'pending', db_path=None) -> int:
    quantity = int(quantity); unit_price = round(float(unit_price), 2)
    if quantity < 1 or unit_price < 0:
        raise ValueError('Quantidade ou preco invalido.')
    total = round(quantity * unit_price, 2)
    now = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        conn.execute('BEGIN IMMEDIATE')
        product = conn.execute('SELECT stock, active FROM products WHERE id=?', (int(product_id),)).fetchone()
        if product is None or not product['active']:
            raise ValueError('Produto inexistente ou inativo.')
        if int(product['stock']) < quantity:
            raise ValueError('Estoque insuficiente.')
        cur = conn.execute('''INSERT INTO orders
            (user_id,product_id,qty,unit_price,total,status,created_at,delivery)
            VALUES (?,?,?,?,?,?,?,?)''',
            (int(user_id), int(product_id), quantity, unit_price, total, status, now, delivery))
        if status == 'completed':
            conn.execute('UPDATE products SET stock=stock-? WHERE id=?', (quantity, int(product_id)))
            conn.execute('UPDATE users SET purchases=purchases+1 WHERE user_id=?', (int(user_id),))
        return int(cur.lastrowid)


def get_order(order_id: int, db_path=None):
    with _connect(db_path) as conn:
        row = conn.execute('''SELECT o.*, p.name AS product_name FROM orders o
            LEFT JOIN products p ON p.id=o.product_id WHERE o.id=?''', (int(order_id),)).fetchone()
        return dict(row) if row else None


def list_orders(user_id: int | None = None, status: str | None = None,
                limit: int = 50, offset: int = 0, db_path=None) -> list[dict[str, Any]]:
    clauses, params = [], []
    if user_id is not None:
        clauses.append('o.user_id=?'); params.append(int(user_id))
    if status:
        clauses.append('o.status=?'); params.append(status)
    sql = '''SELECT o.*, p.name AS product_name FROM orders o
             LEFT JOIN products p ON p.id=o.product_id'''
    if clauses:
        sql += ' WHERE ' + ' AND '.join(clauses)
    sql += ' ORDER BY o.id DESC LIMIT ? OFFSET ?'
    params += [max(1, min(int(limit), 200)), max(0, int(offset))]
    with _connect(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def set_order_status(order_id: int, new_status: str, db_path=None) -> bool:
    allowed = {'pending', 'completed', 'cancelled', 'refunded', 'failed'}
    if new_status not in allowed:
        raise ValueError('Status de pedido invalido.')
    with _connect(db_path) as conn:
        cur = conn.execute('UPDATE orders SET status=? WHERE id=?', (new_status, int(order_id)))
        return cur.rowcount > 0
