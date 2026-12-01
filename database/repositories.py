"""Repository layer for BELLAMY SQLite data access."""
from contextlib import contextmanager
from datetime import datetime
import json

try:
    from .connection import get_connection
except ImportError:
    from connection import get_connection


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


@contextmanager
def connection_scope():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


class UserRepository:
    @staticmethod
    def get(user_id):
        with connection_scope() as c:
            return c.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()

    @staticmethod
    def create_or_update(user_id, username=None, full_name=None, referrer=None):
        with connection_scope() as c:
            existing = c.execute("SELECT user_id, referrer FROM users WHERE user_id=?", (user_id,)).fetchone()
            if existing:
                c.execute("UPDATE users SET username=?, full_name=? WHERE user_id=?", (username, full_name, user_id))
            else:
                c.execute("INSERT INTO users(user_id, username, full_name, referrer, joined_at) VALUES(?,?,?,?,?)",
                          (user_id, username, full_name, referrer, now_iso()))
            return c.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()

    @staticmethod
    def set_blocked(user_id, blocked=True):
        with connection_scope() as c:
            c.execute("UPDATE users SET blocked=? WHERE user_id=?", (int(blocked), user_id))

    @staticmethod
    def adjust_balance(user_id, amount, description, reference=None):
        with connection_scope() as c:
            c.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (amount, user_id))
            c.execute("INSERT INTO transactions(user_id,type,amount,description,created_at,reference) VALUES(?,?,?,?,?,?)",
                      (user_id, "adjustment", amount, description, now_iso(), reference))
            return c.execute("SELECT balance FROM users WHERE user_id=?", (user_id,)).fetchone()["balance"]


class CategoryRepository:
    @staticmethod
    def list_active():
        with connection_scope() as c:
            return c.execute("SELECT * FROM categories WHERE active=1 ORDER BY sort,id").fetchall()

    @staticmethod
    def get(category_id):
        with connection_scope() as c:
            return c.execute("SELECT * FROM categories WHERE id=?", (category_id,)).fetchone()


class ProductRepository:
    @staticmethod
    def list_active(category_id=None):
        with connection_scope() as c:
            if category_id is None:
                return c.execute("SELECT * FROM products WHERE active=1 ORDER BY sort,id").fetchall()
            return c.execute("SELECT * FROM products WHERE active=1 AND category_id=? ORDER BY sort,id", (category_id,)).fetchall()

    @staticmethod
    def get(product_id):
        with connection_scope() as c:
            return c.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()

    @staticmethod
    def available_stock(product_id):
        with connection_scope() as c:
            product = c.execute("SELECT stock FROM products WHERE id=?", (product_id,)).fetchone()
            return int(product["stock"]) if product else 0


class CartRepository:
    @staticmethod
    def list_for_user(user_id):
        with connection_scope() as c:
            return c.execute("SELECT carts.*, products.name, products.price, products.stock, products.active "
                             "FROM carts JOIN products ON products.id=carts.product_id WHERE carts.user_id=? ORDER BY products.sort, products.id",
                             (user_id,)).fetchall()

    @staticmethod
    def add(user_id, product_id, quantity=1):
        quantity = max(1, int(quantity))
        with connection_scope() as c:
            c.execute("INSERT INTO carts(user_id,product_id,quantity) VALUES(?,?,?) "
                      "ON CONFLICT(user_id,product_id) DO UPDATE SET quantity=quantity+excluded.quantity",
                      (user_id, product_id, quantity))

    @staticmethod
    def set_quantity(user_id, product_id, quantity):
        with connection_scope() as c:
            if int(quantity) <= 0:
                c.execute("DELETE FROM carts WHERE user_id=? AND product_id=?", (user_id, product_id))
            else:
                c.execute("UPDATE carts SET quantity=? WHERE user_id=? AND product_id=?", (int(quantity), user_id, product_id))

    @staticmethod
    def remove(user_id, product_id):
        with connection_scope() as c:
            c.execute("DELETE FROM carts WHERE user_id=? AND product_id=?", (user_id, product_id))

    @staticmethod
    def clear(user_id):
        with connection_scope() as c:
            c.execute("DELETE FROM carts WHERE user_id=?", (user_id,))


