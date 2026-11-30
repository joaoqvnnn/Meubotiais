"""Conexao SQLite do BELLAMY.

Utilitario compartilhado para os proximos modulos do projeto.
O schema inicial ainda e criado pelo init_db() do bot.py.
"""
import sqlite3
import config

DB_PATH = config.DB_PATH

def get_connection():
    """Abre uma conexao SQLite configurada para o banco do projeto."""
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection

# Alias de compatibilidade/conveniencia.
db = get_connection
