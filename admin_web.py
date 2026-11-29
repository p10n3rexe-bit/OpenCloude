import asyncio
import json
import re
import secrets
import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from catalog import check_key
from db import db
from providers import base_url
from security import ADMIN_IDS, CIPHER, cookie, digest, now, read_data as data

router = APIRouter()
HERE = Path(__file__).resolve().parent
SLUG = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}"

def admin(request: Request):
    token = request.cookies.get("__Host-oc-admin", "")
    if len(token) != 43:
        raise HTTPException(403, "Откройте панель через /admin")
    with db() as con:
        row = con.execute("SELECT uid FROM sessions WHERE hash=? AND expires>? AND scope='admin'", (digest(token),now())).fetchone()
        if not row or row[0] not in ADMIN_IDS:
            raise HTTPException(403, "Доступ запрещён")
        return row[0]

@router.get("/admin-panel")
def admin_page():
    return FileResponse(HERE / "admin.html", media_type="text/html")

@router.post("/api/admin/session")
async def admin_session(request: Request):
    raw = (await data(request,4096)).get("ticket")
    if not isinstance(raw,str) or len(raw)!=43:
        raise HTTPException(403,"Ссылка недействительна")
    raw_session = secrets.token_urlsafe(32)
    with db() as con:
        row = con.execute("DELETE FROM tickets WHERE hash=? AND expires>? RETURNING uid",
                          (digest(raw),now())).fetchone()
        if not row or row[0] not in ADMIN_IDS:
            raise HTTPException(403,"Откройте новую ссылку через /admin")
        t = now()
        con.execute("INSERT OR IGNORE INTO users(id,created,seen) VALUES(?,?,?)",(row[0],t,t))
        con.execute("INSERT INTO sessions(hash,uid,expires,scope) VALUES(?,?,?,'admin')",(digest(raw_session),row[0],t+900))
    res = JSONResponse({"ok":True})
    cookie(res,"__Host-oc-admin",raw_session,900)
    return res

PROVIDER_CONFIG = {"name","base","adapter","list_path","verify_path","auth","enabled"}
ROUTE_CONFIG = {"model","name","developer","description","provider","api_id","enabled","fallback","images",
                "files","reasoning","stream","context","max_output","tier","basis","daily","rpm","tpm",
                "in_price","out_price","monthly"}
SETTINGS = {"maintenance","paid_budget","user_daily","user_monthly","user_rpm","global_daily","global_monthly","global_tpm","user_tpm"}

def string(value, length, minimum=0):
    if not isinstance(value,str) or not minimum<=len(value)<=length or any(ord(c)<32 for c in value):
        raise ValueError()
    return value

def slug(value):
    if not isinstance(value,str) or not re.fullmatch(SLUG,value):
        raise ValueError()
    return value

def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError()
    return value

def flag(value):
    if type(value) is not bool:
        raise ValueError()
    return int(value)

@router.get("/api/admin/state")
def snapshot(uid: int = Depends(admin)):
    with db() as con:
        providers = [dict(row) for row in con.execute("SELECT * FROM provider ORDER BY rowid")]
        keys = [dict(row) for row in con.execute(
            "SELECT id,provider,suffix,state,checked,cooldown FROM credential ORDER BY id")]
        models = [dict(row) for row in con.execute("""SELECT r.*,m.name,m.developer,m.description,m.enabled AS visible
                                                       FROM route r JOIN model m ON m.id=r.model ORDER BY r.id""")]
        return {"providers":providers,"keys":keys,"models":models,
                "settings":dict(con.execute("SELECT name,value FROM settings"))}

@router.get("/api/admin/catalog/{key_id}")
def key_catalog(key_id: int, uid: int = Depends(admin)):
    with db() as con:
        row = con.execute("SELECT catalog FROM credential WHERE id=?",(key_id,)).fetchone()
    if not row:
        raise HTTPException(404,"Ключ отсутствует")
    return json.loads(row[0])

@router.get("/api/admin/users")
def recent_users(uid: int = Depends(admin)):
    with db() as con:
        return [dict(row) for row in con.execute("""
            SELECT u.id,u.seen,u.blocked,COUNT(l.id) AS requests FROM
            (SELECT id,seen,blocked FROM users ORDER BY seen DESC LIMIT 50) u
            LEFT JOIN request_log l ON l.uid=u.id GROUP BY u.id ORDER BY u.seen DESC
        """)]

