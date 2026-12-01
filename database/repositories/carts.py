"""Repositorio do carrinho de compras do BELLAMY."""
from __future__ import annotations
from typing import Any
from .users import _connect


def get_cart(user_id: int, db_path=None) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute("""SELECT c.user_id, c.product_id, c.quantity,
            p.name, p.description, p.price, p.stock, p.active, p.cart_enabled
            FROM carts c JOIN products p ON p.id=c.product_id
            WHERE c.user_id=? ORDER BY p.sort, p.id""", (int(user_id),)).fetchall()
        return [dict(row) for row in rows]


def add_item(user_id: int, product_id: int, quantity: int = 1, db_path=None) -> dict[str, Any]:
    quantity = int(quantity)
    if quantity < 1:
        raise ValueError("Quantidade deve ser pelo menos 1.")
    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        product = conn.execute("SELECT id, stock, active, cart_enabled FROM products WHERE id=?",
                               (int(product_id),)).fetchone()
        if product is None or not product["active"]:
            raise ValueError("Produto inexistente ou inativo.")
        if not product["cart_enabled"]:
            raise ValueError("Este produto nao permite adicionar ao carrinho.")
        current = conn.execute("SELECT quantity FROM carts WHERE user_id=? AND product_id=?",
                               (int(user_id), int(product_id))).fetchone()
        new_quantity = quantity + (int(current["quantity"]) if current else 0)
        if new_quantity > int(product["stock"]):
            raise ValueError(f"Estoque insuficiente. Disponivel: {product['stock']}.")
        conn.execute("""INSERT INTO carts(user_id, product_id, quantity) VALUES(?,?,?)
            ON CONFLICT(user_id, product_id) DO UPDATE SET quantity=excluded.quantity""",
            (int(user_id), int(product_id), new_quantity))
        return {"product_id": int(product_id), "quantity": new_quantity}


def set_quantity(user_id: int, product_id: int, quantity: int, db_path=None) -> bool:
    quantity = int(quantity)
    if quantity < 1:
        raise ValueError("Use remove_item para retirar o produto do carrinho.")
    with _connect(db_path) as conn:
        product = conn.execute("SELECT stock, active, cart_enabled FROM products WHERE id=?",
                               (int(product_id),)).fetchone()
        if product is None or not product["active"] or not product["cart_enabled"]:
            raise ValueError("Produto indisponivel para o carrinho.")
        if quantity > int(product["stock"]):
            raise ValueError(f"Estoque insuficiente. Disponivel: {product['stock']}.")
        cur = conn.execute("UPDATE carts SET quantity=? WHERE user_id=? AND product_id=?",
                           (quantity, int(user_id), int(product_id)))
        return cur.rowcount > 0


def remove_item(user_id: int, product_id: int, db_path=None) -> bool:
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM carts WHERE user_id=? AND product_id=?",
                           (int(user_id), int(product_id)))
        return cur.rowcount > 0


def clear_cart(user_id: int, db_path=None) -> int:
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM carts WHERE user_id=?", (int(user_id),))
        return cur.rowcount


def cart_summary(user_id: int, db_path=None) -> dict[str, Any]:
    items = get_cart(user_id, db_path)
    total_quantity = sum(int(item["quantity"]) for item in items)
    total = round(sum(float(item["price"]) * int(item["quantity"]) for item in items), 2)
    return {"items": items, "item_count": len(items),
            "total_quantity": total_quantity, "total": total}
