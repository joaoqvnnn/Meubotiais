"""Configuracao do BELLAMY (bot membro).

Defina os valores como variaveis de ambiente no Render.
Este arquivo fornece defaults locais e nao guarda tokens secretos.
"""
import os

# Tokens: configure como Environment Variables no Render.
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
MP_ACCESS_TOKEN = os.getenv("MP_ACCESS_TOKEN", "")

# Banco e links.
DB_PATH = os.getenv("DB_PATH", "bellamy.db")
SUPPORT_URL = os.getenv("SUPPORT_URL", "https://t.me/")
MINIAPP_URL = os.getenv("MINIAPP_URL", "")

# PIX.
MIN_PIX = os.getenv("MIN_PIX", "5")
MAX_PIX = os.getenv("MAX_PIX", "1000")
PIX_EXPIRY_MIN = os.getenv("PIX_EXPIRY_MIN", "15")

# Pontos e afiliados.
POINTS_PER_REAL = os.getenv("POINTS_PER_REAL", "100")
POINTS_MIN_EXCHANGE = os.getenv("POINTS_MIN_EXCHANGE", "100")

# Participacao obrigatoria em canais/grupos (ID de chat, geralmente -100...).
REQUIRED_CHAT_1 = os.getenv("REQUIRED_CHAT_1", "")
REQUIRED_CHAT_2 = os.getenv("REQUIRED_CHAT_2", "")
REQUIRED_LINK_1 = os.getenv("REQUIRED_LINK_1", "")
REQUIRED_LINK_2 = os.getenv("REQUIRED_LINK_2", "")

# Carrega os valores deste arquivo no ambiente do processo, para que bot.py
# (que le os.getenv) consiga utiliza-los. Variaveis externas prevalecem.
for key, value in globals().copy().items():
    if key.isupper() and isinstance(value, str):
        os.environ.setdefault(key, value)
