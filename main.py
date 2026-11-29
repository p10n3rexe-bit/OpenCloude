import asyncio
import base64
import binascii
import contextlib
import json
import logging
import os
import re
import secrets
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramAPIError
from aiogram.types import MenuButtonWebApp, WebAppInfo
from cryptography.fernet import InvalidToken
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from catalog import record_error, refresh_keys, reserve, routes
from db import DATA, db, initialize, setting
from providers import ProviderError, generate
from security import ADMIN_IDS, BOT_TOKEN, CIPHER, WEBAPP_URL, cookie, digest, now, read_data as data, signed_in, user, validate

ROOT = Path(__file__).resolve().parent
log = logging.getLogger("openclaude")
logging.getLogger("aiogram").setLevel(logging.CRITICAL)

@asynccontextmanager
async def lifespan(app):
    initialize()
    jobs = []
    bot = None
    async def notify(text):
        if bot:
            for uid in ADMIN_IDS:
                with contextlib.suppress(Exception):
                    await bot.send_message(uid, text)
    app.state.notify = notify
    app.state.large_bodies = asyncio.Semaphore(3)
    app.state.limit_notice_after = 0
    if BOT_TOKEN and WEBAPP_URL:
        from bot_ui import setup
        bot = Bot(BOT_TOKEN)
        dp = Dispatcher()
        setup(dp)
        async def poll():
            while True:
                try:
                    await bot.delete_webhook(drop_pending_updates=False)
                    await dp.start_polling(bot, handle_signals=False, close_bot_session=False)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.warning("Telegram polling unavailable")
                await asyncio.sleep(10)
        async def configure_menu():
            menu = MenuButtonWebApp(text="OpenClaude", web_app=WebAppInfo(url=WEBAPP_URL))
            while True:
                try:
                    await bot.set_chat_menu_button(menu_button=menu)
                    return
                except TelegramAPIError:
                    log.warning("Could not configure the OpenClaude Telegram menu button")
                    await asyncio.sleep(30)

        jobs.append(asyncio.create_task(poll()))
        jobs.append(asyncio.create_task(configure_menu()))
    jobs.append(asyncio.create_task(refresh_keys(notify)))
    try:
        yield
    finally:
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        if bot:
            await bot.session.close()

