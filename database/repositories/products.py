"""Repositorio de categorias, produtos e estoque do BELLAMY."""
from __future__ import annotations
from typing import Any
from .users import _connect


def create_category(name: str, sort: int = 0, active: bool = True, db_path=None) -> int:
    name = name.strip()
    if not name:
        raise ValueError('O nome da categoria e obrigatorio.')
    with _connect(db_path) as conn:
        cur = conn.execute('INSERT INTO categories(name, active, sort) VALUES (?, ?, ?)',
                           (name, int(active), int(sort)))
        return int(cur.lastrowid)


def list_categories(active_only: bool = True, db_path=None) -> list[dict[str, Any]]:
    sql = 'SELECT * FROM categories'
    if active_only:
        sql += ' WHERE active = 1'
    sql += ' ORDER BY sort, id'
    with _connect(db_path) as conn:
        return [dict(r) for r in conn.execute(sql).fetchall()]


def create_product(name: str, price: float, category_id: int | None = None,
                   description: str = '', stock: int = 0, active: bool = True,
                   delivery_type: str = 'manual', validity_days: int = 0,
                   multi_enabled: bool = True, cart_enabled: bool = True,
                   sort: int = 0, db_path=None) -> int:
    name = name.strip()
    price, stock = round(float(price), 2), int(stock)
    if not name or price < 0 or stock < 0:
        raise ValueError('Nome, preco ou estoque invalido.')
    with _connect(db_path) as conn:
        cur = conn.execute('''INSERT INTO products
            (category_id,name,description,price,stock,active,delivery_type,validity_days,
             multi_enabled,cart_enabled,sort) VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
            (category_id, name, description, price, stock, int(active), delivery_type,
             int(validity_days), int(multi_enabled), int(cart_enabled), int(sort)))
        return int(cur.lastrowid)


def get_product(product_id: int, db_path=None):
    with _connect(db_path) as conn:
        row = conn.execute('SELECT * FROM products WHERE id=?', (int(product_id),)).fetchone()
        return dict(row) if row else None


def list_products(category_id: int | None = None, active_only: bool = True, db_path=None):
    clauses, params = [], []
    if category_id is not None:
        clauses.append('category_id=?'); params.append(int(category_id))
    if active_only:
        clauses.append('active=1')
    sql = 'SELECT * FROM products'
    if clauses:
        sql += ' WHERE ' + ' AND '.join(clauses)
    sql += ' ORDER BY sort,id'
    with _connect(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def update_product(product_id: int, db_path=None, **fields) -> bool:
    allowed = {'category_id','name','description','price','active','delivery_type',
               'validity_days','multi_enabled','cart_enabled','sort'}
    data = {k: v for k, v in fields.items() if k in allowed}
    if not data:
        return False
    if 'price' in data and float(data['price']) < 0:
        raise ValueError('Preco nao pode ser negativo.')
    if 'name' in data:
        data['name'] = str(data['name']).strip()
        if not data['name']:
            raise ValueError('Nome do produto obrigatorio.')
    keys = list(data)
    with _connect(db_path) as conn:
        cur = conn.execute('UPDATE products SET ' + ', '.join(f'{k}=?' for k in keys) + ' WHERE id=?',
                           [data[k] for k in keys] + [int(product_id)])
        return cur.rowcount > 0


def adjust_stock(product_id: int, delta: int, db_path=None) -> int:
    delta = int(delta)
    with _connect(db_path) as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT stock FROM products WHERE id=?', (int(product_id),)).fetchone()
        if row is None:
            raise ValueError('Produto nao encontrado.')
        new_stock = int(row['stock']) + delta
        if new_stock < 0:
            raise ValueError('Estoque nao pode ficar negativo.')
        conn.execute('UPDATE products SET stock=? WHERE id=?', (new_stock, int(product_id)))
        return new_stock


def set_product_active(product_id: int, active: bool, db_path=None) -> bool:
    with _connect(db_path) as conn:
        cur = conn.execute('UPDATE products SET active=? WHERE id=?', (int(active), int(product_id)))
        return cur.rowcount > 0
