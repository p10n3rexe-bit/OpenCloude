import asyncio
import json
from datetime import datetime, timezone

from cryptography.fernet import InvalidToken

from db import db, setting
from providers import ProviderError, discover, request
from security import CIPHER, now

ROUTES = """
SELECT r.*, m.name, m.developer, m.description, p.adapter, p.base, p.auth, p.list_path, p.verify_path,
       k.id AS key_id, k.secret
FROM route r JOIN model m ON m.id=r.model JOIN provider p ON p.id=r.provider
JOIN credential k ON k.provider=p.id
WHERE p.enabled=1 AND r.enabled=1 AND m.enabled=1 AND r.unavailable=0
AND NOT EXISTS(SELECT 1 FROM route_access WHERE route=r.id AND credential=k.id)
AND k.state IN ('valid','manual','verified_no_catalog') AND k.checked>=? AND k.cooldown<=? AND r.cooldown<=?
AND (k.state IN ('manual','verified_no_catalog') OR EXISTS(SELECT 1 FROM json_each(k.catalog) WHERE value=r.api_id))
AND ((r.tier='free' AND r.basis!='') OR (r.tier='paid' AND r.basis!=''
     AND (r.in_price>0 OR r.out_price>0) AND CAST(COALESCE((SELECT value FROM settings WHERE name='paid_budget'), '0') AS INTEGER)>0))
ORDER BY r.fallback,r.id,k.id
"""

def routes(con):
    t = now()
    return con.execute(ROUTES, (t - 86400, t, t)).fetchall() if CIPHER else []

def utc_windows():
    t = datetime.now(timezone.utc)
    return int(t.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()), int(
        t.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp())

def reserve(uid, route, tokens):
    day, month = utc_windows()
    cost = ((tokens - route["max_output"]) * route["in_price"] + route["max_output"] * route["out_price"] + 999999) // 1000000
    t = now()
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        current = [r for r in routes(con) if r["id"]==route["id"] and r["key_id"]==route["key_id"]]
        if not current or tuple(current[0]) != tuple(route) or setting(con, "maintenance", "0") == "1":
            return None
        u = con.execute("SELECT daily,monthly,blocked FROM users WHERE id=?", (uid,)).fetchone()
        if u["blocked"] > t:
            return None
        checks = [
            ("uid=?", uid, day, "COUNT(*)", u["daily"] if u["daily"] is not None else int(setting(con, "user_daily", "50")), 1),
            ("uid=?", uid, month, "COUNT(*)", u["monthly"] if u["monthly"] is not None else int(setting(con,"user_monthly","1000")), 1),
            ("uid=?", uid, t-60, "COUNT(*)", int(setting(con, "user_rpm", "8")), 1),
            ("uid=?", uid, t-300, "SUM(state='running')", 1, 1),
            ("1=?", 1, day, "COUNT(*)", int(setting(con, "global_daily", "1000")), 1),
            ("1=?", 1, month, "COUNT(*)", int(setting(con, "global_monthly", "10000")), 1),
            ("1=?", 1, t-60, "SUM(reserved)", int(setting(con, "global_tpm", "2000000")), tokens),
            ("uid=?", uid, t-60, "SUM(reserved)", int(setting(con, "user_tpm", "650000")), tokens),
            ("route=?", route["id"], day, "COUNT(*)", route["daily"], 1),
            ("route=?", route["id"], month, "COUNT(*)", route["monthly"], 1),
            ("route=?", route["id"], t-60, "COUNT(*)", route["rpm"], 1),
            ("route=?", route["id"], t-60, "SUM(reserved)", route["tpm"], tokens),
        ]
        if route["tier"] == "paid":
            checks.append(("1=?", 1, month, "SUM(cost)", int(setting(con, "paid_budget", "0")), max(1,cost)))
        if any(limit is not None and (con.execute(f"SELECT {agg} FROM request_log WHERE {where} AND ts>=?",
                (value, since)).fetchone()[0] or 0) + amount > limit
               for where,value,since,agg,limit,amount in checks):
            return None
        if route["tier"] == "free":
            cost = 0
        return con.execute("""INSERT INTO request_log(uid,provider,model,route,ts,state,reserved,cost)
                              VALUES(?,?,?,?,?,'running',?,?)""",
                           (uid,route["provider"],route["model"],route["id"],t,tokens,cost)).lastrowid

