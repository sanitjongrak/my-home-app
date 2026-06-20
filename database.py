# database.py — My Home (NATU-3 style) · SQLite (dev) / Postgres-ready (DATABASE_URL reserved)
import os, datetime, aiosqlite
from auth import hash_pin

DB_PATH = os.environ.get("DB_PATH", "/data/myhome.db" if os.path.isdir("/data") else "myhome.db")
ADMIN_NAME = os.environ.get("APP_ADMIN_NAME", "sysadmin")
ADMIN_PIN  = os.environ.get("APP_ADMIN_PIN", "999999")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT UNIQUE, role TEXT DEFAULT 'customer', pin_hash TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS accounts(id INTEGER PRIMARY KEY, owner_id INTEGER, grp TEXT, emoji TEXT, name TEXT, balance REAL DEFAULT 0, sort INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY, owner_id INTEGER, kind TEXT, emoji TEXT, name TEXT, parent_id INTEGER, sort INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS transactions(id INTEGER PRIMARY KEY, owner_id INTEGER, type TEXT, account_id INTEGER, category_id INTEGER, amount REAL, note TEXT, datetime TEXT);
CREATE TABLE IF NOT EXISTS budgets(id INTEGER PRIMARY KEY, owner_id INTEGER, category_id INTEGER, amount REAL, period TEXT DEFAULT 'month', rollover INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS goals(id INTEGER PRIMARY KEY, owner_id INTEGER, type TEXT, emoji TEXT, name TEXT, target REAL, why TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY, user_id INTEGER, text TEXT, created_at TEXT);
"""
DEFAULT_ACCOUNTS=[("payment","💵","เงินสด",0),("payment","🏦","ธนาคารหลัก",0),("asset","🐷","เงินออม",0)]
DEFAULT_CATS=[("expense","🍚","อาหาร"),("expense","☕","กาแฟ"),("expense","🚕","เดินทาง"),("expense","🏠","บ้าน"),("expense","🛍️","ช้อปปิ้ง"),("income","💰","เงินเดือน"),("income","🎁","รายได้เสริม")]

def _now(): return datetime.datetime.now().isoformat()

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(SCHEMA)
        cur=await db.execute("SELECT id FROM users WHERE name=?",(ADMIN_NAME,)); row=await cur.fetchone()
        if not row:
            await db.execute("INSERT INTO users(name,role,pin_hash,created_at) VALUES(?,?,?,?)",
                             (ADMIN_NAME,"sysadmin",hash_pin(ADMIN_PIN),_now()))
        await db.commit()

async def _rows(sql,args=()):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory=aiosqlite.Row
        cur=await db.execute(sql,args); return [dict(r) for r in await cur.fetchall()]
async def _one(sql,args=()):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory=aiosqlite.Row
        cur=await db.execute(sql,args); r=await cur.fetchone(); return dict(r) if r else None

# ---- users ----
async def get_user(uid): return await _one("SELECT id,name,role,created_at FROM users WHERE id=?",(uid,))
async def get_user_by_name(name): return await _one("SELECT * FROM users WHERE name=?",(name,))
async def create_customer(name, pin):
    async with aiosqlite.connect(DB_PATH) as db:
        cur=await db.execute("INSERT INTO users(name,role,pin_hash,created_at) VALUES(?,?,?,?)",
                             (name,"customer",hash_pin(pin),_now()))
        uid=cur.lastrowid
        for g,e,nm,bal in DEFAULT_ACCOUNTS:
            await db.execute("INSERT INTO accounts(owner_id,grp,emoji,name,balance) VALUES(?,?,?,?,?)",(uid,g,e,nm,bal))
        for k,e,nm in DEFAULT_CATS:
            await db.execute("INSERT INTO categories(owner_id,kind,emoji,name) VALUES(?,?,?,?)",(uid,k,e,nm))
        await db.commit(); return uid
async def list_users():
    return await _rows("""SELECT u.id,u.name,u.role,u.created_at,
        (SELECT COUNT(*) FROM transactions t WHERE t.owner_id=u.id) AS tx_count
        FROM users u ORDER BY u.id""")
async def set_pin(uid,pin):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET pin_hash=? WHERE id=?",(hash_pin(pin),uid)); await db.commit()
async def delete_user(uid):
    async with aiosqlite.connect(DB_PATH) as db:
        for t in ("transactions","accounts","categories","budgets","goals","feedback"):
            col="user_id" if t=="feedback" else "owner_id"
            await db.execute(f"DELETE FROM {t} WHERE {col}=?",(uid,))
        await db.execute("DELETE FROM users WHERE id=? AND role!='sysadmin'",(uid,)); await db.commit()

# ---- data (owner-scoped) ----
async def get_accounts(uid): return await _rows("SELECT * FROM accounts WHERE owner_id=? ORDER BY sort,id",(uid,))
async def get_categories(uid): return await _rows("SELECT * FROM categories WHERE owner_id=? ORDER BY sort,id",(uid,))
async def get_transactions(uid,limit=50): return await _rows("SELECT * FROM transactions WHERE owner_id=? ORDER BY id DESC LIMIT ?",(uid,limit))
async def add_transaction(uid,ttype,account_id,category_id,amount,note):
    signed=-abs(amount) if ttype=="expense" else abs(amount)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO transactions(owner_id,type,account_id,category_id,amount,note,datetime) VALUES(?,?,?,?,?,?,?)",
                         (uid,ttype,account_id,category_id,signed,note,_now()))
        await db.execute("UPDATE accounts SET balance=balance+? WHERE id=? AND owner_id=?",(signed,account_id,uid))
        await db.commit()
    return {"signed":signed}
async def net_worth(uid):
    r=await _one("SELECT COALESCE(SUM(balance),0) AS nw FROM accounts WHERE owner_id=?",(uid,)); return r["nw"]

# ---- feedback ----
async def add_feedback(uid,text):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO feedback(user_id,text,created_at) VALUES(?,?,?)",(uid,text,_now())); await db.commit()
async def list_feedback():
    return await _rows("""SELECT f.id,f.text,f.created_at,u.name FROM feedback f
        LEFT JOIN users u ON u.id=f.user_id ORDER BY f.id DESC LIMIT 200""")