class OrderRepository:
    @staticmethod
    def list_for_user(user_id, limit=50, offset=0):
        with connection_scope() as c:
            return c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT ? OFFSET ?",
                             (user_id, int(limit), int(offset))).fetchall()

    @staticmethod
    def get(order_id):
        with connection_scope() as c:
            return c.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()


class PaymentRepository:
    @staticmethod
    def get_by_external_id(external_id):
        with connection_scope() as c:
            return c.execute("SELECT * FROM payments WHERE external_id=?", (external_id,)).fetchone()

    @staticmethod
    def create(user_id, external_id, amount, bonus=0, status="pending", expires_at=None):
        with connection_scope() as c:
            c.execute("INSERT INTO payments(user_id,external_id,amount,bonus,status,created_at,expires_at) VALUES(?,?,?,?,?,?,?)",
                      (user_id, external_id, amount, bonus, status, now_iso(), expires_at))
            return c.execute("SELECT * FROM payments WHERE external_id=?", (external_id,)).fetchone()

    @staticmethod
    def set_status(external_id, status):
        with connection_scope() as c:
            c.execute("UPDATE payments SET status=? WHERE external_id=?", (status, external_id))


class TransactionRepository:
    @staticmethod
    def list_for_user(user_id, limit=100, offset=0):
        with connection_scope() as c:
            return c.execute("SELECT * FROM transactions WHERE user_id=? ORDER BY id DESC LIMIT ? OFFSET ?",
                             (user_id, int(limit), int(offset))).fetchall()

    @staticmethod
    def record(user_id, tx_type, amount, description="", reference=None):
        with connection_scope() as c:
            c.execute("INSERT INTO transactions(user_id,type,amount,description,created_at,reference) VALUES(?,?,?,?,?,?)",
                      (user_id, tx_type, amount, description, now_iso(), reference))
            return c.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]


class ReferralRepository:
    @staticmethod
    def get_for_user(referred_id):
        with connection_scope() as c:
            return c.execute("SELECT * FROM referrals WHERE referred_id=?", (referred_id,)).fetchone()

    @staticmethod
    def add(referrer_id, referred_id, reward_points=0):
        if int(referrer_id) == int(referred_id):
            return False
        with connection_scope() as c:
            existing = c.execute("SELECT 1 FROM referrals WHERE referred_id=?", (referred_id,)).fetchone()
            if existing:
                return False
            c.execute("INSERT INTO referrals(referrer_id,referred_id,created_at,reward_points) VALUES(?,?,?,?)",
                      (referrer_id, referred_id, now_iso(), int(reward_points)))
            c.execute("UPDATE users SET referral_count=referral_count+1, points=points+? WHERE user_id=?",
                      (int(reward_points), referrer_id))
            return True

    @staticmethod
    def list_for_referrer(referrer_id):
        with connection_scope() as c:
            return c.execute("SELECT referrals.*, users.username, users.full_name FROM referrals "
                             "JOIN users ON users.user_id=referrals.referred_id WHERE referrer_id=? ORDER BY referrals.id DESC",
                             (referrer_id,)).fetchall()


class SubscriptionRepository:
    @staticmethod
    def list_for_user(user_id, active_only=False):
        with connection_scope() as c:
            query = "SELECT * FROM subscriptions WHERE user_id=?"
            if active_only:
                query += " AND status='active'"
            query += " ORDER BY id DESC"
            return c.execute(query, (user_id,)).fetchall()


class SettingsRepository:
    @staticmethod
    def get(key, default=None):
        with connection_scope() as c:
            row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return row["value"] if row else default

    @staticmethod
    def set(key, value):
        with connection_scope() as c:
            c.execute("INSERT INTO settings(key,value,updated_at) VALUES(?,?,?) "
                      "ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
                      (key, json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value, now_iso()))


class AuditRepository:
    @staticmethod
    def log(actor_id, action, object_type=None, object_id=None, details=""):
        with connection_scope() as c:
            c.execute("INSERT INTO audit_logs(actor_id,action,object_type,object_id,details,created_at) VALUES(?,?,?,?,?,?)",
                      (actor_id, action, object_type, str(object_id) if object_id is not None else None, details, now_iso()))