def save_provider(con, pid, cfg):
    if set(cfg)-PROVIDER_CONFIG:
        raise ValueError()
    name = string(cfg["name"],100,1)
    endpoint = base_url(cfg["base"]) if cfg.get("base") else ""
    adapter = cfg.get("adapter","chat")
    path = string(cfg.get("list_path","models"),100)
    if adapter not in {"chat","responses","cohere"} or not (
        path in {"", "../v1/models?endpoint=chat&page_size=1000"} or re.fullmatch(r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*",path)
    ):
        raise ValueError()
    verify = string(cfg.get("verify_path",""),120)
    if verify and not re.fullmatch(r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*",verify):
        raise ValueError()
    auth = cfg.get("auth","bearer")
    if not isinstance(auth,str) or not re.fullmatch(r"bearer|[xX]-[a-zA-Z0-9-]{1,45}",auth):
        raise ValueError()
    enabled = flag(cfg.get("enabled",False))
    old = con.execute("SELECT base,auth,adapter,list_path,verify_path FROM provider WHERE id=?",(pid,)).fetchone()
    if old and tuple(old)!=(endpoint,auth,adapter,path,verify):
        if old[0] != endpoint:
            con.execute("DELETE FROM credential WHERE provider=?",(pid,))
        else:
            con.execute("UPDATE credential SET state='new',catalog='[]',checked=NULL WHERE provider=?",(pid,))
        con.execute("UPDATE route SET enabled=0 WHERE provider=?",(pid,))
    con.execute("""INSERT INTO provider(id,name,base,adapter,list_path,auth,enabled,verify_path) VALUES(?,?,?,?,?,?,?,?)
      ON CONFLICT(id) DO UPDATE SET name=excluded.name,base=excluded.base,adapter=excluded.adapter,
      list_path=excluded.list_path,auth=excluded.auth,enabled=excluded.enabled,verify_path=excluded.verify_path""",
      (pid,name,endpoint,adapter,path,auth,enabled,verify))

def save_route(con, cfg):
    if set(cfg)-ROUTE_CONFIG:
        raise ValueError()
    mid,pid = slug(cfg["model"]),slug(cfg["provider"])
    api_id = string(cfg["api_id"],200,1)
    if api_id.endswith("/auto") or api_id in {"auto","openrouter/auto","openrouter/free"}:
        raise ValueError()
    tier = cfg.get("tier","unknown")
    if tier not in {"unknown","free","paid"}:
        raise ValueError()
    basis = string(cfg.get("basis",""),500)
    if tier != "unknown" and not basis:
        raise ValueError()
    if tier == "free" and pid == "openrouter" and not api_id.endswith(":free"):
        raise ValueError()
    fields = {name:flag(cfg.get(name, name=="stream")) for name in (
        "enabled","fallback","images","files","reasoning","stream")}
    for name in ("context","daily","monthly","rpm","tpm"):
        v = cfg.get(name)
        fields[name] = integer(v,1,100_000_000) if v is not None else None
    fields["max_output"] = integer(cfg.get("max_output",1024),1,32768)
    for name in ("in_price","out_price"):
        fields[name] = integer(cfg.get(name,0),0,1_000_000_000)
    if tier=="free" and any(fields[n] for n in ("in_price","out_price")):
        raise ValueError()
    name, developer = string(cfg["name"],150,1),string(cfg["developer"],100,1)
    description = string(cfg.get("description",""),500)
    con.execute("""INSERT INTO model(id,name,developer,description) VALUES(?,?,?,?)
      ON CONFLICT(id) DO UPDATE SET name=excluded.name,developer=excluded.developer,description=excluded.description""",
      (mid,name,developer,description))
    if fields["enabled"] and not fields["fallback"] and con.execute(
        """SELECT 1 FROM route WHERE model=? AND enabled=1 AND fallback=0
           AND NOT (provider=? AND api_id=?)""", (mid,pid,api_id)
    ).fetchone():
        raise ValueError()
    fields.update(model=mid,provider=pid,api_id=api_id,tier=tier,basis=basis,unavailable=0)
    updates = ",".join(f"{k}=excluded.{k}" for k in fields)
    placeholders = ",".join("?" for _ in fields)
    con.execute(f"INSERT INTO route({','.join(fields)}) VALUES({placeholders}) ON CONFLICT(provider,api_id) DO UPDATE SET {updates}",tuple(fields.values()))
    con.execute("DELETE FROM route_access WHERE route IN (SELECT id FROM route WHERE provider=? AND api_id=?)",(pid,api_id))

@router.post("/api/admin/change")
async def change(request: Request, uid: int = Depends(admin)):
    obj = await data(request)
    op, cfg = obj.get("op"), obj.get("config",{})
    check = None
    try:
        with db() as con:
            con.execute("BEGIN IMMEDIATE")
            if op == "provider":
                save_provider(con,slug(obj["id"]),cfg)
            elif op == "route":
                save_route(con,cfg)
            elif op == "key":
                pid = slug(obj["provider"])
                p = con.execute("SELECT base FROM provider WHERE id=?",(pid,)).fetchone()
                if not p or not p[0] or obj.get("confirmed_base")!=p[0] or not CIPHER:
                    raise ValueError()
                key = string(obj["key"],4096,8)
                if not key.isascii() or any(c.isspace() or ord(c)==127 for c in key):
                    raise ValueError()
                headers = obj.get("headers",{})
                if not isinstance(headers,dict) or len(headers)>8:
                    raise ValueError()
                for header,value in headers.items():
                    if not re.fullmatch(r"[xX]-[a-zA-Z0-9-]{1,45}",header) or header.lower().startswith(
                        ("x-forwarded-","x-original-","x-rewrite-","x-host","x-real-ip","x-http-method")
                    ) or not string(value,1024,1).isascii() or "\x7f" in value:
                        raise ValueError()
                encrypted = CIPHER.encrypt(json.dumps({"key":key,"headers":headers}).encode())
                if obj.get("id") is not None:
                    check = integer(obj["id"],1,2**53-1)
                    if not con.execute("""UPDATE credential SET secret=?,suffix=?,state='new',catalog='[]',checked=NULL,cooldown=0
                                          WHERE id=? AND provider=?""",(encrypted,key[-4:],check,pid)).rowcount:
                        raise ValueError()
                    con.execute("DELETE FROM route_access WHERE credential=?",(check,))
                else:
                    check = con.execute("INSERT INTO credential(provider,secret,suffix) VALUES(?,?,?)",
                                        (pid,encrypted,key[-4:])).lastrowid
            elif op in {"delete_key","check_key","confirm_manual"}:
                key_id = integer(obj["id"],1,2**53-1)
                if op == "delete_key":
                    con.execute("DELETE FROM credential WHERE id=?",(key_id,))
                elif op == "check_key":
                    check = key_id
                else:
                    # A manual attestation is distinct from a successful API probe.
                    if obj.get("attested") is not True:
                        raise ValueError()
                    con.execute("""UPDATE credential SET state='manual',checked=? WHERE id=? AND provider IN
                                   (SELECT id FROM provider WHERE list_path='') AND state!='invalid'""",(now(),key_id))
            elif op == "settings":
                if set(cfg)-SETTINGS:
                    raise ValueError()
                for name, value in cfg.items():
                    val = flag(value) if name=="maintenance" else integer(value,0,1_000_000_000)
                    con.execute("INSERT OR REPLACE INTO settings VALUES(?,?)",(name,str(val)))
            elif op == "user":
                target = integer(cfg["id"],1,2**52-1)
                hours = integer(cfg.get("block_hours",0),0,8760)
                daily = cfg.get("daily")
                if daily is not None:
                    integer(daily,0,1_000_000)
                monthly = cfg.get("monthly")
                if monthly is not None:
                    integer(monthly,0,1_000_000)
                if not con.execute("UPDATE users SET blocked=?,daily=?,monthly=? WHERE id=?",
                                   (now()+hours*3600 if hours else 0,daily,monthly,target)).rowcount:
                    raise ValueError()
            elif op == "model":
                con.execute("UPDATE model SET enabled=? WHERE id=?",(flag(cfg["enabled"]),slug(cfg["id"])))
            else:
                raise ValueError()
    except (ValueError,TypeError,KeyError,AttributeError,sqlite3.IntegrityError) as exc:
        raise HTTPException(422,"Проверьте настройки, идентификаторы и подтверждение адреса") from exc
    if check:
        try:
            async with asyncio.timeout(28):
                status = await check_key(check)
        except TimeoutError:
            status = "timeout"
        return {"key_id":check,"result":status}
    return {"ok":True}
