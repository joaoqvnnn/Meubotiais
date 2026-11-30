"""Schema declarations/constants for BELLAMY's SQLite database."""

# SQLite table definitions are kept here for the migration runner.
SCHEMA = {
    "users": """CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY, username TEXT, full_name TEXT,
        balance REAL NOT NULL DEFAULT 0, points INTEGER NOT NULL DEFAULT 0,
        referrer INTEGER, joined_at TEXT, blocked INTEGER NOT NULL DEFAULT 0,
        wallet_id TEXT UNIQUE, purchases INTEGER NOT NULL DEFAULT 0,
        deposited REAL NOT NULL DEFAULT 0, referral_count INTEGER NOT NULL DEFAULT 0
    )""",
    "categories": """CREATE TABLE IF NOT EXISTS categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1, sort INTEGER NOT NULL DEFAULT 0
    )""",
    "products": """CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER, name TEXT NOT NULL,
        description TEXT DEFAULT '', price REAL NOT NULL DEFAULT 0,
        stock INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1,
        delivery_type TEXT DEFAULT 'manual', validity_days INTEGER NOT NULL DEFAULT 0,
        multi_enabled INTEGER NOT NULL DEFAULT 1, cart_enabled INTEGER NOT NULL DEFAULT 1,
        sort INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY(category_id) REFERENCES categories(id)
    )""",
    "stock_items": """CREATE TABLE IF NOT EXISTS stock_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL,
        payload TEXT NOT NULL, reserved INTEGER NOT NULL DEFAULT 0,
        sold INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY(product_id) REFERENCES products(id)
    )""",
    "orders": """CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        product_id INTEGER NOT NULL, qty INTEGER NOT NULL,
        unit_price REAL NOT NULL, total REAL NOT NULL, status TEXT NOT NULL,
        created_at TEXT, delivery TEXT DEFAULT '',
        FOREIGN KEY(user_id) REFERENCES users(user_id),
        FOREIGN KEY(product_id) REFERENCES products(id)
    )""",
    "payments": """CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        external_id TEXT UNIQUE, amount REAL NOT NULL, bonus REAL NOT NULL DEFAULT 0,
        status TEXT NOT NULL, created_at TEXT, expires_at TEXT,
        FOREIGN KEY(user_id) REFERENCES users(user_id)
    )""",
    "transactions": """CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        type TEXT NOT NULL, amount REAL NOT NULL, description TEXT DEFAULT '',
        created_at TEXT, reference TEXT,
        FOREIGN KEY(user_id) REFERENCES users(user_id)
    )""",
    "referrals": """CREATE TABLE IF NOT EXISTS referrals (
        id INTEGER PRIMARY KEY AUTOINCREMENT, referrer_id INTEGER NOT NULL,
        referred_id INTEGER NOT NULL UNIQUE, created_at TEXT,
        reward_points INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY(referrer_id) REFERENCES users(user_id),
        FOREIGN KEY(referred_id) REFERENCES users(user_id)
    )""",
    "subscriptions": """CREATE TABLE IF NOT EXISTS subscriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
        product_id INTEGER, order_id INTEGER, starts_at TEXT, expires_at TEXT,
        status TEXT NOT NULL DEFAULT 'active',
        FOREIGN KEY(user_id) REFERENCES users(user_id)
    )""",
    "carts": """CREATE TABLE IF NOT EXISTS carts (
        user_id INTEGER NOT NULL, product_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY(user_id, product_id),
        FOREIGN KEY(user_id) REFERENCES users(user_id),
        FOREIGN KEY(product_id) REFERENCES products(id)
    )""",
    "settings": """CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT
    )""",
    "audit_logs": """CREATE TABLE IF NOT EXISTS audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id INTEGER,
        action TEXT NOT NULL, object_type TEXT, object_id TEXT,
        details TEXT DEFAULT '', created_at TEXT
    )""",
}

INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_orders_created ON orders(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_transactions_user ON transactions(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_subscriptions_user ON subscriptions(user_id)",
]
