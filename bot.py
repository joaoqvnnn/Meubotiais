"""BELLAMY - bot do painel membro.

Base monolitica inicial: Aiogram 3, SQLite e Mercado Pago PIX.
Configurar variaveis de ambiente antes de executar.
"""
import os, asyncio, logging, sqlite3, json, secrets, time
import config  # carrega as configuracoes antes de ler os.getenv
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

try:
    import mercadopago
except ImportError:
    mercadopago = None

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
MP_ACCESS_TOKEN = os.getenv("MP_ACCESS_TOKEN", "")
DB_PATH = os.getenv("DB_PATH", "bellamy.db")
SUPPORT_URL = os.getenv("SUPPORT_URL", "https://t.me/")
MIN_PIX = Decimal(os.getenv("MIN_PIX", "5"))
MAX_PIX = Decimal(os.getenv("MAX_PIX", "1000"))
PIX_EXPIRY_MIN = int(os.getenv("PIX_EXPIRY_MIN", "15"))
POINTS_PER_REAL = Decimal(os.getenv("POINTS_PER_REAL", "100"))
POINTS_MIN_EXCHANGE = int(os.getenv("POINTS_MIN_EXCHANGE", "100"))
REQUIRED_CHAT_1 = os.getenv("REQUIRED_CHAT_1", "")
REQUIRED_CHAT_2 = os.getenv("REQUIRED_CHAT_2", "")
REQUIRED_LINK_1 = os.getenv("REQUIRED_LINK_1", "")
REQUIRED_LINK_2 = os.getenv("REQUIRED_LINK_2", "")
MINIAPP_URL = os.getenv("MINIAPP_URL", "")

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bellamy")
if not BOT_TOKEN:
    raise RuntimeError("Defina BOT_TOKEN nas variaveis de ambiente.")