def record_error(pid, code, key=None, route=None, cooldown=60):
    with db() as con:
        state = None
        if key:
            state = con.execute("SELECT state FROM credential WHERE id=?", (key,)).fetchone()
        if code == 401 and key:
            con.execute("UPDATE credential SET state='invalid' WHERE id=?", (key,))
        if code in (402,429) and key:
            con.execute("UPDATE credential SET cooldown=? WHERE id=?", (now()+cooldown,key))
        if code in (403, 404) and route and key and state:
            con.execute("INSERT OR IGNORE INTO route_access VALUES(?,?)", (route,key))
        con.execute("UPDATE provider SET error=? WHERE id=?", (str(code),pid))
        con.execute("INSERT INTO error_log(ts,provider,code) VALUES(?,?,?)", (now(),pid,str(code)))
        con.execute("DELETE FROM error_log WHERE id < (SELECT MAX(id)-999 FROM error_log)")
    return code == 401 and state and state[0] != "invalid"

async def check_key(key_id):
    if not CIPHER:
        return "encryption_missing"
    with db() as con:
        row = con.execute("""SELECT p.*,k.secret,k.state FROM credential k JOIN provider p ON p.id=k.provider
                             WHERE k.id=?""", (key_id,)).fetchone()
    if not row:
        return "unknown_key"
    try:
        key = CIPHER.decrypt(row["secret"]).decode()
        if row["verify_path"]:
            async with request(row, row["verify_path"], key):
                pass
        if row["id"] == "xkiro" and not row["verify_path"]:
            raise ProviderError("manual_catalog")
        ids = await discover(row, key) if row["list_path"] else None
        if ids is None and not row["verify_path"]:
            raise ProviderError("manual_catalog")
    except InvalidToken:
        record_error(row["id"], "encryption_key_mismatch")
        return "encryption_key_mismatch"
    except ProviderError as exc:
        record_error(row["id"], exc.code, key_id, cooldown=getattr(exc,"retry",60))
        return str(exc.code)
    with db() as con:
        updated = con.execute("""UPDATE credential SET state=?, catalog=?, checked=?
                                 WHERE id=? AND secret=? AND EXISTS(SELECT 1 FROM provider WHERE id=? AND base=?)""",
                              ("valid" if ids is not None else "verified_no_catalog", json.dumps(sorted(ids or [])), now(), key_id, row["secret"], row["id"], row["base"]))
        if updated.rowcount:
            con.execute("UPDATE provider SET last_ok=?,error=NULL WHERE id=?", (now(),row["id"]))
    return f"Каталог: {len(ids)}" if ids is not None else "Ключ проверен. Добавьте ID моделей вручную."

async def refresh_keys(notify):
    while True:
        with db() as con:
            keys = con.execute("""SELECT k.id,k.provider FROM credential k JOIN provider p ON p.id=k.provider
                                  WHERE p.enabled=1 AND (p.list_path!='' OR p.verify_path!='') AND k.state IN ('valid','new','verified_no_catalog')
                                  AND k.cooldown<=?""", (now(),)).fetchall()
        for key in keys:
            try:
                async with asyncio.timeout(25):
                    if await check_key(key["id"]) == "401":
                        await notify(f"Ключ провайдера {key['provider']} отклонён. Проверьте подключение в /admin.")
            except (TimeoutError, ValueError):
                record_error(key["provider"], "catalog_check")
        await asyncio.sleep(900)
