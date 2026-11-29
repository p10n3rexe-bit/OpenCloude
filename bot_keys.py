import asyncio
import hashlib
import json
import sqlite3

from aiogram import F
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import ForceReply

from admin_web import save_route, store_key
from catalog import check_key
from db import db
from providers import base_url
from security import CIPHER, now


def activate(connection, key_id, model_id, confirmed_free=False):
    row = connection.execute("""
        SELECT k.catalog,k.checked,k.state,k.provider,k.cooldown,p.name,p.base
        FROM credential k JOIN provider p ON p.id=k.provider WHERE k.id=?
    """, (key_id,)).fetchone()
    if (not row or row["state"] != "valid" or row["checked"] < now()-86400
            or row["cooldown"] > now() or model_id not in json.loads(row["catalog"])):
        raise ValueError("Модель отсутствует в свежем каталоге этого ключа.")
    route = connection.execute("""
        SELECT id,tier,basis FROM route WHERE provider=? AND api_id=?
    """, (row["provider"], model_id)).fetchone()
    is_openrouter_free = (row["provider"] == "openrouter"
                          and row["base"] == "https://openrouter.ai/api/v1"
                          and model_id.endswith(":free"))
    if route:
        if route["tier"] != "free" or not route["basis"]:
            raise ValueError("У маршрута уже есть настройки тарифа. Проверьте их в панели администратора.")
        connection.execute("UPDATE route SET enabled=1 WHERE id=?", (route["id"],))
        connection.execute("DELETE FROM route_access WHERE route=? AND credential=?", (route["id"], key_id))
    else:
        if not (is_openrouter_free or confirmed_free):
            raise ValueError("Подтвердите, что провайдер исключает платные списания, командой /model_free.")
        digest = hashlib.sha256(f"{row['provider']}:{model_id}".encode()).hexdigest()[:32]
        save_route(connection, {
            "model": f"{row['provider'][:35]}-{digest}", "provider": row["provider"],
            "api_id": model_id, "name": model_id[:150], "developer": row["name"],
            "tier": "free", "basis": "OpenRouter :free" if is_openrouter_free else
            "Администратор подтвердил отсутствие платных списаний на стороне провайдера",
            "enabled": True, "stream": False,
        })
    connection.execute("UPDATE provider SET enabled=1 WHERE id=?", (row["provider"],))
    connection.execute("UPDATE model SET enabled=1 WHERE id=(SELECT model FROM route WHERE provider=? AND api_id=?)",
                       (row["provider"], model_id))