bot = Bot(BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
mp_sdk = mercadopago.SDK(MP_ACCESS_TOKEN) if mercadopago and MP_ACCESS_TOKEN else None

class Flow(StatesGroup):
    quantity = State()
    pix_amount = State()

# -------------------------- Database --------------------------
def db():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def init_db():
    with db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(
          user_id INTEGER PRIMARY KEY, username TEXT, full_name TEXT,
          balance REAL NOT NULL DEFAULT 0, points INTEGER NOT NULL DEFAULT 0,
          referrer INTEGER, joined_at TEXT, blocked INTEGER NOT NULL DEFAULT 0,
          wallet_id TEXT UNIQUE, purchases INTEGER NOT NULL DEFAULT 0,
          deposited REAL NOT NULL DEFAULT 0, referral_count INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS categories(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, active INTEGER DEFAULT 1, sort INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS products(
          id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER, name TEXT, description TEXT,
          price REAL, stock INTEGER DEFAULT 0, active INTEGER DEFAULT 1, delivery_type TEXT DEFAULT 'manual',
          validity_days INTEGER DEFAULT 0, multi_enabled INTEGER DEFAULT 1, cart_enabled INTEGER DEFAULT 1,
          sort INTEGER DEFAULT 0, FOREIGN KEY(category_id) REFERENCES categories(id));
        CREATE TABLE IF NOT EXISTS stock_items(
          id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER, payload TEXT, reserved INTEGER DEFAULT 0,
          sold INTEGER DEFAULT 0, FOREIGN KEY(product_id) REFERENCES products(id));
        CREATE TABLE IF NOT EXISTS orders(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, product_id INTEGER, qty INTEGER,
          unit_price REAL, total REAL, status TEXT, created_at TEXT, delivery TEXT DEFAULT '',
          expires_at TEXT DEFAULT '', FOREIGN KEY(product_id) REFERENCES products(id));
        CREATE TABLE IF NOT EXISTS ledger(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, kind TEXT, amount REAL,
          before REAL, after REAL, reference TEXT, note TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS pix(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, payment_id TEXT UNIQUE,
          provider_id TEXT, amount REAL, bonus REAL DEFAULT 0, status TEXT,
          qr TEXT, qr_base64 TEXT, expires_at TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS referrals(
          id INTEGER PRIMARY KEY AUTOINCREMENT, inviter INTEGER, invitee INTEGER UNIQUE,
          points_awarded INTEGER DEFAULT 0, created_at TEXT);
        CREATE TABLE IF NOT EXISTS cart(
          user_id INTEGER, product_id INTEGER, qty INTEGER, PRIMARY KEY(user_id,product_id));
        CREATE TABLE IF NOT EXISTS subscriptions(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, product_id INTEGER,
          order_id INTEGER, started_at TEXT, expires_at TEXT, status TEXT DEFAULT 'active');
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS audit(
          id INTEGER PRIMARY KEY AUTOINCREMENT, actor INTEGER, action TEXT, details TEXT, created_at TEXT);
        ''')
        # Defaults are intentionally modest and editable later through admin tooling.
        for key, value in {
            'store_name':'BELLAMY','welcome_text':'✨ <b>Bem-vindo ao {store}!</b>\n\n🆔 ID: <code>{id}</code>\n💰 Saldo: <b>R$ {balance}</b>\n\nEscolha uma opção abaixo.',
            'gate_text':'🔒 Para usar o bot, entre nos canais/grupos obrigatórios e volte aqui.',
            'catalog_text':'🛍️ <b>Catálogo</b>\n💰 Saldo: R$ {balance}\n\nSelecione uma categoria:',
            'profile_text':'👤 <b>Seu perfil</b>\nNome: {name}\nUsuário: @{username}\nID: <code>{id}</code>\nCarteira: <code>{wallet}</code>\nSaldo: <b>R$ {balance}</b>\nPontos: {points}\nCompras: {purchases}\nRecargas: R$ {deposited}\nIndicações: {referrals}',
            'bonus_percent':'0','referral_points':'0','cart_limit':'30','ranking_enabled':'1','points_exchange_enabled':'1'
        }.items():
            c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key,value))
        c.commit()

def setting(key, default=''):
    with db() as c:
        r=c.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
        return r['value'] if r else default

def set_setting(key, value):
    with db() as c: c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)',(key,str(value)))

def now(): return datetime.now().astimezone().isoformat(timespec='seconds')
def money(v): return f'{float(v):.2f}'.replace('.', ',')
def get_user(uid):
    with db() as c: return c.execute('SELECT * FROM users WHERE user_id=?',(uid,)).fetchone()

def ensure_user(tg, ref=None):
    with db() as c:
        u=c.execute('SELECT * FROM users WHERE user_id=?',(tg.id,)).fetchone()
        if u: 
            c.execute('UPDATE users SET username=?,full_name=? WHERE user_id=?',(tg.username or '',tg.full_name,tg.id)); return
        wallet='W'+secrets.token_hex(5).upper()
        valid_ref=ref if ref and ref!=tg.id and c.execute('SELECT 1 FROM users WHERE user_id=?',(ref,)).fetchone() else None
        c.execute('INSERT INTO users(user_id,username,full_name,joined_at,referrer,wallet_id) VALUES(?,?,?,?,?,?)',
                  (tg.id,tg.username or '',tg.full_name,now(),valid_ref,wallet))
        if valid_ref:
            c.execute('INSERT OR IGNORE INTO referrals(inviter,invitee,created_at) VALUES(?,?,?)',(valid_ref,tg.id,now()))
            pts=int(setting('referral_points','0'))
            if pts>0:
                c.execute('UPDATE users SET points=points+?, referral_count=referral_count+1 WHERE user_id=?',(pts,valid_ref))
                c.execute('UPDATE referrals SET points_awarded=? WHERE invitee=?',(pts,tg.id))
        c.commit()

def audit(actor, action, details):
    with db() as c: c.execute('INSERT INTO audit(actor,action,details,created_at) VALUES(?,?,?,?)',(actor,action,details,now()))

# -------------------------- UI helpers --------------------------
def btn(text, data=None, url=None):
    if url: return InlineKeyboardButton(text=text,url=url)
    return InlineKeyboardButton(text=text,callback_data=data)
def kb(rows): return InlineKeyboardMarkup(inline_keyboard=rows)
def home_keyboard(uid):
    rows=[[btn('🛍️ Comprar','catalog'),btn('👤 Perfil','profile')],[btn('💳 Carteira','wallet'),btn('🏆 Ranking','ranking')],[btn('🤝 Afiliados','affiliates'),btn('📦 Assinaturas','subs')]]
    with db() as c:
        n=c.execute('SELECT COALESCE(SUM(qty),0) n FROM cart WHERE user_id=?',(uid,)).fetchone()['n']
    if n: rows.append([btn(f'🛒 Carrinho ({n})','cart')])
    rows.append([btn('🆘 Suporte',url=SUPPORT_URL)])
    if MINIAPP_URL: rows.append([btn('📱 Mini App',url=MINIAPP_URL)])
    return kb(rows)
def gate_keyboard():
    rows=[]
    if REQUIRED_LINK_1: rows.append([btn('📢 Entrar no canal/grupo 1',url=REQUIRED_LINK_1)])
    if REQUIRED_LINK_2: rows.append([btn('📢 Entrar no canal/grupo 2',url=REQUIRED_LINK_2)])
    rows.append([btn('🔄 Verificar novamente','gate_check')])
    return kb(rows)
def back(to='home'): return kb([[btn('⬅️ Voltar',to)]])
async def edit_or_send(target, text, keyboard=None):
    try:
        if isinstance(target, CallbackQuery):
            if target.message: await target.message.edit_text(text,reply_markup=keyboard,parse_mode='HTML')
        else: await target.answer(text,reply_markup=keyboard,parse_mode='HTML')
    except Exception as e:
        if isinstance(target,CallbackQuery) and target.message:
            try: await target.message.answer(text,reply_markup=keyboard,parse_mode='HTML')
            except Exception: log.exception('edit/send failed')
        else: log.warning('UI edit failed: %s',e)
async def toast(cb, text):
    try: await cb.answer(text,show_alert=False)
    except Exception: pass
async def gate_pass(uid):
    for chat in (REQUIRED_CHAT_1, REQUIRED_CHAT_2):
        if not chat: continue
        try:
            member=await bot.get_chat_member(chat,uid)
            if member.status in ('left','kicked'): return False
        except Exception:
            # If configuration cannot be checked, fail closed instead of bypassing.
            return False
    return True
async def home(target, uid):
    u=get_user(uid)
    if not u: return
    text=setting('welcome_text').format(store=setting('store_name','BELLAMY'),id=uid,balance=money(u['balance']))
    await edit_or_send(target,text,home_keyboard(uid))
async def show_gate(target): await edit_or_send(target,setting('gate_text'),gate_keyboard())

# -------------------------- Screens --------------------------
async def catalog_screen(target, uid, page=0):
    u=get_user(uid); text=setting('catalog_text').format(balance=money(u['balance']))
    with db() as c:
        cats=c.execute('SELECT * FROM categories WHERE active=1 ORDER BY sort,id').fetchall()
    rows=[]
    for cat in cats: rows.append([btn('📁 '+cat['name'],f'cat:{cat["id"]}:0')])
    rows.append([btn('⬅️ Menu','home')])
    await edit_or_send(target,text,kb(rows))
async def category_screen(target,uid,cat_id,page=0):
    with db() as c:
        cat=c.execute('SELECT * FROM categories WHERE id=?',(cat_id,)).fetchone()
        products=c.execute('SELECT * FROM products WHERE category_id=? AND active=1 ORDER BY sort,id',(cat_id,)).fetchall()
    if not cat: await edit_or_send(target,'Categoria não encontrada.',back('catalog')); return
    per=8; page=max(0,page); chunk=products[page*per:(page+1)*per]
    rows=[[btn(f'{p["name"]} — R$ {money(p["price"])} ({p["stock"]})',f'prod:{p["id"]}')] for p in chunk]
    nav=[]
    if page>0: nav.append(btn('◀️',f'cat:{cat_id}:{page-1}'))
    if (page+1)*per<len(products): nav.append(btn('▶️',f'cat:{cat_id}:{page+1}'))
    if nav: rows.append(nav)
    rows.append([btn('⬅️ Categorias','catalog')])
    await edit_or_send(target,f'📁 <b>{cat["name"]}</b>\nPágina {page+1}',kb(rows))
async def product_screen(target,uid,pid):
    with db() as c: p=c.execute('SELECT * FROM products WHERE id=? AND active=1',(pid,)).fetchone()
    if not p: await edit_or_send(target,'Produto indisponível.',back('catalog')); return
    text=f'🛍️ <b>{p["name"]}</b>\n\n{p["description"] or ""}\n\n💰 Preço: <b>R$ {money(p["price"])}</b>\n📦 Disponível: <b>{p["stock"]}</b>'
    rows=[[btn('🛒 Comprar','buy:'+str(pid))]]
    if p['multi_enabled']: rows.append([btn('🔢 Comprar várias unidades','multi:'+str(pid))])
    if p['cart_enabled']: rows.append([btn('➕ Adicionar ao carrinho','addcart:'+str(pid))])
    rows.append([btn('💳 Adicionar saldo','wallet')]); rows.append([btn('⬅️ Voltar ao catálogo','catalog')])
    await edit_or_send(target,text,kb(rows))
async def profile_screen(target,uid):
    u=get_user(uid); text=setting('profile_text').format(name=u['full_name'],username=u['username'] or 'sem_usuario',id=uid,wallet=u['wallet_id'],balance=money(u['balance']),points=u['points'],purchases=u['purchases'],deposited=money(u['deposited']),referrals=u['referral_count'])
    rows=[[btn('📜 Histórico','history'),btn('📦 Assinaturas','subs')],[btn('🔄 Trocar pontos','exchange')],[btn('🤝 Indicações','affiliates')],[btn('⬅️ Menu','home')]]
    await edit_or_send(target,text,kb(rows))
async def wallet_screen(target,uid):
    u=get_user(uid)
    await edit_or_send(target,f'💳 <b>Carteira</b>\n\nSaldo: <b>R$ {money(u["balance"])}</b>\n\nEscolha uma opção.',kb([[btn('⚡ Gerar PIX','pix_start')],[btn('📜 Extrato','history')],[btn('⬅️ Voltar','home')]]))
async def history_screen(target,uid):
    with db() as c:
        rows=c.execute('SELECT * FROM ledger WHERE user_id=? ORDER BY id DESC LIMIT 25',(uid,)).fetchall()
    if not rows: text='📜 <b>Extrato</b>\n\nNenhuma movimentação registrada.'
    else:
        text='📜 <b>Extrato recente</b>\n\n'+ '\n'.join(f'#{r["id"]} · {r["kind"]} · R$ {money(r["amount"])} · {r["created_at"][:16]}' for r in rows)
    await edit_or_send(target,text,back('profile'))
async def subscriptions_screen(target,uid,page=0):
    with db() as c: rows=c.execute('SELECT s.*,p.name FROM subscriptions s LEFT JOIN products p ON p.id=s.product_id WHERE s.user_id=? ORDER BY s.id DESC',(uid,)).fetchall()
    if not rows: text='📦 <b>Assinaturas</b>\n\nVocê não possui assinaturas registradas.'
    else: text='📦 <b>Suas assinaturas</b>\n\n'+ '\n'.join(f'{r["name"] or "Produto"} · {r["status"]} · expira {r["expires_at"][:10]}' for r in rows[:20])
    await edit_or_send(target,text,back('profile'))
async def affiliates_screen(target,uid):
    u=get_user(uid); link=f'https://t.me/{(await bot.get_me()).username}?start=ref_{uid}'
    text=f'🤝 <b>Programa de indicação</b>\n\nIndicações: {u["referral_count"]}\nPontos: {u["points"]}\n\nSeu link:\n<code>{link}</code>'
    await edit_or_send(target,text,kb([[btn('📋 Copiar link (envie abaixo)','copyref')],[btn('⬅️ Voltar','profile')]]))
async def ranking_screen(target,uid,kind='sales'):
    with db() as c:
        if kind=='ref': rows=c.execute('SELECT full_name,referral_count val FROM users ORDER BY referral_count DESC LIMIT 10').fetchall(); label='Indicações'
        elif kind=='deposits': rows=c.execute('SELECT full_name,deposited val FROM users ORDER BY deposited DESC LIMIT 10').fetchall(); label='Recargas'
        elif kind=='points': rows=c.execute('SELECT full_name,points val FROM users ORDER BY points DESC LIMIT 10').fetchall(); label='Pontos'
        else: rows=c.execute('SELECT p.name,COUNT(o.id) val FROM products p LEFT JOIN orders o ON o.product_id=p.id AND o.status="completed" GROUP BY p.id ORDER BY val DESC LIMIT 10').fetchall(); label='Produtos vendidos'
    text=f'🏆 <b>Ranking — {label}</b>\n\n'+('\n'.join(f'{i+1}. {r["full_name"] if "full_name" in r.keys() else r["name"]} · {r["val"]}' for i,r in enumerate(rows)) if rows else 'Sem dados ainda.')
    await edit_or_send(target,text,kb([[btn('🛍️ Produtos','rank:sales'),btn('💳 Recargas','rank:deposits')],[btn('⭐ Pontos','rank:points'),btn('🤝 Indicações','rank:ref')],[btn('⬅️ Voltar','home')]]))

# -------------------------- Purchase engine --------------------------
def purchase(uid,pid,qty):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        u=c.execute('SELECT * FROM users WHERE user_id=?',(uid,)).fetchone(); p=c.execute('SELECT * FROM products WHERE id=? AND active=1',(pid,)).fetchone()
        if not u or not p: return ('missing',None)
        qty=int(qty); total=round(p['price']*qty,2)
        if qty<1 or qty>p['stock']: return ('stock',p['stock'])
        if u['balance']+1e-9<total: return ('funds',round(total-u['balance'],2))
        # Reserve/consume stock atomically; inventory-backed delivery is used only for authorized items.
        items=c.execute('SELECT id,payload FROM stock_items WHERE product_id=? AND sold=0 AND reserved=0 ORDER BY id LIMIT ?', (pid,qty)).fetchall()
        if p['delivery_type']=='inventory' and len(items)<qty: return ('stock',len(items))
        before=u['balance']; after=round(before-total,2)
        c.execute('UPDATE users SET balance=?,purchases=purchases+1 WHERE user_id=?',(after,uid))
        c.execute('UPDATE products SET stock=stock-? WHERE id=?',(qty,pid))
        delivery=''
        if p['delivery_type']=='inventory':
            delivery='\n'.join(x['payload'] for x in items)
            c.executemany('UPDATE stock_items SET sold=1 WHERE id=?',[(x['id'],) for x in items])
        c.execute('INSERT INTO orders(user_id,product_id,qty,unit_price,total,status,created_at,delivery) VALUES(?,?,?,?,?,?,?,?)',(uid,pid,qty,p['price'],total,'completed',now(),delivery))
        oid=c.execute('SELECT last_insert_rowid()').fetchone()[0]
        c.execute('INSERT INTO ledger(user_id,kind,amount,before,after,reference,note,created_at) VALUES(?,?,?,?,?,?,?,?)',(uid,'purchase',total,before,after,str(oid),p['name'],now()))
        if p['validity_days']>0:
            exp=(datetime.now().astimezone()+timedelta(days=p['validity_days'])).isoformat(timespec='seconds')
            c.execute('INSERT INTO subscriptions(user_id,product_id,order_id,started_at,expires_at,status) VALUES(?,?,?,?,?,?)',(uid,pid,oid,now(),exp,'active'))
        c.commit()
        return ('ok',{'oid':oid,'name':p['name'],'qty':qty,'total':total,'before':before,'after':after,'delivery':delivery,'expiry':p['validity_days']})
async def finish_purchase(target,uid,pid,qty):
    result,data=purchase(uid,pid,qty)
    if result=='funds': await edit_or_send(target,f'⚠️ Saldo insuficiente. Falta <b>R$ {money(data)}</b>.',kb([[btn('⚡ Gerar PIX','pix_start')],[btn('⬅️ Voltar','catalog')]])); return
    if result=='stock': await edit_or_send(target,f'⚠️ Estoque insuficiente. Disponível: {data}.',back('catalog')); return
    if result!='ok': await edit_or_send(target,'Produto não disponível.',back('catalog')); return
    d=data; extra=f'\n\n📦 Entrega:\n<code>{d["delivery"]}</code>' if d['delivery'] else '\n\n📦 Seu pedido foi registrado.'
    exp=f'\n⏳ Validade: {d["expiry"]} dias' if d['expiry'] else ''
    await edit_or_send(target,f'✅ <b>Compra concluída!</b>\n\nPedido: #{d["oid"]}\nProduto: {d["name"]}\nQuantidade: {d["qty"]}\nTotal: R$ {money(d["total"])}\nSaldo anterior: R$ {money(d["before"])}\nSaldo atual: R$ {money(d["after"])}{exp}{extra}',kb([[btn('🛍️ Continuar comprando','catalog')],[btn('🏠 Menu','home')]]))

# -------------------------- PIX --------------------------
def create_pix(uid,amount):
    if not mp_sdk: raise RuntimeError('SDK Mercado Pago ou MP_ACCESS_TOKEN ausente.')
    payment_ref='BELL-'+secrets.token_hex(8).upper()
    bonus_percent=Decimal(setting('bonus_percent','0'))
    bonus=round(float(amount)*float(bonus_percent)/100,2)
    expiration=(datetime.now().astimezone()+timedelta(minutes=PIX_EXPIRY_MIN)).isoformat()
    body={'transaction_amount':float(amount),'description':'Recarga Bellamy','payment_method_id':'pix','payer':{'email':f'{uid}@telegram.local'},'external_reference':payment_ref,'date_of_expiration':expiration}
    result=mp_sdk.payment().create(body)
    if result.get('status') not in (200,201): raise RuntimeError('Falha ao criar pagamento PIX: '+str(result))
    data=result['response']; tx=data.get('id'); point=data.get('point_of_interaction',{}).get('transaction_data',{})
    with db() as c:
        c.execute('INSERT INTO pix(user_id,payment_id,provider_id,amount,bonus,status,qr,qr_base64,expires_at,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(uid,payment_ref,str(tx),float(amount),bonus,'pending',point.get('qr_code',''),point.get('qr_code_base64',''),expiration,now()))
    return payment_ref,tx,point,bonus,expiration
async def check_payment(ref):
    with db() as c: p=c.execute('SELECT * FROM pix WHERE payment_id=?',(ref,)).fetchone()
    if not p or not mp_sdk: return False
    try:
        res=mp_sdk.payment().get(int(p['provider_id']))
        if res.get('status') not in (200,201): return False
        status=res['response'].get('status')
    except Exception: log.exception('Payment check'); return False
    if status=='approved':
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT * FROM pix WHERE payment_id=?',(ref,)).fetchone()
            if row and row['status']=='pending':
                u=c.execute('SELECT balance FROM users WHERE user_id=?',(row['user_id'],)).fetchone(); before=u['balance']; credit=round(row['amount']+row['bonus'],2); after=round(before+credit,2)
                c.execute('UPDATE users SET balance=?,deposited=deposited+? WHERE user_id=?',(after,row['amount'],row['user_id']))
                c.execute('UPDATE pix SET status="approved" WHERE payment_id=?',(ref,))
                c.execute('INSERT INTO ledger(user_id,kind,amount,before,after,reference,note,created_at) VALUES(?,?,?,?,?,?,?,?)',(row['user_id'],'pix_credit',credit,before,after,ref,'PIX confirmado',now()))
                c.commit()
        return True
    if status in ('cancelled','rejected','expired'):
        with db() as c: c.execute('UPDATE pix SET status=? WHERE payment_id=? AND status="pending"',(status,ref))
    return False
async def pix_status_loop():
    while True:
        try:
            with db() as c: rows=c.execute('SELECT payment_id,user_id FROM pix WHERE status="pending"').fetchall()
            for r in rows:
                approved=await check_payment(r['payment_id'])
                if approved:
                    with db() as c: p=c.execute('SELECT * FROM pix WHERE payment_id=?',(r['payment_id'],)).fetchone(); u=c.execute('SELECT balance FROM users WHERE user_id=?',(r['user_id'],)).fetchone()
                    try: await bot.send_message(r['user_id'],f'✅ <b>PIX confirmado!</b>\n\nValor: R$ {money(p["amount"])}\nBônus: R$ {money(p["bonus"])}\nSaldo atual: R$ {money(u["balance"])}',reply_markup=kb([[btn('🛍️ Ir para loja','catalog')],[btn('🏠 Menu','home')]]),parse_mode='HTML')
                    except Exception: log.exception('Notify payment')
        except Exception: log.exception('PIX polling loop')
        await asyncio.sleep(12)

# -------------------------- Handlers --------------------------
@dp.message(CommandStart())
async def start(m:Message,state:FSMContext):
    await state.clear(); ref=None
    parts=(m.text or '').split(maxsplit=1)
    if len(parts)>1 and parts[1].startswith('ref_'):
        try: ref=int(parts[1][4:])
        except ValueError: pass
    ensure_user(m.from_user,ref)
    if not await gate_pass(m.from_user.id): await show_gate(m); return
    await home(m,m.from_user.id)
@dp.message(Command('cancelar'))
async def cancel(m:Message,state:FSMContext):
    await state.clear(); await m.answer('❌ Operação cancelada.');
    if await gate_pass(m.from_user.id): await home(m,m.from_user.id)
    else: await show_gate(m)
@dp.callback_query(F.data=='gate_check')
async def gatecheck(cb:CallbackQuery):
    if await gate_pass(cb.from_user.id): await home(cb,cb.from_user.id)
    else: await toast(cb,'Você ainda precisa entrar nos canais/grupos.')
@dp.callback_query(F.data=='home')
async def gohome(cb:CallbackQuery,state:FSMContext): await state.clear(); await home(cb,cb.from_user.id)
@dp.callback_query(F.data=='catalog')
async def gocat(cb:CallbackQuery): await catalog_screen(cb,cb.from_user.id)
@dp.callback_query(F.data.startswith('cat:'))
async def gocatpage(cb:CallbackQuery):
    _,cid,page=cb.data.split(':'); await category_screen(cb,cb.from_user.id,int(cid),int(page))
@dp.callback_query(F.data.startswith('prod:'))
async def goproduct(cb:CallbackQuery): await product_screen(cb,cb.from_user.id,int(cb.data.split(':')[1]))
@dp.callback_query(F.data=='profile')
async def goprofile(cb:CallbackQuery): await profile_screen(cb,cb.from_user.id)
@dp.callback_query(F.data=='wallet')
async def gowallet(cb:CallbackQuery): await wallet_screen(cb,cb.from_user.id)
@dp.callback_query(F.data=='history')
async def gohistory(cb:CallbackQuery): await history_screen(cb,cb.from_user.id)
@dp.callback_query(F.data=='subs')
async def gosubs(cb:CallbackQuery): await subscriptions_screen(cb,cb.from_user.id)
@dp.callback_query(F.data=='affiliates')
async def goaff(cb:CallbackQuery): await affiliates_screen(cb,cb.from_user.id)
@dp.callback_query(F.data=='copyref')
async def copyref(cb:CallbackQuery):
    u=get_user(cb.from_user.id); link=f'https://t.me/{(await bot.get_me()).username}?start=ref_{cb.from_user.id}'
    await cb.message.answer(f'🔗 Link de indicação:\n<code>{link}</code>',parse_mode='HTML'); await toast(cb,'Link enviado.')
@dp.callback_query(F.data=='ranking')
async def gorank(cb:CallbackQuery): await ranking_screen(cb,cb.from_user.id)
@dp.callback_query(F.data.startswith('rank:'))
async def goranktype(cb:CallbackQuery): await ranking_screen(cb,cb.from_user.id,cb.data.split(':')[1])
@dp.callback_query(F.data=='pix_start')
async def pixprompt(cb:CallbackQuery,state:FSMContext):
    await state.set_state(Flow.pix_amount); await state.update_data(origin='wallet')
    await edit_or_send(cb,f'⚡ <b>Recarga PIX</b>\n\nDigite o valor entre R$ {money(MIN_PIX)} e R$ {money(MAX_PIX)}.\n\nEnvie /cancelar para desistir.',None)
@dp.message(Flow.pix_amount)
async def pixamount(m:Message,state:FSMContext):
    try: amount=Decimal((m.text or '').replace(',','.').strip()).quantize(Decimal('0.01'))
    except (InvalidOperation,AttributeError): await m.answer('Valor inválido. Envie apenas um valor numérico.'); return
    if amount<MIN_PIX or amount>MAX_PIX: await m.answer(f'Valor fora do limite. Mínimo R$ {money(MIN_PIX)} e máximo R$ {money(MAX_PIX)}.'); return
    try:
        ref,tx,point,bonus,expiry=create_pix(m.from_user.id,amount)
    except Exception as e:
        log.exception('PIX creation'); await m.answer('Não foi possível gerar o PIX agora. Tente novamente mais tarde.'); await state.clear(); return
    await state.clear()
    text=f'⚡ <b>PIX gerado</b>\n\nValor: R$ {money(amount)}\nBônus: R$ {money(bonus)}\nTotal após confirmação: R$ {money(amount+Decimal(str(bonus)))}\n\nID: <code>{ref}</code>\n\nPIX copia e cola:\n<code>{point.get("qr_code","")}</code>\n\n⏳ Expira em {PIX_EXPIRY_MIN} minutos. O saldo só será creditado após confirmação do Mercado Pago.'
    await m.answer(text,reply_markup=kb([[btn('🔄 Verificar pagamento','checkpix:'+ref)],[btn('⬅️ Menu','home')]]),parse_mode='HTML')
    if point.get('qr_code_base64'):
        try:
            from aiogram.types import BufferedInputFile
            import base64
            await m.answer_photo(BufferedInputFile(base64.b64decode(point['qr_code_base64']),filename='pix.png'),caption='QR Code PIX')
        except Exception: log.exception('QR display')
@dp.callback_query(F.data.startswith('checkpix:'))
async def checkpix(cb:CallbackQuery):
    ref=cb.data.split(':',1)[1]
    with db() as c: p=c.execute('SELECT * FROM pix WHERE payment_id=? AND user_id=?',(ref,cb.from_user.id)).fetchone()
    if not p: await toast(cb,'Cobrança não encontrada.'); return
    if p['status']=='approved': await toast(cb,'Pagamento já confirmado!'); await wallet_screen(cb,cb.from_user.id); return
    ok=await check_payment(ref)
    if ok: await toast(cb,'PIX confirmado!'); await wallet_screen(cb,cb.from_user.id)
    else: await toast(cb,'Pagamento ainda não confirmado.')

@dp.callback_query(F.data.startswith('buy:'))
async def buy(cb:CallbackQuery): await finish_purchase(cb,cb.from_user.id,int(cb.data.split(':')[1]),1)
@dp.callback_query(F.data.startswith('multi:'))
async def multi(cb:CallbackQuery,state:FSMContext):
    pid=int(cb.data.split(':')[1])
    with db() as c: p=c.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone()
    if not p or not p['active']: await toast(cb,'Produto indisponível.'); return
    await state.set_state(Flow.quantity); await state.update_data(pid=pid)
    await edit_or_send(cb,f'🔢 <b>Comprar várias unidades</b>\n\nProduto: {p["name"]}\nPreço unitário: R$ {money(p["price"])}\nEstoque: {p["stock"]}\n\nDigite a quantidade desejada ou /cancelar.',None)
@dp.message(Flow.quantity)
async def quantity(m:Message,state:FSMContext):
    try: qty=int((m.text or '').strip())
    except ValueError: await m.answer('Informe uma quantidade inteira.'); return
    data=await state.get_data(); pid=data['pid']
    with db() as c: p=c.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone()
    if qty<1: await m.answer('Quantidade deve ser maior que zero.'); return
    if not p or qty>p['stock']: await m.answer(f'Quantidade indisponível. Estoque: {p["stock"] if p else 0}. Informe outra quantidade ou /cancelar.'); return
    await state.clear(); await finish_purchase(m,m.from_user.id,pid,qty)

@dp.callback_query(F.data.startswith('addcart:'))
async def addcart(cb:CallbackQuery):
    pid=int(cb.data.split(':')[1])
    with db() as c:
        p=c.execute('SELECT * FROM products WHERE id=? AND active=1',(pid,)).fetchone()
        if not p or p['stock']<1: await toast(cb,'Produto sem estoque.'); return
        existing=c.execute('SELECT qty FROM cart WHERE user_id=? AND product_id=?',(cb.from_user.id,pid)).fetchone()
        q=existing['qty'] if existing else 0
        if q+1>p['stock']: await toast(cb,'Limite do estoque atingido.'); return
        c.execute('INSERT INTO cart(user_id,product_id,qty) VALUES(?,?,1) ON CONFLICT(user_id,product_id) DO UPDATE SET qty=qty+1',(cb.from_user.id,pid)); c.commit()
    await toast(cb,'Produto adicionado ao carrinho!')
@dp.callback_query(F.data=='cart')
async def cart_screen_handler(cb:CallbackQuery):
    with db() as c: rows=c.execute('SELECT cart.*,products.name,products.price,products.stock FROM cart JOIN products ON products.id=cart.product_id WHERE user_id=?',(cb.from_user.id,)).fetchall()
    if not rows: await edit_or_send(cb,'🛒 Seu carrinho está vazio.',back('catalog')); return
    total=sum(r['qty']*r['price'] for r in rows)
    lines=[]; buttons=[]
    for r in rows:
        lines.append(f'{r["name"]} · {r["qty"]}x · R$ {money(r["qty"]*r["price"])}')
        buttons.append([btn('❌ Remover '+r['name'][:20],f'remove:{r["product_id"]}')])
    buttons.append([btn('✅ Finalizar carrinho','checkoutcart')]); buttons.append([btn('🗑️ Limpar carrinho','clearcart')]); buttons.append([btn('⬅️ Menu','home')])
    await edit_or_send(cb,'🛒 <b>Carrinho</b>\n\n'+'\n'.join(lines)+f'\n\nTotal: <b>R$ {money(total)}</b>',kb(buttons))
@dp.callback_query(F.data.startswith('remove:'))
async def remove_cart(cb:CallbackQuery):
    pid=int(cb.data.split(':')[1])
    with db() as c: c.execute('DELETE FROM cart WHERE user_id=? AND product_id=?',(cb.from_user.id,pid)); c.commit()
    await cart_screen_handler(cb)
@dp.callback_query(F.data=='clearcart')
async def clearcart(cb:CallbackQuery):
    with db() as c: c.execute('DELETE FROM cart WHERE user_id=?',(cb.from_user.id,)); c.commit()
    await edit_or_send(cb,'🗑️ Carrinho limpo.',back('home'))
@dp.callback_query(F.data=='checkoutcart')
async def checkoutcart(cb:CallbackQuery):
    with db() as c: rows=c.execute('SELECT cart.*,products.price,products.stock,products.active FROM cart JOIN products ON products.id=cart.product_id WHERE user_id=?',(cb.from_user.id,)).fetchall()
    if not rows: await toast(cb,'Carrinho vazio.'); return
    if any(r['active']==0 or r['qty']>r['stock'] for r in rows): await toast(cb,'Algum produto ficou indisponível. Revise o carrinho.'); await cart_screen_handler(cb); return
    total=round(sum(r['qty']*r['price'] for r in rows),2); u=get_user(cb.from_user.id)
    if u['balance']+1e-9<total: await edit_or_send(cb,f'⚠️ Falta R$ {money(total-u["balance"])} para finalizar.',kb([[btn('⚡ Gerar PIX','pix_start')],[btn('⬅️ Carrinho','cart')]])); return
    # sequential execution is safe for the user's cart; each purchase is atomic. Cart retained if a transaction fails.
    for r in rows:
        result,_=purchase(cb.from_user.id,r['product_id'],r['qty'])
        if result!='ok': await toast(cb,'Falha ao processar um item; confira o carrinho.'); return
    with db() as c: c.execute('DELETE FROM cart WHERE user_id=?',(cb.from_user.id,)); c.commit()
    await edit_or_send(cb,f'✅ <b>Carrinho finalizado!</b>\n\nTotal: R$ {money(total)}',kb([[btn('🛍️ Loja','catalog')],[btn('🏠 Menu','home')]]))

# -------------------------- Points exchange --------------------------
@dp.callback_query(F.data=='exchange')
async def exchange(cb:CallbackQuery):
    if setting('points_exchange_enabled','1')!='1': await toast(cb,'Troca de pontos desativada.'); return
    u=get_user(cb.from_user.id)
    if u['points']<POINTS_MIN_EXCHANGE: await edit_or_send(cb,f'⭐ Você tem {u["points"]} pontos. Mínimo para troca: {POINTS_MIN_EXCHANGE}.',kb([[btn('🤝 Indicações','affiliates')],[btn('⬅️ Perfil','profile')]])); return
    value=round(u['points']/float(POINTS_PER_REAL),2)
    await edit_or_send(cb,f'⭐ <b>Trocar pontos por saldo</b>\n\nPontos disponíveis: {u["points"]}\nConversão: {POINTS_PER_REAL} pontos = R$ 1,00\nValor disponível: R$ {money(value)}\n\nConfirmar troca de todos os pontos disponíveis?',kb([[btn('✅ Confirmar','exchange_confirm')],[btn('❌ Cancelar','profile')]]))
@dp.callback_query(F.data=='exchange_confirm')
async def exchange_confirm(cb:CallbackQuery):
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); u=c.execute('SELECT * FROM users WHERE user_id=?',(cb.from_user.id,)).fetchone()
        if not u or u['points']<POINTS_MIN_EXCHANGE: await toast(cb,'Pontos insuficientes.'); return
        pts=u['points']; amount=round(pts/float(POINTS_PER_REAL),2); before=u['balance']; after=round(before+amount,2)
        c.execute('UPDATE users SET points=0,balance=? WHERE user_id=?',(after,cb.from_user.id))
        c.execute('INSERT INTO ledger(user_id,kind,amount,before,after,reference,note,created_at) VALUES(?,?,?,?,?,?,?,?)',(cb.from_user.id,'points_exchange',amount,before,after,str(pts),f'{pts} pontos',now())); c.commit()
    await edit_or_send(cb,f'✅ <b>Troca concluída!</b>\n\nPontos utilizados: {pts}\nSaldo recebido: R$ {money(amount)}\nSaldo anterior: R$ {money(before)}\nSaldo atual: R$ {money(after)}',kb([[btn('🛍️ Loja','catalog')],[btn('🏠 Menu','home')]]))

# -------------------------- Admin placeholder guard --------------------------
# Admin web-panel endpoints and content management are deliberately separate from
# this member bot file. This bot does not expose unrestricted admin commands.

async def main():
    init_db()
    if mp_sdk: asyncio.create_task(pix_status_loop())
    else: log.warning('PIX polling desativado: instale mercadopago e configure MP_ACCESS_TOKEN.')
    await dp.start_polling(bot)
if __name__=='__main__': asyncio.run(main())
