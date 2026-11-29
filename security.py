import hashlib
import hmac
import json
import os
import re
import secrets
import time
from urllib.parse import parse_qsl, urlsplit

from cryptography.fernet import Fernet
from fastapi import HTTPException, Request

from db import db

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_IDS = {int(i) for i in re.split(r"[,\s]+", os.getenv("ADMIN_IDS", "").strip()) if i}
WEBAPP_URL = (os.getenv("WEBAPP_URL") or
              ("https://" + os.environ["DOMAIN"] if os.getenv("DOMAIN") else "")).rstrip("/")
if WEBAPP_URL and (urlsplit(WEBAPP_URL).scheme != "https" or urlsplit(WEBAPP_URL).path
                   or urlsplit(WEBAPP_URL).netloc != urlsplit(WEBAPP_URL).hostname
                   or urlsplit(WEBAPP_URL).query or urlsplit(WEBAPP_URL).fragment):
    raise RuntimeError("WEBAPP_URL must be an HTTPS origin")
CIPHER = Fernet(os.environ["ENCRYPTION_KEY"].encode()) if os.getenv("ENCRYPTION_KEY") else None

def now():
    return int(time.time())

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def validate(raw, known_uid=None):
    try:
        if not BOT_TOKEN or len(raw) > 16_384:
            raise ValueError()
        pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True, max_num_fields=24)
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError()
        signature = fields.pop("hash")
        check = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
        secret = hmac.digest(b"WebAppData", BOT_TOKEN.encode(), "sha256")
        if not re.fullmatch(r"[0-9a-f]{64}", signature) or not hmac.compare_digest(
            hmac.new(secret, check.encode(), hashlib.sha256).hexdigest(), signature
        ):
            raise ValueError()
        ts = int(fields["auth_date"])
        info = json.loads(fields["user"])
        if type(info["id"]) is not int or not 0 < info["id"] < 2**52:
            raise ValueError()
        if ts > now()+30 or (ts < now()-300 and info["id"] != known_uid):
            raise ValueError()
        return info, signature, ts + 300
    except (ValueError, KeyError, TypeError, UnicodeError, OverflowError, RecursionError) as exc:
        raise HTTPException(401, "Откройте приложение заново через Telegram") from exc

def signed_in(request: Request):
    token = request.cookies.get("__Host-oc", "")
    if len(token) != 43:
        return None
    with db() as con:
        return con.execute("""SELECT u.* FROM sessions s JOIN users u ON u.id=s.uid
                              WHERE s.hash=? AND s.expires>? AND s.scope='user'""",
                           (digest(token), now())).fetchone()

def user(request: Request):
    row = signed_in(request)
    if not row:
        raise HTTPException(401, "Откройте приложение через Telegram")
    if row["blocked"] > now():
        raise HTTPException(403, "Доступ временно ограничен")
    return row["id"]

def cookie(response, name, raw, seconds):
    response.headers.append("Set-Cookie", f"{name}={raw}; Path=/; Max-Age={seconds}; Secure; HttpOnly; SameSite=None; Partitioned")

def ticket(uid):
    raw = secrets.token_urlsafe(32)
    with db() as con:
        con.execute("DELETE FROM tickets WHERE expires<?", (now(),))
        con.execute("INSERT INTO tickets VALUES(?,?,?)", (digest(raw), uid, now() + 300))
    return raw

async def read_data(request, limit=32_768):
    if request.headers.get("content-type","").split(";")[0] != "application/json":
        raise HTTPException(415, "Требуется JSON")
    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > limit:
            raise HTTPException(413, "Запрос слишком большой")
        chunks.extend(chunk)
    try:
        result = json.loads(chunks, parse_constant=lambda _: None)
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except (ValueError, RecursionError) as exc:
        raise HTTPException(400, "Некорректный JSON") from exc

