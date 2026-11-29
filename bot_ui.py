import asyncio
import io
import os
import re
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from contextlib import closing

from aiogram import F
from aiogram.filters import Command, CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from db import DATA, FILE, db, setting
from security import ADMIN_IDS, WEBAPP_URL, now, ticket

ROOT = Path(__file__).resolve().parent
SITE_LIMIT = 512_000

def private(event):
    message = getattr(event,"message",event)
    return bool(isinstance(message, Message) and message.chat.type=="private" and event.from_user
                and event.from_user.id in ADMIN_IDS)

def keyboard(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[list(row) for row in rows])

def cb(label, key):
    return InlineKeyboardButton(text=label,callback_data="oc:"+key)

def web(label, path):
    return InlineKeyboardButton(text=label,web_app=WebAppInfo(url=WEBAPP_URL+path))

def panel():
    return keyboard(
        (cb("API-провайдеры","providers"),cb("API-ключи","keys"),cb("Управление моделями","models")),
        (cb("Пользователи","users"),cb("Лимиты","limits")),
        (cb("Статистика","stats"),cb("Расходы","cost")),
        (cb("Состояние сервисов","health"),cb("Журнал ошибок","errors")),
        (cb("Настройки приложения","settings"),cb("Технические работы","maintenance")),
        (cb("Обновить сайт","update"),cb("Откатить обновление","rollback")),
        (cb("Резервное копирование","backup"),cb("Восстановить настройки","restore_prompt")),
    )

def short(value):
    return str(value)[:150]

def send_panel(uid, provider=None, label="Открыть защищённую панель"):
    query = "?provider="+provider if provider else ""
    return keyboard((web(label,"/admin-panel"+query+"#ticket="+ticket(uid)),))

def stats(con, mode):
    t = now()
    if mode=="users":
        n,active,new,blocked = con.execute("""SELECT COUNT(*),SUM(seen>=?),SUM(created>=?),SUM(blocked>?)
            FROM users""",(t-86400,t-86400,t)).fetchone()
        return f"Пользователей: {n}. Активных за 24 ч: {active or 0}. Новых за 24 ч: {new or 0}. Блокировок: {blocked or 0}."
    if mode=="errors":
        rows = con.execute("SELECT datetime(ts,'unixepoch'),provider,code FROM error_log ORDER BY id DESC LIMIT 15")
        return "\n".join(" · ".join(map(str,row)) for row in rows) or "Ошибок в журнале нет."
    if mode=="cost":
        a,b = con.execute("SELECT COUNT(*), SUM(cost) FROM request_log WHERE cost>0").fetchone()
        return f"Платных запросов: {a}. Учтённый резерв расходов за всё время: ${(b or 0)/1_000_000:.6f} USD. Фактические списания показывает кабинет провайдера."
    if mode=="health":
        return f"SQLite: доступна. Технические работы: {'включены' if setting(con,'maintenance','0')=='1' else 'выключены'}."
    rows = con.execute("""SELECT model,COUNT(*),SUM(input),SUM(output),SUM(input IS NULL)
        FROM request_log GROUP BY model ORDER BY COUNT(*) DESC LIMIT 15""")
    return "\n".join(f"{a}: {b} запросов, вход {c if c is not None else '—'}, выход {d if d is not None else '—'}, без отчёта API: {e}" for a,b,c,d,e in rows) or "Запросов пока нет."

def write_atomic(target, body):
    fd,name = tempfile.mkstemp(dir=DATA)
    try:
        with os.fdopen(fd,"wb") as handle:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name,target)
    finally:
        Path(name).unlink(missing_ok=True)

def validated_site(body):
    raw = body.decode("utf-8")
    baseline = (ROOT/"static/index.html").read_text()
    pattern = r"(<[^<>]+>)"
    current, expected = re.split(pattern,raw), re.split(pattern,baseline)
    if len(current)!=len(expected) or current[1::2]!=expected[1::2]:
        raise ValueError()
    for i in range(0,len(current),2):
        if "<" in current[i] or re.search(r"<(?:style|script|title)\b",current[i-1],re.I) and current[i]!=expected[i]:
            raise ValueError()
        if not expected[i].strip() and current[i]!=expected[i]:
            raise ValueError()
    return raw.encode()

