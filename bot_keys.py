import asyncio
import hashlib
import json
import sqlite3
import secrets

from aiogram import F
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import ForceReply

from admin_web import save_route, store_key
from catalog import check_key
from db import db
from providers import base_url
from security import CIPHER, now


class FreeConfirmationRequired(ValueError):
    pass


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
            raise FreeConfirmationRequired()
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
    confirmations = {}

    async def providers_menu(message):
        with db() as con:
            providers = con.execute("SELECT id,name FROM provider WHERE base!='' OR id='relay' ORDER BY name").fetchall()
        rows = [(cb(p["name"][:60], "key_to:" + p["id"]),) for p in providers if len(p["id"]) <= 45]
        rows.append((cb("Уже добавленные ключи", "key_saved"),))
        await message.answer("Где вы получили API-ключ?", reply_markup=keyboard(*rows))

    @dp.callback_query(F.data == "oc:key_add")
    async def add_button(q):
        await q.answer()
        if private(q):
            if CIPHER:
                await providers_menu(q.message)
            else:
                await q.message.answer("Добавьте ENCRYPTION_KEY в настройках Bothost и перезапустите бота.")

    @dp.callback_query(F.data == "oc:key_saved")
    async def saved_button(q):
        await q.answer()
        if not private(q):
            return
        with db() as con:
            keys = con.execute("""SELECT k.id,k.suffix,p.name FROM credential k JOIN provider p ON p.id=k.provider
                                 ORDER BY k.id DESC LIMIT 50""").fetchall()
        if not keys:
            await q.message.answer("Ключей пока нет.", reply_markup=keyboard((cb("Подключить ключ", "key_add"),)))
            return
        await q.message.answer("Для какого ключа показать модели?", reply_markup=keyboard(*[
            (cb(f"{k['name'][:40]} · ••••{k['suffix']}", f"key_reopen:{k['id']}"),) for k in keys
        ]))

    @dp.callback_query(F.data.regexp(r"^oc:key_reopen:\d{1,18}$"))
    async def reopen(q):
        await q.answer()
        if private(q):
            confirmations.pop(q.from_user.id, None)
            await show_models(q.message, q.from_user.id, int(q.data.rsplit(":",1)[1]), recheck=True)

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
        if not arg:
            await providers_menu(message)
            return
        await prompt(message, message.from_user.id, arg[0])

    async def prompt(message, uid, pid):
        with db() as con:
            p = con.execute("SELECT base FROM provider WHERE id=?", (pid,)).fetchone()
        try:
            host = base_url(p["base"]) if p and p["base"] else None
        except ValueError:
            host = None
        if p and not host and pid == "relay":
            sent = await message.answer(
                "Скопируйте адрес API (Base URL) из кабинета Codex Relay и отправьте ответом на это сообщение. "
                "На этом шаге нужен только HTTPS-адрес.",
                reply_markup=ForceReply(input_field_placeholder="HTTPS-адрес API"),
            )
            prompts[uid] = (sent.message_id, pid, None, now()+300)
            return
        if not host:
            await message.answer("Для этого провайдера сначала нужно настроить адрес API в /admin.")
            return
        sent = await message.answer(
            f"Ответьте на это сообщение только ключом. Адрес проверки — {host}. "
            "Единственная модель с подтверждённым бесплатным маршрутом включится автоматически. "
            "Ключ будет зашифрован. Telegram хранит переписку с ботами без сквозного шифрования.",
            reply_markup=ForceReply(input_field_placeholder="API-ключ"),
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
        if pending[2] is None:
            try:
                host = base_url(message.text.strip())
                if host.endswith(("/chat/completions", "/responses", "/models")):
                    raise ValueError()
            except ValueError:
                await message.answer("Нужен базовый HTTPS-адрес из кабинета. Например, если адрес запроса оканчивается на /chat/completions, скопируйте часть до этого пути.")
                await prompt(message, uid, pending[1])
                return
            with db() as con:
                con.execute("UPDATE provider SET base=?,list_path='models' WHERE id=? AND base=''", (host,pending[1]))
            await prompt(message, uid, pending[1])
            return
        try:
            with db() as con:
                con.execute("BEGIN IMMEDIATE")
                key_id = store_key(con, {"provider":pending[1], "confirmed_base":pending[2], "key":message.text.strip()})
        except (ValueError, sqlite3.IntegrityError):
            await message.answer("Ключ не сохранён. Проверьте формат, адрес провайдера и наличие дубликата.")
            return
        await show_models(message, uid, key_id, recheck=True, auto=True)

    async def show_models(message, uid, key_id, recheck=False, auto=False):
        if recheck:
            try:
                async with asyncio.timeout(28):
                    await check_key(key_id)
            except TimeoutError:
                pass
        with db() as con:
            row = con.execute("""SELECT k.state,k.catalog,k.checked,p.id,p.base FROM credential k
                                 JOIN provider p ON p.id=k.provider WHERE k.id=?""", (key_id,)).fetchone()
            configured = dict(con.execute("SELECT api_id,tier FROM route WHERE provider=?", (row["id"],))) if row else {}
        if not row or row["state"] != "valid" or row["checked"] < now()-86400:
            reason = "Провайдер отклонил ключ." if row and row["state"] == "invalid" else "Провайдер не подтвердил список моделей."
            await message.answer(reason, reply_markup=keyboard(
                (cb("Проверить ещё раз", f"key_reopen:{key_id}"),),
                (cb("Подключить другой ключ", "key_add"),),
            ))
            return
        models = sorted(json.loads(row["catalog"]), key=lambda x: (not x.endswith(":free"), x))
        if row["id"] == "openai":
            models = [model for model in models if not model.startswith(
                ("gpt-image-", "gpt-audio", "gpt-realtime", "text-embedding-", "dall-e-", "whisper-", "tts-", "omni-moderation")
            )]
        if not models:
            await message.answer("Ключ проверен. В каталоге нет моделей для текстового чата.")
            return
        free = [model for model in models if configured.get(model) == "free" or (
            model not in configured and row["id"] == "openrouter" and row["base"] == "https://openrouter.ai/api/v1"
            and model.endswith(":free")
        )]
        if auto and len(free) == 1:
            await enable(message, key_id, free[0])
            return
        choices[uid] = (key_id, models, now()+600)
        await message.answer("Ключ проверен. Нажмите на модель, которую хотите подключить.",
                             reply_markup=model_page(key_id, models, 0))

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
            await q.message.answer("Список устарел.", reply_markup=keyboard((cb("Открыть список снова", f"key_reopen:{key_id}"),)))
            return
        await q.message.edit_reply_markup(reply_markup=model_page(key_id, choice[1], offset))

    async def enable(message, key_id, model_id, confirmed=False, uid=None):
        try:
            with db() as con:
                con.execute("BEGIN IMMEDIATE")
                activate(con, key_id, model_id, confirmed)
        except FreeConfirmationRequired:
            if uid is None:
                await message.answer("Для этой модели бесплатное использование ещё не подтверждено.")
                return
            token = secrets.token_urlsafe(12)
            confirmations[uid] = (token, key_id, model_id, now()+300)
            await message.answer(
                f"Модель: {model_id}\nПровайдер может брать плату. Нажмите «Да, списаний нет» только если вы проверили, "
                "что для этого ключа провайдер не списывает деньги за запросы к модели.",
                reply_markup=keyboard((cb("Да, списаний нет", "key_confirm:"+token),),
                                       (cb("Назад к моделям", f"key_reopen:{key_id}"),)),
            )
            return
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
            await q.message.answer("Список устарел.", reply_markup=keyboard((cb("Открыть список снова", f"key_reopen:{key_id}"),)))
            return
        await enable(q.message, key_id, choice[1][index], uid=q.from_user.id)

    @dp.callback_query(F.data.startswith("oc:key_confirm:"))
    async def confirm_button(q):
        await q.answer()
        if not private(q):
            return
        uid = q.from_user.id
        pending = confirmations.get(uid)
        if not pending or pending[0] != q.data.removeprefix("oc:key_confirm:") or pending[3] < now():
            await q.message.answer("Подтверждение устарело. Выберите модель снова.",
                                   reply_markup=keyboard((cb("Мои ключи", "key_saved"),)))
            return
        confirmations.pop(uid)
        await enable(q.message, pending[1], pending[2], confirmed=True)

    @dp.message(Command("model_free"), F.chat.type == "private")
    async def confirm(message, command):
        if not private(message):
            return
        raw = (command.args or "").split(maxsplit=1)
        if len(raw) != 2 or not raw[0].isascii() or not raw[0].isdigit() or len(raw[0])>15:
            await message.answer("Формат: /model_free ID_ключа API_ID. Используйте только если провайдер гарантирует отсутствие списаний.")
            return
        await enable(message, int(raw[0]), raw[1], confirmed=True)
