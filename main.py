# main.py — My Home backend (FastAPI · NATU-3 style) v0.2 — auth + roles + admin
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
from pydantic import BaseModel
from typing import Optional
import os, re, database as db, auth

@asynccontextmanager
async def lifespan(app):
    await db.init_db(); yield

app = FastAPI(title="My Home API", lifespan=lifespan)

async def current_user(request):
    uid = auth.real_uid(request)
    if not uid: return None
    return await db.get_user(uid)

def err(msg, code=400): return JSONResponse({"error":msg}, status_code=code)

class Cred(BaseModel):
    name: str
    pin: str
class TxIn(BaseModel):
    type: str; account_id: int; category_id: Optional[int]=None; amount: float; note: str=""
class Fb(BaseModel):
    text: str
class UidIn(BaseModel):
    uid: int
class PinIn(BaseModel):
    uid: int; pin: str

@app.get("/health")
async def health(): return {"status":"ok","app":"my-home"}

# ---------- auth ----------
@app.post("/api/signup")
async def signup(c: Cred):
    name=c.name.strip()
    if not name: return err("กรุณาใส่ชื่อ")
    if not re.fullmatch(r"\d{6}", c.pin): return err("PIN ต้องเป็นตัวเลข 6 หลัก")
    if await db.get_user_by_name(name): return err("ชื่อนี้มีคนใช้แล้ว ลองชื่ออื่น")
    uid=await db.create_customer(name, c.pin)
    resp=JSONResponse({"id":uid,"name":name,"role":"customer"})
    auth.set_session(resp, uid); return resp

@app.post("/api/login")
async def login(c: Cred):
    u=await db.get_user_by_name(c.name.strip())
    if not u or not auth.verify_pin(c.pin, u["pin_hash"]): return err("ชื่อหรือ PIN ไม่ถูกต้อง", 401)
    resp=JSONResponse({"id":u["id"],"name":u["name"],"role":u["role"]})
    auth.set_session(resp, u["id"]); return resp

@app.post("/api/logout")
async def logout():
    resp=JSONResponse({"ok":True}); auth.clear_session(resp); return resp

@app.get("/api/me")
async def me(request: Request):
    uid=auth.acting_uid(request)
    if not uid: return err("ยังไม่ได้เข้าสู่ระบบ", 401)
    u=await db.get_user(uid); 
    if not u: return err("not found",404)
    real=await current_user(request)
    u["impersonating"]= (real and real["id"]!=uid)
    return u

# ---------- data (acting user) ----------
async def _acting(request):
    uid=auth.acting_uid(request)
    return uid
@app.get("/api/accounts")
async def accounts(request: Request):
    uid=await _acting(request)
    if not uid: return err("unauth",401)
    return await db.get_accounts(uid)
@app.get("/api/categories")
async def categories(request: Request):
    uid=await _acting(request)
    if not uid: return err("unauth",401)
    return await db.get_categories(uid)
@app.get("/api/transactions")
async def transactions(request: Request):
    uid=await _acting(request)
    if not uid: return err("unauth",401)
    return await db.get_transactions(uid)
@app.get("/api/summary")
async def summary(request: Request):
    uid=await _acting(request)
    if not uid: return err("unauth",401)
    return {"net_worth": await db.net_worth(uid)}
@app.post("/api/transactions")
async def add_tx(t: TxIn, request: Request):
    uid=await _acting(request)
    if not uid: return err("unauth",401)
    if t.amount<=0: return err("จำนวนต้องมากกว่า 0")
    if t.type not in ("expense","income"): return err("ประเภทไม่ถูกต้อง")
    r=await db.add_transaction(uid,t.type,t.account_id,t.category_id,t.amount,t.note)
    return {"ok":True,**r,"net_worth":await db.net_worth(uid)}

# ---------- feedback ----------
@app.post("/api/feedback")
async def feedback(f: Fb, request: Request):
    uid=auth.real_uid(request)
    if not uid: return err("unauth",401)
    await db.add_feedback(uid, f.text.strip()); return {"ok":True}

# ---------- admin (sysadmin only) ----------
async def require_admin(request):
    u=await current_user(request)
    if not u or u["role"]!="sysadmin": return None
    return u
@app.get("/api/admin/users")
async def admin_users(request: Request):
    if not await require_admin(request): return err("forbidden",403)
    return await db.list_users()
@app.get("/api/admin/feedback")
async def admin_feedback(request: Request):
    if not await require_admin(request): return err("forbidden",403)
    return await db.list_feedback()
@app.post("/api/admin/reset-pin")
async def admin_reset_pin(p: PinIn, request: Request):
    if not await require_admin(request): return err("forbidden",403)
    if not re.fullmatch(r"\d{6}", p.pin): return err("PIN 6 หลัก")
    await db.set_pin(p.uid, p.pin); return {"ok":True}
@app.post("/api/admin/delete-user")
async def admin_delete(u: UidIn, request: Request):
    if not await require_admin(request): return err("forbidden",403)
    await db.delete_user(u.uid); return {"ok":True}
@app.post("/api/admin/impersonate")
async def impersonate(u: UidIn, request: Request):
    adm=await require_admin(request)
    if not adm: return err("forbidden",403)
    resp=JSONResponse({"ok":True,"acting":u.uid}); auth.set_session(resp, adm["id"], act=u.uid); return resp
@app.post("/api/admin/stop-impersonate")
async def stop_imp(request: Request):
    adm=await require_admin(request)
    if not adm: return err("forbidden",403)
    resp=JSONResponse({"ok":True}); auth.set_session(resp, adm["id"]); return resp

# serve PWA (ไฟล์เรียบที่ root — อัป GitHub ง่าย)
from fastapi.responses import FileResponse
@app.get("/")
async def _root(): return FileResponse("index.html")
@app.get("/manifest.webmanifest")
async def _mani(): return FileResponse("manifest.webmanifest")
@app.get("/sw.js")
async def _sw(): return FileResponse("sw.js")
@app.get("/icon-192.png")
async def _i1(): return FileResponse("icon-192.png")
@app.get("/icon-512.png")
async def _i2(): return FileResponse("icon-512.png")