def upload_site(name, body):
    if name.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            entries = archive.infolist()
            if len(entries)!=1 or entries[0].filename!="index.html" or entries[0].file_size>SITE_LIMIT:
                raise ValueError()
            with archive.open(entries[0]) as f:
                body = f.read(SITE_LIMIT+1)
    if len(body)>SITE_LIMIT:
        raise ValueError()
    body = validated_site(body)
    live, previous = DATA/"site.html",DATA/"site.previous.html"
    old = live.read_bytes() if live.exists() else (ROOT/"static/index.html").read_bytes()
    write_atomic(previous,old)
    write_atomic(live,body)
    try:
        validated_site(live.read_bytes())
    except (ValueError,OSError):
        write_atomic(live,old)
        raise

def backup():
    tmp = DATA/"openclaude.backup.tmp"
    target = DATA/"openclaude.backup.sqlite3"
    try:
        with db() as source:
            with closing(sqlite3.connect(tmp)) as dest:
                source.backup(dest)
                dest.execute("PRAGMA journal_mode=DELETE")
                with dest:
                    for table in ("sessions","tickets","replay"):
                        dest.execute(f"DELETE FROM {table}")
                dest.execute("VACUUM")
                if dest.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ValueError("Backup integrity check failed")
        os.replace(tmp,target)
    finally:
        tmp.unlink(missing_ok=True)

def restore_settings():
    path = DATA/"openclaude.backup.sqlite3"
    src = sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
    try:
        if src.execute("PRAGMA quick_check").fetchone()[0]!="ok":
            raise ValueError()
        items = src.execute("SELECT name,value FROM settings").fetchall()
        with db() as con:
            con.execute("DELETE FROM settings")
            con.executemany("INSERT INTO settings VALUES(?,?)",items)
    finally:
        src.close()