app = FastAPI(lifespan=lifespan, docs_url=None, openapi_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

@app.middleware("http")
async def browser_security(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method not in {"GET", "HEAD"} and (
            (origin and origin != WEBAPP_URL) or request.headers.get("sec-fetch-site") == "cross-site"):
        return JSONResponse({"detail": "Запрос отклонён"}, status_code=403)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: https://t.me https://*.telegram.org; font-src 'self'; "
        "connect-src 'self'; form-action 'none'; base-uri 'none'; object-src 'none'; "
        "frame-ancestors 'self' https://web.telegram.org"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "public, max-age=3600" if request.url.path.startswith("/static/vendor/") else "no-store"
    return response

@app.get("/")
def index():
    active = DATA / "site.html"
    return FileResponse(active if active.is_file() else ROOT / "static/index.html", media_type="text/html")

@app.get("/health")
def health():
    with db() as con:
        con.execute("SELECT 1")
    return {"status":"ok"}

@app.post("/api/auth")
async def auth(request: Request):
    raw = (await data(request)).get("initData")
    if not isinstance(raw, str):
        raise HTTPException(400, "Требуется initData")
    existing = signed_in(request)
    profile, signature, expiry = validate(raw, existing["id"] if existing else None)
    uid, t = profile["id"], now()
    token = secrets.token_urlsafe(32)
    name = " ".join(str(profile.get(k) or "") for k in ("first_name","last_name")).strip()[:180]
    photo = profile.get("photo_url")
    if not isinstance(photo, str) or not re.fullmatch(r"https://(?:t\.me|[a-z0-9.-]+\.telegram\.org)/[^\s]{1,950}", photo):
        photo = None
    if expiry < t:
        return {"id":uid,"name":name,"photo":photo}
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM replay WHERE expires<?", (t,))
        con.execute("DELETE FROM sessions WHERE expires<=?", (t,))
        try:
            con.execute("INSERT INTO replay VALUES(?,?)", (signature, expiry))
        except sqlite3.IntegrityError as exc:
            prior = request.cookies.get("__Host-oc","")
            session = con.execute("SELECT uid FROM sessions WHERE hash=? AND expires>? AND scope='user'", (digest(prior),t)).fetchone() if len(prior)==43 else None
            if session and session[0]==uid:
                return {"id":uid,"name":name,"photo":photo}
            raise HTTPException(409, "Данные Telegram уже использованы. Откройте приложение заново.") from exc
        con.execute("""INSERT INTO users(id,name,photo,created,seen) VALUES(?,?,?,?,?)
                       ON CONFLICT(id) DO UPDATE SET name=excluded.name,photo=excluded.photo,seen=excluded.seen""",
                    (uid,name,photo,t,t))
        con.execute("INSERT INTO sessions(hash,uid,expires,scope) VALUES(?,?,?,'user')", (digest(token),uid,t+43200))
    res = JSONResponse({"id":uid,"name":name,"photo":photo})
    cookie(res, "__Host-oc", token, 43200)
    return res

@app.get("/api/settings")
def settings(uid: int = Depends(user)):
    with db() as con:
        profile = con.execute("SELECT id,name,photo FROM users WHERE id=?", (uid,)).fetchone()
        con.execute("UPDATE users SET seen=? WHERE id=? AND seen<?", (now(), uid, now()-60))
        return {"maintenance": setting(con,"maintenance","0")=="1", "profile":dict(profile)}

@app.get("/api/models")
def models(uid: int = Depends(user)):
    rows = {}
    with db() as con:
        if setting(con,"maintenance","0") == "1":
            return []
        for r in routes(con):
            if r["model"] not in rows:
                rows[r["model"]] = {"id":r["model"], **{k:r[k] for k in (
                    "name","developer","description","images","files","reasoning","stream","context","tier")}}
    return list(rows.values())

@app.get("/api/history")
def history(uid: int = Depends(user)):
    with db() as con:
        row = con.execute("SELECT revision,data FROM history WHERE uid=?", (uid,)).fetchone()
    return {"revision":row[0],"state":json.loads(row[1])} if row else {"revision":0,"state":None}

def valid_history(state):
    if not isinstance(state,dict) or set(state)-{"chats","projects","active","project","model","effort"}:
        return False
    chats, projects = state.get("chats"), state.get("projects")
    return (isinstance(chats,list) and len(chats)<=250 and isinstance(projects,list) and len(projects)<=250
            and all(isinstance(p,dict) and isinstance(p.get("id"),str) and isinstance(p.get("name"),str) for p in projects)
            and all(isinstance(c,dict) and isinstance(c.get("id"),str) and isinstance(c.get("title"),str)
                    and isinstance(c.get("updated"),(int,float)) and isinstance(c.get("messages"),list)
                    and len(c["messages"])<=1000 and all(
                        isinstance(m,dict) and m.get("role") in ("user","assistant")
                        and isinstance(m.get("id"),str) and isinstance(m.get("text"),str)
                        and isinstance(m.get("files",[]),list) and all(isinstance(f,dict) and isinstance(f.get("name"),str)
                        for f in m.get("files",[])) for m in c["messages"]) for c in chats))

@app.put("/api/history")
async def save_history(request: Request, uid: int = Depends(user)):
    async with request.app.state.large_bodies:
        info = await data(request, 12_000_000)
    state, revision = info.get("state"), info.get("revision")
    if not valid_history(state) or type(revision) is not int or not 0 <= revision < 2**53:
        raise HTTPException(422, "Некорректная история")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT revision FROM history WHERE uid=?", (uid,)).fetchone()
        if revision != (row[0] if row else 0):
            raise HTTPException(409, "История изменена в другом окне. Откройте приложение заново.")
        con.execute("""INSERT INTO history VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE
                      SET revision=excluded.revision,data=excluded.data""",
                    (uid,revision+1,json.dumps(state,ensure_ascii=True,separators=(",",":"))))
    return {"revision":revision+1}

def parse_messages(items):
    if not isinstance(items,list) or not 1 <= len(items) <= 100:
        raise ValueError()
    messages, chars, pictures, files = [], 0, 0, False
    for item in items:
        role, parts = item["role"], item["content"]
        if role not in {"user","assistant"}:
            raise ValueError()
        if isinstance(parts,str):
            chars += len(parts.encode())
        elif role == "user" and isinstance(parts,list) and 1 <= len(parts) <= 4:
            safe = []
            for part in parts:
                kind = part["type"]
                if kind in {"text","document"}:
                    value = part["text"]
                    if not isinstance(value,str):
                        raise ValueError()
                    files = files or kind == "document"
                    chars += len(value.encode())
                    safe.append({"type":"text","text":value})
                elif kind == "image_url":
                    value = part["image_url"]["url"]
                    header, _, binary = value.partition(",")
                    if not re.fullmatch(r"data:image/(png|jpeg|webp|gif);base64",header) or len(binary)>2_796_204:
                        raise ValueError()
                    blob = base64.b64decode(binary,validate=True)
                    if not (header.endswith("/png;base64") and blob.startswith(b"\x89PNG\r\n\x1a\n")
                            or header.endswith("/jpeg;base64") and blob.startswith(b"\xff\xd8\xff")
                            or header.endswith("/gif;base64") and blob[:6] in {b"GIF87a",b"GIF89a"}
                            or header.endswith("/webp;base64") and blob[:4]==b"RIFF" and blob[8:12]==b"WEBP"):
                        raise ValueError()
                    pictures += 1
                    safe.append({"type":kind,"image_url":{"url":value}})
                else:
                    raise ValueError()
            parts = safe
        else:
            raise ValueError()
        messages.append({"role":role,"content":parts})
    if messages[-1]["role"] != "user" or chars>600_000 or pictures>3:
        raise ValueError()
    if not pictures:
        for msg in messages:
            if isinstance(msg["content"],list):
                msg["content"] = "\n".join(part["text"] for part in msg["content"])
    # Deliberately conservative estimate for rate limits. Image billing varies by provider.
    return messages, chars + 16*len(messages) + 4096*pictures, pictures, files

def sse(key, value):
    return "data: " + json.dumps({key:value}, ensure_ascii=True) + "\n\n"

@app.post("/api/chat")
async def chat(request: Request, uid: int = Depends(user)):
    async with request.app.state.large_bodies:
        info = await data(request, 9_000_000)
    target, effort = info.get("model"), info.get("effort")
    try:
        if not isinstance(target,str) or effort not in {None,"low","medium","high"}:
            raise ValueError()
        messages, estimated, images, files = parse_messages(info.get("messages"))
    except (ValueError, TypeError, KeyError, AttributeError, binascii.Error) as exc:
        raise HTTPException(422,"Неподдерживаемое сообщение, формат или размер вложения") from exc
    with db() as con:
        if setting(con,"maintenance","0") == "1":
            raise HTTPException(503,"Идут технические работы")
        available = [r for r in routes(con) if r["model"]==target]
    if not available:
        raise HTTPException(503,"Модель временно недоступна")
    # A fallback must match the model and must be individually enabled for fallback.
    primary = [r for r in available if not r["fallback"]]
    candidates = primary + [r for r in available if r["fallback"]]
    candidates = [r for r in candidates if (not images or r["images"] and r["tier"]=="free")
                  and (not files or r["files"]) and (not effort or r["reasoning"])
                  and (not r["context"] or estimated+r["max_output"]<=r["context"])]
    if not candidates:
        raise HTTPException(422,"Модель не поддерживает вложения или параметры, либо контекст слишком большой")
    async def stream():
        started = False
        attempted = False
        error = "Лимит запросов или бюджета исчерпан"
        for r in candidates:
            reservation = reserve(uid,r,estimated+r["max_output"])
            if not reservation:
                continue
            attempted = True
            tokens, length, state = None, 0, "cancelled"
            try:
                p = dict(r)
                p["id"] = r["provider"]
                async with asyncio.timeout(125):
                    async with contextlib.aclosing(generate(p,r,CIPHER.decrypt(r["secret"]).decode(),messages,effort)) as output:
                        async for piece, counted in output:
                            tokens = counted or tokens
                            if isinstance(piece,str) and piece:
                                length += len(piece)
                                if length > 600_000:
                                    raise ProviderError("response_limit")
                                started = True
                                yield sse("delta",piece)
                if not length:
                    raise ProviderError("empty")
                state = "ok"
                yield sse("done",True)
                return
            except (ProviderError, TimeoutError, ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError, InvalidToken) as exc:
                code = getattr(exc,"code","response_or_timeout")
                state = "error"
                rejected = record_error(r["provider"],code,r["key_id"],r["id"],getattr(exc,"retry",60))
                if rejected or code in (402,429):
                    asyncio.create_task(app.state.notify(f"Провайдер {r['provider']}: {'ключ отклонён' if rejected else 'достигнута квота или частота запросов'}."))
                error = "Квота или частота запросов провайдера исчерпана" if code in (402,429) else "Провайдер не завершил запрос"
            finally:
                with db() as con:
                    con.execute("UPDATE request_log SET state=?,input=?,output=? WHERE id=?",
                                (state,*(tokens or (None,None)),reservation))
            if started or r["tier"]=="paid" or code in (402,429):
                break
        if not attempted:
            error = "Лимит запросов или бюджета исчерпан"
            if now() >= app.state.limit_notice_after:
                app.state.limit_notice_after = now()+900
                asyncio.create_task(app.state.notify("Один из запросов ограничен локальными лимитами OpenClaude."))
        yield sse("error",error)
    return StreamingResponse(stream(),media_type="text/event-stream",headers={"X-Accel-Buffering":"no"})

from admin_web import router
app.include_router(router)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")), access_log=False,
                limit_concurrency=40, timeout_graceful_shutdown=12)