def setup_keys(dp, private, keyboard, cb):
    prompts = {}
    choices = {}

    @dp.message(Command("apikey"), F.chat.type == "private")
    async def ask(message, command):
        if not private(message):
            return
        if not CIPHER:
            await message.answer("Сначала настройте ENCRYPTION_KEY на Bothost.")
            return
        arg = (command.args or "").split()
        if len(arg) > 1:
            try:
                await message.delete()
            except TelegramAPIError:
                pass
            await message.answer("Введите только /apikey и ID провайдера. Ключ отправляется ответом на запрос бота.")
            return
        with db() as con:
            providers = con.execute("SELECT id,name,base FROM provider WHERE base!='' ORDER BY name").fetchall()
        if not arg:
            await message.answer("Выберите провайдера.", reply_markup=keyboard(*[
                (cb(p["name"][:60], "key_to:" + p["id"]),) for p in providers if len(p["id"]) <= 45
            ]))
            return
        await prompt(message, message.from_user.id, arg[0])

    async def prompt(message, uid, pid):
        with db() as con:
            p = con.execute("SELECT base FROM provider WHERE id=?", (pid,)).fetchone()
        try:
            host = base_url(p["base"]) if p and p["base"] else None
        except ValueError:
            host = None
        if not host:
            await message.answer("У провайдера нет подтверждённого адреса. Настройте его через /admin.")
            return
        sent = await message.answer(
            f"Ответьте на это сообщение только ключом. Адрес проверки — {host}. "
            "Единственная модель с подтверждённым бесплатным маршрутом включится автоматически. "
            "Ключ будет зашифрован. Telegram хранит переписку с ботами без сквозного шифрования.",
            reply_markup=ForceReply(selective=True, input_field_placeholder="API-ключ"),
        )
        prompts[uid] = (sent.message_id, pid, host, now()+300)

    @dp.callback_query(F.data.startswith("oc:key_to:"))
    async def pick(q):
        await q.answer()
        if private(q) and CIPHER:
            await prompt(q.message, q.from_user.id, q.data.removeprefix("oc:key_to:"))

    @dp.message(F.chat.type == "private", F.text, F.reply_to_message)
    async def receive(message):
        if not private(message):
            return
        uid = message.from_user.id
        pending = prompts.get(uid)
        if not pending or message.reply_to_message.message_id != pending[0]:
            return
        prompts.pop(uid, None)
        try:
            await message.delete()
        except TelegramAPIError:
            await message.answer("Telegram не удалил сообщение. Удалите его из чата вручную.")
        if pending[3] < now():
            await message.answer("Время ввода истекло. Снова отправьте /apikey.")
            return
        try:
            with db() as con:
                con.execute("BEGIN IMMEDIATE")
                key_id = store_key(con, {"provider":pending[1], "confirmed_base":pending[2], "key":message.text.strip()})
        except (ValueError, sqlite3.IntegrityError):
            await message.answer("Ключ не сохранён. Проверьте формат, адрес провайдера и наличие дубликата.")
            return
        try:
            async with asyncio.timeout(28):
                await check_key(key_id)
        except TimeoutError:
            pass
        with db() as con:
            row = con.execute("SELECT state,catalog FROM credential WHERE id=?", (key_id,)).fetchone()
            configured = dict(con.execute("SELECT api_id,tier FROM route WHERE provider=?", (pending[1],)))
        if not row or row["state"] != "valid":
            await message.answer(f"Ключ сохранён (ID {key_id}). Каталог не подтверждён. Проверьте ключ через /admin.")
            return
        models = sorted(json.loads(row["catalog"]), key=lambda x: (not x.endswith(":free"), x))
        if not models:
            await message.answer(f"Ключ проверен (ID {key_id}). Провайдер вернул пустой каталог.")
            return
        free = [model for model in models if configured.get(model) == "free" or (
            model not in configured and pending[1:3] == ("openrouter", "https://openrouter.ai/api/v1")
            and model.endswith(":free")
        )]
        if len(free) == 1:
            await enable(message, key_id, free[0])
            return
        choices[uid] = (key_id, models, now()+600)
        await message.answer(
            f"Ключ проверен (ID {key_id}). В каталоге {len(models)} моделей. "
            "Выберите бесплатную модель. Для другого ID с гарантией отсутствия списаний используйте "
            f"/model_free {key_id} API_ID.",
            reply_markup=model_page(key_id, models, 0),
        )

    def model_page(key_id, models, offset):
        rows = [(cb(label[:60], f"key_model:{key_id}:{i}"),)
                for i,label in enumerate(models[offset:offset+12], start=offset)]
        navigation = []
        if offset:
            navigation.append(cb("Назад", f"key_page:{key_id}:{offset-12}"))
        if offset+12 < len(models):
            navigation.append(cb("Далее", f"key_page:{key_id}:{offset+12}"))
        if navigation:
            rows.append(tuple(navigation))
        return keyboard(*rows)

    @dp.callback_query(F.data.regexp(r"^oc:key_page:\d+:\d+$"))
    async def page(q):
        await q.answer()
        if not private(q):
            return
        _, _, key_id, offset = q.data.split(":")
        key_id, offset = int(key_id), int(offset)
        choice = choices.get(q.from_user.id)
        if not choice or choice[0] != key_id or choice[2] < now() or offset >= len(choice[1]):
            await q.message.answer("Список устарел. Используйте /model_free с номером ключа и API ID.")
            return
        await q.message.edit_reply_markup(reply_markup=model_page(key_id, choice[1], offset))

    async def enable(message, key_id, model_id, confirmed=False):
        try:
            with db() as con:
                con.execute("BEGIN IMMEDIATE")
                activate(con, key_id, model_id, confirmed)
        except (ValueError, sqlite3.IntegrityError) as exc:
            await message.answer(str(exc) if isinstance(exc,ValueError) and str(exc) else "Не удалось настроить модель.")
            return
        await message.answer(f"Модель включена: {model_id}")

    @dp.callback_query(F.data.regexp(r"^oc:key_model:\d+:\d+$"))
    async def choose(q):
        await q.answer()
        if not private(q):
            return
        _, _, key_id, index = q.data.split(":")
        key_id, index = int(key_id), int(index)
        choice = choices.get(q.from_user.id)
        if not choice or choice[0] != key_id or choice[2] < now() or index >= len(choice[1]):
            await q.message.answer("Список устарел. Используйте /model_free с номером ключа и API ID.")
            return
        await enable(q.message, key_id, choice[1][index])

    @dp.message(Command("model_free"), F.chat.type == "private")
    async def confirm(message, command):
        if not private(message):
            return
        raw = (command.args or "").split(maxsplit=1)
        if len(raw) != 2 or not raw[0].isascii() or not raw[0].isdigit() or len(raw[0])>15:
            await message.answer("Формат: /model_free ID_ключа API_ID. Используйте только если провайдер гарантирует отсутствие списаний.")
            return
        await enable(message, int(raw[0]), raw[1], confirmed=True)