def setup(dp):
    from bot_keys import setup_keys
    setup_keys(dp, private, keyboard, cb)
    pending = {}
    action_lock = asyncio.Lock()

    @dp.message(CommandStart(), F.chat.type=="private")
    async def start(m):
        with db() as con:
            maintenance = setting(con,"maintenance","0")=="1"
        await m.answer("Добро пожаловать в OpenClaude." + (" Сейчас идут технические работы." if maintenance else ""),
                       reply_markup=keyboard((web("Открыть OpenClaude","/"),cb("Помощь","help"))))

    @dp.callback_query(F.data=="oc:help")
    async def help_user(q):
        await q.answer("Откройте OpenClaude, выберите доступную модель и отправьте сообщение.",show_alert=True)

    @dp.message(Command("help"), F.chat.type=="private")
    async def help_command(m):
        await m.answer("Откройте OpenClaude через /start, выберите доступную модель и отправьте сообщение.")

    @dp.message(Command("admin"), F.chat.type=="private")
    async def admin_command(m):
        if private(m):
            await m.answer("Управление OpenClaude",reply_markup=panel())

    @dp.callback_query(F.data.startswith("oc:"))
    async def action(q):
        if not private(q):
            await q.answer()
            return
        cmd=q.data[3:]
        await q.answer()
        async def reply(text, markup=None):
            await q.message.answer(text,reply_markup=markup)
        uid=q.from_user.id
        if cmd=="menu":
            await reply("Управление OpenClaude",panel())
        elif cmd=="providers":
            with db() as con:
                ps=con.execute("SELECT id,name FROM provider ORDER BY rowid").fetchall()
            rows=[(cb(short(row["name"])[:38],"p:"+row["id"]),) for row in ps if len(row["id"])<=55]
            rows.append((web("Добавить провайдера","/admin-panel#ticket="+ticket(uid)),))
            await reply("API-провайдеры",keyboard(*rows))
        elif cmd.startswith("p:"):
            pid=cmd[2:]
            with db() as con:
                p=con.execute("SELECT * FROM provider WHERE id=?",(pid,)).fetchone()
                if not p:
                    return
                k,verified=con.execute("SELECT COUNT(*),SUM(state='valid') FROM credential WHERE provider=?",(pid,)).fetchone()
                n,on,tiers=con.execute("SELECT COUNT(*),SUM(enabled),GROUP_CONCAT(DISTINCT tier) FROM route WHERE provider=?",(pid,)).fetchone()
                total,i,o=con.execute("SELECT COUNT(*),SUM(input),SUM(output) FROM request_log WHERE provider=?",(pid,)).fetchone()
                last=con.execute("SELECT datetime(?,'unixepoch')",(p["last_ok"],)).fetchone()[0]
            await reply(f"{short(p['name'])}\nПровайдер: {'включён' if p['enabled'] else 'выключен'}\n"
                        f"Ключей: {k}, проверено через API: {verified or 0}\nМаршрутов: {n}, включено: {on or 0}\n"
                        f"Проверка UTC: {last or '—'}\nПоследняя ошибка: {p['error'] or '—'}\n"
                        f"Запросов: {total}, токены: {i if i is not None else '—'} / {o if o is not None else '—'}\n"
                        f"Тарифы маршрутов: {tiers or '—'}\nОстаток квоты: данных нет",
                        send_panel(uid,pid,"Добавить API-ключ / настроить"))
        elif cmd=="keys":
            await reply("Что хотите сделать?", keyboard(
                (cb("Подключить ключ", "key_add"),),
                (cb("Выбрать модель для сохранённого ключа", "key_saved"),),
                *send_panel(uid, label="Расширенные настройки").inline_keyboard,
            ))
        elif cmd in {"models","limits","settings"}:
            await reply("Управление настройками",send_panel(uid))
        elif cmd in {"users","stats","cost","errors","health"}:
            with db() as con:
                report=stats(con,cmd)
            await reply(report,send_panel(uid) if cmd=="users" else None)
        elif cmd=="maintenance":
            with db() as con:
                current=setting(con,"maintenance","0")=="1"
            await reply("Технические работы " + ("включены" if current else "выключены"),
                        keyboard((cb("Включить","maint_on"),cb("Выключить","maint_off"))))
        elif cmd in {"maint_on","maint_off"}:
            with db() as con:
                con.execute("INSERT OR REPLACE INTO settings VALUES('maintenance',?)",("1" if cmd=="maint_on" else "0",))
            await reply("Режим сохранён. Пользователи увидят состояние в приложении и в /start.")
        elif cmd=="update":
            pending[uid]=now()+300
            await reply("Отправьте обновлённый index.html или ZIP с одним index.html в течение 5 минут. Доступно изменение текста при сохранении исходной разметки и подключаемых ресурсов.")
        elif cmd=="rollback":
            await reply("Восстановить предыдущую страницу?",keyboard((cb("Подтвердить откат","rollback_go"),)))
        elif cmd=="restore_prompt":
            await reply("Восстановить глобальные настройки из последней копии SQLite?",
                        keyboard((cb("Восстановить","restore_go"),)))
        elif cmd in {"backup","restore_go","rollback_go"}:
            try:
                async with action_lock:
                    if cmd=="backup":
                        await asyncio.to_thread(backup)
                        msg="Резервная копия обновлена в постоянном каталоге Bothost."
                    elif cmd=="restore_go":
                        await asyncio.to_thread(restore_settings)
                        msg="Глобальные настройки восстановлены."
                    else:
                        body=validated_site((DATA/"site.previous.html").read_bytes())
                        write_atomic(DATA/"site.html",body)
                        msg="Предыдущая страница восстановлена."
                await reply(msg)
            except (ValueError,OSError,sqlite3.Error):
                await reply("Операция недоступна. Проверьте наличие рабочей резервной копии.")

    @dp.message(F.document,F.chat.type=="private")
    async def upload(m,bot):
        if not private(m) or pending.pop(m.from_user.id,0)<now():
            return
        doc=m.document
        name=doc.file_name or ""
        if not doc.file_size or doc.file_size>SITE_LIMIT or not name.lower().endswith((".html",".zip")):
            await m.answer("Допустим HTML или ZIP до 512 КБ.")
            return
        try:
            output=io.BytesIO()
            await bot.download(doc,destination=output,timeout=20)
            async with action_lock:
                upload_site(name,output.getvalue())
        except (ValueError,OSError,zipfile.BadZipFile,RuntimeError,TimeoutError):
            await m.answer("Обновление отклонено. Проверьте разметку и структуру архива.")
            return
        await m.answer("Страница прошла проверку и опубликована.")
