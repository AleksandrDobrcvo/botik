import asyncio
import logging
import html
import os
import time
import aiosqlite
from dataclasses import dataclass
from typing import Optional
from collections import defaultdict, deque

from aiogram import Bot, Dispatcher, F  # pyright: ignore[reportMissingImports]
from aiogram.enums import ParseMode  # pyright: ignore[reportMissingImports]
from aiogram.filters import CommandStart, Command  # pyright: ignore[reportMissingImports]
from aiogram.client.default import DefaultBotProperties  # pyright: ignore[reportMissingImports]
from aiogram.types import (
    Message,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
    LinkPreviewOptions,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ChatMemberMember,
    ChatMemberAdministrator,
    ChatMemberOwner,
    InputMediaPhoto,
)  # pyright: ignore[reportMissingImports]
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError  # pyright: ignore[reportMissingImports]
from aiogram.dispatcher.middlewares.base import BaseMiddleware  # pyright: ignore[reportMissingImports]
from dotenv import load_dotenv  # pyright: ignore[reportMissingImports]

# Anti-spam protection
_user_requests = defaultdict(deque)  # user_id -> deque of timestamps
_user_limits = defaultdict(int)  # user_id -> current limit
MAX_REQUESTS_PER_MINUTE = 30  # Максимум запросов в минуту
MAX_REQUESTS_PER_SECOND = 5   # Максимум запросов в секунду
SPAM_COOLDOWN = 60  # Время блокировки в секундах

# Performance optimization
_response_cache = {}  # Кэш для быстрых ответов
_cache_ttl = 2  # Быстрый кеш - только для критических запросов

# Update notifications system
_update_notifications = {}  # user_id -> last_update_seen

# Review system
_review_states = {}  # user_id -> withdrawal_id
_rejection_reason_wait = {}  # admin_id -> withdrawal_id

from db import (
    DB_PATH,
    add_lottery_participant,
    create_ticket_lottery,
    get_all_lotteries,
    get_waiting_lottery,
    init_db,
    update_lottery_status,
    update_lottery_post_id,
    upsert_user,
    get_user,
    get_total_users,
    get_total_banned,
    get_total_with_referrer,
    get_first_join_date,
    get_daily_joins,
    touch_user,
    get_last_bonus_at,
    set_last_bonus_now,
    add_balance_cents,
    set_balance_cents,
    set_ban,
    get_all_user_ids,
    set_referrer_if_empty,
    get_ref_bonus_cents,
    set_ref_bonus_cents,
    get_referral_count,
    has_referral_award,
    save_referral_award,
    award_referrer_on_subscription,
    revoke_referrer_on_unsubscribe,
    get_top_referrals,
    get_top_balances,
    get_bonus_range_cents,
    set_bonus_range_cents,
    get_bonus_cooldown_minutes,
    set_bonus_cooldown_minutes,
    create_support_session,
    find_open_session,
    assign_session,
    close_session,
    bump_user_message,
    bump_admin_message,
    get_session,
    get_all_support_sessions,
    get_support_open_count,
    get_support_assigned_count,
    get_pending_withdrawals,
    get_withdrawals_by_status,
    update_withdraw_review,
    get_user_withdraw_stats,
    add_gems,
    create_topup,
    get_topup,
    set_topup_status,
    get_gem_price_cents,
    set_gem_price_cents,
    get_bank_requisites,
    set_bank_requisites,
    get_gems,
    create_withdraw,
    get_withdraw,
    get_withdraw_fee_percent,
    set_withdraw_fee_percent,
    set_withdraw_channel_id,
    get_withdraw_channel_id,
    set_withdraw_success_channel_id,
    get_withdraw_success_channel_id,
    set_withdraw_status,
    cancel_withdraw,
    get_user_pending_withdrawals,
    get_user_withdrawal_history,
    get_active_lottery,
    get_lottery,
    create_lottery,
    deactivate_lottery,
    delete_lottery,
    get_user_ticket_count,
    add_ticket,
    get_total_tickets,
    get_total_participants,
    pick_random_winner,
    pick_multiple_winners,
    delete_user_full,
    create_join_task,
    get_active_tasks,
    get_task_by_id,
    mark_task_done,
    is_task_done,
    deactivate_all_tasks,
    activate_last_task,
    get_tasks_count,
    get_all_tasks,
    get_feature_flag,
    set_feature_flag,
    create_event,
    get_active_event,
    get_all_events,
    activate_event,
    deactivate_event,
    delete_event,
    delete_case,
    list_mandatory_channels,
    add_mandatory_channel,
    delete_mandatory_channel,
    get_online_users,
    log_action,
    get_recent_actions,
    create_crypto_invoice,
    set_crypto_invoice_status,
    get_crypto_invoice,
    get_payments_log_channel_id,
    set_payments_log_channel_id,
    get_recent_crypto_invoices,
    get_recent_topups,
    get_recent_withdrawals,
    get_template_services_text,
    set_template_services_text,
    get_success_feed_cta_link,
    set_success_feed_cta_link,
    get_setting,
    set_setting,
    get_item_qty,
    add_item,
    craft_make_key,
    get_active_cases,
    get_all_cases,
    get_case_count,
    seed_default_cases,
    set_case_active,
    activate_all_cases,
    deactivate_all_cases,
    get_case_rewards,
    save_case_open,
    get_case_rtp_percent,
    get_case_min_pct,
    get_case_max_pct,
    get_case_pool_percent,
    set_case_pool_cents,
    get_case_pool_cents,
    get_case_jackpot_chance_pct,
    get_case_jackpot_multiplier,
)
from datetime import datetime, timezone, timedelta
import random
import re
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

# Admin IDs can be configured via env ADMIN_IDS=123,456


def log_message_event(message: Message) -> None:
    try:
        u = message.from_user
        logging.info(
            "[MSG] uid=%s username=%s chat=%s text=%r",
            getattr(u, "id", None), getattr(u, "username", None),
            getattr(message.chat, "id", None), getattr(message, "text", None),
        )
    except Exception:
        pass


def log_callback_event(callback: CallbackQuery) -> None:
    try:
        u = callback.from_user
        chat_id = callback.message.chat.id if callback.message else None
        logging.info(
            "[CB] uid=%s username=%s chat=%s data=%r",
            getattr(u, "id", None), getattr(u, "username", None), chat_id, getattr(callback, "data", None),
        )
    except Exception:
        pass

class LoggingMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):  # type: ignore[override]
        try:
            if isinstance(event, Message):
                u = event.from_user
                logging.info(
                    "[MSG] uid=%s username=%s chat=%s text=%r",
                    getattr(u, "id", None), getattr(u, "username", None),
                    getattr(event.chat, "id", None), getattr(event, "text", None),
                )
                try:
                    await log_action(getattr(u, "id", None), "message", (event.text or "")[:512])
                except Exception:
                    pass
                try:
                    if u and getattr(u, "id", None):
                        await touch_user(u.id)
                except Exception:
                    pass
            elif isinstance(event, CallbackQuery):
                u = event.from_user
                logging.info(
                    "[CB] uid=%s username=%s chat=%s data=%r",
                    getattr(u, "id", None), getattr(u, "username", None),
                    getattr(event.message.chat if event.message else None, "id", None),
                    getattr(event, "data", None),
                )
                try:
                    await log_action(getattr(u, "id", None), "callback", (event.data or "")[:512])
                except Exception:
                    pass
                try:
                    if u and getattr(u, "id", None):
                        await touch_user(u.id)
                except Exception:
                    pass
        except Exception:
            # Never break flow because of logging
            pass
        return await handler(event, data)


class AntiSpamMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        # Упрощенная проверка - только для callback'ов (кнопки)
        if hasattr(event, 'data'):  # Это callback query
            user_id = getattr(event.from_user, 'id', None) if event.from_user else None
            if user_id and is_user_spam_blocked(user_id):
                return  # Игнорируем заблокированных
        
        return await handler(event, data)

@dataclass
class Settings:
    bot_token: str


def load_settings() -> Settings:
    # Load from .env if present
    load_dotenv()
    token = os.getenv("BOT_TOKEN")
    # Fallback to provided token to make it work out-of-the-box
    if not token:
        token = "7444690033:AAEnkGUsdTaUYy1D11JfGzxEH9C_n_5-ce0"
    return Settings(bot_token=token)


def _admin_ids() -> set[int]:
    raw = os.getenv("ADMIN_IDS", "").strip()
    ids: set[int] = set()
    print(f"[ADMIN_IDS] Переменная ADMIN_IDS: '{raw}'")
    
    if raw:
        for part in raw.split(','):
            part = part.strip()
            if not part:
                continue
            try:
                admin_id = int(part)
                ids.add(admin_id)
                print(f"[ADMIN_IDS] ✅ Добавлен админ: {admin_id}")
            except Exception as e:
                print(f"[ADMIN_IDS] ❌ Ошибка парсинга ID '{part}': {e}")
                pass
    else:
        print("[ADMIN_IDS] ⚠️  Переменная ADMIN_IDS пуста или не установлена")
    
    print(f"[ADMIN_IDS] Итого админов: {len(ids)}")
    return ids


def _is_admin(user_id: int | None) -> bool:
    return bool(user_id and user_id in _admin_ids())


def _dev_ids() -> set[int]:
    raw = os.getenv("DEV_IDS", "").strip()
    ids: set[int] = set()
    if raw:
        for part in raw.split(','):
            part = part.strip()
            if not part:
                continue
            try:
                ids.add(int(part))
            except Exception:
                pass
    return ids


def _is_dev(user_id: int | None) -> bool:
    return bool(user_id and user_id in _dev_ids())


def build_main_menu(is_admin: bool = False, has_active_event: bool = False) -> ReplyKeyboardMarkup:
    keyboard = [
        [
            KeyboardButton(text="Заработать ⭐️"),
        ],
        [
            KeyboardButton(text="Розыгрыши 🎟️"),
            KeyboardButton(text="Кейсы 🎁"),
        ],
    ]
    
    # Add event button if there's an active event
    if has_active_event:
        keyboard.append([KeyboardButton(text="🎉 Событие")])
    
    keyboard.extend([
        [
            KeyboardButton(text="Топ 🏆"),
            KeyboardButton(text="Профиль 👤"),
        ],
    ])
    
    # Add support and admin buttons (hide services button for now)
    last_row = [KeyboardButton(text="Поддержка🧑🏼‍🔧")]
    if is_admin:
        last_row.insert(0, KeyboardButton(text="Админка 🔐"))
    keyboard.append(last_row)
    
    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True,
        input_field_placeholder="Выбери действие…",
        is_persistent=True,
    )


def build_admin_menu() -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="👁 Профиль"), KeyboardButton(text="📣 Рассылка")],
        [KeyboardButton(text="📞 Диалоги поддержки"), KeyboardButton(text="💸 Управление пополнениями")],
        [KeyboardButton(text="💳 Управление балансами"), KeyboardButton(text="🎯 Реф. бонус")],
        [KeyboardButton(text="🎰 Диапазон бонуса")],
        [KeyboardButton(text="⏱ КД бонуса (мин)")],
        [KeyboardButton(text="🎁 Кейсы — шансы"), KeyboardButton(text="🎁 Кейсы — управление")],
        [KeyboardButton(text="🔗 Обязательные каналы")],
        [KeyboardButton(text="💎 Реквизиты"), KeyboardButton(text="💎 Цена 1💎")],
        [KeyboardButton(text="🔑 Крафт — настройки")],
        [KeyboardButton(text="⚙️ Вывод — комиссия"), KeyboardButton(text="⚙️ Вывод — канал")],
        [KeyboardButton(text="⚙️ Вывод — канал успешных")],
        [KeyboardButton(text="🧪 Тест — канал заявок"), KeyboardButton(text="🧪 Тест — канал успешных")],
        [KeyboardButton(text="💳 Лог пополнений — канал")],
        [KeyboardButton(text="📈 Полная статистика"), KeyboardButton(text="🧾 Логи действий")],
        [KeyboardButton(text="📚 Создать задание"), KeyboardButton(text="📚 Управление заданиями")],
        [KeyboardButton(text="🚫 Бан"), KeyboardButton(text="✅ Разбан")],
                [KeyboardButton(text="🎮 Игра в канале на приз"), KeyboardButton(text="🎮 Управление играми")],
        [KeyboardButton(text="🎟️ Создать розыгрыш"), KeyboardButton(text="🎛 Управление розыгрышем")],
        [KeyboardButton(text="🎉 События"), KeyboardButton(text="📊 Статистика")],
        [KeyboardButton(text="📢 Уведомление об обновлениях")],
        [KeyboardButton(text="🗑 Удалить пользователя")],
    ]
    # Developer-only toggles
    rows.insert(0, [KeyboardButton(text="🧩 Фичи")])
    rows.append([KeyboardButton(text="⬅️ Назад")])
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        input_field_placeholder="Админка: выбери действие…",
        is_persistent=True,
    )


def build_balance_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="💰 Пополнить"), KeyboardButton(text="➕ Выдать")],
            [KeyboardButton(text="➖ Забрать"), KeyboardButton(text="💎 Выдать")],
            [KeyboardButton(text="💎 Забрать")],
            [KeyboardButton(text="⬅️ Назад")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Выбор действия…",
        is_persistent=True,
    )


def build_profile_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🛒 Магазин"), KeyboardButton(text="Вывести звезды 🎁")],
            [KeyboardButton(text="📋 История заявок")],
            [KeyboardButton(text="⬅️ Назад")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Профиль: выбери действие…",
        is_persistent=True,
    )


def build_earn_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Бонус 💰"), KeyboardButton(text="Задания 📚")],
            [KeyboardButton(text="⬅️ Назад")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Заработок: выбери действие…",
        is_persistent=True,
    )


def build_back_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="⬅️ Назад")]],
        resize_keyboard=True,
        input_field_placeholder="Нажмите ← Назад",
        is_persistent=True,
    )


async def build_welcome_text(first_name: str | None) -> str:
    safe_name = html.escape(first_name or "дружок")
    
    # Check for active events
    active_event = await get_active_event()
    event_text = ""
    
    if active_event:
        event_text = f"\n🎉 <b>АКТИВНОЕ СОБЫТИЕ: {active_event['title']}</b>\n"
        if active_event.get('description'):
            event_text += f"📝 {active_event['description']}\n"
        
        # Show bonuses
        bonuses = []
        if active_event.get('topup_bonus_percent', 0) > 0:
            bonuses.append(f"💰 Пополнение: +{active_event['topup_bonus_percent']}%")
        if active_event.get('referral_bonus_cents', 0) > 0:
            bonuses.append(f"👥 Реферал: +{(active_event['referral_bonus_cents']/100):.2f}⭐️")
        if active_event.get('gem_bonus', 0) > 0:
            bonuses.append(f"💎 Кристаллы: +{active_event['gem_bonus']}")
        
        if bonuses:
            event_text += "🎁 <b>Бонусы:</b> " + " | ".join(bonuses) + "\n"
        
        event_text += "⚡ <b>Успей принять участие!</b>\n"
    
    return (
        f"<b>🌟 Добро пожаловать в Get Stars!</b>\n\n"
        f"<b>Привет, {safe_name}! 👋</b>\n\n"
        f"<b>🎯 Что ты можешь здесь:</b>\n"
        f"• <b>Зарабатывать ⭐️</b> за активность и задания\n"
        f"• <b>Получать ежедневные бонусы 💎</b> и кристаллы\n"
        f"• <b>Открывать кейсы 🎁</b> с крутыми призами\n"
        f"• <b>Смотреть топ участников 🏆</b> и соревноваться\n"
        f"• <b>Управлять профилем 👤</b> и выводить звезды\n"
        f"• <b>Получать поддержку 🧑🏼‍🔧</b> 24/7\n"
        f"{event_text}\n"
        f"<b>🚀 Выбирай действие на кнопках ниже и начинай зарабатывать прямо сейчас!</b>\n\n"
        f"<b>💡 Совет:</b> Приглашай друзей и получай бонусы за каждого!"
    )


async def on_menu(message: Message) -> None:
    is_admin = _is_admin(message.from_user.id if message.from_user else None)
    
    # Check for active events
    active_event = await get_active_event()
    menu_text = (
        "<b>🚀 Добро пожаловать!</b>\n"
        "Выбирай раздел ниже — прокачай профиль, открой кейсы, забери бонус и участвуй в активности!"
    )
    
    if active_event:
        menu_text += f"\n🎉 <b>АКТИВНОЕ СОБЫТИЕ: {active_event['title']}</b>\n"
        if active_event.get('description'):
            menu_text += f"📝 {active_event['description']}\n"
        
        # Show bonuses
        bonuses = []
        if active_event.get('topup_bonus_percent', 0) > 0:
            bonuses.append(f"💰 Пополнение: +{active_event['topup_bonus_percent']}%")
        if active_event.get('referral_bonus_cents', 0) > 0:
            bonuses.append(f"👥 Реферал: +{(active_event['referral_bonus_cents']/100):.2f}⭐️")
        if active_event.get('gem_bonus', 0) > 0:
            bonuses.append(f"💎 Кристаллы: +{active_event['gem_bonus']}")
        
        if bonuses:
            menu_text += "🎁 <b>Бонусы:</b> " + " | ".join(bonuses) + "\n"
        
        menu_text += "⚡ <b>Успей принять участие!</b>\n"
    
    menu_text += "\n\n<b>Меню:</b> выбери, с чего начнём?"
    
    # Send with photo if active event has photo
    photo_id = active_event.get('photo_id') if active_event else None
    
    has_active_event = active_event is not None
    
    if photo_id:
        sent = await message.answer_photo(
            photo=photo_id,
            caption=menu_text,
            reply_markup=build_main_menu(is_admin=is_admin, has_active_event=has_active_event),
            link_preview_options=LinkPreviewOptions(is_disabled=True)
        )
    else:
        sent = await message.answer(
            menu_text,
            reply_markup=build_main_menu(is_admin=is_admin, has_active_event=has_active_event),
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )
    _remember_last(message.chat.id, sent.message_id)


async def _notify_admins_new_user(bot: Bot, user_id: int, username: str | None, first_name: str | None, last_name: str | None) -> None:
    total = await get_total_users()
    ref_info = await get_user(user_id)
    referrer_id = ref_info.get("referrer_id") if ref_info else None
    referrer = await get_user(int(referrer_id)) if referrer_id else None
    
    # User info
    uname = ("@" + username) if username else "—"
    fullname = (((first_name or "") + " " + (last_name or "")).strip())
    
    # Build modern notification
    text_lines = [
        "🎉 <b>Новый пользователь!</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"👤 <b>Имя:</b> {html.escape(fullname) if fullname else '—'}",
        f"🆔 <b>ID:</b> <code>{user_id}</code>",
        f"📱 <b>Username:</b> {uname}",
    ]
    
    # Referrer info with stats
    if referrer:
        ref_id = referrer.get('user_id')
        ref_username = referrer.get('username')
        ref_firstname = referrer.get('first_name') or ''
        ref_lastname = referrer.get('last_name') or ''
        ref_fullname = (ref_firstname + ' ' + ref_lastname).strip()
        
        # Referrer display name
        ref_display = []
        if ref_fullname:
            ref_display.append(html.escape(ref_fullname))
        if ref_username:
            ref_display.append(f"@{ref_username}")
        if not ref_display:
            ref_display.append(f"ID {ref_id}")
        ref_name = " · ".join(ref_display)
        
        # Get referrer stats
        ref_balance = int(referrer.get('balance') or 0)
        ref_gems = int(referrer.get('gems') or 0)
        ref_count = await get_referral_count(ref_id)
        
        text_lines.extend([
            "",
            "━━━━━━━━━━━━━━━━━━━━",
            "👥 <b>Пригласил:</b>",
            f"   {ref_name}",
            f"   🆔 <code>{ref_id}</code>",
            "",
            "📊 <b>Статистика реферера:</b>",
            f"   👥 Приглашено: <b>{ref_count}</b> чел.",
            f"   💰 Баланс: <b>{ref_balance/100:.2f}</b> ⭐ | <b>{ref_gems}</b> 💎",
        ])
    else:
        text_lines.extend([
            "",
            "━━━━━━━━━━━━━━━━━━━━",
            "👥 <b>Реферер:</b> Нет (прямая регистрация)",
        ])
    
    text_lines.extend([
        "",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📈 <b>Всего пользователей:</b> {total}",
    ])
    
    text = "\n".join(text_lines)

    # Send only to admins (no channel fallback) — ensure robust per-admin delivery
    admin_ids = _admin_ids()
    print(f"[NOTIFY] Отправка уведомления о новом пользователе {user_id} админам: {admin_ids}")
    
    success_count = 0
    for aid in admin_ids:
        try:
            await bot.send_message(aid, text, parse_mode=ParseMode.HTML)
            print(f"[NOTIFY] ✅ Уведомление отправлено админу {aid}")
            success_count += 1
            await asyncio.sleep(0.05)
        except Exception as e:
            print(f"[NOTIFY] ❌ Ошибка отправки админу {aid}: {e}")
            await asyncio.sleep(0.05)
            continue
    
    print(f"[NOTIFY] Отправлено {success_count} из {len(admin_ids)} уведомлений")


async def in_development(callback: CallbackQuery) -> None:
    try:
        await callback.answer("Функция еще в разработке", show_alert=False)
    except Exception:
        # Ignore if already answered
        pass
    try:
        await callback.message.edit_text(
            "<b>Эта функция еще в разработке. Следи за обновлениями ✨ Разраб: TG: @palmaron</b>",
            reply_markup=build_main_menu(),
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )
    except TelegramBadRequest as e:
        # If text is identical, just refresh the keyboard to avoid spam
        if "message is not modified" in str(e).lower():
            try:
                await callback.message.edit_reply_markup(reply_markup=build_main_menu())
            except Exception:
                pass
        else:
            raise
# Store last bot message id per chat to edit in place and avoid spam
_last_bot_message_id_by_chat: dict[int, int] = {}


def _remember_last(chat_id: int, message_id: int) -> None:
    _last_bot_message_id_by_chat[chat_id] = message_id


def _get_last(chat_id: int) -> int | None:
    return _last_bot_message_id_by_chat.get(chat_id)


async def handle_menu_text(message: Message) -> None:
    log_message_event(message)
    chat_id = message.chat.id
    text = (message.text or "").strip()
    
    # Проверяем, ожидает ли пользователь отзыв
    if message.from_user and message.from_user.id in _review_states:
        user_id = message.from_user.id
        wid = _review_states[user_id]
        review_text = text
        
        if not review_text.strip():
            await message.answer("Пожалуйста, напишите отзыв или нажмите 'Отказаться'.")
            return
        
        # Обновляем отзыв в базе данных
        try:
            await update_withdraw_review(wid, review_text)
        except Exception:
            pass
        
        # Убираем состояние ожидания
        del _review_states[user_id]
        
        # Отправляем подтверждение пользователю
        await message.answer(
            f"<b>✅ Отзыв принят!</b>\n\n"
            f"<b>Выплата #{wid}</b>\n"
            f"<b>Ваш отзыв:</b> {html.escape(review_text)}\n\n"
            f"Спасибо за отзыв! Он поможет другим пользователям."
        )
        
        # Обновляем сообщение в админ-канале
        try:
            # Find and update admin message
            admin_chat = await get_withdraw_channel_id()
            if admin_chat:
                # Try to find the admin message and update it
                pass  # This would require more complex message tracking
        except Exception:
            pass
        
        return
    
    # Проверяем, ожидает ли админ ввод причины отклонения
    if message.from_user and message.from_user.id in _rejection_reason_wait:
        admin_id = message.from_user.id
        wid = _rejection_reason_wait[admin_id]
        reason_text = text
        
        if not reason_text.strip():
            await message.answer("Пожалуйста, укажите причину отклонения.")
            return
        
        # Get withdrawal data
        data = await get_withdraw(wid)
        if not data or data.get('status') != 'pending':
            await message.answer("Заявка не найдена или уже обработана.")
            del _rejection_reason_wait[admin_id]
            return
        
        # Reject with custom reason
        await set_withdraw_status(wid, 'rejected', 
                               approver_id=admin_id,
                               rejection_reason=reason_text)
        
        # Refund reserved amount
        try:
            uid = int(data.get('user_id'))
            await add_balance_cents(uid, int(data.get('reserved_cents') or data.get('amount_cents') or 0))
        except Exception:
            pass
        
        # Remove waiting state
        del _rejection_reason_wait[admin_id]
        
        # Notify admin
        await message.answer(
            f"<b>✅ Заявка #{wid} отклонена</b>\n\n"
            f"<b>Причина:</b> {html.escape(reason_text)}\n\n"
            f"Пользователь уведомлен об отклонении."
        )
        
        # Notify user
        try:
            await message.bot.send_message(
                int(data.get('user_id')), 
                f"😔 <b>ЗАЯВКА НА ВЫВОД ОТКЛОНЕНА</b> 😔\n\n"
                f"🆔 <b>Номер заявки:</b> #{wid}\n"
                f"💰 <b>Сумма:</b> {int(data.get('amount_cents') or 0)/100:.2f} ⭐️\n"
                f"❌ <b>Причина отклонения:</b> <i>{html.escape(reason_text)}</i>\n"
                f"🕒 <b>Время отклонения:</b> {datetime.now().strftime('%d.%m.%Y в %H:%M')}\n\n"
                f"💡 <b>Что делать дальше?</b>\n"
                f"• Проверьте соответствие требованиям\n"
                f"• Попробуйте оформить заявку снова\n"
                f"• Обратитесь в поддержку за разъяснениями\n\n"
                f"🔄 <b>Средства возвращены на ваш баланс</b>"
            )
        except Exception:
            pass
        
        return

    # Check feature flags for responses
    
    # Touch activity timestamp (упрощенно)
    if message.from_user:
        try:
            await touch_user(message.from_user.id)
        except Exception:
            pass

    # If user was in Support draft mode but pressed any menu/admin button or command,
    # silently cancel the draft instead of sending that label to admins.
    try:
        if message.from_user and (message.from_user.id in _support_pending_by_user):  # pyright: ignore[reportUndefinedVariable]
            menu_like_texts = {
                "Заработать ⭐️", "Бонус 💰", "Топ 🏆", "Профиль 👤", "Магазин 🛒",
                "Розыгрыши 🎟️", "Задания 📚", "Поддержка🧑🏼‍🔧", "Вывести звезды 🎁",
                "Админка 🔐", "⬅️ Назад",
            }
            if text in menu_like_texts or text.startswith("/"):
                _support_pending_by_user.discard(message.from_user.id)  # pyright: ignore[reportUndefinedVariable]
                # do not return; let the normal routing below handle this button
    except Exception:
        pass

    # Subscription gate on any message-button use
    if await _check_subscriptions_and_reply(None, message):
        return
    # Handle gems-buy input if waiting for amount
    if await process_buy_input(message):
        return
    # Profile is a special view backed by DB
    if text == "Профиль 👤":
        if not await get_feature_flag("profile") and not _is_dev(message.from_user.id if message.from_user else None):
            await _edit_or_send(message, "<b>Функция временно отключена разработчиком.</b>")
            return
        await show_profile(message)  # pyright: ignore[reportUndefinedVariable]
        return
    if text == "🛒 Магазин":
        # Отображаем витрину магазина: покупка 💎
        price = await get_gem_price_cents()
        kb_inline = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💎 Купить 💎", callback_data="shop_buy_gems")],
            [InlineKeyboardButton(text="💰 Через CryptoBot", callback_data="shop_buy_crypto")],
            [InlineKeyboardButton(text="⬅️ В профиль", callback_data="shop_back_profile"), InlineKeyboardButton(text="🏠 В меню", callback_data="shop_back")],
        ])
        last_id = _get_last(message.chat.id)
        if last_id:
            try:
                await message.bot.delete_message(chat_id=message.chat.id, message_id=last_id)
            except Exception:
                pass
        sent = await message.answer(
            f"<b>Магазин 🛒</b>\n\n<b>Цена 1💎:</b> {price/100:.2f} ₽",
            reply_markup=kb_inline,
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )
        _remember_last(message.chat.id, sent.message_id)
        return
    if text == "Вывести звезды 🎁":
        if not await get_feature_flag("withdraw") and not _is_dev(message.from_user.id if message.from_user else None):
            await _edit_or_send(message, "<b>Функция временно отключена разработчиком.</b>")
            return
        # Открываем прежний быстрый флоу с пресетами и кнопками
        try:
            await _delete_user_message(message)
        except Exception:
            pass
        last_id = _get_last(message.chat.id)
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="15⭐️", callback_data="withdraw_fast:15"), InlineKeyboardButton(text="25⭐️", callback_data="withdraw_fast:25"), InlineKeyboardButton(text="50⭐️", callback_data="withdraw_fast:50")],
            [InlineKeyboardButton(text="❌ Отменить", callback_data="withdraw_cancel")],
        ])
        bal_user = await get_user(message.from_user.id if message.from_user else 0)
        bal = int((bal_user or {}).get("balance", 0))
        text_w = (
            "<b>Вывод звёзд 🎁</b>\n\n"
            f"<b>Ваш баланс:</b> {bal/100:.2f} ⭐️\n"
            "Выберите быстрый вывод или введите сумму в ответ."
        )
        sent = await message.answer(text_w, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
        _remember_last(message.chat.id, sent.message_id)
        return
    if _is_admin(message.from_user.id if message.from_user else None):
        print(f"[DEBUG] Пользователь {message.from_user.id if message.from_user else None} является админом")
        admin_buttons = {
            "👁 Профиль", "📣 Рассылка", "➕ Выдать", "➖ Забрать",
            "✅ Разбан", "🚫 Бан", "🎯 Реф. бонус", "💳 Управление балансами",
            "💰 Пополнить", "📊 Статистика", "🎟️ Создать розыгрыш", "🎛 Управление розыгрышем", "💎 Выдать", "💎 Забрать",
            "🗑 Удалить пользователя", "🎰 Диапазон бонуса", "⏱ КД бонуса (мин)", "📚 Создать задание", "📚 Управление заданиями", "🧩 Фичи",
            "💎 Реквизиты", "💎 Цена 1💎", "🎉 События", "🔗 Обязательные каналы",
            "🎁 Кейсы — шансы", "🎁 Кейсы — управление",
            "⚙️ Вывод — комиссия", "⚙️ Вывод — канал", "⚙️ Вывод — канал успешных",
            "🧪 Тест — канал заявок", "🧪 Тест — канал успешных",
            "💳 Лог пополнений — канал",
            "📈 Полная статистика", "🧾 Логи действий",
            "📞 Диалоги поддержки", "💸 Управление пополнениями",
            "🔑 Крафт — настройки",
            "🎮 Игра в канале на приз", "🎮 Управление играми",
            "⬅️ Назад", "Админка 🔐",
        }
        # Buttons should always override any pending input (cancel dialog state)
        if text in admin_buttons:
            print(f"[DEBUG] Кнопка '{text}' найдена в admin_buttons")
            _admin_clear_state(message.from_user.id if message.from_user else None)
            if text == "⬅️ Назад":
                # Check if there's an active event
                active_event = await get_active_event()
                has_active_event = active_event is not None
                
                await _edit_or_send_kb(
                    message,
                    "<b>🚀 Добро пожаловать!</b>\nВыбирай раздел ниже — прокачай профиль, открой кейсы, забери бонус и участвуй в активности!\n\n<b>Меню:</b> выбери, с чего начнём?",
                    build_main_menu(is_admin=True, has_active_event=has_active_event),
                )
                return
            if text == "Админка 🔐":
                await admin_panel(message)
                return
            print(f"[DEBUG] Вызываем admin_button_handler с текстом '{text}'")
            await admin_button_handler(message, text)
            return
        else:
            print(f"[DEBUG] Кнопка '{text}' НЕ найдена в admin_buttons")
            print(f"[DEBUG] Доступные кнопки: {list(admin_buttons)}")
        # If not a button and we are in a dialog state, treat input as data (e.g., ID, amount, text)
        if _admin_has_state(message.from_user.id if message.from_user else None):
            handled = await admin_flow_input(message)  # pyright: ignore[reportUndefinedVariable]
            if handled:
                return
        # Admin one-shot reply mode: requires pressing 'Ответить'
        sid = _support_admin_reply_wait.get(message.from_user.id)
        if sid:
            sess = await get_session(sid)
            
            # Проверка: диалог закрыт?
            if sess and sess.get('status') == 'closed':
                try:
                    await message.reply(
                        f"<b>❌ Диалог #{sid} уже закрыт</b>\n\n"
                        f"<i>Невозможно отправить сообщение в закрытый диалог.</i>"
                    )
                except Exception:
                    pass
                _support_admin_reply_wait.pop(message.from_user.id, None)
                return
            
            if sess and sess.get('status') in ('open','assigned'):
                try:
                    await bump_admin_message(sid)
                except Exception:
                    pass
                
                # Get user info for confirmation
                user_info = await get_user(sess['user_id'])
                u_display = user_info.get('first_name') or f"ID {sess['user_id']}"
                
                # Send message to user
                from datetime import datetime
                now = datetime.now()
                time_str = now.strftime("%H:%M:%S")
                
                delivery_status = "❌ не доставлено"
                try:
                    await message.bot.send_message(
                        sess['user_id'], 
                        f"<b>💬 Ответ поддержки ({time_str}):</b>\n\n{html.escape(message.text)}", 
                        reply_markup=_support_user_markup(sid)
                    )
                    delivery_status = "✅ доставлено"
                except Exception as e:
                    delivery_status = f"❌ ошибка: {e}"
                
                # Confirmation for admin - НЕ УДАЛЯЕМ сообщение!
                confirmation_text = (
                    f"<b>📤 Ваше сообщение отправлено</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"👤 <b>Получатель:</b> {html.escape(u_display)}\n"
                    f"🆔 <b>Диалог:</b> #{sid}\n"
                    f"⏰ <b>Время:</b> {time_str}\n"
                    f"📊 <b>Статус:</b> {delivery_status}\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📝 <b>Ваше сообщение:</b>\n"
                    f"<i>{html.escape(message.text[:150])}{('...' if len(message.text) > 150 else '')}</i>\n\n"
                    f"<i>Можете продолжить диалог или закрыть его</i>"
                )
                
                try:
                    await message.reply(
                        confirmation_text,
                        reply_markup=_support_admin_markup(sid)
                    )
                except Exception:
                    pass
                
                # consume one-shot
                _support_admin_reply_wait.pop(message.from_user.id, None)
                return
    if text == "Админка 🔐":
        await admin_panel(message)
        return

    # Placeholder responses for now
    responses = {
        "Заработать ⭐️": None,
        "Бонус  💰": None,
        "Топ 🏆": None,
        "Вывести звезды 🎁": "Эта функция еще в разработке. Следи за обновлениями ✨ Разраб: TG: @palmaron",
        "Поддержка🧑🏼‍🔧": None,
        "Поддержка🧑🏼‍🔧": "Эта функция еще в разработке. Следи за обновлениями ✨ Разраб: TG: @palmaron",
        "Розыгрыши 🎟️": None,
        "Задания 📚": None,
        "Купить 💎": None,
        "Магазин 🛒": None,
    }

    # Delete user's command message to avoid chat spam (но не во время админ-ввода)
    if not _admin_has_state(message.from_user.id if message.from_user else None):
        await _delete_user_message(message)
    # Feature gating: Bonus
    if text == "Бонус 💰":
        bonus_enabled = await get_feature_flag("bonus")
        is_dev = _is_dev(message.from_user.id if message.from_user else None)
        logging.info(f"Bonus check: enabled={bonus_enabled}, is_dev={is_dev}, user_id={message.from_user.id if message.from_user else None}")
        if not bonus_enabled and not is_dev:
            await _edit_or_send(message, "<b>Функция временно отключена разработчиком.</b>")
            return
        await handle_bonus(message)
        return
    # Раздел «Заработать»: показываем меню с реф. ссылкой и кнопками
    if text == "Заработать ⭐️":
        # Отобразим старый earn-блок (реф. ссылка)
        await handle_earn(message)
        # Сразу подменим клавиатуру на меню заработка (Бонус/Задания/Назад)
        try:
            sent = await message.answer("Выберите действие ниже:", reply_markup=build_earn_menu(), link_preview_options=LinkPreviewOptions(is_disabled=True))
            _remember_last(message.chat.id, sent.message_id)
        except Exception:
            pass
        return
    if text == "Задания 📚":
        if not await get_feature_flag("tasks") and not _is_dev(message.from_user.id if message.from_user else None):
            await _edit_or_send(message, "<b>Функция временно отключена разработчиком.</b>")
            return
        await show_tasks(message)
        return
    if text == "Топ 🏆":
        if not await get_feature_flag("top") and not _is_dev(message.from_user.id if message.from_user else None):
            await _edit_or_send(message, "<b>Функция временно отключена разработчиком.</b>")
            return
        await handle_top(message)
        return
    if text == "Поддержка🧑🏼‍🔧":
        if not await get_feature_flag("support") and not _is_dev(message.from_user.id if message.from_user else None):
            await _edit_or_send(message, "<b>Функция временно отключена разработчиком.</b>")
            return
        await support_start(message)
        return
    if text == "Розыгрыши 🎟️":
        if not await get_feature_flag("lottery") and not _is_dev(message.from_user.id if message.from_user else None):
            await _edit_or_send(message, "<b>Функция временно отключена разработчиком.</b>")
            return
        await show_lottery(message)
        return
    if text == "Крафт 🔑":
        await show_craft_menu(message)
        return
    if text == "Кейсы 🎁":
        if not await get_feature_flag("cases") and not _is_dev(message.from_user.id if message.from_user else None):
            await _edit_or_send(message, "<b>Функция временно отключена разработчиком.</b>")
            return
        await show_cases(message)
        return
    if text == "⬅️ Назад":
        is_admin = _is_admin(message.from_user.id if message.from_user else None)
        active_event = await get_active_event()
        has_active_event = active_event is not None
        await _edit_or_send_kb(
            message,
            "<b>🚀 Добро пожаловать!</b>\nВыбирай раздел ниже — прокачай профиль, открой кейсы, забери бонус и участвуй в активности!\n\n<b>Меню:</b> выбери, с чего начнём?",
            build_main_menu(is_admin=is_admin, has_active_event=has_active_event)
        )
        return
    if text == "🎉 Событие":
        await show_active_event(message)
        return
    if text == "Мои услуги ⚙️":
        # Рекламный блок автора
        ad_text = (
            "<b>⚙️ Разработка Telegram-ботов</b>\n\n"
            "— Боты под ключ: платежи, интеграции, админки\n"
            "— Автоматизация продаж, CRM, WebApp\n"
            "— Поддержка и развитие проектов\n\n"
            "Связаться с разработчиком: <b>@palmaron</b>"
        )
        await _edit_or_send(message, ad_text)
        return

    # Handle support draft message: if user is in pending set, treat this text as first message of ticket
    # Withdraw flow intercept
    if await process_withdraw_input(message):
        return
    if message.from_user and (message.from_user.id in _support_pending_by_user):  # pyright: ignore[reportUndefinedVariable]  # pyright: ignore[reportUndefinedVariable]
        # If user typed a command or pressed known menu texts while in draft — cancel instead of sending to admins
        if (message.text or '').startswith('/'):
            _support_pending_by_user.discard(message.from_user.id)  # pyright: ignore[reportUndefinedVariable]
            # route command normally
            return
        _support_pending_by_user.discard(message.from_user.id)  # pyright: ignore[reportUndefinedVariable]
        # Create session and notify admins with the content
        sid = await create_support_session(message.from_user.id)
        await bump_user_message(sid)
        
        # Get detailed user info
        user_info = await get_user(message.from_user.id)
        balance = user_info.get('balance', 0) if user_info else 0
        gems = user_info.get('gems', 0) if user_info else 0
        
        # Queue stats
        try:
            queue_open = await get_support_open_count()  # pyright: ignore[reportUndefinedVariable]
            queue_assigned = await get_support_assigned_count()  # pyright: ignore[reportUndefinedVariable]
        except Exception:
            queue_open = queue_assigned = 0
        
        # Create detailed notification with timestamp
        from datetime import datetime
        now = datetime.now()
        time_str = now.strftime("%H:%M:%S")
        
        alert = (
            f"<b>🆘 Новый запрос в поддержку #{sid}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"⏰ <b>Время:</b> {time_str}\n"
            f"👤 <b>Пользователь:</b> {html.escape(message.from_user.first_name or 'Без имени')}\n"
            f"🆔 <b>ID:</b> <code>{message.from_user.id}</code>\n"
            f"📱 <b>Username:</b> @{message.from_user.username or '—'}\n"
            f"💰 <b>Баланс:</b> {balance/100:.2f} ⭐ | {gems} 💎\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📝 <b>Сообщение:</b>\n"
            f"<code>{html.escape(message.text)}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 <b>Очередь:</b> {queue_open} открыто | {queue_assigned} взято\n\n"
            f"<i>Нажмите 'Ответить' чтобы взять тикет</i>"
        )
        for aid in _admin_ids():
            try:
                await message.bot.send_message(aid, alert, reply_markup=_support_admin_markup(sid))
            except Exception:
                pass
        # Replace draft message with confirmation (without cancel button)
        last_id = _get_last(message.chat.id)
        if last_id:
            try:
                await message.bot.edit_message_text(
                    chat_id=message.chat.id,
                    message_id=last_id,
                    text="<b>Спасибо!</b> Ваш запрос отправлен. Ожидайте ответа от администратора.",
                    link_preview_options=LinkPreviewOptions(is_disabled=True),
                )
            except Exception:
                pass
        else:
            await _edit_or_send(message, "<b>Спасибо!</b> Ваш запрос отправлен. Ожидайте ответа от администратора.")
        return

    # If user pressed 'Ответить' (one-shot), send this message to assigned admin
    sid_wait = _support_user_reply_wait.get(message.from_user.id)
    if sid_wait:
        sess = await get_session(sid_wait)
        
        # Проверка: диалог закрыт?
        if sess and sess.get('status') == 'closed':
            try:
                await message.reply(
                    f"<b>❌ Диалог #{sid_wait} уже закрыт</b>\n\n"
                    f"<i>Этот диалог завершён. Если у вас новый вопрос - нажмите кнопку \"Поддержка🧑🏼‍🔧\" в главном меню.</i>"
                )
            except Exception:
                pass
            _support_user_reply_wait.pop(message.from_user.id, None)
            return
        
        if sess and sess.get('admin_id') and sess.get('status') in ('open','assigned'):
            try:
                await bump_user_message(sess['id'])
            except Exception:
                pass
            
            # Send to admin
            from datetime import datetime
            now = datetime.now()
            time_str = now.strftime("%H:%M:%S")
            
            user_display = message.from_user.first_name or f"ID {message.from_user.id}"
            
            delivery_status = "❌ не доставлено"
            try:
                await message.bot.send_message(
                    sess['admin_id'], 
                    f"<b>💬 Сообщение от {html.escape(user_display)} ({time_str}):</b>\n\n{html.escape(message.text)}", 
                    reply_markup=_support_admin_markup(sess['id'])
                )
                delivery_status = "✅ доставлено"
            except Exception as e:
                delivery_status = f"❌ ошибка: {e}"
            
            # Confirmation for user - НЕ УДАЛЯЕМ сообщение!
            confirmation_text = (
                f"<b>📤 Ваше сообщение отправлено</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🆔 <b>Диалог:</b> #{sess['id']}\n"
                f"⏰ <b>Время:</b> {time_str}\n"
                f"📊 <b>Статус:</b> {delivery_status}\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"📝 <b>Ваше сообщение:</b>\n"
                f"<i>{html.escape(message.text[:150])}{('...' if len(message.text) > 150 else '')}</i>\n\n"
                f"<i>Ожидайте ответ от администратора</i>"
            )
            
            try:
                await message.reply(
                    confirmation_text,
                    reply_markup=_support_user_markup(sess['id'])
                )
            except Exception:
                pass
            
            _support_user_reply_wait.pop(message.from_user.id, None)
            return

    # Check feature flags for responses
    if text == "Вывести звезды 🎁":
        if not await get_feature_flag("withdraw") and not _is_dev(message.from_user.id if message.from_user else None):
            await _edit_or_send(message, "<b>Функция временно отключена разработчиком.</b>")
            return
        # Use inline flow from profile
        await _edit_or_send(message, "<b>Откройте профиль и нажмите 'Вывести звезды'.</b>")
        return
    
    if text == "📋 История заявок":
        await show_withdrawal_history(message)
        return

    new_text = responses.get(text)
    if not new_text:
        return  # ignore other messages

    last_id = _get_last(chat_id)
    if last_id:
        try:
            await message.bot.edit_message_text(
                chat_id=chat_id,
                message_id=last_id,
                text=new_text,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
            return
        except TelegramBadRequest as e:
            if "message to edit not found" not in str(e).lower():
                # Fall through to send new message if not found, else re-raise
                pass
            else:
                pass

    # If we couldn't edit (no last message, or edit failed), send a new one and remember it
    is_admin = _is_admin(message.from_user.id if message.from_user else None)
    sent = await message.answer(new_text, reply_markup=build_main_menu(is_admin=is_admin))
    _remember_last(chat_id, sent.message_id)


async def _edit_or_send_kb(message: Message, text: str, keyboard: ReplyKeyboardMarkup, inline_keyboard: InlineKeyboardMarkup = None) -> None:
    last_id = _get_last(message.chat.id)
    if last_id:
        try:
            await message.bot.delete_message(chat_id=message.chat.id, message_id=last_id)
        except Exception:
            pass
    try:
        # Send message with reply keyboard
        sent = await message.answer(text, reply_markup=keyboard)
        _remember_last(message.chat.id, sent.message_id)
        
        # If inline keyboard provided, edit the message to add inline buttons
        if inline_keyboard:
            try:
                await sent.edit_reply_markup(reply_markup=inline_keyboard)
            except Exception:
                pass
    except TelegramNetworkError:
        try:
            await asyncio.sleep(1)
            sent = await message.answer(text, reply_markup=keyboard)
            _remember_last(message.chat.id, sent.message_id)
            
            if inline_keyboard:
                try:
                    await sent.edit_reply_markup(reply_markup=inline_keyboard)
                except Exception:
                    pass
        except Exception:
            pass


def _fmt_money(cents: int) -> str:
    return f"{cents/100:.2f}"


def _fmt_dt(dt: datetime) -> str:
    return dt.strftime("%d.%m.%Y %H:%M")


def _fmt_money_trim(cents: int) -> str:
    # Up to 4 decimals, but remove trailing zeros and dot
    s = f"{cents/100:.4f}".rstrip('0').rstrip('.')
    return s if s else "0"


async def _delete_user_message(message: Message) -> None:
    try:
        await message.bot.delete_message(chat_id=message.chat.id, message_id=message.message_id)
    except Exception:
        pass


def _extract_forward_chat_id(message: Message) -> int | None:
    """Return chat id if message is forwarded from a channel/group.
    Supports aiogram v3 (forward_origin) and legacy (forward_from_chat).
    """
    try:
        # aiogram v3: message.forward_origin can be MessageOriginChannel with .chat.id
        fo = getattr(message, "forward_origin", None)
        if fo is not None:
            chat = getattr(fo, "chat", None)
            if chat is not None and getattr(chat, "id", None) is not None:
                return int(chat.id)
        # fallback (older APIs)
        fchat = getattr(message, "forward_from_chat", None)
        if fchat is not None and getattr(fchat, "id", None) is not None:
            return int(fchat.id)
    except Exception:
        return None
    return None


async def _resolve_chat_id_from_input(bot: Bot, raw: str) -> int:
    """Resolve channel/group id from @username, t.me/... link or numeric id string."""
    s = (raw or '').strip()
    # Numeric id
    try:
        return int(s)
    except Exception:
        pass
    # t.me link
    if 't.me/' in s:
        try:
            part = s.split('t.me/', 1)[1]
            part = part.strip().strip('/')
            # t.me/c/<internal_id>/<post>
            if part.startswith('c/'):
                seg = part.split('/')
                if len(seg) >= 2:
                    internal_id = int(seg[1])
                    return int(f"-100{internal_id}")
            # username path
            username = part.split('/', 1)[0]
            if username:
                chat = await bot.get_chat(username)
                return int(chat.id)
        except Exception:
            pass
    # @username
    if s.startswith('@'):
        chat = await bot.get_chat(s)
        return int(chat.id)
    # Fallback: try as chat link directly
    chat = await bot.get_chat(s)
    return int(chat.id)


async def _user_mention(user_id: int) -> str:
    """Return rich mention with deep link and @username if available."""
    try:
        data = await get_user(int(user_id))
    except Exception:
        data = None
    try:
        first = (data.get('first_name') if data else '') or ''
        last = (data.get('last_name') if data else '') or ''
        name = (first + ' ' + last).strip() or f"ID {int(user_id)}"
        name = html.escape(name)
        username = (data.get('username') if data else None) or ''
        at = (f"@{username}" if username else '')
        link = f"tg://user?id={int(user_id)}"
        return f"<a href=\"{link}\">{name}</a>" + (f" ({at})" if at else '')
    except Exception:
        return f"<a href=\"tg://user?id={int(user_id)}\">ID {int(user_id)}</a>"


async def _ensure_main_keyboard(message: Message) -> None:
    """Ensure reply keyboard is shown without leaving an extra message in chat."""
    try:
        is_admin = _is_admin(message.from_user.id if message.from_user else None)
        active_event = await get_active_event()
        has_active_event = active_event is not None
        kb = build_main_menu(is_admin=is_admin, has_active_event=has_active_event)
        # 1) Optional sticker (visual)
        if _kb_sticker_id and _kb_mode in {"both", "sticker"}:
            try:
                sent_st = await message.answer_sticker(_kb_sticker_id)
                if _kb_ephemeral:
                    async def _del_st():
                        try:
                            await asyncio.sleep(1.2)
                            await message.bot.delete_message(chat_id=message.chat.id, message_id=sent_st.message_id)
                        except Exception:
                            pass
                    asyncio.create_task(_del_st())
            except Exception:
                pass
        # 2) Reliable keyboard carrier (text message with keyboard)
        if _kb_mode in {"both", "text"} or not _kb_sticker_id:
            # Use zero-width space to be invisible; delete shortly after to avoid clutter
            sent = await message.answer("\u200B", reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
            if _kb_ephemeral:
                async def _del():
                    try:
                        await asyncio.sleep(1.2)
                        await message.bot.delete_message(chat_id=message.chat.id, message_id=sent.message_id)
                    except Exception:
                        pass
                asyncio.create_task(_del())
    except Exception:
        pass
async def handle_bonus(message: Message) -> None:
    u = message.from_user
    if not u:
        return

    # Ensure user exists before reading/updating bonus/balance
    await upsert_user(u.id, u.username, u.first_name, u.last_name)

    user_id = u.id
    last_bonus_raw = await get_last_bonus_at(user_id)
    now = datetime.now(timezone.utc)
    if last_bonus_raw:
        try:
            last_dt = datetime.fromisoformat(str(last_bonus_raw).replace(' ', 'T')).replace(tzinfo=timezone.utc)
        except Exception:
            last_dt = now - timedelta(days=2)
        delta = now - last_dt
        cooldown_min = await get_bonus_cooldown_minutes()
        if delta < timedelta(minutes=cooldown_min):
            remaining = timedelta(minutes=cooldown_min) - delta
            hours_total = remaining.days * 24 + remaining.seconds // 3600
            minutes = (remaining.seconds % 3600) // 60
            pretty = f"{hours_total:02d}ч {minutes:02d}м"
            
            # Delete user message
            await _delete_user_message(message)
            
            last_id = _get_last(message.chat.id)
            text = (
                    "<b>💰 Ежедневный бонус</b>\n\n"
                    f"<b>Ты уже получал бонус сегодня.</b>\n"
                    f"<b>Следующий через {pretty}.</b>"
            )
            if last_id:
                try:
                    await message.bot.edit_message_text(
                        chat_id=message.chat.id,
                        message_id=last_id,
                        text=text,
                        link_preview_options=LinkPreviewOptions(is_disabled=True),
                    )
                    try:
                        await _ensure_main_keyboard(message)
                    except Exception:
                        pass
                    return
                except TelegramBadRequest:
                    # Could be a photo message, delete it
                    try:
                        await message.bot.delete_message(chat_id=message.chat.id, message_id=last_id)
                    except Exception:
                        pass
            
            is_admin = _is_admin(message.from_user.id if message.from_user else None)
            active_event = await get_active_event()
            has_active_event = active_event is not None
            
            sent = await message.answer(text, reply_markup=build_main_menu(is_admin=is_admin, has_active_event=has_active_event), link_preview_options=LinkPreviewOptions(is_disabled=True))
            _remember_last(message.chat.id, sent.message_id)
            return

    symbols = ["🍒", "⭐", "💎", "7️⃣", "🍀"]
    min_c, max_c = await get_bonus_range_cents()
    reward_cents = random.randint(min_c, max_c)

    # Delete user's message to avoid clutter
    await _delete_user_message(message)

    # Prepare animation
    steps = 10
    bar_len = 10
    # Ensure we have a message to animate: try edit last, else send new
    last_id = _get_last(message.chat.id)
    created_new = False
    if last_id:
        try:
            await message.bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=last_id,
                text="<b>💰 Ежедневный бонус</b>\n\n<i>Запуск спина…</i>",
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
        except Exception:
            try:
                await message.bot.delete_message(chat_id=message.chat.id, message_id=last_id)
            except Exception:
                pass
            created_new = True
    else:
        created_new = True

    if created_new:
        try:
            is_admin = _is_admin(message.from_user.id if message.from_user else None)
            active_event = await get_active_event()
            has_active_event = active_event is not None
            sent = await message.answer("<b>💰 Ежедневный бонус</b>\n\n<i>Запуск спина…</i>", reply_markup=build_main_menu(is_admin=is_admin, has_active_event=has_active_event), link_preview_options=LinkPreviewOptions(is_disabled=True))
            _remember_last(message.chat.id, sent.message_id)
            last_id = sent.message_id
        except Exception:
            last_id = None

    # Animate emoji and progress bar
    if last_id:
        for i in range(steps):
            cur = [random.choice(symbols) for _ in range(3)]
            filled = int((i + 1) / steps * bar_len)
            bar = "▰" * filled + "▱" * (bar_len - filled)
            frame = (
        "<b>💰 Ежедневный бонус</b>\n\n"
                + "<b>Твой спин:</b> " + "  ".join(cur) + "\n"
                + f"<i>Крутится…</i> [{bar}]"
            )
            try:
                await message.bot.edit_message_text(
                    chat_id=message.chat.id,
                    message_id=last_id,
                    text=frame,
                    link_preview_options=LinkPreviewOptions(is_disabled=True),
                )
            except Exception:
                pass
            await asyncio.sleep(0.22)

    # Final result
    final_spin = [random.choice(symbols) for _ in range(3)]
    text_final = (
        "<b>💰 Ежедневный бонус</b>\n\n"
        "<b>Твой спин:</b> " + "  ".join(final_spin) + "\n"
        f"<b>Выигрыш: {_fmt_money(reward_cents)} ⭐️</b>\n"
        f"<b>(диапазон {min_c/100:.2f}–{max_c/100:.2f}, честный рандом)</b>\n\n"
        f"<b>Получено: {_fmt_dt(now)}</b>"
    )
    
    # Apply reward after animation
    await add_balance_cents(user_id, reward_cents)
    await set_last_bonus_now(user_id)

    if last_id:
        try:
            await message.bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=last_id,
                text=text_final,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
            try:
                await _ensure_main_keyboard(message)
            except Exception:
                pass
            return
        except Exception:
            pass

    # Fallback send new if editing failed
    is_admin = _is_admin(message.from_user.id if message.from_user else None)
    active_event = await get_active_event()
    has_active_event = active_event is not None
    sent = await message.answer(text_final, reply_markup=build_main_menu(is_admin=is_admin, has_active_event=has_active_event), link_preview_options=LinkPreviewOptions(is_disabled=True))
    _remember_last(message.chat.id, sent.message_id)


# Track users in support draft mode (waiting for first message)
_support_pending_by_user: set[int] = set()

# Track active assigned session per admin to route text replies
_support_active_by_admin: dict[int, int] = {}

# One-shot reply modes: require pressing "Ответить" before sending next message
_support_admin_reply_wait: dict[int, int] = {}
_support_user_reply_wait: dict[int, int] = {}

# Task navigation state
_task_current_index: dict[int, int] = {}  # user_id -> current task index

# Main keyboard sticker (optional, admin configurable)
_kb_sticker_id: str | None = None
# Modes: "both" (sticker + text), "sticker" (sticker only), "text" (text only)
_kb_mode: str = "both"
# If True, the keyboard carrier messages are auto-deleted to avoid clutter
_kb_ephemeral: bool = True


def _support_admin_markup(session_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✉️ Ответить", callback_data=f"support_reply:{session_id}"),
        InlineKeyboardButton(text="✅ Закрыть", callback_data=f"support_close:{session_id}"),
    ]])


def _support_user_markup(session_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✉️ Ответить", callback_data=f"support_user_reply:{session_id}"),
        InlineKeyboardButton(text="✅ Завершить", callback_data=f"support_user_close:{session_id}"),
    ]])


async def support_start(message: Message) -> None:
    u = message.from_user
    if not u:
        return
    # Draft phase: ask and wait for first message
    _support_pending_by_user.add(u.id)  # pyright: ignore[reportUndefinedVariable]
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отменить", callback_data="support_cancel_draft")]])
    last_id = _get_last(message.chat.id)
    if last_id:
        try:
            await message.bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=last_id,
                text=(
                    "<b>Поддержка</b>\n\n"
                    "<b>Опишите вашу проблему одним сообщением и отправьте.</b>\n"
                    "Если передумали — нажмите 'Отменить'.'."
                ),
                reply_markup=kb,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
            _remember_last(message.chat.id, last_id)
            return
        except TelegramBadRequest:
            pass
    sent = await message.answer(
        (
            "<b>Поддержка</b>\n\n"
            "<b>Опишите вашу проблему одним сообщением и отправьте.</b>\n"
            "Если передумали — нажмите 'Отменить'.'."
        ),
        reply_markup=kb,
    )
    _remember_last(message.chat.id, sent.message_id)


async def _edit_or_send(message: Message, text: str) -> None:
    last_id = _get_last(message.chat.id)
    if last_id:
        try:
            await message.bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=last_id,
                text=text,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
            return
        except TelegramBadRequest:
            # Could be a photo message, try to delete it
            try:
                await message.bot.delete_message(chat_id=message.chat.id, message_id=last_id)
            except Exception:
                pass
    is_admin = _is_admin(message.from_user.id if message.from_user else None)
    
    # Check if there's an active event
    active_event = await get_active_event()
    has_active_event = active_event is not None
    
    try:
        sent = await message.answer(text, reply_markup=build_main_menu(is_admin=is_admin, has_active_event=has_active_event))
        _remember_last(message.chat.id, sent.message_id)
    except TelegramNetworkError:
        try:
            await asyncio.sleep(1)
            sent = await message.answer(text, reply_markup=build_main_menu(is_admin=is_admin, has_active_event=has_active_event))
            _remember_last(message.chat.id, sent.message_id)
        except Exception:
            pass


async def cb_support_reply(callback: CallbackQuery) -> None:
    log_callback_event(callback)
    if not _is_admin(callback.from_user.id if callback.from_user else None):
        return
    sid = int(callback.data.split(":",1)[1])
    # Try to assign; if already assigned by someone else, inform this admin
    sess = await get_session(sid)
    
    # ПРОВЕРКА: Диалог уже закрыт?
    if sess and sess.get('status') == 'closed':
        try:
            await callback.answer("❌ Диалог уже закрыт!", show_alert=True)
        except Exception:
            pass
        try:
            await callback.message.edit_text(
                f"<b>❌ Диалог #{sid} уже закрыт.</b>\n\n"
                f"<i>Невозможно ответить на закрытый диалог.</i>"
            )
        except Exception:
            pass
        return
    
    if sess and sess.get('admin_id') and sess.get('admin_id') != callback.from_user.id:
        try:
            await callback.answer("Тикет уже принят другим админом", show_alert=True)
        except Exception:
            pass
        await callback.message.edit_text(
            f"<b>Тикет #{sid} уже взят админом {sess.get('admin_id')}.</b>")
        return
    
    await assign_session(sid, callback.from_user.id)
    _support_active_by_admin[callback.from_user.id] = sid
    _support_admin_reply_wait[callback.from_user.id] = sid
    
    # Получаем информацию о пользователе для красивого вывода
    user_info = await get_user(sess['user_id']) if sess else None
    user_display = user_info.get('first_name') if user_info else f"ID {sess.get('user_id') if sess else '?'}"
    
    try:
        await callback.answer("Напишите ваше сообщение")
    except Exception:
        pass
    try:
        await callback.message.edit_text(
            f"<b>💬 Ответ пользователю</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 <b>Диалог:</b> #{sid}\n"
            f"👤 <b>Пользователь:</b> {html.escape(user_display)}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n\n"
            f"✍️ <b>Напишите ваше сообщение</b> в чат, и оно будет отправлено пользователю.",
            reply_markup=_support_admin_markup(sid)
        )
    except TelegramBadRequest as e:
        # Ignore duplicate presses where content/markup don't change
        if "message is not modified" not in str(e).lower():
            raise


async def cb_support_close(callback: CallbackQuery) -> None:
    log_callback_event(callback)
    if not _is_admin(callback.from_user.id if callback.from_user else None):
        return
    sid = int(callback.data.split(":",1)[1])
    
    # Get session stats before closing
    sess = await get_session(sid)
    
    await close_session(sid)
    _support_active_by_admin.pop(callback.from_user.id, None)
    
    try:
        await callback.answer("Диалог закрыт")
    except Exception:
        pass
    
    if sess:
        # Get user info
        user_info = await get_user(sess['user_id'])
        user_display = user_info.get('first_name') if user_info else f"ID {sess['user_id']}"
        
        # Calculate session duration
        from datetime import datetime
        try:
            created_at = datetime.fromisoformat(sess.get('created_at', ''))
            now = datetime.now()
            duration = now - created_at
            duration_str = f"{duration.seconds // 60} мин {duration.seconds % 60} сек"
        except:
            duration_str = "—"
        
        # Notify user
        try:
            await callback.bot.send_message(
                sess['user_id'], 
                "<b>✅ Диалог поддержки закрыт.</b>\n\n<i>Спасибо за обращение! Если возникнут вопросы - обращайтесь снова.</i>"
            )
        except Exception:
            pass
        
        # Show detailed stats to admin
        stats_text = (
            f"<b>✅ Диалог #{sid} закрыт</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Пользователь:</b> {html.escape(user_display)}\n"
            f"🆔 <b>ID:</b> <code>{sess['user_id']}</code>\n"
            f"⏱ <b>Длительность:</b> {duration_str}\n"
            f"💬 <b>Сообщений:</b> от пользователя {sess.get('user_messages', 0)} | от админа {sess.get('admin_messages', 0)}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>Диалог успешно завершен</i>"
        )
        
        await callback.message.edit_text(stats_text)
    else:
        await callback.message.edit_text(f"<b>Диалог #{sid} закрыт.</b>")


async def cb_support_user_reply(callback: CallbackQuery) -> None:
    log_callback_event(callback)
    # user chooses to write a message; set one-shot waiting state
    sid = int(callback.data.split(":",1)[1])
    
    # Проверка: диалог закрыт?
    sess = await get_session(sid)
    if sess and sess.get('status') == 'closed':
        try:
            await callback.answer("❌ Диалог уже закрыт", show_alert=True)
        except Exception:
            pass
        try:
            await callback.message.edit_text(
                f"<b>❌ Диалог закрыт</b>\n\n"
                f"<i>Этот диалог уже завершён. Если у вас есть новый вопрос, нажмите кнопку \"Поддержка\" в главном меню.</i>"
            )
        except Exception:
            pass
        return
    
    _support_user_reply_wait[callback.from_user.id] = sid
    try:
        await callback.answer("Напишите ваше сообщение")
    except Exception:
        pass
    
    # Показываем пользователю что ждём сообщение
    try:
        await callback.message.edit_text(
            f"<b>✍️ Ответ администратору</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 <b>Диалог:</b> #{sid}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n\n"
            f"✍️ <b>Напишите ваше сообщение</b> в чат, и оно будет отправлено администратору.",
            reply_markup=_support_user_markup(sid)
        )
    except Exception:
        pass


async def cb_support_user_close(callback: CallbackQuery) -> None:
    log_callback_event(callback)
    sid = int(callback.data.split(":",1)[1])
    await close_session(sid)
    try:
        await callback.answer("Диалог завершён")
    except Exception:
        pass
    sess = await get_session(sid)
    if sess and sess.get('admin_id'):
        try:
            await callback.bot.send_message(sess['admin_id'], f"<b>Пользователь завершил диалог #{sid}.</b>")
        except Exception:
            pass
    await callback.message.edit_text("<b>Спасибо! Диалог закрыт.</b>")


async def cb_support_cancel_draft(callback: CallbackQuery) -> None:
    log_callback_event(callback)
    uid = callback.from_user.id if callback.from_user else None
    if uid in _support_pending_by_user:  # pyright: ignore[reportUndefinedVariable]
        _support_pending_by_user.discard(uid)  # pyright: ignore[reportUndefinedVariable]
    try:
        await callback.answer("Отменено")
    except Exception:
        pass
    await callback.message.edit_text("<b>Поддержка отменена.</b>")


async def cb_lot_buy(callback: CallbackQuery) -> None:
    log_callback_event(callback)
    lot_id = int(callback.data.split(":",1)[1])
    u = callback.from_user
    if not u:
        return
    # Check limits
    tickets = await get_user_ticket_count(lot_id, u.id)
    if tickets >= 3:
        try:
            await callback.answer("Лимит 3 билета на пользователя", show_alert=True)
        except Exception:
            pass
        return
    gems = await get_gems(u.id)
    # Check max participants limit if configured
    try:
        lot_info = await get_lottery(lot_id)
        maxp = int(lot_info.get('max_participants')) if lot_info and lot_info.get('max_participants') is not None else None
    except Exception:
        lot_info, maxp = None, None
    if maxp is not None:
        current_participants = await get_total_participants(lot_id)
        if current_participants >= maxp and await get_user_ticket_count(lot_id, u.id) == 0:
            try:
                await callback.answer("Лимит участников достигнут", show_alert=True)
            except Exception:
                pass
            return
    if gems < 1:
        try:
            await callback.answer("Недостаточно 💎", show_alert=True)
        except Exception:
            pass
        return
    # Deduct and add ticket
    await add_gems(u.id, -1)
    await add_ticket(lot_id, u.id)
    try:
        await callback.answer("Билет куплен!", show_alert=False)
    except Exception:
        pass
    # Refresh the current lottery message in place
    try:
        lot = await get_active_lottery()
        total = await get_total_tickets(lot_id)
        participants = await get_total_participants(lot_id)
        user_tickets = await get_user_ticket_count(lot_id, u.id)
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎟️ Купить билет — 1💎", callback_data=f"lot_buy:{lot_id}")]])
        limit_txt = (f"\n<b>👥 Участников:</b> {participants}"
                     + (f" / {lot_info.get('max_participants')}" if lot_info and lot_info.get('max_participants') else ""))
        caption = (
            "<b>🎟️ Розыгрыш</b>\n\n"
            f"{(lot or {}).get('title','')}\n\n"
            f"<b>📈 Билетов всего:</b> {total}"
            + limit_txt + "\n"
            f"<b>🎫 Ваши билеты:</b> {user_tickets}/3\n\n"
            "<i>Купите до 3 билетов, чтобы увеличить шансы на победу.</i>"
        )
        if callback.message.photo and len(callback.message.photo) > 0:
            await callback.message.edit_caption(caption=caption, parse_mode=ParseMode.HTML, reply_markup=kb)
        else:
            await callback.message.edit_text(text=caption, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        # Fallback to re-render via helper if editing fails
        msg = CallbackQuery.message.fget(callback)
        if msg:
            fake_message = msg
            fake_message.from_user = u
            await show_lottery(fake_message)


async def cb_lot_stop(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id if callback.from_user else None):
        return
    lot_id = int(callback.data.split(":",1)[1])
    # deactivate and remove fully
    await deactivate_lottery(lot_id)
    try:
        await delete_lottery(lot_id)
    except Exception:
        pass
    try:
        await callback.answer("Розыгрыш остановлен")
    except Exception:
        pass
    await callback.message.edit_text(f"<b>Розыгрыш #{lot_id} остановлен.</b>")


async def cb_lot_back(callback: CallbackQuery) -> None:
    try:
        await callback.answer()
    except Exception:
        pass
    # Return to main menu with reply keyboard
    fake = callback.message
    if fake and callback.from_user:
        is_admin = _is_admin(callback.from_user.id)
        active_event = await get_active_event()
        has_active_event = active_event is not None
        await _edit_or_send_kb(fake, "<b>🚀 Добро пожаловать!</b>\nВыбирай раздел ниже — прокачай профиль, открой кейсы, забери бонус и участвуй в активности!", build_main_menu(is_admin=is_admin, has_active_event=has_active_event))



async def cb_lot_pick(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id if callback.from_user else None):
        return
    lot_id = int(callback.data.split(":",1)[1])
    
    # Get lottery info
    lottery = await get_lottery(lot_id)
    if not lottery:
        await callback.answer("Розыгрыш не найден", show_alert=True)
        return
    
    # Pick multiple winners (use count from lottery settings)
    winners = await pick_multiple_winners(lot_id)
    if not winners:
        try:
            await callback.answer("Нет билетов — выбрать нельзя", show_alert=True)
        except Exception:
            pass
        return
    
    await deactivate_lottery(lot_id)
    try:
        await callback.answer("Победители выбраны!", show_alert=False)
    except Exception:
        pass
    
    # Get winner info
    winner_info = []
    for i, winner_id in enumerate(winners):
        user_info = await get_user(winner_id)
        if user_info:
            name = user_info.get('first_name', 'Пользователь')
            username = user_info.get('username', '')
            username_display = f"@{username}" if username else ""
            # Generate random ID for display
            random_id = ''.join(random.choices('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789', k=5))
            winner_info.append((name, username_display, random_id))
    
    # Format admin message
    admin_text = f"<b>🏆 Розыгрыш #{lot_id} завершён</b>\n\n"
    admin_text += f"<b>Победители:</b>\n"
    for i, (name, username, random_id) in enumerate(winner_info):
        if i < 3:
            medal = ["🥇", "🥈", "🥉"][i]
        else:
            medal = f"{i + 1}."
        admin_text += f"{medal} {name} {username} #{random_id}\n"
    
    await callback.message.edit_text(admin_text)
    
    # Broadcast to all non-banned users with beautiful format
    try:
        ids = await get_all_user_ids(include_banned=False)
        broadcast_text = (
            f"🍀 <b>Розыгрыш</b>\n"
            f"⭐️<b>РОЗЫГРЫШ {lottery.get('title', '')}</b>⭐️\n"
            f"был завершён.\n\n"
            f"🏆 <b>Поздравляем победителей:</b>\n\n"
        )
        
        for i, (name, username, random_id) in enumerate(winner_info):
            if i < 3:
                medal = ["🥇", "🥈", "🥉"][i]
            else:
                medal = f"{i + 1}."
            broadcast_text += f"{medal}{name} {username} #{random_id}\n"
        
        # Send with photo if available
        photo_id = lottery.get('photo_id')
        for rid in ids:
            try:
                if photo_id:
                    await callback.bot.send_photo(
                        rid, 
                        photo_id, 
                        caption=broadcast_text,
                        parse_mode="HTML"
                    )
                else:
                    await callback.bot.send_message(rid, broadcast_text)
                
                # Send main menu after lottery results
                # Check if there's an active event
                active_event = await get_active_event()
                has_active_event = active_event is not None
                
                await callback.bot.send_message(
                    rid,
                    "<b>🚀 Добро пожаловать!</b>\nВыбирай раздел ниже — прокачай профиль, открой кейсы, забери бонус и участвуй в активности!\n\n<b>Меню:</b> выбери, с чего начнём?",
                    reply_markup=build_main_menu(has_active_event=has_active_event)
                )
            except Exception:
                pass
    except Exception:
        pass


async def cb_lot_refresh(callback: CallbackQuery) -> None:
    # Re-render current lottery view for the user and close spinner
    try:
        await callback.answer()
    except Exception:
        pass
    msg = callback.message
    if msg and callback.from_user:
        # Create a new message object to avoid frozen instance error
        from aiogram.types import Message
        new_msg = Message(
            message_id=msg.message_id,
            from_user=callback.from_user,
            date=msg.date,
            chat=msg.chat,
            content_type=msg.content_type
        )
        await show_lottery(new_msg)


async def cb_lot_my(callback: CallbackQuery) -> None:
    # Show user's ticket count in an alert
    try:
        lot_id = int(callback.data.split(":", 1)[1])
    except Exception:
        lot_id = 0
    uid = callback.from_user.id if callback.from_user else 0
    try:
        count = await get_user_ticket_count(lot_id, uid)
        await callback.answer(f"Ваши билеты: {count}/3", show_alert=True)
    except Exception:
        try:
            await callback.answer()
        except Exception:
            pass


async def _check_subscriptions_and_reply(callback: CallbackQuery | None, message: Message | None) -> bool:
    """Return True if user still has unsubscribed mandatory channels and show the gate again."""
    try:
        channels = await list_mandatory_channels()
    except Exception:
        channels = []
    user = (callback.from_user if callback else (message.from_user if message else None))
    if not channels or not user:
        return False
    not_joined: list[dict] = []
    for ch in channels:
        cid = int(ch.get('channel_id'))
        try:
            member = await (callback.message.bot if callback else message.bot).get_chat_member(cid, user.id)  # type: ignore
            if not isinstance(member, (ChatMemberMember, ChatMemberAdministrator, ChatMemberOwner)):
                not_joined.append(ch)
        except Exception:
            not_joined.append(ch)
    
    # Проверка отписки: если пользователь отписался, снимаем бонус с реферера
    if not_joined:
        try:
            success = await revoke_referrer_on_unsubscribe(user.id)
            if success:
                # Бонус успешно снят
                pass
        except Exception as e:
            print(f"[REF] Error revoking referrer bonus: {e}")
    
    if not not_joined:
        return False
    kb_rows = []
    lines = ["<b>Подпишитесь на каналы, чтобы пользоваться ботом</b>", ""]
    for ch in not_joined:
        cid = int(ch.get('channel_id'))
        title = ch.get('title') or 'Канал'
        # Try to build t.me link if channel has public username
        link_url = None
        try:
            chat_info = await (callback.message.bot if callback else message.bot).get_chat(cid)  # type: ignore
            uname = getattr(chat_info, 'username', None)
            if uname:
                link_url = f"https://t.me/{uname}"
        except Exception:
            pass
        if link_url:
            kb_rows.append([InlineKeyboardButton(text=f"🔗 {title}", url=link_url)])
        lines.append(f"• {html.escape(title)}")
    kb_rows.append([InlineKeyboardButton(text="✅ Проверить подписку", callback_data="sub_check")])
    kb = InlineKeyboardMarkup(inline_keyboard=kb_rows)
    target = callback.message if callback else message
    try:
        await target.edit_text("\n".join(lines), reply_markup=kb, parse_mode=ParseMode.HTML)  # type: ignore
    except Exception:
        await target.answer("\n".join(lines), reply_markup=kb)  # type: ignore
    return True


async def cb_sub_check(callback: CallbackQuery) -> None:
    try:
        await callback.answer()
    except Exception:
        pass
    
    uid = callback.from_user.id if callback.from_user else 0
    
    # If still missing — show gate; else show main menu
    if await _check_subscriptions_and_reply(callback, None):
        return
    
    # Успешная подписка! Начисляем бонус реферу (если есть)
    try:
        success, referrer_id, bonus_cents = await award_referrer_on_subscription(uid)
        if success and referrer_id and bonus_cents:
            # Notify referrer
            try:
                user_info = await get_user(uid)
                user_name = user_info.get('first_name') if user_info else f"ID {uid}"
                await callback.bot.send_message(
                    referrer_id,
                    f"🎉 <b>Бонус начислен!</b>\n\n"
                    f"Ваш реферал {html.escape(user_name)} подписался на все каналы!\n"
                    f"💰 Получено: <b>{bonus_cents/100:.2f} ⭐</b>",
                    parse_mode=ParseMode.HTML
                )
            except Exception:
                pass
    except Exception as e:
        print(f"[REF] Error awarding referrer: {e}")
    
    # show menu
    await on_menu(callback.message)
async def cb_task_check(callback: CallbackQuery) -> None:
    # Verify user membership in the target chat and reward
    try:
        await callback.answer()
    except Exception:
        pass
    try:
        task_id = int(callback.data.split(":", 1)[1])
    except Exception:
        logging.exception("task_check: invalid callback data: %r", getattr(callback, 'data', None))
        return
    try:
        task = await get_task_by_id(task_id)
        logging.info("[TASK] check begin id=%s task=%s", task_id, task)
        if not task or task.get('type') != 'join_chat':
            return
        uid = callback.from_user.id if callback.from_user else 0
        if await is_task_done(uid, task_id):
            try:
                await callback.answer("Уже выполнено", show_alert=True)
            except Exception:
                pass
            try:
                await callback.message.edit_text("<b>Задание уже выполнено ✅</b>")
            except Exception:
                pass
            return
        chat_id = task.get('chat_id')
        if not chat_id:
            try:
                await callback.answer("Задание настроено неверно (нет канала). Сообщите администратору.", show_alert=True)
            except Exception:
                pass
            return
        ok = False
        try:
            m = await callback.bot.get_chat_member(int(chat_id), uid)
            ok = isinstance(m, (ChatMemberMember, ChatMemberAdministrator, ChatMemberOwner))
            logging.info("[TASK] membership chat_id=%s uid=%s ok=%s member=%s", chat_id, uid, ok, m)
        except Exception as e:
            logging.exception("[TASK] get_chat_member failed chat_id=%s uid=%s err=%s", chat_id, uid, e)
            ok = False
        if not ok:
            try:
                await callback.answer("Подписка не найдена. Подпишитесь и повторите.", show_alert=True)
            except Exception:
                pass
            # Also show explicit instruction in chat
            try:
                link = (await get_task_by_id(task_id)).get('link')  # type: ignore
            except Exception:
                link = None
            buttons = []
            if link:
                buttons.append([InlineKeyboardButton(text="🔗 Перейти", url=str(link))])
            buttons.append([InlineKeyboardButton(text="✅ Проверить", callback_data=f"task_check:{task_id}")])
            kb = InlineKeyboardMarkup(inline_keyboard=buttons)
            try:
                await callback.message.edit_text(
                    "<b>Подписка не найдена.</b>\n\n1) Зайдите в канал по кнопке ниже и подпишитесь.\n2) Вернитесь и нажмите 'Проверить'.",
                    reply_markup=kb,
                )
            except Exception:
                pass
            return
        # Reward
        await mark_task_done(uid, task_id)
        rc = int(task.get('reward_cents') or 0)
        rg = int(task.get('reward_gems') or 0)
        if rc:
            await add_balance_cents(uid, rc)
        if rg:
            await add_gems(uid, rg)
        try:
            await callback.answer("Готово! Награда зачислена.", show_alert=True)
        except Exception:
            pass
        # Update task message as completed
        reward_txt = ""
        if rc:
            reward_txt += f"{_fmt_money_trim(rc)} ⭐️ "
        if rg:
            reward_txt += f"{rg} 💎"
        try:
            await callback.message.edit_text(
                f"<b>Задание выполнено ✅</b>\nНаграда: {reward_txt or '—'}"
            )
        except Exception:
            pass
    except Exception as e:
        logging.exception("[TASK] check crash for id=%s err=%s", task_id, e)
        try:
            await callback.answer("Ошибка проверки. Сообщите администратору.", show_alert=True)
        except Exception:
            pass


async def cb_topup_ok(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id if callback.from_user else None):
        return
    tid = int(callback.data.split(":",1)[1])
    t = await get_topup(tid)
    if not t or t.get('status') != 'pending':
        try:
            await callback.answer("Уже обработано", show_alert=True)
        except Exception:
            pass
        return
    await set_topup_status(tid, 'approved', approver_id=callback.from_user.id)
    await add_gems(int(t['user_id']), int(t['gems']))
    
    # Enhanced notification to user
    user_notification = (
        f"<b>✅ Пополнение подтверждено!</b>\n\n"
        f"💰 <b>Зачислено:</b> {t['gems']} 💎\n"
        f"📅 <b>Дата:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}\n"
        f"🎉 <b>Спасибо за покупку!</b>"
    )
    try:
        await callback.bot.send_message(int(t['user_id']), user_notification)
        # Отправляем главное меню пользователю
        # Check if there's an active event
        active_event = await get_active_event()
        has_active_event = active_event is not None
        
        await callback.bot.send_message(
            int(t['user_id']), 
            "<b>🚀 Добро пожаловать!</b>\nВыбирай раздел ниже — прокачай профиль, открой кейсы, забери бонус и участвуй в активности!\n\n<b>Меню:</b> выбери, с чего начнём?",
            reply_markup=build_main_menu(has_active_event=has_active_event)
        )
    except Exception:
        pass
    
    # Enhanced admin notification
    admin_notification = (
        f"<b>✅ Заявка #{tid} подтверждена</b>\n\n"
        f"👤 <b>Пользователь:</b> {t['user_id']}\n"
        f"💰 <b>Сумма:</b> {int(t['amount_cents'])/100:.2f} ₽\n"
        f"💎 <b>Кристаллы:</b> {t['gems']} 💎\n"
        f"👨‍💼 <b>Подтвердил:</b> {callback.from_user.first_name if callback.from_user else 'Админ'}\n"
        f"📅 <b>Время:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}"
    )
    await callback.message.edit_text(admin_notification)
    # Log to payments channel if configured
    try:
        ch = await get_payments_log_channel_id()
        if ch:
            uinfo = await get_user(int(t['user_id']))
            uname = ("@" + uinfo.get('username')) if (uinfo and uinfo.get('username')) else "—"
            fullname = ((uinfo.get('first_name') or '') + ' ' + (uinfo.get('last_name') or '')).strip() if uinfo else ''
            ts = datetime.now().strftime('%d.%m.%Y %H:%M')
            text_admin = (
                "<b>💳 Пополнение (ручное)</b>\n\n"
                f"👤 <b>Пользователь:</b> {uname} (ID <code>{int(t['user_id'])}</code>)\n"
                + (f"   • {html.escape(fullname)}\n" if fullname else '') +
                f"💎 <b>Зачислено:</b> {int(t['gems'])} 💎\n"
                f"₽ <b>RUB:</b> {int(t['amount_cents'])/100:.2f}\n"
                f"👨‍💼 <b>Подтвердил:</b> {callback.from_user.first_name if callback.from_user else 'Админ'}\n"
                f"🕒 <b>Время:</b> {ts}"
            )
            await callback.bot.send_message(ch, text_admin, link_preview_options=LinkPreviewOptions(is_disabled=True))
    except Exception:
        pass


async def cb_topup_no(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id if callback.from_user else None):
        return
    tid = int(callback.data.split(":",1)[1])
    t = await get_topup(tid)
    if not t or t.get('status') != 'pending':
        try:
            await callback.answer("Уже обработано", show_alert=True)
        except Exception:
            pass
        return
    await set_topup_status(tid, 'rejected', approver_id=callback.from_user.id)
    
    # Enhanced notification to user
    user_notification = (
        f"<b>❌ Пополнение отклонено</b>\n\n"
        f"💰 <b>Сумма:</b> {int(t['amount_cents'])/100:.2f} ₽\n"
        f"💎 <b>Кристаллы:</b> {t['gems']} 💎\n"
        f"📅 <b>Дата:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n"
        f"💬 <b>Если это ошибка — напишите в поддержку</b>"
    )
    try:
        await callback.bot.send_message(int(t['user_id']), user_notification)
        # Отправляем главное меню пользователю
        # Check if there's an active event
        active_event = await get_active_event()
        has_active_event = active_event is not None
        
        await callback.bot.send_message(
            int(t['user_id']), 
            "<b>🚀 Добро пожаловать!</b>\nВыбирай раздел ниже — прокачай профиль, открой кейсы, забери бонус и участвуй в активности!\n\n<b>Меню:</b> выбери, с чего начнём?",
            reply_markup=build_main_menu(has_active_event=has_active_event)
        )
    except Exception:
        pass
    
    # Enhanced admin notification
    admin_notification = (
        f"<b>❌ Заявка #{tid} отклонена</b>\n\n"
        f"👤 <b>Пользователь:</b> {t['user_id']}\n"
        f"💰 <b>Сумма:</b> {int(t['amount_cents'])/100:.2f} ₽\n"
        f"💎 <b>Кристаллы:</b> {t['gems']} 💎\n"
        f"👨‍💼 <b>Отклонил:</b> {callback.from_user.first_name if callback.from_user else 'Админ'}\n"
        f"📅 <b>Время:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}"
    )
    await callback.message.edit_text(admin_notification)


async def cb_topup_cancel(callback: CallbackQuery) -> None:
    try:
        tid = int(callback.data.split(":",1)[1])
    except Exception:
        return
    t = await get_topup(tid)
    if not t or t.get('status') != 'pending':
        try:
            await callback.answer("Уже обработано", show_alert=True)
        except Exception:
            pass
        return
    uid = callback.from_user.id if callback.from_user else 0
    if int(t.get('user_id')) != uid and not _is_admin(uid):
        return
    await set_topup_status(tid, 'cancelled', approver_id=uid if _is_admin(uid) else None)
    try:
        await callback.answer("Заявка отменена")
    except Exception:
        pass
    await callback.message.edit_text("<b>Покупка отменена.</b>")


async def cb_topup_paid(callback: CallbackQuery) -> None:
    try:
        tid = int(callback.data.split(":",1)[1])
    except Exception:
        return
    t = await get_topup(tid)
    if not t or t.get('status') != 'pending':
        try:
            await callback.answer("Уже обработано", show_alert=True)
        except Exception:
            pass
        return
    # Get user info for better display
    user_info = await get_user(t['user_id'])
    username = user_info.get('username', 'Не указан') if user_info else 'Не найден'
    first_name = user_info.get('first_name', 'Не указано') if user_info else 'Не найдено'
    
    # Notify admins for approval with enhanced info
    text = (
        f"<b>💎 Заявка на пополнение</b> #{tid}\n\n"
        f"👤 <b>Пользователь:</b>\n"
        f"   • ID: <code>{t['user_id']}</code>\n"
        f"   • Имя: {first_name}\n"
        f"   • Username: @{username}\n\n"
        f"💰 <b>Детали заявки:</b>\n"
        f"   • Сумма: <b>{int(t['amount_cents'])/100:.2f} ₽</b>\n"
        f"   • Количество: <b>{t['gems']} 💎</b>\n"
        f"   • Создана: {t['created_at']}\n"
        f"   • Истекает: {t['expires_at']}"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"topup_ok:{tid}"), InlineKeyboardButton(text="❌ Отклонить", callback_data=f"topup_no:{tid}")],
        [InlineKeyboardButton(text="👤 Профиль пользователя", callback_data=f"admin_profile:{t['user_id']}")]
    ])
    for aid in _admin_ids():
        try:
            await callback.bot.send_message(aid, text, reply_markup=kb)
        except Exception:
            pass
    try:
        await callback.answer("Отправлено на проверку", show_alert=False)
    except Exception:
        pass
    await callback.message.edit_text("<b>Заявка отправлена админам. Ожидайте подтверждения.</b>")


async def cb_buy_cancel(callback: CallbackQuery) -> None:
    uid = callback.from_user.id if callback.from_user else 0
    _buy_state.pop(uid, None)
    try:
        await callback.answer("Отменено")
    except Exception:
        pass
    await callback.message.edit_text("<b>Покупка отменена.</b>")


async def cb_shop_buy(callback: CallbackQuery) -> None:
    # Запустить покупку из магазина
    try:
        await callback.answer()
    except Exception:
        pass
    msg = callback.message
    if msg and callback.from_user:
        await buy_gems_start(msg, user_id=callback.from_user.id)


async def cb_shop_back(callback: CallbackQuery) -> None:
    try:
        await callback.answer()
    except Exception:
        pass
    # Вернуться к главному меню (reply клавиатура)
    fake = callback.message
    if fake and callback.from_user:
        try:
            await callback.bot.delete_message(chat_id=fake.chat.id, message_id=fake.message_id)
        except Exception:
            pass
        # Показать главное меню
        is_admin = _is_admin(callback.from_user.id)
        # Check if there's an active event
        active_event = await get_active_event()
        has_active_event = active_event is not None
        
        sent = await callback.bot.send_message(fake.chat.id, "<b>🚀 Добро пожаловать!</b>\nВыбирай раздел ниже — прокачай профиль, открой кейсы, забери бонус и участвуй в активности!\n\n<b>Меню:</b> выбери, с чего начнём?", reply_markup=build_main_menu(is_admin=is_admin, has_active_event=has_active_event), link_preview_options=LinkPreviewOptions(is_disabled=True))
        _remember_last(fake.chat.id, sent.message_id)

async def cb_shop_back_profile(callback: CallbackQuery) -> None:
    try:
        await callback.answer()
    except Exception:
        pass
    # Удаляем витрину и возвращаем кабинет
    try:
        await callback.bot.delete_message(chat_id=callback.message.chat.id, message_id=callback.message.message_id)
    except Exception:
        pass
    # Показываем профиль с его меню
    msg = callback.message
    if msg:
        await show_profile(msg)

async def handle_earn(message: Message) -> None:
    u = message.from_user
    bot_username = (await message.bot.me()).username
    link = f"https://t.me/{bot_username}?start={(u.id if u else '')}"
    refs = await get_referral_count(u.id) if u else 0
    bonus = await get_ref_bonus_cents()
    name = (u.first_name or "") if u else "друг"
    text = (
        f"<b>🌟 Добро пожаловать, {html.escape(name)}!</b>\n\n"
        f"<b>💰 Приглашай друзей и получай {(bonus/100):.0f}⭐️ за каждого!</b>\n\n"
        f"<b>🔗 Твоя реферальная ссылка:</b>\n"
        f"<code>{link}</code>\n\n"
        f"<b>📊 Статистика:</b>\n"
        f"👥 <b>Приглашено:</b> {refs} человек\n\n"
        f"<b>💡 Как это работает:</b>\n"
        f"• Отправь ссылку другу\n"
        f"• Он нажмет /start по твоей ссылке\n"
        f"• Ты получишь {(bonus/100):.0f}⭐️ бонус!\n\n"
        f"<b>🚀 Начинай приглашать прямо сейчас!</b>"
    )
    
    # Delete user message
    await _delete_user_message(message)
    
    last_id = _get_last(message.chat.id)
    if last_id:
        try:
            await message.bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=last_id,
                text=text,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
            return
        except TelegramBadRequest:
            # Could be a photo message, delete it
            try:
                await message.bot.delete_message(chat_id=message.chat.id, message_id=last_id)
            except Exception:
                pass
    
    is_admin = _is_admin(message.from_user.id if message.from_user else None)
    active_event = await get_active_event()
    has_active_event = active_event is not None
    
    sent = await message.answer(text, reply_markup=build_main_menu(is_admin=is_admin, has_active_event=has_active_event), link_preview_options=LinkPreviewOptions(is_disabled=True))
    _remember_last(message.chat.id, sent.message_id)


async def handle_top(message: Message) -> None:
    top_refs = await get_top_referrals(10)
    top_bal = await get_top_balances(10)
    
    def format_user(u):
        """Format user display name - prefer real name over username"""
        firstname = u.get('first_name') or ''
        lastname = u.get('last_name') or ''
        fullname = (firstname + ' ' + lastname).strip()
        
        if fullname:
            return html.escape(fullname)
        elif u.get('username'):
            return '@' + str(u.get('username'))
        else:
            return f"Пользователь {u.get('user_id')}"
    
    # Medal emojis for top 3
    medals = ['🥇', '🥈', '🥉']
    
    refs_nonzero = [u for u in top_refs if int(u.get('refs') or 0) > 0]
    refs_lines = []
    for i, u in enumerate(refs_nonzero):
        medal = medals[i] if i < 3 else f"{i+1}."
        refs_lines.append(f"{medal} <b>{format_user(u)}</b> — {u['refs']} чел.")
    refs_txt = '\n'.join(refs_lines) or '<i>Пока никого нет</i>'
    
    bal_nonzero = [u for u in top_bal if int(u.get('balance') or 0) > 0]
    bal_lines = []
    for i, u in enumerate(bal_nonzero):
        medal = medals[i] if i < 3 else f"{i+1}."
        bal_lines.append(f"{medal} <b>{format_user(u)}</b> — {(int(u['balance'])/100):.2f} ⭐")
    bal_txt = '\n'.join(bal_lines) or '<i>Пока никого нет</i>'
    
    text = (
        "🏆 <b>Таблица лидеров</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "👥 <b>ТОП по рефералам:</b>\n\n" + 
        refs_txt + 
        "\n\n━━━━━━━━━━━━━━━━━━━━\n\n" +
        "💰 <b>ТОП по балансу:</b>\n\n" + 
        bal_txt +
        "\n\n━━━━━━━━━━━━━━━━━━━━\n"
        "<i>Приглашай друзей и зарабатывай больше!</i>"
    )
    
    # Delete user message
    await _delete_user_message(message)
    
    last_id = _get_last(message.chat.id)
    if last_id:
        try:
            await message.bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=last_id,
                text=text,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
            return
        except TelegramBadRequest:
            # Could be a photo message, delete it
            try:
                await message.bot.delete_message(chat_id=message.chat.id, message_id=last_id)
            except Exception:
                pass
    
    is_admin = _is_admin(message.from_user.id if message.from_user else None)
    active_event = await get_active_event()
    has_active_event = active_event is not None
    
    sent = await message.answer(text, reply_markup=build_main_menu(is_admin=is_admin, has_active_event=has_active_event), link_preview_options=LinkPreviewOptions(is_disabled=True))
    _remember_last(message.chat.id, sent.message_id)


async def show_cases(message: Message) -> None:
    # List available cases
    cases = await get_active_cases()
    # If DB has no active cases, seed demo cases once
    try:
        if not cases:
            from db import seed_default_cases
            await seed_default_cases()
            cases = await get_active_cases()
    except Exception:
        pass
    if not cases:
        await _edit_or_send(message, "<b>Кейсы</b>\n\nПока недоступно.")
        return
    buttons = []
    for c in cases:
        label_cost = ""
        if int(c.get('cost_gems') or 0) > 0:
            label_cost = f"{int(c.get('cost_gems') or 0)} 💎"
        elif int(c.get('cost_cents') or 0) > 0:
            label_cost = f"{int(c.get('cost_cents') or 0)/100:.2f} ⭐️"
        else:
            label_cost = "0"
        buttons.append([InlineKeyboardButton(text=f"{c.get('name')} — {label_cost}", callback_data=f"case_view:{c.get('id')}")])
    # Add craft entry inside cases menu
    buttons.append([InlineKeyboardButton(text="🔑 Крафт — собрать ключ", callback_data="cases_craft")])
    buttons.append([InlineKeyboardButton(text="🏠 Главное меню", callback_data="cases_to_menu")])
    kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    await _edit_or_send_kb(message, "<b>Кейсы 🎁</b>\n\nВыберите кейс для открытия или соберите ключ:", kb)


async def show_craft_menu(message: Message) -> None:
    fragments = await get_item_qty(message.from_user.id if message.from_user else 0, 'fragment')
    keys = await get_item_qty(message.from_user.id if message.from_user else 0, 'key')
    need_raw = await get_setting('craft_fragments_per_key')
    try:
        need = int(need_raw or '5')
    except Exception:
        need = 5
    filled = max(0, min(10, int((fragments / need) * 10))) if need > 0 else 0
    bar = "▰" * filled + "▱" * (10 - filled)
    text = (
        "<b>Крафт 🔑</b>\n\n"
        f"🧩 <b>Фрагменты:</b> {fragments}/{need}  [{bar}]\n"
        f"🔑 <b>Ключи:</b> {keys}\n\n"
        "Соберите нужное количество фрагментов и нажмите 'Скрафтить ключ'.\n"
        "Фрагменты выпадают при открытии кейсов."
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✨ Скрафтить ключ", callback_data="craft_make")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="craft_back")],
    ])
    await _edit_or_send_kb(message, text, kb)

async def show_stats(message: Message) -> None:
    # Кэширование отключено для максимальной скорости
    # Получаем данные из базы
    total = await get_total_users()
    banned = await get_total_banned()
    with_ref = await get_total_with_referrer()
    first_join = await get_first_join_date()
    daily_joins = await get_daily_joins(7)
    
    daily = daily_joins

    daily_lines = "\n".join([f"{d}: <b>{c}</b>" for d, c in daily]) or "—"

    # Упрощенная статистика выводов
    total_withdrawn = 0
    successful_withdrawals = 0

    text = (
        "<b>📊 Статистика бота</b>\n\n"
        f"<b>Всего пользователей:</b> {total}\n"
        f"<b>Забанено:</b> {banned}\n"
        f"<b>С реферером:</b> {with_ref}\n"
        f"<b>Первая регистрация:</b> {first_join or '—'}\n\n"
        f"<b>💰 Выводы:</b>\n"
        f"<b>Всего выведено:</b> {total_withdrawn/100:.2f} ⭐️\n"
        f"<b>Успешных выводов:</b> {successful_withdrawals}\n\n"
        "<b>Регистрации за последние 7 дней</b>:\n" + daily_lines
    )
    await _edit_or_send(message, text)


async def show_events_menu(message: Message) -> None:
    """Show events management menu"""
    events = await get_all_events()
    active_event = await get_active_event()
    
    if not events:
        # Create inline keyboard for events management even when no events
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Создать событие", callback_data="event_create")],
            [InlineKeyboardButton(text="📋 Все события", callback_data="event_list")],
            [InlineKeyboardButton(text="🎯 Активировать", callback_data="event_activate")],
            [InlineKeyboardButton(text="⏹ Деактивировать", callback_data="event_deactivate")]
        ])
        
        # Send message with inline keyboard
        sent = await message.answer(
            "<b>🎉 Управление событиями</b>\n\n"
            "📝 <b>Событий пока нет</b>\n\n"
            "🎯 <b>Создайте первое событие!</b>", 
            reply_markup=kb,
            link_preview_options=LinkPreviewOptions(is_disabled=True)
        )
        _remember_last(message.chat.id, sent.message_id)
        # Keep reply keyboard visible alongside inline keyboard
        try:
            await _ensure_main_keyboard(message)
        except Exception:
            pass
        return
    
    # Create events list
    events_text = ""
    for event in events:
        status = "🟢 Активно" if event.get('is_active') else "⚪ Неактивно"
        events_text += f"📅 <b>{event['title']}</b> {status}\n"
    
    active_info = ""
    if active_event:
        active_info = f"\n🎉 <b>Активное событие:</b>\n{active_event['title']}\n"
        if active_event.get('topup_bonus_percent', 0) > 0:
            active_info += f"💰 Пополнение: +{active_event['topup_bonus_percent']}%\n"
        if active_event.get('referral_bonus_cents', 0) > 0:
            active_info += f"👥 Реферал: +{(active_event['referral_bonus_cents']/100):.2f}⭐️\n"
        if active_event.get('gem_bonus', 0) > 0:
            active_info += f"💎 Кристаллы: +{active_event['gem_bonus']}\n"
    
    text = (
        f"<b>🎉 Управление событиями</b>\n\n"
        f"📋 <b>Все события:</b>\n{events_text}"
        f"{active_info}\n"
        f"🎯 <b>Выберите действие:</b>"
    )
    
    # Create inline keyboard for events management
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Создать событие", callback_data="event_create")],
        [InlineKeyboardButton(text="📋 Все события", callback_data="event_list")],
        [InlineKeyboardButton(text="🎯 Активировать", callback_data="event_activate")],
        [InlineKeyboardButton(text="⏹ Деактивировать", callback_data="event_deactivate")]
    ])
    
    # Send message with inline keyboard
    sent = await message.answer(
        text, 
        reply_markup=kb,
        link_preview_options=LinkPreviewOptions(is_disabled=True)
    )
    _remember_last(message.chat.id, sent.message_id)
    # Keep reply keyboard visible alongside inline keyboard
    try:
        await _ensure_main_keyboard(message)
    except Exception:
        pass


# Events callback handlers
async def cb_event_create(callback: CallbackQuery) -> None:
    """Start creating a new event"""
    if not _is_admin(callback.from_user.id if callback.from_user else None):
        return
    
    try:
        await callback.answer()
    except Exception:
        pass
    
    # Set admin state for event creation
    uid = callback.from_user.id if callback.from_user else None
    _admin_set_state(uid, "event_wait_title")
    
    sent = await callback.message.answer(
        "<b>🎉 Создание события</b>\n\n"
        "📝 <b>Шаг 1/6:</b> Название события\n\n"
        "💬 <b>Введите название события:</b>\n"
        "<i>Например: \"Новогодний хот-сейл\"</i>", 
        reply_markup=build_admin_menu(),
        link_preview_options=LinkPreviewOptions(is_disabled=True)
    )
    _remember_last(callback.message.chat.id, sent.message_id)


async def cb_event_list(callback: CallbackQuery) -> None:
    """Show all events"""
    if not _is_admin(callback.from_user.id if callback.from_user else None):
        return
    
    try:
        await callback.answer()
    except Exception:
        pass
    
    events = await get_all_events()
    if not events:
        sent = await callback.message.answer(
            "<b>📋 Все события</b>\n\n"
            "📝 <b>Событий пока нет</b>", 
            reply_markup=build_admin_menu(),
            link_preview_options=LinkPreviewOptions(is_disabled=True)
        )
        _remember_last(callback.message.chat.id, sent.message_id)
        return
    
    events_text = ""
    for event in events:
        status = "🟢 Активно" if event.get('is_active') else "⚪ Неактивно"
        events_text += f"📅 <b>{event['title']}</b> {status}\n"
        if event.get('description'):
            events_text += f"   📝 {event['description'][:50]}{'...' if len(event.get('description', '')) > 50 else ''}\n"
        events_text += "\n"
    
    sent = await callback.message.answer(
        f"<b>📋 Все события</b>\n\n{events_text}", 
        reply_markup=build_admin_menu(),
        link_preview_options=LinkPreviewOptions(is_disabled=True)
    )
    _remember_last(callback.message.chat.id, sent.message_id)
async def cb_event_activate(callback: CallbackQuery) -> None:
    """Activate an event"""
    if not _is_admin(callback.from_user.id if callback.from_user else None):
        return
    
    try:
        await callback.answer()
    except Exception:
        pass
    
    events = await get_all_events()
    if not events:
        sent = await callback.message.answer(
            "<b>🎯 Активация события</b>\n\n"
            "📝 <b>Событий нет</b>", 
            reply_markup=build_admin_menu(),
            link_preview_options=LinkPreviewOptions(is_disabled=True)
        )
        _remember_last(callback.message.chat.id, sent.message_id)
        return
    
    # Create keyboard with events
    buttons = []
    for event in events:
        if not event.get('is_active'):
            buttons.append([InlineKeyboardButton(
                text=f"📅 {event['title']}", 
                callback_data=f"event_activate_id:{event['id']}"
            )])
    
    if not buttons:
        sent = await callback.message.answer(
            "<b>🎯 Активация события</b>\n\n"
            "🟢 <b>Все события уже активны</b>", 
            reply_markup=build_admin_menu(),
            link_preview_options=LinkPreviewOptions(is_disabled=True)
        )
        _remember_last(callback.message.chat.id, sent.message_id)
        return
    
    kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    sent = await callback.message.answer(
        "<b>🎯 Активация события</b>\n\n"
        "📋 <b>Выберите событие для активации:</b>", 
        reply_markup=kb,
        link_preview_options=LinkPreviewOptions(is_disabled=True)
    )
    _remember_last(callback.message.chat.id, sent.message_id)


async def cb_event_deactivate(callback: CallbackQuery) -> None:
    """Deactivate current event"""
    if not _is_admin(callback.from_user.id if callback.from_user else None):
        return
    
    try:
        await callback.answer()
    except Exception:
        pass
    
    active_event = await get_active_event()
    if not active_event:
        sent = await callback.message.answer(
            "<b>⏹ Деактивация события</b>\n\n"
            "⚪ <b>Нет активных событий</b>", 
            reply_markup=build_admin_menu(),
            link_preview_options=LinkPreviewOptions(is_disabled=True)
        )
        _remember_last(callback.message.chat.id, sent.message_id)
        return
    
    await deactivate_event(active_event['id'])
    sent = await callback.message.answer(
        f"<b>⏹ Событие деактивировано</b>\n\n"
        f"📅 <b>{active_event['title']}</b> больше не активно", 
        reply_markup=build_admin_menu(),
        link_preview_options=LinkPreviewOptions(is_disabled=True)
    )
    _remember_last(callback.message.chat.id, sent.message_id)


async def cb_event_activate_id(callback: CallbackQuery) -> None:
    """Activate specific event by ID"""
    if not _is_admin(callback.from_user.id if callback.from_user else None):
        return
    
    try:
        await callback.answer()
    except Exception:
        pass
    
    try:
        event_id = int(callback.data.split(":")[1])
        await activate_event(event_id)
        
        # Get event details
        events = await get_all_events()
        event = next((e for e in events if e['id'] == event_id), None)
        
        if event:
            sent = await callback.message.answer(
                f"<b>🎯 Событие активировано!</b>\n\n"
                f"📅 <b>{event['title']}</b> теперь активно\n\n"
                f"🎉 <b>Пользователи увидят это событие при входе в бот</b>", 
                reply_markup=build_admin_menu(),
                link_preview_options=LinkPreviewOptions(is_disabled=True)
            )
            _remember_last(callback.message.chat.id, sent.message_id)
        else:
            sent = await callback.message.answer(
                "<b>❌ Ошибка</b>\n\n"
                "📝 <b>Событие не найдено</b>", 
                reply_markup=build_admin_menu(),
                link_preview_options=LinkPreviewOptions(is_disabled=True)
            )
            _remember_last(callback.message.chat.id, sent.message_id)
    except Exception as e:
        sent = await callback.message.answer(
            "<b>❌ Ошибка</b>\n\n"
            f"📝 <b>Не удалось активировать событие</b>", 
            reply_markup=build_admin_menu(),
            link_preview_options=LinkPreviewOptions(is_disabled=True)
        )
        _remember_last(callback.message.chat.id, sent.message_id)


async def show_active_event(message: Message) -> None:
    """Show active event details"""
    active_event = await get_active_event()
    if not active_event:
        await _edit_or_send(message, "<b>Нет активных событий</b>")
        return
    
    # Build event text
    event_text = f"<b>🎉 {active_event['title']}</b>\n\n"
    if active_event.get('description'):
        event_text += f"{active_event['description']}\n\n"
    
    # Show bonuses
    bonuses = []
    if active_event.get('topup_bonus_percent', 0) > 0:
        bonuses.append(f"💰 Пополнение: +{active_event['topup_bonus_percent']}%")
    if active_event.get('referral_bonus_cents', 0) > 0:
        bonuses.append(f"👥 Реферал: +{(active_event['referral_bonus_cents']/100):.2f}⭐️")
    if active_event.get('gem_bonus', 0) > 0:
        bonuses.append(f"💎 Кристаллы: +{active_event['gem_bonus']}")
    
    if bonuses:
        event_text += f"🎁 <b>Бонусы:</b>\n" + "\n".join(bonuses) + "\n\n"
    
    event_text += "⚡ <b>Успей принять участие!</b>"
    
    # Delete user message
    await _delete_user_message(message)
    
    # Send with photo if available
    photo_id = active_event.get('photo_id')
    last_id = _get_last(message.chat.id)
    
    if photo_id:
        # Try to edit existing message with photo
        if last_id:
            try:
                media = InputMediaPhoto(media=photo_id, caption=event_text, parse_mode=ParseMode.HTML)
                await message.bot.edit_message_media(
                    chat_id=message.chat.id,
                    message_id=last_id,
                    media=media
                )
                return
            except Exception:
                try:
                    await message.bot.delete_message(chat_id=message.chat.id, message_id=last_id)
                except Exception:
                    pass
        sent = await message.answer_photo(
            photo=photo_id,
            caption=event_text,
            link_preview_options=LinkPreviewOptions(is_disabled=True)
        )
        _remember_last(message.chat.id, sent.message_id)
        # Send keyboard separately to keep it visible
        await _ensure_main_keyboard(message)
        return
    else:
        # Text only - try to edit first
        if last_id:
            try:
                await message.bot.edit_message_text(
                    chat_id=message.chat.id,
                    message_id=last_id,
                    text=event_text,
                    link_preview_options=LinkPreviewOptions(is_disabled=True)
                )
                return
            except TelegramBadRequest:
                # Could be a photo message, delete it
                try:
                    await message.bot.delete_message(chat_id=message.chat.id, message_id=last_id)
                except Exception:
                    pass
        
        sent = await message.answer(
            event_text,
            link_preview_options=LinkPreviewOptions(is_disabled=True)
        )
    _remember_last(message.chat.id, sent.message_id)
    
    # Send keyboard separately to keep it visible
    await _ensure_main_keyboard(message)


async def show_lottery(message: Message) -> None:
    lot = await get_active_lottery()
    if not lot:
        # Delete user message
        await _delete_user_message(message)
        await _edit_or_send(
            message,
            (
            "<b>Розыгрыши 🎟️</b>\n\n"
            "<i>Сейчас активных розыгрышей нет.</i>\n\n"
            "🗓 Следите за анонсами — совсем скоро запустим новый!\n"
            "💡 Хотите участвовать чаще? Открывайте кейсы и будьте активнее — розыгрыши появляются чаще при высокой активности." 
            )
        )
        return
    total = await get_total_tickets(lot['id'])
    participants = await get_total_participants(lot['id'])
    user_tickets = await get_user_ticket_count(lot['id'], message.from_user.id if message.from_user else 0)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎟️ Купить билет — 1💎", callback_data=f"lot_buy:{lot['id']}")],
        [InlineKeyboardButton(text="🎫 Мои билеты", callback_data=f"lot_my:{lot['id']}"), InlineKeyboardButton(text="🔄 Обновить", callback_data=f"lot_refresh:{lot['id']}")]
    ])
    limit_txt = (f"\n<b>👥 Участников:</b> {participants}"
                 + (f" / {lot.get('max_participants')}" if lot.get('max_participants') else ""))
    winners_count = lot.get('winners_count', 3)
    caption = (
        "<b>🎟️ Розыгрыш</b>\n\n"
        f"{lot['title']}\n\n"
        f"<b>📈 Билетов всего:</b> {total}"
        + limit_txt + "\n"
        f"<b>🏆 Победителей:</b> {winners_count}\n"
        f"<b>🎫 Ваши билеты:</b> {user_tickets}/3\n\n"
        "<i>Купите до 3 билетов, чтобы увеличить шансы на победу.</i>"
    )
    
    # Delete user message
    await _delete_user_message(message)
    
    last_id = _get_last(message.chat.id)
    
    if lot.get('photo_id'):
        # Try to edit existing message with photo
        if last_id:
            try:
                media = InputMediaPhoto(media=lot['photo_id'], caption=caption, parse_mode=ParseMode.HTML)
                await message.bot.edit_message_media(
                    chat_id=message.chat.id,
                    message_id=last_id,
                    media=media,
                    reply_markup=kb
                )
                # ensure reply keyboard is visible alongside inline keyboard
                await _ensure_main_keyboard(message)
                return
            except Exception:
                try:
                    await message.bot.delete_message(chat_id=message.chat.id, message_id=last_id)
                except Exception:
                    pass
        
        # Send new photo message
        sent = await message.bot.send_photo(
            chat_id=message.chat.id, 
            photo=lot['photo_id'], 
            caption=caption, 
            parse_mode=ParseMode.HTML, 
            reply_markup=kb
        )
        _remember_last(message.chat.id, sent.message_id)
        # ensure reply keyboard is visible alongside inline keyboard
        await _ensure_main_keyboard(message)
        return
    
    # No photo - use text message with inline keyboard
    if last_id:
        try:
            await message.bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=last_id,
                text=caption,
                reply_markup=kb,
                link_preview_options=LinkPreviewOptions(is_disabled=True)
            )
            # ensure reply keyboard is visible alongside inline keyboard
            try:
                await _ensure_main_keyboard(message)
            except Exception:
                pass
            return
        except TelegramBadRequest:
            pass
        except Exception:
            pass
    
    sent = await message.answer(caption, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
    _remember_last(message.chat.id, sent.message_id)
    # keep reply keyboard visible alongside inline keyboard
    try:
        await _ensure_main_keyboard(message)
    except Exception:
        pass


async def show_tasks(message: Message) -> None:
    tasks = await get_active_tasks()
    if not tasks:
        # Delete user message
        await _delete_user_message(message)
        await _edit_or_send(message, "<b>Задания 📚</b>\n\n<b>Сейчас заданий нет.</b>")
        return
    
    user_id = message.from_user.id if message.from_user else 0
    current_index = _task_current_index.get(user_id, 0)
    
    # Ensure index is within bounds
    if current_index >= len(tasks):
        current_index = 0
        _task_current_index[user_id] = 0
    
    t = tasks[current_index]
    if t.get('type') == 'join_chat':
        title = t.get('title') or 'Подписка'
        link = t.get('link') or ''
        reward = ''
        if int(t.get('reward_cents') or 0) > 0:
            reward_amount = int(t.get('reward_cents'))/100
            # Убираем лишние нули
            reward += f"{reward_amount:g} ⭐️ "
        if int(t.get('reward_gems') or 0) > 0:
            reward += f"{int(t.get('reward_gems'))} 💎"
        
        # Build navigation buttons
        buttons = []
        if link:
            buttons.append([InlineKeyboardButton(text="🔗 Перейти", url=link)])
        
        # Task navigation buttons
        nav_buttons = []
        if len(tasks) > 1:
            if current_index > 0:
                nav_buttons.append(InlineKeyboardButton(text="⬅️", callback_data=f"task_prev:{current_index}"))
            if current_index < len(tasks) - 1:
                nav_buttons.append(InlineKeyboardButton(text="➡️", callback_data=f"task_next:{current_index}"))
        
        if nav_buttons:
            buttons.append(nav_buttons)
        
        buttons.append([InlineKeyboardButton(text="✅ Проверить", callback_data=f"task_check:{t['id']}")])
        
        kb = InlineKeyboardMarkup(inline_keyboard=buttons)
        text = f"<b>Задания 📚</b>\n\n<b>{title}</b>\nНаграда: {reward or '—'}" + (f"\nСсылка: {link}" if link else "")
        if len(tasks) > 1:
            text += f"\n\n📄 Задание {current_index + 1} из {len(tasks)}"
        
        # Delete user message
        await _delete_user_message(message)
        
        last_id = _get_last(message.chat.id)
        if last_id:
            try:
                await message.bot.edit_message_text(chat_id=message.chat.id, message_id=last_id, text=text, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
                # ensure reply keyboard is visible alongside inline keyboard
                try:
                    is_admin = _is_admin(message.from_user.id if message.from_user else None)
                    active_event = await get_active_event()
                    has_active_event = active_event is not None
                    await _ensure_main_keyboard(message)
                except Exception:
                    pass
                return
            except TelegramBadRequest:
                # Could be a photo message, delete it
                try:
                    await message.bot.delete_message(chat_id=message.chat.id, message_id=last_id)
                except Exception:
                    pass
        is_admin = _is_admin(message.from_user.id if message.from_user else None)
        active_event = await get_active_event()
        has_active_event = active_event is not None
        
        sent = await message.answer(text, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
        _remember_last(message.chat.id, sent.message_id)
        
        # Send keyboard separately to keep it visible
        await _ensure_main_keyboard(message)


# ---- Gems purchase flow ----
_buy_state: dict[int, dict] = {}


async def buy_gems_start(message: Message, user_id: int | None = None) -> None:
    uid = user_id if user_id is not None else (message.from_user.id if message.from_user else 0)
    _buy_state[uid] = {"state": "wait_amount"}
    price = await get_gem_price_cents()
    text = (
        f"<b>Покупка 💎</b>\n\n<b>Цена 1💎:</b> {price/100:.2f} ₽\n"
        "<b>Сколько хотите купить?</b> Введите число, например 10"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отменить", callback_data="buy_cancel")]])
    last_id = _get_last(message.chat.id)
    if last_id:
        try:
            await message.bot.edit_message_text(chat_id=message.chat.id, message_id=last_id, text=text, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
            return
        except Exception:
            pass
    try:
        sent = await message.answer(text, reply_markup=kb)
        _remember_last(message.chat.id, sent.message_id)
    except Exception:
        pass

# ---- Withdraw flow ----
_withdraw_state: dict[int, dict] = {}


async def process_withdraw_input(message: Message) -> bool:
    uid = message.from_user.id if message.from_user else 0
    st = _withdraw_state.get(uid)
    if not st:
        return False
    if st.get("state") == "wait_amount":
        # parse amount in stars (float), convert to cents
        try:
            amount_text = (message.text or '').replace(',', '.').strip()
            parts = amount_text.split()
            amount_val = float(parts[0])
            amount_cents = int(round(amount_val * 100))
        except Exception:
            await _edit_or_send(message, "<b>Введите сумму в формате 100 или 100.50</b>")
            return True
        user = await get_user(uid)
        bal = int((user or {}).get("balance", 0))
        if amount_cents <= 0 or amount_cents > bal:
            # Inform user clearly (edit/send main view + visible chat message)
            await _edit_or_send(message, f"<b>Сумма недопустима. Доступно: {bal/100:.2f} ⭐️</b>")
            try:
                await message.bot.send_message(message.chat.id, f"<b>Недостаточно средств. Доступно: {bal/100:.2f} ⭐️</b>", parse_mode=ParseMode.HTML)
            except Exception:
                pass
            return True
        st.update({"amount_cents": amount_cents, "state": "wait_method"})
        # Show method selection with cancel
        text_sel = (
            "<b>Вывод звёзд</b> — <i>шаг 2/2</i>\n\n"
            f"<b>Сумма:</b> {amount_cents/100:.2f} ⭐️\n\n"
            "Нажмите, чтобы продолжить:"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🌟 Звёзды — продолжить", callback_data="withdraw_stars")],
            [InlineKeyboardButton(text="❌ Отменить", callback_data="withdraw_cancel")],
        ])
        last_id = _get_last(message.chat.id)
        if last_id:
            try:
                await message.bot.edit_message_text(chat_id=message.chat.id, message_id=last_id, text=text_sel, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
                return True
            except Exception:
                pass
        try:
            sent = await message.answer(text_sel, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
            _remember_last(message.chat.id, sent.message_id)
        except Exception:
            pass
        return True
    elif st.get("state") == "wait_method":
        # User pressed text button "Звёзды" via callback; ignore free text here
        # Create withdrawal immediately without review
        amount_cents = int(st.get("amount_cents", 0))
        
        # ФИНАЛЬНАЯ ПРОВЕРКА БАЛАНСА перед созданием заявки
        user = await get_user(uid)
        bal = int((user or {}).get("balance", 0))
        if amount_cents <= 0 or amount_cents > bal:
            await _edit_or_send(message, f"<b>❌ Ошибка: недостаточно средств!</b>\n\n<b>Доступно:</b> {bal/100:.2f} ⭐️\n<b>Запрошено:</b> {amount_cents/100:.2f} ⭐️")
            _withdraw_state.pop(uid, None)
            return True
        
        wid = await create_withdraw(uid, amount_cents, "stars", None)  # No review at creation
        # Reserve funds immediately
        try:
            await add_balance_cents(uid, -amount_cents)
        except Exception:
            pass
        _withdraw_state.pop(uid, None)
        
        # Create confirmation message with cancel button
        cancel_kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отменить заявку", callback_data=f"withdraw_cancel:{wid}")]
        ])
        
        await _edit_or_send(message, 
            f"🎉 <b>ЗАЯВКА НА ВЫВОД СОЗДАНА!</b> 🎉\n\n"
            f"🆔 <b>Номер заявки:</b> #{wid}\n"
            f"💰 <b>Сумма к выводу:</b> <b>{amount_cents/100:.2f} ⭐️</b>\n"
            f"⏰ <b>Время создания:</b> {datetime.now().strftime('%d.%m.%Y в %H:%M')}\n\n"
            f"🔔 <b>Статус:</b> <i>Ожидает подтверждения администратора</i>\n"
            f"📋 <b>Что дальше?</b> Администратор рассмотрит вашу заявку в ближайшее время\n\n"
            f"💡 <b>Совет:</b> Вы можете отменить заявку, если передумали",
            reply_markup=cancel_kb
        )
        return True
    return False


async def process_buy_input(message: Message) -> bool:
    uid = message.from_user.id if message.from_user else 0
    st = _buy_state.get(uid)
    if not st:
        return False
    if st.get("state") != "wait_amount":
        # CryptoBot purchase flow
        if st.get("state") == "wait_crypto_amount":
            try:
                grams = int((message.text or '').strip())
                if grams <= 0:
                    raise ValueError
            except Exception:
                await _delete_user_message(message)
                await _edit_or_send(message, "<b>Введите целое число.</b>")
                return True
            # Clean up user's message after successful parse
            await _delete_user_message(message)
            price = await get_gem_price_cents()
            amount_rub = grams * price / 100.0
            # For MVP we create a local placeholder invoice and show instructions to pay via CryptoBot
            # In future, integrate API createInvoice to generate pay link directly
            local_id = await create_crypto_invoice(message.from_user.id if message.from_user else 0, "USDT", f"{amount_rub:.2f}", None, None, grams)
            pay_text = (
                "<b>Покупка через CryptoBot</b>\n\n"
                f"<b>Вы покупаете:</b> {grams} 💎\n"
                f"<b>К оплате:</b> {amount_rub:.2f} ₽\n"
                "Счёт выставлю в RUB; оплатить можно криптой: <i>USDT/TON/BTC/ETH/LTC/BNB/TRX/USDC</i>.\n"
                "Нажмите 'Создать счёт CryptoBot', получите ссылку и оплатите, затем — 'Проверить оплату'.\n\n"
                f"<b>ID заявки:</b> <code>{local_id}</code>"
            )
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔗 Создать счёт CryptoBot", callback_data=f"crypto_make:{local_id}")],
                [InlineKeyboardButton(text="🔄 Проверить оплату", callback_data=f"crypto_check:{local_id}")],
                [InlineKeyboardButton(text="❌ Отменить", callback_data="buy_cancel")]
            ])
            last_id = _get_last(message.chat.id)
            if last_id:
                try:
                    await message.bot.edit_message_text(chat_id=message.chat.id, message_id=last_id, text=pay_text, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
                except Exception:
                    await _edit_or_send(message, pay_text)
            else:
                try:
                    sent = await message.answer(pay_text, reply_markup=kb)
                    _remember_last(message.chat.id, sent.message_id)
                except Exception:
                    pass
            _buy_state.pop(uid, None)
            return True
        return False
    # cancel support
    if (message.text or '').strip().lower() in {"отмена", "cancel"}:
        _buy_state.pop(uid, None)
        await _edit_or_send(message, "<b>Покупка отменена.</b>")
        return True
    try:
        grams = int((message.text or '').strip())
    except Exception:
        await _delete_user_message(message)
        await _edit_or_send(message, "<b>Введите целое число.</b>")
        return True
    if grams <= 0:
        await _delete_user_message(message)
        await _edit_or_send(message, "<b>Количество должно быть > 0</b>")
        return True
    # Clean up user's message after successful parse
    await _delete_user_message(message)
    price = await get_gem_price_cents()
    amount_cents = grams * price
    topup_id = await create_topup(uid, grams, amount_cents, minutes_expire=30)
    req = await get_bank_requisites()
    text = (
        "<b>Покупка 💎</b>\n\n"
        f"<b>Количество:</b> {grams} 💎\n"
        f"<b>Сумма к оплате:</b> {amount_cents/100:.2f} ₽\n"
        f"<b>Реквизиты:</b> {html.escape(req)}\n"
        f"<b>Время на оплату:</b> 30 минут\n\n"
        f"После оплаты нажмите: /paid_{topup_id}"
    )
    # Show cancel inline button
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Я оплатил", callback_data=f"topup_paid:{topup_id}")],
        [InlineKeyboardButton(text="❌ Отменить", callback_data=f"topup_cancel:{topup_id}")]
    ])
    last_id = _get_last(message.chat.id)
    if last_id:
        try:
            await message.bot.edit_message_text(chat_id=message.chat.id, message_id=last_id, text=text, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
        except Exception:
            await _edit_or_send(message, text)
    else:
        try:
            sent = await message.answer(text, reply_markup=kb)
            _remember_last(message.chat.id, sent.message_id)
        except Exception:
            pass
    _buy_state.pop(uid, None)
    return True


# ---- Admin state and handlers (button flows) ----
_admin_state: dict[int, dict] = {}


def _admin_set_state(user_id: int, state: str, payload: dict | None = None) -> None:
    _admin_state[user_id] = {"state": state, "payload": payload or {}}


def _admin_clear_state(user_id: int | None) -> None:
    if not user_id:
        return
    _admin_state.pop(user_id, None)


def check_spam_protection(user_id: int) -> tuple[bool, str]:
    """Минимальная проверка спама"""
    current_time = time.time()
    
    # Только критический спам - очень быстрые запросы
    user_requests = _user_requests[user_id]
    recent_count = sum(1 for req in user_requests if current_time - req < 0.3)
    
    if recent_count >= 5:  # Очень строгий лимит
        return True, "Слишком быстро"
    
    # Добавляем запрос
    user_requests.append(current_time)
    
    # Очищаем старые
    if len(user_requests) > 10:
        user_requests.clear()
    
    return False, ""


def is_user_spam_blocked(user_id: int) -> bool:
    """Проверяет, заблокирован ли пользователь за спам"""
    return _user_limits[user_id] > time.time()


def block_user_for_spam(user_id: int) -> None:
    """Блокирует пользователя за спам"""
    _user_limits[user_id] = time.time() + SPAM_COOLDOWN
    print(f"[ANTI-SPAM] Пользователь {user_id} заблокирован на {SPAM_COOLDOWN} секунд")


def get_cached_response(cache_key: str) -> Optional[dict]:
    """Получает кэшированный ответ"""
    if cache_key in _response_cache:
        cached_data, timestamp = _response_cache[cache_key]
        if time.time() - timestamp < _cache_ttl:
            return cached_data
        else:
            del _response_cache[cache_key]
    return None


def set_cached_response(cache_key: str, data: dict) -> None:
    """Сохраняет ответ в кэш"""
    _response_cache[cache_key] = (data, time.time())


def clear_old_cache() -> None:
    """Очищает старый кэш"""
    current_time = time.time()
    keys_to_remove = []
    for key, (_, timestamp) in _response_cache.items():
        if current_time - timestamp > _cache_ttl:
            keys_to_remove.append(key)
    for key in keys_to_remove:
        del _response_cache[key]


def mark_update_as_seen(user_id: int) -> None:
    """Отмечает, что пользователь видел последнее обновление"""
    _update_notifications[user_id] = time.time()


def has_new_updates(user_id: int) -> bool:
    """Проверяет, есть ли новые обновления для пользователя"""
    last_seen = _update_notifications.get(user_id, 0)
    # Считаем, что есть новые обновления, если пользователь не заходил больше 24 часов
    return time.time() - last_seen > 86400  # 24 часа


def get_update_notification_text() -> str:
    """Возвращает текст уведомления об обновлениях"""
    return """
🆕 <b>Обновления бота!</b>

✨ <b>Что нового:</b>
• 🛡️ <b>Защита от спама</b> - бот теперь защищен от перегрузки
• ⚡ <b>Ускоренная работа</b> - кнопки отвечают быстрее
• 🎰 <b>Улучшенные кейсы</b> - более справедливые награды
• 🔧 <b>Стабильность</b> - исправлены ошибки с базой данных

💡 <b>Совет:</b> Теперь бот работает стабильнее и быстрее!

<i>Спасибо за использование нашего бота! 🚀</i>
    """


async def send_update_to_all_users(bot: Bot) -> None:
    """Отправляет уведомление об обновлениях всем пользователям"""
    try:
        # Получаем всех пользователей
        all_users = await get_all_user_ids()
        update_text = get_update_notification_text()
        
        sent_count = 0
        failed_count = 0
        
        for user_id in all_users:
            try:
                await bot.send_message(user_id, update_text)
                sent_count += 1
                # Небольшая задержка между отправками
                await asyncio.sleep(0.1)
            except Exception:
                failed_count += 1
        
        print(f"[UPDATE] Отправлено уведомлений: {sent_count}, ошибок: {failed_count}")
        
    except Exception as e:
        print(f"[UPDATE] Ошибка массовой рассылки: {e}")


def _admin_has_state(user_id: int | None) -> bool:
    return bool(user_id and user_id in _admin_state)
def _admin_get_state(user_id: int | None) -> dict | None:
    if not user_id:
        return None
    return _admin_state.get(user_id)


async def admin_panel(message: Message) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        await _edit_or_send(message, "Недостаточно прав.")
        return
    _admin_clear_state(message.from_user.id)
    await _edit_or_send_kb(
        message,
        "<b>🔐 Админка</b>\nВыбери действие:",
        build_admin_menu(),
    )


async def admin_button_handler(message: Message, label: str) -> None:
    uid = message.from_user.id if message.from_user else None
    if not _is_admin(uid):
        return
    # Normalize label variants to be tolerant to minor differences/whitespace
    label_norm = (label or '').strip()
    print(f"[DEBUG] admin_button_handler вызван с label='{label_norm}' для пользователя {uid}")
    print(f"[DEBUG] Проверяем кнопку '🎮 Игра в канале на приз': {label_norm == '🎮 Игра в канале на приз'}")
    logging.info("admin_button_handler invoked with label=%s by uid=%s", label_norm, uid)
    if 'кейсы' in label_norm.lower() and 'управлен' in label_norm.lower():
        label = "🎁 Кейсы — управление"
    elif 'кейсы' in label_norm.lower() and 'шанс' in label_norm.lower():
        label = "🎁 Кейсы — шансы"
    elif 'крафт' in label_norm.lower() or 'крафт' in label_norm.lower():
        label = "🔑 Крафт — настройки"
    if label == "👁 Профиль":
        _admin_set_state(uid, "info_wait_id")
        await _edit_or_send_kb(message, 
            "<b>👁 Просмотр профиля</b>\n\n"
            "🔍 <b>Введите ID пользователя:</b>\n"
            "<i>Например: 123456789</i>", 
            build_admin_menu())
    elif label == "📣 Рассылка":
        _admin_set_state(uid, "broadcast_wait_text")
        await _edit_or_send_kb(message, 
            "<b>📣 Рассылка сообщений</b>\n\n"
            "💬 <b>Введите текст рассылки:</b>\n"
            "<i>Сообщение будет отправлено всем незабаненным пользователям</i>", 
            build_admin_menu())
    elif label == "📞 Диалоги поддержки":
        _admin_clear_state(uid)
        # Get statistics
        open_count = await get_support_open_count()
        assigned_count = await get_support_assigned_count()
        
        buttons = [
            [InlineKeyboardButton(text=f"🆕 Открытые ({open_count})", callback_data="support_list:open")],
            [InlineKeyboardButton(text=f"💬 Взятые в работу ({assigned_count})", callback_data="support_list:assigned")],
            [InlineKeyboardButton(text="✅ Закрытые (последние 20)", callback_data="support_list:closed")],
            [InlineKeyboardButton(text="📊 Все (последние 30)", callback_data="support_list:all")],
        ]
        kb = InlineKeyboardMarkup(inline_keyboard=buttons)
        
        text = (
            "<b>📞 Управление диалогами поддержки</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🆕 <b>Открытых:</b> {open_count}\n"
            f"💬 <b>В работе:</b> {assigned_count}\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "<i>Выберите категорию для просмотра:</i>"
        )
        await _edit_or_send_kb(message, text, kb)
    elif label == "💸 Управление пополнениями":
        _admin_clear_state(uid)
        # Get topup statistics
        from db import get_recent_topups
        all_topups = await get_recent_topups(limit=100)
        
        # Filter by status
        pending_topups = [t for t in all_topups if t.get('status') == 'pending']
        pending_count = len(pending_topups)
        
        buttons = [
            [InlineKeyboardButton(text=f"⏳ Ожидают ({pending_count})", callback_data="topups_list:pending")],
            [InlineKeyboardButton(text="✅ Одобренные (последние 20)", callback_data="topups_list:approved")],
            [InlineKeyboardButton(text="❌ Отклонённые (последние 20)", callback_data="topups_list:rejected")],
            [InlineKeyboardButton(text="📊 Все (последние 30)", callback_data="topups_list:all")],
        ]
        kb = InlineKeyboardMarkup(inline_keyboard=buttons)
        
        total_gems = sum(t.get('gems', 0) for t in pending_topups)
        total_amount = sum(t.get('amount_cents', 0) for t in pending_topups)
        
        text = (
            "<b>💸 Управление пополнениями</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"⏳ <b>Ожидают обработки:</b> {pending_count}\n"
            f"💎 <b>Всего гемов:</b> {total_gems}\n"
            f"💰 <b>Общая сумма:</b> {total_amount/100:.2f} ⭐\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "<i>Выберите категорию для просмотра:</i>"
        )
        await _edit_or_send_kb(message, text, kb)
    elif label == "💳 Управление балансами":
        _admin_clear_state(uid)
        await _edit_or_send_kb(message, 
            "<b>💳 Управление балансами</b>\n\n"
            "⚖️ <b>Выберите действие:</b>\n"
            "<i>Выдача, забор или пополнение баланса пользователей</i>", 
            build_balance_menu())
    elif label == "💰 Пополнить":
        _admin_set_state(uid, "topup_wait_id")
        await _edit_or_send_kb(message, "<b>💰 Пополнить</b>\n\n<b>Введите ID пользователя для пополнения:</b>", build_balance_menu())
    elif label == "➕ Выдать":
        _admin_set_state(uid, "give_wait_id")
        await _edit_or_send_kb(message, "<b>➕ Выдать</b>\n\n<b>Кому выдать? Введите ID пользователя:</b>", build_balance_menu())
    elif label == "➖ Забрать":
        _admin_set_state(uid, "take_wait_id")
        await _edit_or_send_kb(message, "<b>➖ Забрать</b>\n\n<b>У кого забрать? Введите ID пользователя:</b>", build_balance_menu())
    elif label == "💎 Выдать":
        _admin_set_state(uid, "gems_give_wait_id")
        await _edit_or_send_kb(message, "<b>💎 Выдать</b>\n\n<b>Кому выдать? Введите ID пользователя:</b>", build_balance_menu())
    elif label == "💎 Забрать":
        _admin_set_state(uid, "gems_take_wait_id")
        await _edit_or_send_kb(message, "<b>💎 Забрать</b>\n\n<b>У кого забрать? Введите ID пользователя:</b>", build_balance_menu())
    elif label == "🚫 Бан":
        _admin_set_state(uid, "ban_wait_id")
        await _edit_or_send_kb(message, "<b>🚫 Бан</b>\n\n<b>Введите ID пользователя для бана:</b>", build_admin_menu())
    elif label == "✅ Разбан":
        _admin_set_state(uid, "unban_wait_id")
        await _edit_or_send_kb(message, "<b>✅ Разбан</b>\n\n<b>Введите ID пользователя для разбана:</b>", build_balance_menu())
    elif label == "📢 Уведомление об обновлениях":
        _admin_clear_state(uid)
        await _edit_or_send_kb(message, 
            "<b>📢 Уведомление об обновлениях</b>\n\n"
            "Отправить уведомление об обновлениях всем пользователям?\n\n"
            "<i>Это займет некоторое время в зависимости от количества пользователей.</i>", 
            InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ Отправить всем", callback_data="admin_send_update")],
                [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_back")]
            ])
        )
    elif label == "🗑 Удалить пользователя":
        _admin_set_state(uid, "delete_wait_id")
        await _edit_or_send_kb(message, "<b>🗑 Удаление пользователя</b>\n\n<b>Введите ID пользователя для полного удаления:</b>", build_admin_menu())
    elif label == "🎯 Реф. бонус":
        bonus = await get_ref_bonus_cents()
        _admin_set_state(uid, "ref_bonus_wait_value")
        await _edit_or_send_kb(message, f"<b>🎯 Реф. бонус</b>\n\n<b>Текущий бонус:</b> {(bonus/100):.2f} ⭐️\n<b>Введите новое значение (например 1.25):</b>", build_admin_menu())
    elif label == "🎉 Создать розыгрыш":
        print(f"[DEBUG] Обработка кнопки '🎉 Создать розыгрыш' для пользователя {uid}")
        await _edit_or_send_kb(message, 
            "<b>🎉 Создание розыгрыша</b>\n\n"
            "<b>Используйте команду:</b>\n"
            "<code>/lottery create \"Название\" \"Описание\" 22 -1002863627478 123 \"Приз\"</code>\n\n"
            "<b>Параметры:</b>\n"
            "• Название розыгрыша\n"
            "• Описание\n"
            "• Количество лайков для запуска\n"
            "• ID канала (например: -1002863627478)\n"
            "• ID поста\n"
            "• Приз\n\n"
            "<b>Пример:</b>\n"
            "<code>/lottery create \"Розыгрыш мишки\" \"Получи мишку!\" 22 -1002863627478 123 \"Фирменный мишка Telegram\"</code>\n\n"
            "<b>💡 Или используйте:</b>\n"
            "<code>/lottery quick \"Название\"</code> - быстрое создание с дефолтными значениями", 
            build_admin_menu()
        )
    elif label == "🎮 Игра в канале на приз":
        print(f"[DEBUG] Обработка кнопки '🎮 Игра в канале на приз' для пользователя {uid}")
        print(f"[DEBUG] Устанавливаем состояние 'game_wait_title' для пользователя {uid}")
        _admin_set_state(uid, "game_wait_title")
        print(f"[DEBUG] Отправляем сообщение пользователю {uid}")
        await _edit_or_send_kb(message, 
            "<b>🎮 Создание игры в канале на приз</b>\n\n"
            "<b>📝 Шаг 1/6:</b> Название игры\n\n"
            "<b>💬 Введите название игры:</b>\n"
            "<i>Например: \"Розыгрыш мишки Telegram\"</i>", 
            build_admin_menu()
        )
        print(f"[DEBUG] Сообщение отправлено пользователю {uid}")
    elif label == "🎮 Управление играми":
        # Получаем все активные игры
        from db import get_all_lotteries
        lotteries = await get_all_lotteries()
        
        active_games = [l for l in lotteries if l.get('status') in ['waiting', 'active']]
        
        if not active_games:
            await _edit_or_send_kb(message, 
                "<b>🎮 Управление играми</b>\n\n"
                "<b>📊 Статус:</b> Нет активных игр\n\n"
                "<b>🎯 Доступные действия:</b>\n"
                "• Создать новую игру через \"🎮 Игра в канале на приз\"\n"
                "• Проверить все игры командой <code>/lottery status</code>\n\n"
                "<b>⚙️ Команды управления:</b>\n"
                "• <code>/lottery status</code> - показать все игры\n"
                "• <code>/lottery stop</code> - остановить все игры\n"
                "• <code>/lottery check</code> - проверить лайки", 
                build_admin_menu()
            )
        else:
            games_text = ""
            for game in active_games:
                status_emoji = "⏳" if game.get('status') == 'waiting' else "🎮"
                games_text += f"{status_emoji} <b>ID {game['id']}</b> - {game.get('title', 'Без названия')}\n"
                games_text += f"   📺 Канал: {game.get('channel_id', 'Не указан')}\n"
                games_text += f"   🎁 Приз: {game.get('prize', 'Не указан')}\n"
                games_text += f"   ❤️ Лайков: {game.get('target_likes', 0)}\n\n"
            
            await _edit_or_send_kb(message, 
                f"<b>🎮 Управление играми</b>\n\n"
                f"<b>📊 Активных игр:</b> {len(active_games)}\n\n"
                f"{games_text}"
                f"<b>⚙️ Команды управления:</b>\n"
                f"• <code>/lottery stop</code> - остановить ВСЕ игры\n"
                f"• <code>/lottery stop {active_games[0]['id']}</code> - остановить игру ID {active_games[0]['id']}\n"
                f"• <code>/lottery status</code> - подробный статус\n"
                f"• <code>/lottery check</code> - проверить лайки", 
                build_admin_menu()
            )
    elif label == "🎟️ Создать розыгрыш":
        print(f"[DEBUG] Обработка кнопки '🎟️ Создать розыгрыш' для пользователя {uid}")
        _admin_set_state(uid, "lottery_wait_title")
        await _edit_or_send_kb(message, 
            "<b>🎟️ Создание розыгрыша с билетами</b>\n\n"
            "<b>📝 Шаг 1/4:</b> Название розыгрыша\n\n"
            "<b>💬 Введите название розыгрыша:</b>\n"
            "<i>Например: \"Розыгрыш мишки Telegram\"</i>", 
            build_admin_menu()
        )
    elif label == "🎛 Управление розыгрышем":
        lot = await get_active_lottery()
        if not lot:
            await _edit_or_send_kb(message, "<b>Сейчас нет активного розыгрыша.</b>", build_admin_menu())
            return
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⏹ Остановить", callback_data=f"lot_stop:{lot['id']}"), InlineKeyboardButton(text="🏆 Выбрать победителя", callback_data=f"lot_pick:{lot['id']}")]])
        await _edit_or_send_kb(message, f"<b>Активный розыгрыш #{lot['id']}</b>\n{lot['title']}", kb)
    elif label == "🎉 События":
        await show_events_menu(message)
    elif label == "🔗 Обязательные каналы":
        _admin_set_state(uid, "subs_menu")
        channels = await list_mandatory_channels()
        if not channels:
            text = "<b>🔗 Обязательные каналы</b>\n\nПока список пуст. Добавьте канал по ID.\n\nОтправьте: <code>add -1001234567890 Название</code>\nИли удалите: <code>del -1001234567890</code>"
        else:
            lines = ["<b>🔗 Обязательные каналы</b>", ""]
            for ch in channels:
                lines.append(f"• <code>{ch.get('channel_id')}</code> — {html.escape(ch.get('title') or '')}")
            lines.append("\nДобавить: <code>add -1001234567890 Название</code>")
            lines.append("Удалить: <code>del -1001234567890</code>")
            text = "\n".join(lines)
        await _edit_or_send_kb(message, text, build_admin_menu())
    elif label == "📊 Статистика":
        await show_stats(message)
    elif label == "🧾 Логи действий":
        actions = await get_recent_actions(50)
        lines = []
        for a in actions:
            who = f"@{a.get('user_id')}"
            kind = a.get('kind')
            payload = html.escape(a.get('payload') or '')
            ts = a.get('created_at')
            lines.append(f"<code>{ts}</code> — <b>{kind}</b> — {who}: {payload}")
        text = ("<b>🧾 Последние действия</b> (50)\n\n" + ("\n".join(lines) or "—"))
        await _edit_or_send_kb(message, text, build_admin_menu())
    elif label == "📈 Полная статистика":
        total = await get_total_users()
        banned = await get_total_banned()
        with_ref = await get_total_with_referrer()
        first_join = await get_first_join_date()
        daily = await get_daily_joins(30)
        online = await get_online_users(5)
        online_txt = "\n".join([f"• @{(u.get('username') or '—')} (ID {u.get('user_id')}), {u.get('updated_at')}" for u in online]) or "—"
        daily_lines = "\n".join([f"{d}: <b>{c}</b>" for d,c in daily]) or "—"
        text = (
            "<b>📈 Полная статистика</b>\n\n"
            f"Всего пользователей: <b>{total}</b>\n"
            f"Забанено: <b>{banned}</b>\n"
            f"С реферером: <b>{with_ref}</b>\n"
            f"Первая регистрация: {first_join or '—'}\n\n"
            f"<b>Онлайн (за 5 мин)</b>:\n{online_txt}\n\n"
            f"<b>Регистрации за 30 дней</b>:\n{daily_lines}"
        )
        await _edit_or_send_kb(message, text, build_admin_menu())
    elif label == "📈 Полная статистика":
        total = await get_total_users()
        banned = await get_total_banned()
        with_ref = await get_total_with_referrer()
        first_join = await get_first_join_date()
        daily = await get_daily_joins(30)
        online = await get_online_users(5)
        online_txt = "\n".join([f"• @{(u.get('username') or '—')} (ID {u.get('user_id')}), {u.get('updated_at')}" for u in online]) or "—"
        daily_lines = "\n".join([f"{d}: <b>{c}</b>" for d,c in daily]) or "—"
        text = (
            "<b>📈 Полная статистика</b>\n\n"
            f"Всего пользователей: <b>{total}</b>\n"
            f"Забанено: <b>{banned}</b>\n"
            f"С реферером: <b>{with_ref}</b>\n"
            f"Первая регистрация: {first_join or '—'}\n\n"
            f"<b>Онлайн (за 5 мин)</b>:\n{online_txt}\n\n"
            f"<b>Регистрации за 30 дней</b>:\n{daily_lines}"
        )
        await _edit_or_send_kb(message, text, build_admin_menu())
    elif label == "🧾 Логи действий":
        actions = await get_recent_actions(50)
        lines = []
        for a in actions:
            who = f"@{a.get('user_id')}"
            kind = a.get('kind')
            payload = html.escape(a.get('payload') or '')
            ts = a.get('created_at')
            lines.append(f"<code>{ts}</code> — <b>{kind}</b> — {who}: {payload}")
        text = (
            "<b>🧾 Последние действия</b> (50)\n\n" + ("\n".join(lines) or "—")
        )
        await _edit_or_send_kb(message, text, build_admin_menu())
    elif label == "🧩 Фичи":
        if not _is_dev(uid):
            await _edit_or_send_kb(message, "<b>Доступно только разработчику.</b>", build_admin_menu())
            return
        # показать все флаги главного меню
        flags = [
            ("bonus", "Бонус 💰", await get_feature_flag("bonus")),
            ("withdraw", "Вывод 🎁", await get_feature_flag("withdraw")),
            ("shop", "Магазин 🛒", await get_feature_flag("shop")),
            ("support", "Поддержка 🧑🏼‍🔧", await get_feature_flag("support")),
            ("earn", "Заработать ⭐️", await get_feature_flag("earn")),
            ("top", "Топ 🏆", await get_feature_flag("top")),
            ("lottery", "Розыгрыши 🎟️", await get_feature_flag("lottery")),
            ("tasks", "Задания 📚", await get_feature_flag("tasks")),
            ("profile", "Профиль 👤", await get_feature_flag("profile")),
        ]
        
        # Создаем inline клавиатуру с кнопками переключения
        keyboard_buttons = []
        for flag_key, flag_name, is_enabled in flags:
            status_emoji = "🟢" if is_enabled else "🔴"
            action = "off" if is_enabled else "on"
            keyboard_buttons.append([InlineKeyboardButton(
                text=f"{status_emoji} {flag_name}",
                callback_data=f"toggle_flag:{flag_key}:{action}"
            )])
        
        # Dev-only panels
        keyboard_buttons.append([InlineKeyboardButton(text="🧷 Лента выплат/пополнений", callback_data="dev_feed")])
        keyboard_buttons.append([InlineKeyboardButton(text="✍️ Быстрые тексты", callback_data="dev_templates")])
        keyboard_buttons.append([InlineKeyboardButton(text="🔍 Модерация логов", callback_data="dev_logs")])
        keyboard_buttons.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_back")])
        
        kb = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        text = "<b>🧩 Управление функциями</b>\n\n🟢 = Включено\n🔴 = Отключено\n\nНажмите на функцию для переключения:"
        await _edit_or_send_kb(message, text, kb)
    elif label == "🎰 Диапазон бонуса":
        mn, mx = await get_bonus_range_cents()
        _admin_set_state(uid, "bonus_range_wait")
        await _edit_or_send_kb(
            message,
            f"<b>🎰 Диапазон бонуса</b>\n\n<b>Текущий:</b> {mn/100:.2f}–{mx/100:.2f} ⭐️\n<b>Введите новый диапазон в формате 0.30-1.50:</b>",
            build_admin_menu(),
        )
    elif label == "⏱ КД бонуса (мин)":
        cur = await get_bonus_cooldown_minutes()
        _admin_set_state(uid, "bonus_cd_wait")
        await _edit_or_send_kb(
            message,
            f"<b>⏱ Кулдаун бонуса</b>\n\n<b>Текущий:</b> {cur} минут\n<b>Введите новое значение в минутах (например 720):</b>",
            build_admin_menu(),
        )
    elif label == "💎 Реквизиты":
        _admin_set_state(uid, "bank_req_wait")
        current = await get_bank_requisites()
        await _edit_or_send_kb(message, f"<b>💎 Реквизиты</b>\n\n<b>Текущие:</b> {html.escape(current)}\n<b>Отправьте новые реквизиты одним сообщением:</b>", build_admin_menu())
    elif label == "💎 Цена 1💎":
        price = await get_gem_price_cents()
        _admin_set_state(uid, "gem_price_wait")
        await _edit_or_send_kb(message, f"<b>💎 Цена 1💎</b>\n\n<b>Текущая:</b> {price/100:.2f} ₽\n<b>Введите новую цену, например 1.50:</b>", build_admin_menu())
    elif label == "🎁 Кейсы — шансы":
        try:
            happy_ch = float((await get_setting('cases_happy_chance_pct')) or '3')
            happy_dur = int((await get_setting('cases_happy_duration_sec')) or '60')
            happy_boost = float((await get_setting('cases_happy_boost_pct')) or '25')
            fragment_drop = float((await get_setting('craft_fragment_drop_pct')) or '5')
        except Exception:
            happy_ch, happy_dur, happy_boost = 3.0, 60, 25.0
            fragment_drop = 5.0
        _admin_set_state(uid, 'cases_happy_menu')
        text = (
            "<b>🎁 Кейсы — настройки шансов</b>\n\n"
            f"🔥 Шанс запуска счастливой минуты: <b>{happy_ch:.1f}%</b>\n"
            f"⏱ Длительность счастливой минуты: <b>{happy_dur}s</b>\n"
            f"📈 Буст наград во время счаст. минуты: <b>{happy_boost:.0f}%</b>\n"
            f"🧩 Шанс выпадения фрагмента: <b>{fragment_drop:.1f}%</b>\n\n"
            "Выберите, что изменить:"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Изм. шанс запуска", callback_data="cases_set:happy_chance")],
            [InlineKeyboardButton(text="Изм. длительность", callback_data="cases_set:happy_dur")],
            [InlineKeyboardButton(text="Изм. буст", callback_data="cases_set:happy_boost")],
            [InlineKeyboardButton(text="Изм. шанс фрагмента", callback_data="cases_set:fragment_drop")],
        ])
        await _edit_or_send_kb(message, text, kb)
    elif label == "🎁 Кейсы — управление":
        # Show admin management for cases
        cases = await get_all_cases()
        if not cases:
            await _edit_or_send_kb(message, "<b>🎁 Кейсы — управление</b>\n\nНет кейсов в базе.", build_admin_menu())
            return
        lines = ["<b>🎁 Кейсы — управление</b>", ""]
        keyboard_buttons = []
        for c in cases:
            sid = c.get('id')
            name = html.escape(str(c.get('name') or '—'))
            active = '🟢' if int(c.get('is_active') or 0) == 1 else '⚪'
            lines.append(f"{active} <b>{name}</b> — <code>{sid}</code>")
            keyboard_buttons.append([InlineKeyboardButton(text=f"Тоггл {sid}", callback_data=f"case_toggle:{sid}")])
            keyboard_buttons.append([InlineKeyboardButton(text=f"Удалить {sid}", callback_data=f"case_del:{sid}")])
        keyboard_buttons.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_back")])
        text_out = "\n".join(lines)
        await _edit_or_send_kb(message, text_out, InlineKeyboardMarkup(inline_keyboard=keyboard_buttons))
    elif label == "🔑 Крафт — настройки":
        need = int((await get_setting('craft_fragments_per_key')) or '5')
        drop = float((await get_setting('craft_fragment_drop_pct')) or '8')
        _admin_set_state(uid, "craft_wait_param")
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Изм. фрагм./ключ", callback_data="craft_set:need")],
            [InlineKeyboardButton(text="Изм. шанс дропа", callback_data="craft_set:drop")],
        ])
        await _edit_or_send_kb(message, f"<b>🔑 Крафт — настройки</b>\n\n🧩 На ключ: {need}\n🎯 Шанс дропа: {drop:.1f}%\n\nВыберите, что изменить:", kb)
    elif label == "⚙️ Вывод — комиссия":
        cur = await get_withdraw_fee_percent()
        _admin_set_state(uid, "withdraw_fee_wait")
        await _edit_or_send_kb(message, f"<b>⚙️ Комиссия вывода</b>\n\n<b>Текущая:</b> {cur}%\n<b>Введите новую комиссию (0..100):</b>", build_admin_menu())
    elif label == "⚙️ Вывод — канал":
        cur = await get_withdraw_channel_id()
        _admin_set_state(uid, "withdraw_channel_wait")
        await _edit_or_send_kb(message, f"<b>⚙️ Канал/группа для заявок</b>\n\n<b>Текущий:</b> <code>{cur or '—'}</code>\n<b>Отправьте ID, @username или ссылку t.me/...:</b>", build_admin_menu())
    elif label == "⚙️ Вывод — канал успешных":
        cur = await get_withdraw_success_channel_id()
        _admin_set_state(uid, "withdraw_success_channel_wait")
        await _edit_or_send_kb(message, f"<b>⚙️ Канал успешных выплат</b>\n\n<b>Текущий:</b> <code>{cur or '—'}</code>\n<b>Отправьте ID, @username или ссылку t.me/...:</b>", build_admin_menu())
    elif label == "💳 Лог пополнений — канал":
        cur = await get_payments_log_channel_id()
        _admin_set_state(uid, "payments_log_channel_wait")
        await _edit_or_send_kb(message, f"<b>💳 Канал лога пополнений</b>\n\n<b>Текущий:</b> <code>{cur or '—'}</code>\n<b>Отправьте ID, @username или ссылку t.me/... или перешлите сообщение из канала.</b>", build_admin_menu())
    elif label == "🧪 Тест — канал заявок":
        chat = await get_withdraw_channel_id()
        if not chat:
            await _edit_or_send_kb(message, "<b>Канал заявок не задан.</b>", build_admin_menu())
        else:
            try:
                await message.bot.send_message(
                    chat,
                    (
                        "<b>✅ Канал модерации выводов настроен</b>\n"
                        "Бот может публиковать сюда заявки на вывод со встроенными кнопками '✅/❌'.\n"
                        "Для полного теста — создайте заявку через 'Вывести звезды 🎁'."
                    ),
                    link_preview_options=LinkPreviewOptions(is_disabled=True)
                )
                await _edit_or_send_kb(message, "<b>Тест отправлен в канал заявок.</b>", build_admin_menu())
            except Exception as e:
                await _edit_or_send_kb(message, f"<b>Ошибка отправки:</b> <code>{html.escape(str(e))}</code>", build_admin_menu())
    elif label == "🧪 Тест — канал успешных":
        chat = await get_withdraw_success_channel_id()
        if not chat:
            await _edit_or_send_kb(message, "<b>Канал успешных не задан.</b>", build_admin_menu())
        else:
            try:
                await message.bot.send_message(
                    chat,
                    (
                        "<b>✅ Канал успешных выплат настроен</b>\n"
                        "Теперь работаем по серьезному\n"
                        "Готово к полному тесту."
                    ),
                    link_preview_options=LinkPreviewOptions(is_disabled=True)
                )
                await _edit_or_send_kb(message, "<b>Тест отправлен в канал успешных.</b>", build_admin_menu())
            except Exception as e:
                await _edit_or_send_kb(message, f"<b>Ошибка отправки:</b> <code>{html.escape(str(e))}</code>", build_admin_menu())
    else:
        print(f"[DEBUG] Неизвестная кнопка: '{label}' для пользователя {uid}")
        await _edit_or_send_kb(message, f"<b>❌ Неизвестная кнопка:</b> {label}", build_admin_menu())


async def admin_flow_input(message: Message) -> bool:
    uid = message.from_user.id if message.from_user else None
    st = _admin_get_state(uid)
    if not st:
        return False
    state = st.get("state")
    text = (message.text or "").strip()

    def parse_id(s: str) -> int | None:
        try:
            return int(s)
        except Exception:
            return None

    def parse_cents(s: str) -> int | None:
        try:
            return int(round(float(s.replace(',', '.')) * 100))
        except Exception:
            return None

    if state == "subs_menu":
        cmd = (message.text or "").strip()
        parts = cmd.split(maxsplit=2)
        if len(parts) >= 2 and parts[0].lower() == "add":
            try:
                cid = int(parts[1])
                title = parts[2] if len(parts) >= 3 else ""
                await add_mandatory_channel(cid, title)
                await _edit_or_send_kb(message, "<b>Канал добавлен.</b>", build_admin_menu())
            except Exception:
                await _edit_or_send_kb(message, "<b>Ошибка формата. Пример:</b> add -1001234567890 Название", build_admin_menu())
            return True
        if len(parts) >= 2 and parts[0].lower() == "del":
            try:
                cid = int(parts[1])
                await delete_mandatory_channel(cid)
                await _edit_or_send_kb(message, "<b>Канал удалён.</b>", build_admin_menu())
            except Exception:
                await _edit_or_send_kb(message, "<b>Ошибка. Пример:</b> del -1001234567890", build_admin_menu())
            return True
        await _edit_or_send_kb(message, "<b>Неизвестная команда.</b> Пример: add -100.. Название | del -100..", build_admin_menu())
        return True
    if state == "info_wait_id":
        user_id = parse_id(text)
        if not user_id:
            await _edit_or_send_kb(message, "<b>ID должен быть числом.</b>\n<b>Попробуй ещё раз:</b>", build_admin_menu())
            return True
        data = await get_user(user_id)
        if not data:
            await _edit_or_send_kb(message, "<b>Пользователь не найден</b>", build_admin_menu())
            _admin_clear_state(uid)
            return True
        balance = f"{(int(data.get('balance',0))/100):.2f}"
        uname = ("@" + data.get("username")) if data.get("username") else "—"
        fname = ((data.get("first_name") or "") + " " + (data.get("last_name") or "")).strip() or "—"
        banned = "Да" if int(data.get("is_banned") or 0) == 1 else "Нет"
        text_out = (
            "<b>👁 Профиль пользователя</b>\n\n"
            f"<b>ID:</b> <code>{data.get('user_id')}</code>\n"
            f"<b>Username:</b> {uname}\n"
            f"<b>Имя:</b> {html.escape(fname)}\n"
            f"<b>Баланс:</b> {balance} ⭐️\n"
            f"<b>Бан:</b> {banned}\n"
            f"<b>Создан:</b> {data.get('created_at')}\n"
            f"<b>Активность:</b> {data.get('updated_at')}\n"
        )
        await _edit_or_send_kb(message, text_out, build_admin_menu())
        return True
    if state == "withdraw_fee_wait":
        try:
            fee = int(text)
            await set_withdraw_fee_percent(fee)
            await _edit_or_send_kb(message, f"<b>Комиссия установлена:</b> {fee}%", build_admin_menu())
        except Exception:
            await _edit_or_send_kb(message, "<b>Неверное значение. Укажите целое число 0..100</b>", build_admin_menu())
        _admin_clear_state(uid)
        return True
    if state == "withdraw_channel_wait":
        try:
            chat_id: int | None = _extract_forward_chat_id(message)
            if chat_id is None:
                chat_id = await _resolve_chat_id_from_input(message.bot, text)
            await set_withdraw_channel_id(int(chat_id))
            await _edit_or_send_kb(message, f"<b>Канал установлен:</b> <code>{chat_id}</code>", build_admin_menu())
        except Exception:
            await _edit_or_send_kb(message, "<b>Не удалось распознать канал.</b> Отправьте ID, @username, ссылку t.me/... или перешлите сообщение из канала сюда.", build_admin_menu())
        _admin_clear_state(uid)
        return True
    if state == "withdraw_success_channel_wait":
        try:
            chat_id: int | None = _extract_forward_chat_id(message)
            if chat_id is None:
                chat_id = await _resolve_chat_id_from_input(message.bot, text)
            await set_withdraw_success_channel_id(int(chat_id))
            await _edit_or_send_kb(message, f"<b>Канал успешных выплат установлен:</b> <code>{chat_id}</code>", build_admin_menu())
        except Exception:
            await _edit_or_send_kb(message, "<b>Не удалось распознать канал.</b> Отправьте ID, @username, ссылку t.me/... или перешлите сообщение из канала сюда.", build_admin_menu())
        _admin_clear_state(uid)
        return True
    if state == "payments_log_channel_wait":
        try:
            chat_id: int | None = _extract_forward_chat_id(message)
            if chat_id is None:
                chat_id = await _resolve_chat_id_from_input(message.bot, text)
            await set_payments_log_channel_id(int(chat_id))
            await _edit_or_send_kb(message, f"<b>Канал лога пополнений установлен:</b> <code>{chat_id}</code>", build_admin_menu())
        except Exception:
            await _edit_or_send_kb(message, "<b>Не удалось распознать канал.</b> Отправьте ID, @username, ссылку t.me/... или перешлите сообщение из канала сюда.", build_admin_menu())
        _admin_clear_state(uid)
        return True
        _admin_clear_state(uid)
        return True

    if state in {"give_wait_id", "take_wait_id", "topup_wait_id", "gems_give_wait_id", "gems_take_wait_id"}:
        user_id = parse_id(text)
        if not user_id:
            await _edit_or_send_kb(message, "<b>ID должен быть числом.</b>\n<b>Попробуй ещё раз:</b>", build_balance_menu())
            return True
        st["payload"]["target_id"] = user_id
        next_state = (
            "give_wait_amount" if state == "give_wait_id" else (
                "take_wait_amount" if state == "take_wait_id" else (
                    "topup_wait_amount" if state == "topup_wait_id" else (
                        "gems_give_wait_amount" if state == "gems_give_wait_id" else "gems_take_wait_amount"
                    )
                )
            )
        )
        _admin_set_state(uid, next_state, st["payload"])
        await _edit_or_send_kb(message, "<b>Введите сумму (например 1.25):</b>", build_balance_menu())
        return True

    if state in {"give_wait_amount", "take_wait_amount", "topup_wait_amount", "gems_give_wait_amount", "gems_take_wait_amount"}:
        cents = parse_cents(text)
        if state.startswith("gems_"):
            # для gems принимаем целое
            try:
                gems = int(text)
            except Exception:
                await _edit_or_send_kb(message, "<b>Сумма неверна.</b>\n<b>Введите целое число:</b>", build_balance_menu())
                return True
        elif cents is None:
            await _edit_or_send_kb(message, "<b>Сумма неверна.</b>\n<b>Введите заново, например 1.25:</b>", build_balance_menu())
            return True
        target_id = st["payload"].get("target_id")
        if not target_id:
            _admin_clear_state(uid)
            return True
        if state.startswith("gems_"):
            delta_g = gems if state == "gems_give_wait_amount" else -gems
            await add_gems(target_id, delta_g)
            try:
                admin_uname = ("@" + (message.from_user.username or "")) if message.from_user and message.from_user.username else str(message.from_user.id)
                sign = "+" if delta_g > 0 else "-"
                await message.bot.send_message(target_id, f"<b>💎 Изменение Gems</b>\n\n<b>Сумма:</b> {sign}{abs(delta_g)} 💎\n<b>Админ:</b> {admin_uname}")
            except Exception:
                pass
            await _edit_or_send_kb(message, f"<b>Готово.</b>\n<b>Операция с Gems выполнена для пользователя {target_id}.</b>", build_balance_menu())
        else:
            # Apply change for stars money
            delta = (cents if state in {"give_wait_amount", "topup_wait_amount"} else -cents)
            await add_balance_cents(target_id, delta)
            try:
                admin_uname = ("@" + (message.from_user.username or "")) if message.from_user and message.from_user.username else str(message.from_user.id)
                action = "пополнение" if state == "topup_wait_amount" else ("начисление" if state == "give_wait_amount" else "списание")
                sign = "+" if delta > 0 else "-"
                await message.bot.send_message(target_id, f"<b>💳 Изменение баланса</b>\n\n<b>Действие:</b> {action}\n<b>Сумма:</b> {sign}{(abs(delta)/100):.2f} ⭐️\n<b>Админ:</b> {admin_uname}")
            except Exception:
                pass
            await _edit_or_send_kb(message, f"<b>Готово.</b>\n<b>Операция выполнена для пользователя {target_id}.</b>", build_balance_menu())
        _admin_clear_state(uid)
        return True

    if state in {"ban_wait_id", "unban_wait_id"}:
        user_id = parse_id(text)
        if not user_id:
            await _edit_or_send_kb(message, "<b>ID должен быть числом.</b>\n<b>Попробуй ещё раз:</b>", build_admin_menu())
            return True
        await set_ban(user_id, state == "ban_wait_id")
        await _edit_or_send_kb(message, ("<b>Пользователь забанен</b>" if state == "ban_wait_id" else "<b>Пользователь разбанен</b>"), build_admin_menu())
        _admin_clear_state(uid)
        return True

    if state == "delete_wait_id":
        user_id = parse_id(text)
        if not user_id:
            await _edit_or_send_kb(message, "<b>ID должен быть числом.</b>\n<b>Попробуй ещё раз:</b>", build_admin_menu())
            return True
        st["payload"]["delete_user_id"] = user_id
        _admin_set_state(uid, "delete_wait_password", st["payload"])
        await _edit_or_send_kb(message, "<b>Подтверждение</b>\n\n<b>Введите пароль админа из кода (КОД ТОЛЬКО У TG: @PALMARON):</b>", build_admin_menu())
        return True

    if state == "delete_wait_password":
        pwd_env = os.getenv("DELETE_PASSWORD", "")
        if not pwd_env or text != pwd_env:
            await _edit_or_send_kb(message, "<b>Пароль неверный.</b>", build_admin_menu())
            _admin_clear_state(uid)
            return True
        target_id = st["payload"].get("delete_user_id")
        await delete_user_full(int(target_id))
        try:
            await message.bot.send_message(uid, f"<b>Аккаунт {target_id} удалён полностью.</b>")
        except Exception:
            pass
        # Лог в консоль
        logging.info("[ADMIN] user %s fully deleted by %s", target_id, uid)
        _admin_clear_state(uid)
        return True

    if state == "broadcast_wait_text":
        payload = text
        ids = await get_all_user_ids(include_banned=False)
        sent = 0
        for rid in ids:
            try:
                await message.bot.send_message(rid, payload)
                sent += 1
            except Exception:
                pass
        await _edit_or_send_kb(message, f"Рассылка отправлена: {sent} из {len(ids)}", build_admin_menu())
        _admin_clear_state(uid)
        return True

    if state == "ref_bonus_wait_value":
        try:
            cents = int(round(float(text.replace(',', '.')) * 100))
        except Exception:
            await _edit_or_send_kb(message, "<b>Неверный формат.</b>\n<b>Введите заново (например 1.25):</b>", build_admin_menu())
            return True
        await set_ref_bonus_cents(cents)
        await _edit_or_send_kb(message, f"<b>Готово.</b>\n<b>Новый реф. бонус: {(cents/100):.2f} ⭐️</b>", build_admin_menu())
        _admin_clear_state(uid)
        return True

    if state == "bonus_range_wait":
        raw = text.replace(' ', '')
        if '-' not in raw:
            await _edit_or_send_kb(message, "<b>Неверный формат.</b> Введите как 0.30-1.50", build_admin_menu())
            return True
        left, right = raw.split('-', 1)
        try:
            min_c = int(round(float(left.replace(',', '.')) * 100))
            max_c = int(round(float(right.replace(',', '.')) * 100))
        except Exception:
            await _edit_or_send_kb(message, "<b>Неверный формат.</b> Введите как 0.30-1.50", build_admin_menu())
            return True
        try:
            await set_bonus_range_cents(min_c, max_c)
        except Exception:
            await _edit_or_send_kb(message, "<b>Диапазон некорректен.</b> Минимум должен быть меньше максимума и > 0.", build_admin_menu())
            return True
        await _edit_or_send_kb(message, f"<b>Готово.</b> Новый диапазон: {min_c/100:.2f}–{max_c/100:.2f} ⭐️", build_admin_menu())
        _admin_clear_state(uid)
        return True

    if state == "bonus_cd_wait":
        try:
            minutes = int(text)
        except Exception:
            await _edit_or_send_kb(message, "<b>Нужно число в минутах.</b>", build_admin_menu())
            return True
        try:
            await set_bonus_cooldown_minutes(minutes)
        except Exception:
            await _edit_or_send_kb(message, "<b>Значение должно быть > 0.</b>", build_admin_menu())
            return True
        await _edit_or_send_kb(message, f"<b>Готово.</b> Новый кулдаун: {minutes} минут", build_admin_menu())
        _admin_clear_state(uid)
        return True

    if state == "bank_req_wait":
        await set_bank_requisites(text)
        await _edit_or_send_kb(message, "<b>Реквизиты обновлены.</b>", build_admin_menu())
        _admin_clear_state(uid)
        return True

    if state == "gem_price_wait":
        try:
            cents = int(round(float(text.replace(',', '.')) * 100))
        except Exception:
            await _edit_or_send_kb(message, "<b>Неверный формат.</b> Пример: 1.50", build_admin_menu())
            return True
        await set_gem_price_cents(cents)
        await _edit_or_send_kb(message, f"<b>Цена обновлена:</b> {cents/100:.2f} ₽ за 1💎", build_admin_menu())
        _admin_clear_state(uid)
        return True

    # Cases odds settings
    if state == 'cases_happy_chance_wait':
        try:
            val = float(text.replace(',', '.'))
            if val < 0 or val > 100:
                raise ValueError
            await set_setting('cases_happy_chance_pct', str(val))
            await _edit_or_send_kb(message, f"<b>Шанс запуска:</b> {val:.1f}%", build_admin_menu())
        except Exception:
            await _edit_or_send_kb(message, "<b>Введите число 0..100</b>", build_admin_menu())
        _admin_clear_state(uid)
        return True
    if state == 'cases_happy_dur_wait':
        try:
            dur = int(text)
            if dur < 10 or dur > 3600:
                raise ValueError
            await set_setting('cases_happy_duration_sec', str(dur))
            await _edit_or_send_kb(message, f"<b>Длительность счастливой минуты:</b> {dur}s", build_admin_menu())
        except Exception:
            await _edit_or_send_kb(message, "<b>Введите целые секунды 10..3600</b>", build_admin_menu())
        _admin_clear_state(uid)
        return True
    if state == 'cases_happy_boost_wait':
        try:
            boost = float(text.replace(',', '.'))
            if boost < 0 or boost > 200:
                raise ValueError
            await set_setting('cases_happy_boost_pct', str(boost))
            await _edit_or_send_kb(message, f"<b>Буст:</b> {boost:.0f}%", build_admin_menu())
        except Exception:
            await _edit_or_send_kb(message, "<b>Введите число 0..200</b>", build_admin_menu())
        _admin_clear_state(uid)
        return True
    if state == 'cases_fragment_drop_wait':
        try:
            drop_pct = float(text.replace(',', '.'))
            if drop_pct < 0 or drop_pct > 100:
                raise ValueError
            await set_setting('craft_fragment_drop_pct', str(drop_pct))
            await _edit_or_send_kb(message, f"<b>Шанс выпадения фрагмента:</b> {drop_pct:.1f}%", build_admin_menu())
        except Exception:
            await _edit_or_send_kb(message, "<b>Введите число 0..100</b>", build_admin_menu())
        _admin_clear_state(uid)
        return True

    # Create task flow (join_chat)
    if state == "task_wait_title":
        st["payload"]["title"] = text
        _admin_set_state(uid, "task_wait_link", st["payload"])
        await _edit_or_send_kb(message, "<b>Ссылка-приглашение</b> (t.me/... или любой URL):", build_admin_menu())
        return True
    if state == "task_wait_link":
        st["payload"]["link"] = text
        _admin_set_state(uid, "task_wait_chat", st["payload"])
        await _edit_or_send_kb(message, "<b>ID канала/чата</b> (где бот добавлен) или 'нет':", build_admin_menu())
        return True
    if state == "task_wait_chat":
        raw = text.strip()
        if raw.lower() == "нет":
            chat_id_val = None
        else:
            chat_id_val: int | None = None
            # Accept @username or t.me/username
            if raw.startswith('@') or 't.me/' in raw:
                try:
                    username = raw.split('t.me/', 1)[1] if 't.me/' in raw else raw[1:]
                    chat = await message.bot.get_chat('@' + username if not raw.startswith('@') else raw)
                    chat_id_val = chat.id
                except Exception:
                    chat_id_val = None
            if chat_id_val is None:
                # Try numeric id
                try:
                    rawnum = raw.lstrip('+')
                    num = int(rawnum)
                    if str(num).startswith('-'):
                        chat_id_val = num
                    else:
                        s = str(num)
                        # If admin pasted 100xxxxxxxxxx (without minus) → use -100xxxxxxxxxx
                        if s.startswith('100'):
                            chat_id_val = -num
                        else:
                            # Plain id without -100 → prefix -100
                            chat_id_val = int('-100' + s)
                except Exception:
                    await _edit_or_send_kb(message, "<b>ID/ссылка некорректны.</b> Отправьте @username, t.me/username или числовой ID (можно без -100).", build_admin_menu())
                    return True
        # If provided, verify bot is a member/admin there
        if chat_id_val is not None:
            try:
                me_member = await message.bot.get_chat_member(chat_id_val, message.bot.id)
            except Exception:
                await _edit_or_send_kb(message, "<b>Бот не администратор или не добавлен в этот канал/чат.</b> Добавьте бота (лучше админом) и повторите ввод ID, либо напишите 'нет'.", build_admin_menu())
                return True
        st["payload"]["chat_id"] = chat_id_val
        _admin_set_state(uid, "task_wait_reward", st["payload"])
        await _edit_or_send_kb(message, "<b>Награда</b>: введите только в ⭐️, например '0.30⭐️' (мин. 0.0001⭐️, макс. 99999⭐️)", build_admin_menu())
        return True
    if state == "task_wait_reward":
        raw = text.replace(' ', '')
        rc, rg = 0, 0
        # Parse stars like 0.30⭐️ (only stars supported)
        star_match = re.search(r"([0-9]+(?:[\.,][0-9]+)?)\s*⭐", raw)
        if star_match:
            try:
                stars_val = float(star_match.group(1).replace(',', '.'))
                if stars_val < 0.0001 or stars_val > 99999:
                    raise ValueError
                rc = int(round(stars_val * 100))
            except Exception:
                await _edit_or_send_kb(message, "<b>Неверная сумма ⭐️.</b> Допустимо от 0.0001 до 99999.", build_admin_menu())
                return True
        # Gems не поддерживаем в задачах
        rg = 0
        title = st["payload"].get("title")
        link = st["payload"].get("link")
        chat_id_val = st["payload"].get("chat_id")
        tid = await create_join_task(title, None, chat_id_val, link, rc, rg)
        _admin_clear_state(uid)
        await _edit_or_send_kb(message, f"<b>Задание создано</b> (#{tid}).", build_admin_menu())
        return True

    # Обработка состояний создания игры в канале
    if state == "game_wait_title":
        if not text:
            await _edit_or_send_kb(message, "<b>❌ Название не может быть пустым!</b>\n\n<b>💬 Введите название игры:</b>", build_admin_menu())
            return True
        st["payload"] = {"title": text}
        _admin_set_state(uid, "game_wait_description", st["payload"])
        await _edit_or_send_kb(message, 
            f"<b>🎮 Создание игры в канале на приз</b>\n\n"
            f"<b>📝 Шаг 2/6:</b> Описание игры\n\n"
            f"<b>✅ Название:</b> {text}\n\n"
            f"<b>💬 Введите описание игры:</b>\n"
            f"<i>Например: \"Получи мишку!\"</i>", 
            build_admin_menu()
        )
        return True

    if state == "game_wait_description":
        if not text:
            await _edit_or_send_kb(message, "<b>❌ Описание не может быть пустым!</b>\n\n<b>💬 Введите описание игры:</b>", build_admin_menu())
            return True
        st["payload"]["description"] = text
        _admin_set_state(uid, "game_wait_likes", st["payload"])
        await _edit_or_send_kb(message, 
            f"<b>🎮 Создание игры в канале на приз</b>\n\n"
            f"<b>📝 Шаг 3/6:</b> Количество лайков\n\n"
            f"<b>✅ Название:</b> {st['payload']['title']}\n"
            f"<b>✅ Описание:</b> {text}\n\n"
            f"<b>💬 Введите количество лайков для запуска:</b>\n"
            f"<i>Например: 22</i>", 
            build_admin_menu()
        )
        return True

    if state == "game_wait_likes":
        try:
            likes = int(text)
            if likes <= 0:
                raise ValueError()
        except Exception:
            await _edit_or_send_kb(message, "<b>❌ Количество лайков должно быть положительным числом!</b>\n\n<b>💬 Введите количество лайков:</b>", build_admin_menu())
            return True
        st["payload"]["target_likes"] = likes
        _admin_set_state(uid, "game_wait_channel", st["payload"])
        await _edit_or_send_kb(message, 
            f"<b>🎮 Создание игры в канале на приз</b>\n\n"
            f"<b>📝 Шаг 4/6:</b> ID канала\n\n"
            f"<b>✅ Название:</b> {st['payload']['title']}\n"
            f"<b>✅ Описание:</b> {st['payload']['description']}\n"
            f"<b>✅ Лайки:</b> {likes}\n\n"
            f"<b>💬 Введите ID канала:</b>\n"
            f"<i>Например: -1002863627478</i>", 
            build_admin_menu()
        )
        return True

    if state == "game_wait_channel":
        try:
            channel_id = int(text)
        except Exception:
            await _edit_or_send_kb(message, "<b>❌ ID канала должен быть числом!</b>\n\n<b>💬 Введите ID канала:</b>", build_admin_menu())
            return True
        st["payload"]["channel_id"] = channel_id
        _admin_set_state(uid, "game_wait_prize", st["payload"])
        await _edit_or_send_kb(message, 
            f"<b>🎮 Создание игры в канале на приз</b>\n\n"
            f"<b>📝 Шаг 5/6:</b> Приз\n\n"
            f"<b>✅ Название:</b> {st['payload']['title']}\n"
            f"<b>✅ Описание:</b> {st['payload']['description']}\n"
            f"<b>✅ Лайки:</b> {st['payload']['target_likes']}\n"
            f"<b>✅ Канал:</b> {channel_id}\n\n"
            f"<b>💬 Введите приз:</b>\n"
            f"<i>Например: \"Фирменный мишка Telegram\"</i>", 
            build_admin_menu()
        )
        return True

    if state == "game_wait_prize":
        if not text:
            await _edit_or_send_kb(message, "<b>❌ Приз не может быть пустым!</b>\n\n<b>💬 Введите приз:</b>", build_admin_menu())
            return True
        st["payload"]["prize"] = text
        _admin_set_state(uid, "game_wait_confirm", st["payload"])
        await _edit_or_send_kb(message, 
            f"<b>🎮 Создание игры в канале на приз</b>\n\n"
            f"<b>📝 Шаг 6/6:</b> Подтверждение\n\n"
            f"<b>✅ Название:</b> {st['payload']['title']}\n"
            f"<b>✅ Описание:</b> {st['payload']['description']}\n"
            f"<b>✅ Лайки:</b> {st['payload']['target_likes']}\n"
            f"<b>✅ Канал:</b> {st['payload']['channel_id']}\n"
            f"<b>✅ Приз:</b> {text}\n\n"
            f"<b>🎯 Система будет работать так:</b>\n"
            f"1. Отправится пост с лайками в канал\n"
            f"2. Бот будет отслеживать лайки\n"
            f"3. При достижении {st['payload']['target_likes']} лайков запустится игра\n"
            f"4. Пользователи отправят стикеры 🎰 в комментарии\n"
            f"5. Первый с 777 выиграет приз!\n\n"
            f"<b>💬 Напишите 'да' для создания игры:</b>", 
            build_admin_menu()
        )
        return True

    if state == "game_wait_confirm":
        if text.lower() not in ['да', 'yes', 'y', 'д']:
            await _edit_or_send_kb(message, "<b>❌ Игра не создана.</b> Напишите 'да' для подтверждения или начните заново.", build_admin_menu())
            return True
        
        # Создаем игру
        try:
            lottery_id = await create_lottery(
                st["payload"]["title"],
                st["payload"]["description"],
                st["payload"]["target_likes"],
                st["payload"]["channel_id"],
                0,  # post_id будет установлен после отправки поста
                st["payload"]["prize"]
            )
            
            # Отправляем пост в канал
            try:
                post_text = (
                    f"🎉 <b>{st['payload']['title']}</b> 🎉\n\n"
                    f"{st['payload']['description']}\n\n"
                    f"🎁 <b>Приз:</b> {st['payload']['prize']}\n\n"
                    f"❤️ <b>Нужно лайков:</b> {st['payload']['target_likes']}\n\n"
                    f"🎯 <b>Как играть:</b>\n"
                    f"1. Поставьте лайк ❤️ под этим постом\n"
                    f"2. Когда наберется {st['payload']['target_likes']} лайков, начнется игра\n\n"
                    f"🔥 <b>Удачи всем!</b>"
                )
                
                sent_message = await message.bot.send_message(
                    st["payload"]["channel_id"],
                    post_text,
                    parse_mode="HTML"
                )
                
                # Обновляем post_id в базе
                await update_lottery_post_id(lottery_id, sent_message.message_id)
                
                await _edit_or_send_kb(message, 
                    f"<b>✅ Игра создана и пост отправлен!</b>\n\n"
                    f"<b>🎮 ID игры:</b> {lottery_id}\n"
                    f"<b>📝 Название:</b> {st['payload']['title']}\n"
                    f"<b>📄 Описание:</b> {st['payload']['description']}\n"
                    f"<b>❤️ Лайки:</b> {st['payload']['target_likes']}\n"
                    f"<b>📺 Канал:</b> {st['payload']['channel_id']}\n"
                    f"<b>🎁 Приз:</b> {st['payload']['prize']}\n\n"
                    f"<b>🚀 Игра запущена!</b>\n"
                    f"• Бот отслеживает лайки на посте\n"
                    f"• При достижении {st['payload']['target_likes']} лайков начнется игра\n"
                    f"• Пользователи смогут отправлять стикеры 🎰\n"
                    f"• Первый с 777 выиграет приз!\n\n"
                    f"<b>📊 Статус:</b> Ожидание лайков", 
                    build_admin_menu()
                )
            except Exception as e:
                await _edit_or_send_kb(message, f"<b>❌ Ошибка отправки поста в канал:</b> {e}\n\n<b>Игра создана, но пост не отправлен.</b>", build_admin_menu())
        except Exception as e:
            await _edit_or_send_kb(message, f"<b>❌ Ошибка создания игры:</b> {e}", build_admin_menu())
        
        _admin_clear_state(uid)
        return True

    # Lottery creation flow
    if state == "lottery_wait_title":
        title = text
        st["payload"]["lottery_title"] = title
        _admin_set_state(uid, "lottery_wait_max", st["payload"])
        await _edit_or_send_kb(message, 
            "<b>🎟️ Создание розыгрыша</b>\n\n"
            "👥 <b>Шаг 2/4:</b> Максимум участников\n\n"
            "🔢 <b>Введите максимальное количество участников:</b>\n"
            "<i>Или отправьте \"нет\" чтобы не ограничивать</i>\n\n"
            f"📝 <b>Текст:</b> {title[:50]}{'...' if len(title) > 50 else ''}", 
            build_admin_menu())
        return True

    if state == "lottery_wait_max":
        maxp: Optional[int]
        if text.lower() == "нет":
            maxp = None
        else:
            try:
                maxp = int(text)
                if maxp < 1:
                    await _edit_or_send_kb(message, 
                        "<b>❌ Ошибка</b>\n\n"
                        "🔢 <b>Введите число больше 0 или 'нет':</b>", 
                        build_admin_menu())
                    return True
            except Exception:
                await _edit_or_send_kb(message, 
                    "<b>❌ Ошибка</b>\n\n"
                    "🔢 <b>Введите число или 'нет':</b>", 
                    build_admin_menu())
                return True
        st["payload"]["lottery_maxp"] = maxp
        _admin_set_state(uid, "lottery_wait_photo", st["payload"])
        await _edit_or_send_kb(message, 
            "<b>🎟️ Создание розыгрыша</b>\n\n"
            "📸 <b>Шаг 3/4:</b> Фото розыгрыша\n\n"
            "🖼 <b>Отправьте фото или 'нет':</b>\n"
            "<i>Фото будет отображаться в розыгрыше</i>\n\n"
            f"{st['payload'].get('lottery_title', '')[:30]}{'...' if len(st['payload'].get('lottery_title', '')) > 30 else ''}\n"
            f"👥 <b>Участников:</b> {maxp if maxp else 'Без ограничений'}", 
            build_admin_menu())
        return True

    if state == "lottery_wait_photo":
        title = st["payload"].get("lottery_title")
        maxp = st["payload"].get("lottery_maxp")
        photo_id = None
        if message.photo:
            photo_id = message.photo[-1].file_id
        elif text.lower() == "нет":
            photo_id = None
        st["payload"]["lottery_photo"] = photo_id
        _admin_set_state(uid, "lottery_wait_winners", st["payload"])
        await _edit_or_send_kb(message, 
            "<b>🎟️ Создание розыгрыша</b>\n\n"
            "🏆 <b>Шаг 4/4:</b> Количество победителей\n\n"
            "🔢 <b>Сколько победителей выбрать?</b>\n"
            "<i>Введите число (например: 3, 5, 10)</i>\n\n"
            f"{title[:30]}{'...' if len(title) > 30 else ''}\n"
            f"👥 <b>Участников:</b> {maxp if maxp else 'Без ограничений'}\n"
            f"📸 <b>Фото:</b> {'✅ Есть' if photo_id else '❌ Нет'}", 
            build_admin_menu())
        return True

    if state == "lottery_wait_winners":
        title = st["payload"].get("lottery_title")
        maxp = st["payload"].get("lottery_maxp")
        photo_id = st["payload"].get("lottery_photo")
        try:
            winners_count = int(text) if text.strip() else 3
            if winners_count < 1:
                await _edit_or_send_kb(message, 
                    "<b>❌ Ошибка</b>\n\n"
                    "🔢 <b>Введите число больше 0:</b>\n"
                    "<i>Например: 3, 5, 10</i>", 
                    build_admin_menu())
                return True
        except Exception:
            await _edit_or_send_kb(message, 
                "<b>❌ Ошибка</b>\n\n"
                "🔢 <b>Введите корректное число:</b>\n"
                "<i>Например: 3, 5, 10</i>", 
                build_admin_menu())
            return True
        
        lot_id = await create_ticket_lottery(title, photo_id, maxp, winners_count)
        _admin_clear_state(uid)
        await _edit_or_send_kb(message, 
            "<b>✅ Розыгрыш создан!</b>\n\n"
            f"🆔 <b>ID:</b> {lot_id}\n"
            f"🏆 <b>Победителей:</b> {winners_count}\n"
            f"👥 <b>Участников:</b> {maxp if maxp else 'Без ограничений'}\n"
            f"📸 <b>Фото:</b> {'✅ Есть' if photo_id else '❌ Нет'}\n\n"
            "🎉 <b>Пользователи увидят розыгрыш в разделе 'Розыгрыши 🎟️'</b>", 
            build_admin_menu())
        # Broadcast to all non-banned users
        try:
            ids = await get_all_user_ids(include_banned=False)
            # Create detailed lottery announcement
            participants_text = f"👥 <b>Участников:</b> {maxp}" if maxp else "👥 <b>Участников:</b> Без ограничений"
            
            # Add completion info
            completion_text = ""
            if maxp:
                completion_text = f"⏰ <b>Завершится при достижении {maxp} участников</b>\n"
            
            text_b = (
                "<b>🎉 Новый розыгрыш!</b>\n\n"
                f"{title}\n\n"
                f"🏆 <b>Победителей:</b> {winners_count}\n"
                f"{participants_text}\n"
                f"💎 <b>Стоимость билета:</b> 1💎\n"
                f"🎫 <b>Максимум билетов:</b> 3 на человека\n"
                f"{completion_text}\n"
                "🎟️ <b>Участвуйте в разделе 'Розыгрыши 🎟️'!</b>"
            )
            for rid in ids:
                try:
                    if photo_id:
                        await message.bot.send_photo(rid, photo=photo_id, caption=text_b, parse_mode=ParseMode.HTML)
                    else:
                        await message.bot.send_message(rid, text_b)
                except Exception:
                    pass
        except Exception:
            pass
        return True

    # Craft settings input
    if state == 'craft_wait_need':
        try:
            need = int(text)
            if need < 1 or need > 1000:
                raise ValueError
            await set_setting('craft_fragments_per_key', str(need))
            await _edit_or_send_kb(message, f"<b>Установлено:</b> {need} фрагм./ключ", build_admin_menu())
        except Exception:
            await _edit_or_send_kb(message, "<b>Введите целое число 1..1000</b>", build_admin_menu())
        _admin_clear_state(uid)
        return True
    if state == 'craft_wait_drop':
        try:
            val = float(text.replace(',', '.'))
            if val < 0 or val > 100:
                raise ValueError
            await set_setting('craft_fragment_drop_pct', f"{val}")
            await _edit_or_send_kb(message, f"<b>Шанс дропа фрагмента:</b> {val:.1f}%", build_admin_menu())
        except Exception:
            await _edit_or_send_kb(message, "<b>Введите число 0..100</b>", build_admin_menu())
        _admin_clear_state(uid)
        return True

    # Event creation flow
    if state == "event_wait_title":
        title = text
        st["payload"]["event_title"] = title
        _admin_set_state(uid, "event_wait_description", st["payload"])
        await _edit_or_send_kb(message, 
            "<b>🎉 Создание события</b>\n\n"
            "📝 <b>Шаг 2/6:</b> Описание события\n\n"
            "💬 <b>Введите описание события:</b>\n"
            "<i>Например: \"Скидки до 50% на все услуги!\"</i>\n\n"
            f"📝 <b>Название:</b> {title[:30]}{'...' if len(title) > 30 else ''}", 
            build_admin_menu())
        return True

    if state == "event_wait_description":
        description = text
        st["payload"]["event_description"] = description
        _admin_set_state(uid, "event_wait_photo", st["payload"])
        await _edit_or_send_kb(message, 
            "<b>🎉 Создание события</b>\n\n"
            "📸 <b>Шаг 3/6:</b> Фото события (опционально)\n\n"
            "🖼 <b>Отправьте фото или 'нет':</b>\n"
            "<i>Фото будет отображаться в событии</i>\n\n"
            f"📝 <b>Название:</b> {st['payload'].get('event_title', '')[:20]}{'...' if len(st['payload'].get('event_title', '')) > 20 else ''}\n"
            f"{description[:30]}{'...' if len(description) > 30 else ''}", 
            build_admin_menu())
        return True

    if state == "event_wait_photo":
        title = st["payload"].get("event_title")
        description = st["payload"].get("event_description")
        photo_id = None
        if message.photo:
            photo_id = message.photo[-1].file_id
        elif text.lower() == "нет":
            photo_id = None
        st["payload"]["event_photo"] = photo_id
        _admin_set_state(uid, "event_wait_topup_bonus", st["payload"])
        await _edit_or_send_kb(message, 
            "<b>🎉 Создание события</b>\n\n"
            "💰 <b>Шаг 4/6:</b> Бонус на пополнение\n\n"
            "🔢 <b>Введите процент бонуса (0-100):</b>\n"
            "<i>Например: 20 (для +20%)</i>\n\n"
            f"📝 <b>Название:</b> {title[:20]}{'...' if len(title) > 20 else ''}\n"
            f"{description[:20]}{'...' if len(description) > 20 else ''}\n"
            f"📸 <b>Фото:</b> {'✅ Есть' if photo_id else '❌ Нет'}", 
            build_admin_menu())
        return True

    if state == "event_wait_topup_bonus":
        try:
            topup_bonus = int(text) if text.strip() else 0
            if topup_bonus < 0 or topup_bonus > 100:
                await _edit_or_send_kb(message, 
                    "<b>❌ Ошибка</b>\n\n"
                    "🔢 <b>Введите число от 0 до 100:</b>\n"
                    "<i>Например: 20</i>", 
                    build_admin_menu())
                return True
        except Exception:
            await _edit_or_send_kb(message, 
                "<b>❌ Ошибка</b>\n\n"
                "🔢 <b>Введите корректное число:</b>\n"
                "<i>Например: 20</i>", 
                build_admin_menu())
            return True
        
        st["payload"]["event_topup_bonus"] = topup_bonus
        _admin_set_state(uid, "event_wait_referral_bonus", st["payload"])
        await _edit_or_send_kb(message, 
            "<b>🎉 Создание события</b>\n\n"
            "👥 <b>Шаг 5/6:</b> Бонус за реферала\n\n"
            "🔢 <b>Введите бонус в звездах (например 2.5):</b>\n"
            "<i>Например: 2.5 (для +2.5⭐️)</i>\n\n"
            f"📝 <b>Название:</b> {st['payload'].get('event_title', '')[:20]}{'...' if len(st['payload'].get('event_title', '')) > 20 else ''}\n"
            f"💰 <b>Пополнение:</b> +{topup_bonus}%", 
            build_admin_menu())
        return True
    if state == "event_wait_referral_bonus":
        try:
            referral_bonus = float(text) if text.strip() else 0.0
            if referral_bonus < 0:
                referral_bonus = 0.0
        except Exception:
            referral_bonus = 0.0
        
        st["payload"]["event_referral_bonus"] = int(referral_bonus * 100)  # Convert to cents
        _admin_set_state(uid, "event_wait_gem_bonus", st["payload"])
        await _edit_or_send_kb(message, 
            "<b>🎉 Создание события</b>\n\n"
            "💎 <b>Шаг 6/6:</b> Бонус кристаллов\n\n"
            "🔢 <b>Введите количество кристаллов (например 1):</b>\n"
            "<i>Например: 1 (для +1💎)</i>\n\n"
            f"📝 <b>Название:</b> {st['payload'].get('event_title', '')[:20]}{'...' if len(st['payload'].get('event_title', '')) > 20 else ''}\n"
            f"💰 <b>Пополнение:</b> +{st['payload'].get('event_topup_bonus', 0)}%\n"
            f"👥 <b>Реферал:</b> +{referral_bonus:.1f}⭐️", 
            build_admin_menu())
        return True

    if state == "event_wait_gem_bonus":
        try:
            gem_bonus = int(text) if text.strip() else 0
            if gem_bonus < 0:
                gem_bonus = 0
        except Exception:
            gem_bonus = 0
        
        # Create the event
        title = st["payload"].get("event_title")
        description = st["payload"].get("event_description")
        photo_id = st["payload"].get("event_photo")
        topup_bonus = st["payload"].get("event_topup_bonus", 0)
        referral_bonus = st["payload"].get("event_referral_bonus", 0)
        
        event_id = await create_event(
            title, description, photo_id, None, None,
            topup_bonus, referral_bonus, gem_bonus
        )
        
        _admin_clear_state(uid)
        await _edit_or_send_kb(message, 
            "<b>✅ Событие создано!</b>\n\n"
            f"🆔 <b>ID:</b> {event_id}\n"
            f"📝 <b>Название:</b> {title}\n"
            f"{description[:50]}{'...' if len(description) > 50 else ''}\n"
            f"💰 <b>Пополнение:</b> +{topup_bonus}%\n"
            f"👥 <b>Реферал:</b> +{(referral_bonus/100):.2f}⭐️\n"
            f"💎 <b>Кристаллы:</b> +{gem_bonus}\n"
            f"📸 <b>Фото:</b> {'✅ Есть' if photo_id else '❌ Нет'}\n\n"
            "🎯 <b>Активируйте событие в меню 'События'</b>", 
            build_admin_menu())
        return True


    return False


async def admin_flow_media(message: Message) -> None:
    """Handle media inputs for admin flows (e.g., lottery photo)."""
    uid = message.from_user.id if message.from_user else None
    st = _admin_get_state(uid)
    if not st:
        return
    state = st.get("state")

    # Allow setting withdraw channels by simply forwarding any message from the target channel
    if state in {"withdraw_channel_wait", "withdraw_success_channel_wait"}:
        try:
            chat_id = _extract_forward_chat_id(message)
            if chat_id is None:
                return  # not a forward; ignore and allow other media flows
            if state == "withdraw_channel_wait":
                await set_withdraw_channel_id(chat_id)
                await _edit_or_send_kb(message, f"<b>Канал установлен:</b> <code>{chat_id}</code>", build_admin_menu())
            else:
                await set_withdraw_success_channel_id(chat_id)
                await _edit_or_send_kb(message, f"<b>Канал успешных выплат установлен:</b> <code>{chat_id}</code>", build_admin_menu())
        except Exception:
            await _edit_or_send_kb(message, "<b>Не удалось распознать канал.</b> Перешлите сообщение из нужного канала ещё раз.", build_admin_menu())
        _admin_clear_state(uid)
        return
    
    # Handle lottery photo upload
    if state == "lottery_wait_photo":
        title = st["payload"].get("lottery_title")
        maxp = st["payload"].get("lottery_maxp")
        photo_id = message.photo[-1].file_id if message.photo else None
        st["payload"]["lottery_photo"] = photo_id
        _admin_set_state(uid, "lottery_wait_winners", st["payload"])
        await _edit_or_send_kb(message, 
            "<b>🎟️ Создание розыгрыша</b>\n\n"
            "🏆 <b>Шаг 4/4:</b> Количество победителей\n\n"
            "🔢 <b>Сколько победителей выбрать?</b>\n"
            "<i>Введите число (например: 3, 5, 10)</i>\n\n"
            f"📝 <b>Текст:</b> {title[:30]}{'...' if len(title) > 30 else ''}\n"
            f"👥 <b>Участников:</b> {maxp if maxp else 'Без ограничений'}\n"
            f"📸 <b>Фото:</b> {'✅ Есть' if photo_id else '❌ Нет'}", 
            build_admin_menu())
    
    # Handle event photo upload
    if state == "event_wait_photo":
        title = st["payload"].get("event_title")
        description = st["payload"].get("event_description")
        photo_id = message.photo[-1].file_id if message.photo else None
        st["payload"]["event_photo"] = photo_id
        _admin_set_state(uid, "event_wait_topup_bonus", st["payload"])
        await _edit_or_send_kb(message, 
            "<b>🎉 Создание события</b>\n\n"
            "💰 <b>Шаг 4/6:</b> Бонус на пополнение\n\n"
            "🔢 <b>Введите процент бонуса (0-100):</b>\n"
            "<i>Например: 20 (для +20%)</i>\n\n"
            f"📝 <b>Название:</b> {title[:20]}{'...' if len(title) > 20 else ''}\n"
            f"{description[:20]}{'...' if len(description) > 20 else ''}\n"
            f"📸 <b>Фото:</b> {'✅ Есть' if photo_id else '❌ Нет'}", 
            build_admin_menu())


def _split_args(text: str) -> list[str]:
    return [p for p in (text or "").strip().split() if p]


# Removed duplicate text-only admin_panel to ensure button keyboard is shown


async def admin_info_cmd(message: Message) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    parts = _split_args(message.text)
    if len(parts) < 2:
        await message.reply("Usage: /ainfo <user_id>")
        return
    try:
        uid = int(parts[1])
    except Exception:
        await message.reply("user_id должен быть числом")
        return
    data = await get_user(uid)
    if not data:
        await message.reply("Пользователь не найден")
        return
    await message.reply(str({k: data.get(k) for k in ["user_id","username","first_name","last_name","balance","is_banned","created_at","updated_at"]}))


async def admin_give_cmd(message: Message) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    parts = _split_args(message.text)
    if len(parts) < 3:
        await message.reply("Usage: /agive <user_id> <amount>")
        return
    try:
        uid = int(parts[1])
        cents = int(round(float(parts[2].replace(',', '.')) * 100))
    except Exception:
        await message.reply("Неверные аргументы")
        return
    await add_balance_cents(uid, cents)
    await message.reply(f"Выдано {cents/100:.2f} пользователю {uid}")


async def admin_take_cmd(message: Message) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    parts = _split_args(message.text)
    if len(parts) < 3:
        await message.reply("Usage: /atake <user_id> <amount>")
        return
    try:
        uid = int(parts[1])
        cents = int(round(float(parts[2].replace(',', '.')) * 100))
    except Exception:
        await message.reply("Неверные аргументы")
        return
    await add_balance_cents(uid, -cents)
    await message.reply(f"Списано {cents/100:.2f} у пользователя {uid}")


async def admin_ban_cmd(message: Message) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    parts = _split_args(message.text)
    if len(parts) < 2:
        await message.reply("Usage: /aban <user_id>")
        return
    try:
        uid = int(parts[1])
    except Exception:
        await message.reply("user_id должен быть числом")
        return
    await set_ban(uid, True)
    await message.reply(f"Пользователь {uid} забанен")


async def admin_unban_cmd(message: Message) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    parts = _split_args(message.text)
    if len(parts) < 2:
        await message.reply("Usage: /aunban <user_id>")
        return
    try:
        uid = int(parts[1])
    except Exception:
        await message.reply("user_id должен быть числом")
        return
    await set_ban(uid, False)
    await message.reply(f"Пользователь {uid} разбанен")


async def admin_broadcast_cmd(message: Message) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    text = message.text or ""
    try:
        payload = text.split(' ', 1)[1]
    except Exception:
        await message.reply("Usage: /abroadcast <текст>")
        return
    ids = await get_all_user_ids(include_banned=False)
    sent = 0
    for uid in ids:
        try:
            await message.bot.send_message(uid, payload)
            sent += 1
        except Exception:
            pass
    await message.reply(f"Рассылка отправлена: {sent} из {len(ids)}")


async def handle_lottery_sticker(message: Message) -> None:
    """Обработка стикеров в комментариях розыгрышей - поиск 777"""
    if not message.from_user or not message.sticker:
        return
    
    try:
        print(f"[LOTTERY] Получен стикер от пользователя {message.from_user.id}")
        
        # Проверяем, есть ли активный розыгрыш
        lottery = await get_active_lottery()
        if not lottery:
            print("[LOTTERY] Нет активных розыгрышей")
            return
        
        print(f"[LOTTERY] Найден активный розыгрыш {lottery['id']}")
        
        # Проверяем, что стикер отправлен в комментариях к нужному посту
        # Комментарии имеют reply_to_message с ID поста розыгрыша
        if not message.reply_to_message:
            return
            
        # Проверяем, что это комментарий к посту розыгрыша
        if message.reply_to_message.message_id != lottery['post_id']:
            return
        
        # Проверяем, что пользователь в чате @getstarschat
        try:
            chat_id = await get_setting("lottery_chat_id")
            if chat_id:
                chat_member = await message.bot.get_chat_member(int(chat_id), message.from_user.id)
                if chat_member.status not in ['member', 'administrator', 'creator']:
                    return
        except Exception:
            # Если не может проверить членство, пропускаем
            pass
        
        # Проверяем стикер на наличие 777
        sticker_file_id = message.sticker.file_id
        sticker_emoji = message.sticker.emoji or ""
        
        # Ищем 777 в эмодзи стикера или в названии
        has_777 = "777" in sticker_emoji or "🎰" in sticker_emoji
        
        if has_777:
            # Пользователь выиграл!
            user_id = message.from_user.id
            user_name = message.from_user.first_name or "Пользователь"
            username = message.from_user.username or ""
            
            # Добавляем участника в розыгрыш
            await add_lottery_participant(lottery['id'], user_id, "777")
            
            # Отправляем "stop" в ответ на сообщение (в комментариях)
            try:
                await message.reply("stop")
            except Exception:
                pass
            
            # Публикуем сообщение о победителе в комментариях
            await post_winner_announcement(message.bot, lottery, user_id, user_name, username, message.chat.id)
            
            # Уведомляем админов о победителе
            await notify_admins_winner(message.bot, lottery, user_id, user_name, username)
            
            # Останавливаем розыгрыш
            await update_lottery_status(lottery['id'], 'finished')
            
    except Exception as e:
        print(f"[LOTTERY] Ошибка обработки стикера: {e}")

async def handle_lottery_comment(message: Message) -> None:
    """Обработка текстовых комментариев в розыгрышах"""
    if not message.from_user or not message.text:
        return
    
    try:
        # Проверяем, есть ли активный розыгрыш
        lottery = await get_active_lottery()
        if not lottery:
            return
        
        # Проверяем, что это комментарий к посту розыгрыша
        if not message.reply_to_message:
            return
            
        if message.reply_to_message.message_id != lottery['post_id']:
            return
        
        # Проверяем, что пользователь в чате @getstarschat
        try:
            chat_id = await get_setting("lottery_chat_id")
            if chat_id:
                chat_member = await message.bot.get_chat_member(int(chat_id), message.from_user.id)
                if chat_member.status not in ['member', 'administrator', 'creator']:
                    return
        except Exception:
            # Если не может проверить членство, пропускаем
            pass
        
        # Проверяем текст на наличие 777
        text = message.text.lower()
        has_777 = "777" in text or "🎰" in text
        
        if has_777:
            # Пользователь выиграл!
            user_id = message.from_user.id
            user_name = message.from_user.first_name or "Пользователь"
            username = message.from_user.username or ""
            
            # Добавляем участника в розыгрыш
            await add_lottery_participant(lottery['id'], user_id, "777")
            
            # Отправляем "stop" в ответ на сообщение
            try:
                await message.reply("stop")
            except Exception:
                pass
            
            # Публикуем сообщение о победителе в комментариях
            await post_winner_announcement(message.bot, lottery, user_id, user_name, username, message.chat.id)
            
            # Уведомляем админов о победителе
            await notify_admins_winner(message.bot, lottery, user_id, user_name, username)
            
            # Останавливаем розыгрыш
            await update_lottery_status(lottery['id'], 'finished')
            
    except Exception as e:
        print(f"[LOTTERY] Ошибка обработки комментария: {e}")

async def check_lottery_likes(bot: Bot) -> None:
    """Периодическая проверка лайков на постах розыгрышей"""
    try:
        print("[DEBUG] Проверяем лайки...")
        
        # Получаем розыгрыш в статусе waiting
        lottery = await get_waiting_lottery()
        if not lottery:
            print("[DEBUG] Нет розыгрышей в статусе waiting")
            return
        
        # Проверяем что все поля заполнены
        if not lottery.get('channel_id') or not lottery.get('post_id') or not lottery.get('target_likes') or not lottery.get('prize'):
            print(f"[DEBUG] Розыгрыш {lottery['id']} имеет пустые поля - пропускаем")
            return
        
        print(f"[DEBUG] Найден розыгрыш {lottery['id']} в статусе waiting")
        
        # Получаем информацию о посте
        channel_id = lottery['channel_id']
        post_id = lottery['post_id']
        target_likes = lottery.get('target_likes', 0)
        prize = lottery.get('prize', 'приз')
        
        print(f"[DEBUG] Розыгрыш: ID={lottery['id']}, канал={channel_id}, пост={post_id}, лайков={target_likes}, приз={prize}")
        
        # Проверяем количество лайков на посте
        print(f"[DEBUG] Проверяем лайки для розыгрыша {lottery['id']}")
        
        try:
            # Получаем информацию о посте для проверки лайков
            post_info = await bot.get_chat(channel_id)
            print(f"[DEBUG] Получена информация о канале: {post_info.title}")
            
            # Пока что используем тестовый режим - в будущем здесь будет реальная проверка лайков
            # Для этого нужно использовать Telegram Bot API для получения реакций на сообщение
            current_likes = 0  # TODO: Реализовать получение реального количества лайков
            
            print(f"[DEBUG] Текущих лайков: {current_likes}, нужно: {target_likes}")
            
            if current_likes >= target_likes:
                print(f"[DEBUG] ✅ Лайков достаточно! Запускаем игру")
            else:
                print(f"[DEBUG] ⏳ Лайков недостаточно ({current_likes}/{target_likes}), ждем...")
                return  # Не запускаем игру, ждем больше лайков
                
        except Exception as e:
            print(f"[DEBUG] ❌ Ошибка проверки лайков: {e}")
            # В случае ошибки не запускаем игру
            return
        
        # Обновляем статус розыгрыша на active
        await update_lottery_status(lottery['id'], 'active')
        print("[DEBUG] Статус розыгрыша обновлен на 'active'")
        
        # Отправляем сообщение о начале игры
        game_message = (
            f"🎰 <b>КТО ПЕРВЫЙ ВЫБЬЕТ 777 — ПОЛУЧАЕТ {prize.upper()}!</b> 🧸\n\n"
            f"<b>Условия простые:</b>\n"
            f"1️⃣ Будь в чате 👉 @getstarschat\n"
            f"2️⃣ Отправь в комментариях под этим постом стикер 🎰\n"
            f"3️⃣ У кого первым выпадет 777 — получает {prize} 🎁\n\n"
            f"<b>Удачи! 🍀</b>\n"
            f"<b>Кто первый — тот с призом! 🐻✨</b>"
        )
        
        try:
            await bot.send_message(
                channel_id,
                game_message,
                parse_mode="HTML",
                reply_to_message_id=post_id
            )
            print(f"[DEBUG] ✅ Сообщение о начале игры отправлено в канал {channel_id}")
        except Exception as e:
            print(f"[DEBUG] ❌ Ошибка отправки сообщения о начале игры: {e}")
            
    except Exception as e:
        print(f"[DEBUG] ❌ Ошибка в check_lottery_likes: {e}")

async def post_winner_announcement(bot: Bot, lottery: dict, user_id: int, user_name: str, username: str, chat_id: int) -> None:
    """Публикует объявление о победителе в комментариях"""
    try:
        winner_text = (
            f"🎉 <b>ПОБЕДИТЕЛЬ НАЙДЕН!</b> 🎉\n\n"
            f"🏆 <b>Поздравляем:</b> {html.escape(user_name)}\n"
            f"👤 <b>Username:</b> @{username or '—'}\n"
            f"🎁 <b>Приз:</b> {lottery['prize']}\n\n"
            f"🎯 <b>Условие выполнено:</b> Стикер с 777\n"
            f"⏰ <b>Время:</b> {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}\n\n"
            f"🎊 <b>Розыгрыш завершен!</b>"
        )
        
        # Отправляем объявление в комментарии
        await bot.send_message(chat_id, winner_text, parse_mode="HTML")
        
    except Exception as e:
        print(f"[LOTTERY] Ошибка публикации объявления: {e}")

async def notify_admins_winner(bot: Bot, lottery: dict, user_id: int, user_name: str, username: str) -> None:
    """Уведомление админов о победителе розыгрыша"""
    try:
        # Получаем список админов
        admin_ids = _admin_ids()
        
        winner_text = (
            f"🎉 <b>ПОБЕДИТЕЛЬ РОЗЫГРЫША!</b>\n\n"
            f"🎰 <b>Розыгрыш:</b> {lottery['title']}\n"
            f"🏆 <b>Победитель:</b> {html.escape(user_name)}\n"
            f"👤 <b>Username:</b> @{username or '—'}\n"
            f"🆔 <b>ID:</b> <code>{user_id}</code>\n"
            f"🎁 <b>Приз:</b> {lottery['prize']}\n\n"
            f"🎯 <b>Условие выполнено:</b> Стикер с 777\n"
            f"⏰ <b>Время:</b> {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}\n\n"
            f"🎊 <b>Поздравляем победителя!</b>"
        )
        
        # Отправляем уведомление всем админам
        for admin_id in admin_ids:
            try:
                await bot.send_message(admin_id, winner_text, parse_mode="HTML")
            except Exception:
                pass
                
    except Exception as e:
        print(f"[LOTTERY] Ошибка уведомления админов: {e}")

async def admin_lottery_cmd(message: Message) -> None:
    """Админская команда для управления розыгрышами"""
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    
    # Parse command: /lottery <action> [params]
    parts = (message.text or "").split()
    if len(parts) < 2:
        await _edit_or_send(message, 
            "<b>🎉 Управление розыгрышами</b>\n\n"
            "<b>Команды:</b>\n"
            "• <code>/lottery quick</code> - быстрое создание\n"
            "• <code>/lottery create</code> - полное создание\n"
            "• <code>/lottery post</code> - отправить пост\n"
            "• <code>/lottery setchat</code> - настроить чат\n"
            "• <code>/lottery status</code> - статус\n"
            "• <code>/lottery start</code> - запустить\n"
            "• <code>/lottery stop</code> - остановить\n"
            "• <code>/lottery check</code> - проверить лайки"
        )
        return
    
    action = parts[1].lower()
    
    if action == "create":
        # Парсим команду: /lottery create "title" "desc" likes channel_id post_id "prize"
        if len(parts) < 8:
            await _edit_or_send(message, 
                "<b>🎉 Создание розыгрыша</b>\n\n"
                "<b>Использование:</b>\n"
                "<code>/lottery create \"Название\" \"Описание\" 22 -1002863627478 123 \"Приз\"</code>\n\n"
                "<b>Параметры:</b>\n"
                "• Название розыгрыша\n"
                "• Описание\n"
                "• Количество лайков для запуска\n"
                "• ID канала (например: -1002863627478)\n"
                "• ID поста\n"
                "• Приз\n\n"
                "<b>Пример:</b>\n"
                "<code>/lottery create \"Розыгрыш мишки\" \"Получи мишку!\" 22 -1002863627478 123 \"Фирменный мишка Telegram\"</code>\n\n"
                "<b>💡 Совет:</b> Используйте кавычки для текста с пробелами!"
            )
            return
        
        try:
            # Парсим команду более аккуратно
            # Формат: /lottery create "title" "desc" likes channel_id post_id "prize"
            full_text = message.text or ""
            
            # Находим позиции кавычек
            quote_positions = []
            for i, char in enumerate(full_text):
                if char == '"':
                    quote_positions.append(i)
            
            if len(quote_positions) < 4:
                # Попробуем парсинг без кавычек
                if len(parts) >= 8:
                    title = parts[2]
                    description = parts[3]
                    target_likes = int(parts[4])
                    channel_id = int(parts[5])
                    post_id = int(parts[6])
                    prize = parts[7]
                else:
                    raise ValueError("Недостаточно параметров в команде")
            else:
                # Извлекаем части между кавычками
                title = full_text[quote_positions[0]+1:quote_positions[1]]
                description = full_text[quote_positions[2]+1:quote_positions[3]]
                prize = full_text[quote_positions[4]+1:quote_positions[5]]
                
                # Извлекаем числовые параметры
                remaining_parts = full_text[quote_positions[5]+1:].strip().split()
                if len(remaining_parts) < 3:
                    raise ValueError("Недостаточно параметров")
                
                target_likes = int(remaining_parts[0])
                channel_id = int(remaining_parts[1])
                post_id = int(remaining_parts[2])
            
            # Создаем розыгрыш
            lottery_id = await create_lottery(title, description, target_likes, channel_id, post_id, prize)
            
            await _edit_or_send(message, 
                f"<b>✅ Розыгрыш создан!</b>\n\n"
                f"<b>ID:</b> {lottery_id}\n"
                f"<b>Название:</b> {title}\n"
                f"<b>Описание:</b> {description}\n"
                f"<b>Цель лайков:</b> {target_likes}\n"
                f"<b>Канал:</b> {channel_id}\n"
                f"<b>Пост:</b> {post_id}\n"
                f"<b>Приз:</b> {prize}\n\n"
                f"<b>Используйте:</b>\n"
                f"• <code>/lottery start</code> - запустить\n"
                f"• <code>/lottery status</code> - статус\n"
                f"• <code>/lottery check</code> - проверить лайки"
            )
            
        except Exception as e:
            await _edit_or_send(message, f"<b>❌ Ошибка создания:</b> {e}")
        return
    
    elif action == "status":
        try:
            lottery = await get_active_lottery()
            if lottery:
                await _edit_or_send(message, 
                    f"<b>🎉 Активный розыгрыш</b>\n\n"
                    f"<b>Название:</b> {lottery['title']}\n"
                    f"<b>Описание:</b> {lottery['description']}\n"
                    f"<b>Цель лайков:</b> {lottery['target_likes']}\n"
                    f"<b>Приз:</b> {lottery['prize']}\n"
                    f"<b>Статус:</b> {lottery['status']}\n"
                    f"<b>Создан:</b> {lottery['created_at']}"
                )
            else:
                await _edit_or_send(message, "<b>❌ Нет активных розыгрышей</b>")
        except Exception as e:
            await _edit_or_send(message, f"<b>❌ Ошибка:</b> {e}")
        return
    
    elif action == "start":
        try:
            lottery = await get_active_lottery()
            if lottery:
                await update_lottery_status(lottery['id'], 'active')
                await _edit_or_send(message, f"<b>✅ Розыгрыш #{lottery['id']} запущен!</b>")
            else:
                await _edit_or_send(message, "<b>❌ Нет активных розыгрышей</b>")
        except Exception as e:
            await _edit_or_send(message, f"<b>❌ Ошибка:</b> {e}")
        return
    
    elif action == "stop":
        try:
            lottery = await get_active_lottery()
            if lottery:
                await update_lottery_status(lottery['id'], 'finished')
                await _edit_or_send(message, f"<b>⏹️ Розыгрыш #{lottery['id']} остановлен!</b>")
            else:
                await _edit_or_send(message, "<b>❌ Нет активных розыгрышей</b>")
        except Exception as e:
            await _edit_or_send(message, f"<b>❌ Ошибка:</b> {e}")
        return
    
    elif action == "check":
        try:
            lottery = await get_active_lottery()
            if not lottery:
                await _edit_or_send(message, "<b>❌ Нет активных розыгрышей</b>")
                return
            
            # Проверяем лайки на посте
            channel_id = lottery['channel_id']
            post_id = lottery['post_id']
            
            try:
                # Получаем информацию о посте
                post = await message.bot.get_chat_member(channel_id, message.bot.id)
                # Здесь нужно будет добавить логику проверки лайков
                await _edit_or_send(message, 
                    f"<b>🔍 Проверка лайков</b>\n\n"
                    f"<b>Канал:</b> {channel_id}\n"
                    f"<b>Пост:</b> {post_id}\n"
                    f"<b>Цель:</b> {lottery['target_likes']} лайков\n\n"
                    f"<b>⚠️ Функция проверки лайков в разработке</b>"
                )
            except Exception as e:
                await _edit_or_send(message, f"<b>❌ Ошибка проверки:</b> {e}")
        except Exception as e:
            await _edit_or_send(message, f"<b>❌ Ошибка:</b> {e}")
        return
    
    elif action == "quick":
        # Быстрое создание розыгрыша с дефолтными значениями
        if len(parts) < 3:
            await _edit_or_send(message, 
                "<b>🚀 Быстрое создание розыгрыша</b>\n\n"
                "<b>Использование:</b>\n"
                "<code>/lottery quick \"Название\"</code>\n\n"
                "<b>Пример:</b>\n"
                "<code>/lottery quick \"Розыгрыш мишки\"</code>\n\n"
                "<b>Используются дефолтные значения:</b>\n"
                "• Описание: \"Получи мишку!\"\n"
                "• Лайки: 22\n"
                "• Канал: -1002863627478\n"
                "• Пост: 123\n"
                "• Приз: \"Фирменный мишка Telegram\""
            )
            return
        
        try:
            title = parts[2].strip('"')
            description = "Получи мишку!"
            target_likes = 22
            channel_id = -1002863627478
            post_id = 123
            prize = "Фирменный мишка Telegram"
            
            # Создаем розыгрыш
            lottery_id = await create_lottery(title, description, target_likes, channel_id, post_id, prize)
            
            await _edit_or_send(message, 
                f"<b>✅ Розыгрыш создан быстро!</b>\n\n"
                f"<b>ID:</b> {lottery_id}\n"
                f"<b>Название:</b> {title}\n"
                f"<b>Описание:</b> {description}\n"
                f"<b>Цель лайков:</b> {target_likes}\n"
                f"<b>Канал:</b> {channel_id}\n"
                f"<b>Пост:</b> {post_id}\n"
                f"<b>Приз:</b> {prize}\n\n"
                f"<b>Используйте:</b>\n"
                f"• <code>/lottery post</code> - отправить пост\n"
                f"• <code>/lottery start</code> - запустить"
            )
            
        except Exception as e:
            await _edit_or_send(message, f"<b>❌ Ошибка создания:</b> {e}")
        return
    
    elif action == "setchat":
        # Команда для настройки ID чата @getstarschat
        if len(parts) < 3:
            await _edit_or_send(message, 
                "<b>🎯 Настройка чата для розыгрышей</b>\n\n"
                "<b>Использование:</b>\n"
                "<code>/lottery setchat -1001234567890</code>\n\n"
                "<b>Где взять ID чата:</b>\n"
                "1. Добавьте бота в чат @getstarschat\n"
                "2. Отправьте любое сообщение\n"
                "3. Скопируйте ID из уведомления бота"
            )
            return
        
        try:
            chat_id = int(parts[2])
            # Сохраняем ID чата в настройках
            await set_setting("lottery_chat_id", str(chat_id))
            await _edit_or_send(message, f"<b>✅ ID чата установлен:</b> {chat_id}")
        except Exception as e:
            await _edit_or_send(message, f"<b>❌ Ошибка:</b> {e}")
        return
    
    elif action == "post":
        try:
            lottery = await get_active_lottery()
            if not lottery:
                await _edit_or_send(message, "<b>❌ Нет активных розыгрышей</b>")
                return
            
            # Создаем пост розыгрыша
            post_text = (
                f"🎉 <b>РОЗЫГРЫШ ОТ GETSTARS PRO 🏆</b> 🎉\n\n"
                f"Хотите получить 🎁 фирменного МИШКУ Telegram? 🧸\n"
                f"Тогда жми ❤️ под этим постом —\n"
                f"как только наберём {lottery['target_likes']} реакций, запускаем розыгрыш подарка! 🔥\n\n"
                f"⚡️ Хочешь собрать друзей быстрее?\n"
                f"🔁 Просто перешли это сообщение своим друзьям —\n"
                f"пусть они тоже заходят в бота и помогают тебе забрать подарок первым! 🐻\n\n"
                f"А пока можешь:\n"
                f"💰 открывать кейсы\n"
                f"🎁 забирать бонусы\n"
                f"🤝 звать друзей и зарабатывать в нашем боте 👉 @getstarsprobot\n\n"
                f"Не упусти шанс забрать мишку первым! 🐻✨"
            )
            
            # Отправляем пост в канал
            try:
                sent_message = await message.bot.send_message(
                    lottery['channel_id'],
                    post_text,
                    parse_mode="HTML"
                )
                
                # Обновляем ID поста в базе
                await update_lottery_post_id(lottery['id'], sent_message.message_id)
                
                await _edit_or_send(message, 
                    f"<b>✅ Пост розыгрыша отправлен!</b>\n\n"
                    f"<b>Канал:</b> {lottery['channel_id']}\n"
                    f"<b>ID поста:</b> {sent_message.message_id}\n"
                    f"<b>Цель лайков:</b> {lottery['target_likes']}\n\n"
                    f"<b>Теперь используйте:</b>\n"
                    f"• <code>/lottery start</code> - запустить розыгрыш\n"
                    f"• <code>/lottery check</code> - проверить лайки"
                )
                
            except Exception as e:
                await _edit_or_send(message, f"<b>❌ Ошибка отправки поста:</b> {e}")
                
        except Exception as e:
            await _edit_or_send(message, f"<b>❌ Ошибка:</b> {e}")
        return
    
    else:
        await _edit_or_send(message, "<b>❌ Неизвестная команда</b>")
async def cmd_setflag(message: Message) -> None:
    # Only developer can change feature flags
    if not _is_dev(message.from_user.id if message.from_user else None):
        return
    parts = _split_args(message.text)
    if len(parts) < 3:
        await message.reply("Usage: /setflag <name> <0|1>")
        return
    name = parts[1]
    val = parts[2]
    if val not in {"0","1"}:
        await message.reply("value must be 0 or 1")
        return
    # Store in database for persistence
    enabled = val == "1"
    await set_feature_flag(name, enabled)
    await message.reply(f"Флаг {name} = {'ON' if enabled else 'OFF'}")


async def cmd_init_cases(message: Message) -> None:
    """Admin command to initialize cases in database"""
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    
    try:
        # Check current state
        case_count = await get_case_count(active_only=False)
        active_count = await get_case_count(active_only=True)
        cases_enabled = await get_feature_flag("cases")
        
        msg_lines = [
            "🔍 <b>Проверка кейсов:</b>",
            f"Всего кейсов: {case_count}",
            f"Активных: {active_count}",
            f"Feature flag: {'✅ ВКЛ' if cases_enabled else '❌ ВЫКЛ'}",
            ""
        ]
        
        # Enable feature flag if disabled
        if not cases_enabled:
            await set_feature_flag("cases", True)
            msg_lines.append("✅ Feature flag 'cases' включен")
        
        # Create demo cases if none exist
        if case_count == 0:
            msg_lines.append("📦 Создаю демо-кейсы...")
            await seed_default_cases()
            new_count = await get_case_count(active_only=False)
            msg_lines.append(f"✅ Создано кейсов: {new_count}")
            
            # Show created cases
            all_cases = await get_all_cases()
            if all_cases:
                msg_lines.append("\n<b>Созданные кейсы:</b>")
                for c in all_cases:
                    cost_gems = c.get('cost_gems') or 0
                    cost_cents = c.get('cost_cents') or 0
                    status = "🟢" if c.get('is_active') == 1 else "⚪"
                    msg_lines.append(
                        f"{status} {c.get('name')} — {cost_gems}💎 / {cost_cents/100:.2f}⭐"
                    )
        else:
            msg_lines.append("ℹ️ Кейсы уже есть в базе")
            all_cases = await get_all_cases()
            if all_cases:
                msg_lines.append("\n<b>Текущие кейсы:</b>")
                for c in all_cases:
                    cost_gems = c.get('cost_gems') or 0
                    cost_cents = c.get('cost_cents') or 0
                    status = "🟢" if c.get('is_active') == 1 else "⚪"
                    msg_lines.append(
                        f"{status} {c.get('name')} (ID: {c.get('id')}) — {cost_gems}💎"
                    )
        
        msg_lines.append("\n✅ <b>Готово!</b> Кейсы настроены.")
        await message.reply("\n".join(msg_lines))
        
    except Exception as e:
        await message.reply(f"❌ Ошибка: {e}")


async def cb_toggle_flag(callback: CallbackQuery) -> None:
    if not _is_dev(callback.from_user.id if callback.from_user else None):
        await callback.answer("Доступно только разработчику", show_alert=True)
        return
    
    parts = callback.data.split(":")
    if len(parts) != 3:
        await callback.answer("Ошибка данных", show_alert=True)
        return
    
    flag_key = parts[1]
    action = parts[2]
    enabled = action == "on"
    
    await set_feature_flag(flag_key, enabled)
    
    # Обновляем интерфейс
    flags = [
        ("bonus", "Бонус 💰", await get_feature_flag("bonus")),
        ("withdraw", "Вывод 🎁", await get_feature_flag("withdraw")),
        ("shop", "Магазин 🛒", await get_feature_flag("shop")),
        ("support", "Поддержка 🧑🏼‍🔧", await get_feature_flag("support")),
        ("earn", "Заработать ⭐️", await get_feature_flag("earn")),
        ("top", "Топ 🏆", await get_feature_flag("top")),
        ("lottery", "Розыгрыши 🎟️", await get_feature_flag("lottery")),
        ("tasks", "Задания 📚", await get_feature_flag("tasks")),
        ("profile", "Профиль 👤", await get_feature_flag("profile")),
    ]
    
    keyboard_buttons = []
    for flag_key, flag_name, is_enabled in flags:
        status_emoji = "🟢" if is_enabled else "🔴"
        action = "off" if is_enabled else "on"
        keyboard_buttons.append([InlineKeyboardButton(
            text=f"{status_emoji} {flag_name}",
            callback_data=f"toggle_flag:{flag_key}:{action}"
        )])
    
    keyboard_buttons.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_back")])
    
    kb = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
    text = "<b>🧩 Управление функциями</b>\n\n🟢 = Включено\n🔴 = Отключено\n\nНажмите на функцию для переключения:"
    
    await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer(f"Функция {'включена' if enabled else 'отключена'}")


async def cb_admin_back(callback: CallbackQuery) -> None:
    if not _is_dev(callback.from_user.id if callback.from_user else None):
        await callback.answer("Доступно только разработчику", show_alert=True)
        return
    
    # Просто отправляем новое сообщение с reply клавиатурой
    await callback.message.answer(
        "<b>Админка 🔐</b>\nВыбери действие:",
        reply_markup=build_admin_menu()
    )
    await callback.answer()


async def cb_admin_send_update(callback: CallbackQuery) -> None:
    if not _is_dev(callback.from_user.id if callback.from_user else None):
        await callback.answer("Доступно только разработчику", show_alert=True)
        return
    
    try:
        await callback.answer("📢 Начинаю отправку уведомлений...")
    except Exception:
        pass
    
    try:
        # Отправляем уведомления в фоне
        asyncio.create_task(send_update_to_all_users(bot))  # pyright: ignore[reportUndefinedVariable]
        
        await callback.message.edit_text(
            "<b>📢 Уведомления отправляются</b>\n\n"
            "Уведомления об обновлениях отправляются всем пользователям в фоне.\n"
            "Результат будет показан в логах бота.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_back")]
            ])
        )
    except Exception as e:
        try:
            await callback.message.edit_text(
                f"<b>❌ Ошибка</b>\n\nНе удалось отправить уведомления: {str(e)}",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_back")]
                ])
            )
        except Exception:
            pass


async def cb_admin_profile(callback: CallbackQuery) -> None:
    if not _is_admin(callback.from_user.id if callback.from_user else None):
        await callback.answer("Доступно только админу", show_alert=True)
        return
    
    try:
        user_id = int(callback.data.split(":")[1])
    except Exception:
        await callback.answer("Ошибка данных", show_alert=True)
        return
    
    # Get user profile info
    user_info = await get_user(user_id)
    if not user_info:
        await callback.answer("Пользователь не найден", show_alert=True)
        return
    
    # Format profile display
    profile_text = (
        f"<b>👤 Профиль пользователя</b>\n\n"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n"
        f"👤 <b>Имя:</b> {user_info.get('first_name', 'Не указано')}\n"
        f"📝 <b>Username:</b> @{user_info.get('username', 'Не указан')}\n"
        f"📅 <b>Создан:</b> {user_info.get('created_at', 'Неизвестно')}\n"
        f"💰 <b>Баланс:</b> {user_info.get('balance', '0')} ⭐️\n"
        f"💎 <b>Кристаллы:</b> {user_info.get('gems', '0')} 💎\n"
        f"🚫 <b>Статус:</b> {'Забанен' if user_info.get('is_banned') else 'Активен'}\n"
        f"📊 <b>Рефералов:</b> {await get_referral_count(user_id)}"
    )
    
    await callback.message.answer(profile_text)
    await callback.answer()


async def cb_task_prev(callback: CallbackQuery) -> None:
    user_id = callback.from_user.id if callback.from_user else 0
    try:
        current_index = int(callback.data.split(":")[1])
        new_index = max(0, current_index - 1)
        _task_current_index[user_id] = new_index
        await callback.answer()
        # Refresh tasks view
        await show_tasks(callback.message)
    except Exception:
        await callback.answer("Ошибка навигации", show_alert=True)


async def cb_task_next(callback: CallbackQuery) -> None:
    user_id = callback.from_user.id if callback.from_user else 0
    try:
        current_index = int(callback.data.split(":")[1])
        tasks = await get_active_tasks()
        new_index = min(len(tasks) - 1, current_index + 1)
        _task_current_index[user_id] = new_index
        await callback.answer()
        # Refresh tasks view
        await show_tasks(callback.message)
    except Exception:
        await callback.answer("Ошибка навигации", show_alert=True)


async def cmd_tasks_activate_last(message: Message) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    tid = await activate_last_task()
    if tid is None:
        await message.reply("Заданий нет")
        return
    await message.reply(f"Активировано задание #{tid}")


async def cmd_tasks_deactivate_all(message: Message) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    await deactivate_all_tasks()
    await message.reply("Все задания деактивированы")


async def cmd_paid(message: Message) -> None:
    # User confirms payment: /paid_<id>
    try:
        tid = int((message.text or '').split('_',1)[1])
    except Exception:
        return
    t = await get_topup(tid)
    if not t or t.get('status') != 'pending':
        await message.reply("Заявка не найдена или уже обработана.")
        return
    # Get user info for better display
    user_info = await get_user(t['user_id'])
    username = user_info.get('username', 'Не указан') if user_info else 'Не найден'
    first_name = user_info.get('first_name', 'Не указано') if user_info else 'Не найдено'
    
    # Notify admins for approval with enhanced info
    text = (
        f"<b>💎 Заявка на пополнение</b> #{tid}\n\n"
        f"👤 <b>Пользователь:</b>\n"
        f"   • ID: <code>{t['user_id']}</code>\n"
        f"   • Имя: {first_name}\n"
        f"   • Username: @{username}\n\n"
        f"💰 <b>Детали заявки:</b>\n"
        f"   • Сумма: <b>{int(t['amount_cents'])/100:.2f} ₽</b>\n"
        f"   • Количество: <b>{t['gems']} 💎</b>\n"
        f"   • Создана: {t['created_at']}\n"
        f"   • Истекает: {t['expires_at']}"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"topup_ok:{tid}"), InlineKeyboardButton(text="❌ Отклонить", callback_data=f"topup_no:{tid}")],
        [InlineKeyboardButton(text="👤 Профиль пользователя", callback_data=f"admin_profile:{t['user_id']}")]
    ])
    for aid in _admin_ids():
        try:
            await message.bot.send_message(aid, text, reply_markup=kb)
        except Exception:
            pass
    await message.reply("Заявка отправлена админам. Ожидайте подтверждения.")


async def show_withdrawal_history(message: Message) -> None:
    """Show user's withdrawal history"""
    u = message.from_user
    user_id = u.id if u else message.chat.id
    
    # Get withdrawal history
    history = await get_user_withdrawal_history(user_id, 20)
    
    if not history:
        await _edit_or_send(message, 
            "📋 <b>ИСТОРИЯ ЗАЯВОК НА ВЫВОД</b> 📋\n\n"
            "😔 <b>У вас пока нет заявок на вывод</b>\n\n"
            "💡 <b>Совет:</b> Создайте первую заявку через профиль!"
        )
        return
    
    # Build history text
    history_text = "📋 <b>ИСТОРИЯ ЗАЯВОК НА ВЫВОД</b> 📋\n\n"
    
    for w in history:
        status_emoji = {
            'pending': '⏳',
            'approved': '✅', 
            'rejected': '❌',
            'cancelled': '🚫'
        }.get(w['status'], '❓')
        
        status_text = {
            'pending': 'Ожидает',
            'approved': 'Одобрена',
            'rejected': 'Отклонена', 
            'cancelled': 'Отменена'
        }.get(w['status'], 'Неизвестно')
        
        # Format date
        try:
            from datetime import datetime
            created_date = datetime.fromisoformat(w['created_at'].replace('Z', '+00:00'))
            date_str = created_date.strftime('%d.%m.%Y %H:%M')
        except:
            date_str = w['created_at']
        
        history_text += (
            f"{status_emoji} <b>#{w['id']}</b> — {status_text}\n"
            f"💰 <b>Сумма:</b> {w['amount_cents']/100:.2f} ⭐️\n"
            f"📅 <b>Дата:</b> {date_str}\n"
        )
        
        if w['status'] == 'rejected' and w['rejection_reason']:
            history_text += f"❌ <b>Причина:</b> {w['rejection_reason']}\n"
        elif w['status'] == 'approved' and w['review']:
            history_text += f"💬 <b>Отзыв:</b> {w['review'][:50]}{'...' if len(w['review']) > 50 else ''}\n"
        
        history_text += "\n"
    
    # Add statistics
    total_withdrawn = sum(w['amount_cents'] for w in history if w['status'] == 'approved')
    successful_count = len([w for w in history if w['status'] == 'approved'])
    rejected_count = len([w for w in history if w['status'] == 'rejected'])
    
    history_text += (
        f"📊 <b>СТАТИСТИКА:</b>\n"
        f"✅ <b>Одобрено:</b> {successful_count} заявок\n"
        f"❌ <b>Отклонено:</b> {rejected_count} заявок\n"
        f"💰 <b>Всего выведено:</b> {total_withdrawn/100:.2f} ⭐️"
    )
    
    await _edit_or_send(message, history_text)


async def show_profile(message: Message) -> None:
    u = message.from_user
    user_id = u.id if u else message.chat.id
    data = await get_user(user_id)
    total = await get_total_users()
    online_now = await get_online_users(5)
    online_count = len(online_now)
    balance = int(data.get("balance", 0)) if data else 0
    gems = int(data.get("gems", 0)) if data else 0
    username = ("@" + u.username) if (u and u.username) else "—"
    full_name = (((u.first_name or "") + " " + (u.last_name or "")).strip() if u else "—")
    refs = await get_referral_count(user_id)
    
    # Получаем статистику выводов
    withdraw_stats = await get_user_withdraw_stats(user_id)
    
    # Получаем активные заявки на вывод
    pending_withdrawals = await get_user_pending_withdrawals(user_id)

    def format_money_cents(cents: int) -> str:
        return f"{cents/100:.2f}"

    # Форматируем статистику выводов
    withdraw_info = ""
    if withdraw_stats['successful_count'] > 0:
        withdraw_info = (
            f"\n<b>💰 Выводы:</b>\n"
            f"<b>Всего выведено:</b> {format_money_cents(withdraw_stats['total_withdrawn'])} ⭐️\n"
            f"<b>Успешных выводов:</b> {withdraw_stats['successful_count']}\n"
        )
        if withdraw_stats['last_date']:
            from datetime import datetime
            try:
                last_date = datetime.fromisoformat(withdraw_stats['last_date'].replace('Z', '+00:00'))
                last_date_str = last_date.strftime('%d.%m.%Y')
                withdraw_info += f"<b>Последний вывод:</b> {format_money_cents(withdraw_stats['last_amount'])} ⭐️ ({last_date_str})\n"
            except:
                withdraw_info += f"<b>Последний вывод:</b> {format_money_cents(withdraw_stats['last_amount'])} ⭐️\n"
    
    # Добавляем информацию об активных заявках
    if pending_withdrawals:
        withdraw_info += f"\n<b>⏳ Активные заявки:</b>\n"
        for w in pending_withdrawals:
            withdraw_info += f"<b>#{w['id']}</b> {format_money_cents(w['amount_cents'])} ⭐️\n"

    profile_text = (
        "<b>👤 Профиль</b>\n\n"
        f"<b>ID:</b> <code>{user_id}</code>\n"
        f"<b>Имя:</b> {html.escape(full_name) if full_name else '—'}\n"
        f"<b>Username:</b> {username}\n"
        f"<b>Баланс:</b> <b>{format_money_cents(balance)} ⭐️  {gems} 💎</b>\n"
        f"<b>Рефералов:</b> <b>{refs}</b>{withdraw_info}\n"
        f"<b>Всего пользователей в боте:</b> <b>{total}</b>\n"
        f"<b>Сейчас онлайн (5 мин):</b> <b>{online_count}</b>"
    )

    # Delete user message
    await _delete_user_message(message)

    last_id = _get_last(message.chat.id)
    kb = build_profile_menu()
    
    # Add inline keyboard for pending withdrawals if any
    inline_kb = None
    if pending_withdrawals:
        buttons = []
        for w in pending_withdrawals:
            buttons.append([InlineKeyboardButton(
                text=f"❌ Отменить #{w['id']} ({format_money_cents(w['amount_cents'])}⭐)",
                callback_data=f"withdraw_cancel:{w['id']}"
            )])
        inline_kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    
    if last_id:
        try:
            await message.bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=last_id,
                text=profile_text,
                reply_markup=kb,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
            # Send inline keyboard separately if there are pending withdrawals
            if inline_kb:
                try:
                    await message.bot.send_message(
                        chat_id=message.chat.id,
                        text="<b>⏳ Активные заявки на вывод:</b>",
                        reply_markup=inline_kb,
                        link_preview_options=LinkPreviewOptions(is_disabled=True)
                    )
                except Exception:
                    pass
            return
        except TelegramBadRequest:
            # Could be a photo message, delete it
            try:
                await message.bot.delete_message(chat_id=message.chat.id, message_id=last_id)
            except Exception:
                pass
        except TelegramNetworkError:
            # retry once after small delay
            try:
                await asyncio.sleep(1)
                await message.bot.edit_message_text(
                    chat_id=message.chat.id,
                    message_id=last_id,
                    text=profile_text,
                    link_preview_options=LinkPreviewOptions(is_disabled=True),
                )
                return
            except Exception:
                pass
        except Exception:
            # any other edit failure -> fallthrough to send new
            pass

    is_admin = _is_admin(message.from_user.id if message.from_user else None)
    active_event = await get_active_event()
    has_active_event = active_event is not None
    
    try:
        sent = await message.answer(profile_text, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
    except TelegramNetworkError:
        await asyncio.sleep(1)
        sent = await message.answer(profile_text, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
    _remember_last(message.chat.id, sent.message_id)
    
    # Send inline keyboard separately if there are pending withdrawals
    if inline_kb:
        try:
            await message.answer(
                "<b>⏳ Активные заявки на вывод:</b>",
                reply_markup=inline_kb,
                link_preview_options=LinkPreviewOptions(is_disabled=True)
            )
        except Exception:
            pass

async def on_start(message: Message) -> None:
    # Upsert user in DB
    u = message.from_user
    if u:
        # Минимальная обработка пользователя для максимальной скорости
        try:
            was_existing = await get_user(u.id)
            await upsert_user(u.id, u.username, u.first_name, u.last_name)
            await touch_user(u.id)
        except Exception:
            was_existing = None
    
    # Реферальная система с уведомлениями
    try:
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) == 2 and u:
            ref_id = int(parts[1])
            if ref_id == u.id:
                try:
                    await message.answer("<b>❌ Нельзя использовать свою собственную реферальную ссылку.</b>")
                except Exception:
                    pass
            else:
                # Проверяем, есть ли уже реферер
                me_now = await get_user(u.id)
                if me_now and me_now.get('referrer_id'):
                    try:
                        await message.answer("<b>⚠️ У вас уже есть реферер.</b>")
                    except Exception:
                        pass
                else:
                    # Устанавливаем реферера
                    if await set_referrer_if_empty(u.id, ref_id):
                        # Уведомляем реферера
                        try:
                            await message.bot.send_message(
                                ref_id,
                                f"👤 <b>Новый реферал!</b>\n\n"
                                f"Пользователь: {html.escape(u.first_name or 'Без имени')}\n"
                                f"Username: @{u.username or '—'}\n\n"
                                f"💡 <b>Бонус будет начислен после подписки на каналы</b>"
                            )
                        except Exception:
                            pass
    except Exception:
        pass

    # Упрощенная проверка подписок для скорости
    try:
        channels = await list_mandatory_channels()
        if channels and message.from_user:
            not_joined = []
            for ch in channels:
                cid = int(ch.get('channel_id'))
                try:
                    member = await message.bot.get_chat_member(cid, message.from_user.id)
                    if not isinstance(member, (ChatMemberMember, ChatMemberAdministrator, ChatMemberOwner)):
                        not_joined.append(ch)
                except Exception:
                    not_joined.append(ch)
            if not_joined:
                # Красивый экран подписки
                kb_rows = []
                lines = [
                    "<b>📢 Подпишитесь на каналы для продолжения</b>\n",
                    "<b>🎯 Для использования бота необходимо подписаться на:</b>\n"
                ]
                for ch in not_joined:
                    title = ch.get('title', 'Канал')
                    username = ch.get('username')
                    if username:
                        kb_rows.append([InlineKeyboardButton(text=f"📢 {title}", url=f"https://t.me/{username}")])
                        lines.append(f"• <b>{html.escape(title)}</b> — @{username}")
                    else:
                        lines.append(f"• <b>{html.escape(title)}</b>")
                
                lines.extend([
                    "",
                    "<b>💡 После подписки нажмите кнопку ниже:</b>"
                ])
                kb_rows.append([InlineKeyboardButton(text="✅ Проверить подписку", callback_data="sub_check")])
                kb = InlineKeyboardMarkup(inline_keyboard=kb_rows)
                await message.answer("\n".join(lines), reply_markup=kb)
                return
    except Exception:
        pass

    is_admin = _is_admin(message.from_user.id if message.from_user else None)
    active_event = await get_active_event()
    photo_id = active_event.get('photo_id') if active_event else None
    has_active_event = active_event is not None
    if photo_id:
        sent = await message.answer_photo(
            photo=photo_id,
            caption=await build_welcome_text(message.from_user.first_name if message.from_user else None),
            reply_markup=build_main_menu(is_admin=is_admin, has_active_event=has_active_event),
            link_preview_options=LinkPreviewOptions(is_disabled=True)
        )
    else:
        sent = await message.answer(
            await build_welcome_text(message.from_user.first_name if message.from_user else None),
            reply_markup=build_main_menu(is_admin=is_admin, has_active_event=has_active_event),
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )
    _remember_last(message.chat.id, sent.message_id)

    # Notify admins on first join
    if u and not was_existing:  # pyright: ignore[reportUndefinedVariable]
        try:
            print(f"[NEW_USER] Новый пользователь: {u.id} ({u.first_name})")
            await _notify_admins_new_user(message.bot, u.id, u.username, u.first_name, u.last_name)
        except Exception as e:
            print(f"[NEW_USER] Ошибка уведомления: {e}")
    elif u and was_existing:  # pyright: ignore[reportUndefinedVariable]  # pyright: ignore[reportUndefinedVariable]
        print(f"[EXISTING_USER] Существующий пользователь: {u.id} ({u.first_name})")

    # If joined via ref-link, gently notify user about their referrer
    try:
        if u:
            me = await get_user(u.id)
            rid = me.get('referrer_id') if me else None
            if rid:
                refuser = await get_user(int(rid))
                ref_name = (('@' + refuser.get('username')) if (refuser and refuser.get('username')) else ((refuser.get('first_name') or '') + ' ' + (refuser.get('last_name') or '')).strip() or f"ID {rid}") if refuser else f"ID {rid}"
                try:
                    await message.answer(
                        f"<b>Ты присоединился по реферальной ссылке:</b> {ref_name}\n\n"
                        "<b>Совет:</b> активничай, зови друзей и забирай бонусы — чем больше активность, тем больше ⭐️ и 💎!"
                    )
                except Exception:
                    pass
    except Exception:
        pass


async def main() -> None:
    settings = load_settings()
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    
    # Диагностическая информация
    admin_ids = _admin_ids()
    print(f"[STARTUP] Админы настроены: {admin_ids}")
    if not admin_ids:
        print("[STARTUP] ⚠️  ВНИМАНИЕ: ADMIN_IDS не настроены или пусты!")
        print("[STARTUP] Установите переменную окружения ADMIN_IDS с ID админов через запятую")
    else:
        print(f"[STARTUP] ✅ Найдено {len(admin_ids)} админов")
    # Install lightweight logging middleware (user actions to terminal)
    try:
        dp.update.outer_middleware(LoggingMiddleware())
    except Exception:
        pass
    
    # Install anti-spam middleware
    try:
        dp.update.outer_middleware(AntiSpamMiddleware())
    except Exception:
        pass
    
    # Запускаем очистку кэша каждые 30 секунд
    async def cache_cleaner():
        while True:
            await asyncio.sleep(30)
            clear_old_cache()
    
    # Запускаем очистку кэша в фоне
    # asyncio.create_task(cache_cleaner())  # Отключено для скорости

    # Init DB
    await init_db()
    
    # Запускаем проверку лайков каждые 10 секунд
    async def lottery_likes_checker():
        while True:
            await asyncio.sleep(10)
            try:
                await check_lottery_likes(bot)
            except Exception as e:
                print(f"[DEBUG] Ошибка проверки лайков: {e}")
    
    # Запускаем проверку лайков в фоне
    asyncio.create_task(lottery_likes_checker())
    
    # ДИАГНОСТИКА БАЗЫ ДАННЫХ
    try:
        import sqlite3
        from datetime import datetime
        # Проверяем базу до инициализации
        if os.path.exists(DB_PATH):
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM users")
            user_count_before = cur.fetchone()[0]
            conn.close()
            print(f"[DEBUG] Пользователей ДО инициализации: {user_count_before}")
        else:
            print(f"[DEBUG] База НЕ СУЩЕСТВУЕТ: {DB_PATH}")
            
    except Exception as e:
        print(f"[DEBUG] Ошибка проверки базы: {e}")
    
    # Log total users for debugging (helps detect if DB was reset)
    try:
        total_users = await get_total_users()
        print(f"[INIT] 👥 Total users in database: {total_users}")
        if total_users == 0:
            print("[INIT] ⚠️  WARNING: Database is empty! This might be a new deployment or DB was reset.")
        elif total_users < 10:
            print(f"[INIT] ⚠️  WARNING: Only {total_users} users found. Expected more?")
    except Exception as e:
        print(f"[INIT] Could not count users: {e}")
    
    # Ensure demo cases exist if DB is empty
    try:
        case_count = await get_case_count(active_only=False)
        if case_count == 0:
            print("[INIT] No cases found, seeding default cases...")
            await seed_default_cases()
            print(f"[INIT] Seeded {await get_case_count(active_only=False)} default cases")
        # Ensure cases feature is enabled by default
        await set_feature_flag("cases", True)
    except Exception as e:
        print(f"[INIT] Warning: could not seed cases: {e}")

    # Commands
    dp.message.register(on_start, CommandStart())
    dp.message.register(on_menu, Command("menu"))
    # Admin text commands
    dp.message.register(admin_info_cmd, F.text.startswith("/ainfo"))
    dp.message.register(admin_give_cmd, F.text.startswith("/agive"))
    dp.message.register(admin_take_cmd, F.text.startswith("/atake"))
    dp.message.register(admin_ban_cmd, F.text.startswith("/aban"))
    dp.message.register(admin_unban_cmd, F.text.startswith("/aunban"))
    dp.message.register(admin_broadcast_cmd, F.text.startswith("/abroadcast"))
    dp.message.register(admin_lottery_cmd, F.text.startswith("/lottery"))
    dp.message.register(cmd_setflag, F.text.startswith("/setflag"))
    dp.message.register(cmd_init_cases, F.text.startswith("/initcases"))
    # Admin sticker config
    async def cmd_set_kb_sticker(message: Message) -> None:
        if not _is_admin(message.from_user.id if message.from_user else None):
            return
        global _kb_sticker_id
        if message.sticker:
            _kb_sticker_id = message.sticker.file_id
            await _edit_or_send(message, "<b>Стикер для клавиатуры сохранён.</b>")
        else:
            parts = (message.text or '').split(maxsplit=1)
            if len(parts) == 2:
                _kb_sticker_id = parts[1].strip()
                await _edit_or_send(message, "<b>Стикер для клавиатуры сохранён.</b>")
            else:
                await _edit_or_send(message, "<b>Пришлите команду с file_id или отправьте сообщение со стикером и этой командой.</b>")

    async def cmd_clear_kb_sticker(message: Message) -> None:
        if not _is_admin(message.from_user.id if message.from_user else None):
            return
        global _kb_sticker_id
        _kb_sticker_id = None
        await _edit_or_send(message, "<b>Стикер для клавиатуры очищен.</b>")

    async def cmd_kb_mode(message: Message) -> None:
        if not _is_admin(message.from_user.id if message.from_user else None):
            return
        global _kb_mode
        mode = (message.text or '').split(maxsplit=1)
        if len(mode) == 2 and mode[1] in {"both", "sticker", "text"}:
            _kb_mode = mode[1]
            await _edit_or_send(message, f"<b>Режим клавиатуры:</b> {_kb_mode}")
        else:
            await _edit_or_send(message, "<b>Использование:</b> /kb_mode both|sticker|text")

    async def cmd_kb_ephemeral(message: Message) -> None:
        if not _is_admin(message.from_user.id if message.from_user else None):
            return
        global _kb_ephemeral
        parts = (message.text or '').split(maxsplit=1)
        if len(parts) == 2 and parts[1].lower() in {"on", "off"}:
            _kb_ephemeral = (parts[1].lower() == "on")
            await _edit_or_send(message, f"<b>Эфемерная клавиатура:</b> {'ON' if _kb_ephemeral else 'OFF'}")
        else:
            await _edit_or_send(message, "<b>Использование:</b> /kb_ephemeral on|off")

    dp.message.register(cmd_set_kb_sticker, F.text.startswith("/set_kb_sticker") | F.sticker)
    dp.message.register(cmd_clear_kb_sticker, F.text == "/clear_kb_sticker")
    dp.message.register(cmd_kb_mode, F.text.startswith("/kb_mode"))
    dp.message.register(cmd_kb_ephemeral, F.text.startswith("/kb_ephemeral"))
    
    async def cmd_list_cases(message: Message) -> None:
        if not _is_admin(message.from_user.id if message.from_user else None):
            return
        try:
            cases = await get_all_cases()
        except Exception as e:
            await _edit_or_send(message, f"<b>Ошибка чтения кейсов:</b> {html.escape(str(e))}")
            return
        if not cases:
            await _edit_or_send_kb(message, "<b>Кейсов нет в базе.</b>", build_admin_menu())
            return
        lines = ["<b>Список кейсов (админ):</b>", ""]
        for c in cases:
            lines.append(f"ID: <code>{c.get('id')}</code> — {html.escape(str(c.get('name') or '—'))} — {'активен' if int(c.get('is_active') or 0) == 1 else 'неактивен'} — {int(c.get('cost_gems') or 0)}💎 {((int(c.get('cost_cents') or 0)/100) if c.get('cost_cents') else '')}⭐️")
        await _edit_or_send_kb(message, "\n".join(lines), build_admin_menu())

    dp.message.register(cmd_list_cases, F.text == "/list_cases")
    dp.message.register(cmd_tasks_activate_last, F.text == "/tasks_activate_last")
    dp.message.register(cmd_tasks_deactivate_all, F.text == "/tasks_deactivate_all")
    # Admin withdraw settings
    async def cmd_set_withdraw_fee(message: Message) -> None:
        if not _is_admin(message.from_user.id if message.from_user else None):
            return
        try:
            parts = (message.text or '').split(maxsplit=1)
            if len(parts) != 2:
                await _edit_or_send(message, "<b>Использование:</b> /set_withdraw_fee 0..100")
                return
            fee = int(parts[1])
            await set_withdraw_fee_percent(fee)
            await _edit_or_send(message, f"<b>Комиссия вывода установлена:</b> {fee}%")
        except Exception:
            await _edit_or_send(message, "<b>Неверное значение. Укажите целое число 0..100</b>")

    async def cmd_set_withdraw_channel(message: Message) -> None:
        if not _is_admin(message.from_user.id if message.from_user else None):
            return
        parts = (message.text or '').split(maxsplit=1)
        if len(parts) != 2:
            await _edit_or_send(message, "<b>Использование:</b> /set_withdraw_channel -1001234567890 (ID канала/группы)")
            return
        try:
            chat_id = int(parts[1])
            await set_withdraw_channel_id(chat_id)
            await _edit_or_send(message, f"<b>Канал для заявок установлен:</b> <code>{chat_id}</code>")
        except Exception:
            await _edit_or_send(message, "<b>Неверный ID канала</b>")

    dp.message.register(cmd_set_withdraw_fee, F.text.startswith("/set_withdraw_fee"))
    dp.message.register(cmd_set_withdraw_channel, F.text.startswith("/set_withdraw_channel"))
    # Payment confirmation commands like /paid_123
    dp.message.register(cmd_paid, F.text.startswith("/paid_"))
    
    # Channel-binding commands (send these INSIDE the target channel where bot is admin)
    async def bind_withdraw_channel_here(message: Message) -> None:
        try:
            chat_id = int(message.chat.id)
            await set_withdraw_channel_id(chat_id)
            try:
                await message.answer("<b>✅ Канал модерации выводов привязан.</b>")
            except Exception:
                pass
        except Exception:
            pass

    async def bind_success_channel_here(message: Message) -> None:
        try:
            chat_id = int(message.chat.id)
            await set_withdraw_success_channel_id(chat_id)
            try:
                await message.answer("<b>✅ Канал успешных выплат привязан.</b>")
            except Exception:
                pass
        except Exception:
            pass

    # Register channel post handlers
    dp.channel_post.register(bind_withdraw_channel_here, F.text == "/bind_withdraw_channel")
    dp.channel_post.register(bind_success_channel_here, F.text == "/bind_success_channel")
    dp.message.register(handle_menu_text, F.text)
    # on_review_message будет вызываться только для пользователей в состоянии ожидания отзыва
    # Media inputs for admin flows (e.g., lottery photo)
    dp.message.register(admin_flow_media, F.photo | F.document | F.video | F.animation)

    # Callbacks (placeholders)
    dp.callback_query.register(in_development, F.data.in_({
        "earn", "bonus", "top", "profile", "withdraw", "support"
    }))

    # Support management callbacks
    async def cb_support_list(callback: CallbackQuery) -> None:
        """Show list of support sessions filtered by status"""
        if not _is_admin(callback.from_user.id if callback.from_user else None):
            await callback.answer("Недостаточно прав", show_alert=True)
            return
        
        try:
            await callback.answer()
        except Exception:
            pass
        
        status = callback.data.split(":", 1)[1]
        
        # Get sessions
        if status == "all":
            sessions = await get_all_support_sessions(limit=30)
            title = "📊 Все диалоги (последние 30)"
        else:
            sessions = await get_all_support_sessions(status=status, limit=50)
            title_map = {
                "open": "🆕 Открытые диалоги",
                "assigned": "💬 Взятые в работу",
                "closed": "✅ Закрытые диалоги (последние 20)"
            }
            title = title_map.get(status, "Диалоги")
        
        if not sessions:
            text = f"<b>{title}</b>\n\n<i>Диалогов нет</i>"
            await callback.message.edit_text(text)
            return
        
        # Format list
        lines = [f"<b>{title}</b>\n━━━━━━━━━━━━━━━━━━━━\n"]
        
        for sess in sessions[:20]:  # Show max 20
            sid = sess.get('id')
            user_id = sess.get('user_id')
            admin_id = sess.get('admin_id')
            user_msgs = sess.get('user_messages', 0)
            admin_msgs = sess.get('admin_messages', 0)
            sess_status = sess.get('status', 'unknown')
            
            # Get user info
            user_info = await get_user(user_id)
            user_name = user_info.get('first_name') if user_info else f"ID {user_id}"
            
            # Status emoji
            status_emoji = {"open": "🆕", "assigned": "💬", "closed": "✅"}.get(sess_status, "❓")
            
            # Admin info
            admin_info = f" | 👤 Админ: {admin_id}" if admin_id else ""
            
            lines.append(
                f"{status_emoji} <b>#{sid}</b> {html.escape(user_name)}\n"
                f"   💬 Сообщ: {user_msgs}↑ / {admin_msgs}↓{admin_info}"
            )
        
        lines.append("\n<i>Нажмите на кнопку для взаимодействия</i>")
        text = "\n".join(lines)
        
        # Add action buttons for dialogs - 2 buttons per row
        buttons = []
        for sess in sessions[:10]:  # Show buttons for first 10
            sid = sess.get('id')
            sess_status = sess.get('status')
            
            if sess_status == 'open':
                # Открытые: можно взять в работу или закрыть
                buttons.append([
                    InlineKeyboardButton(text=f"💬 Взять #{sid}", callback_data=f"support_reply:{sid}"),
                    InlineKeyboardButton(text=f"✅ Закрыть", callback_data=f"support_close:{sid}")
                ])
            elif sess_status == 'assigned':
                # Взятые в работу: можно ответить или закрыть
                buttons.append([
                    InlineKeyboardButton(text=f"💬 Ответить #{sid}", callback_data=f"support_reply:{sid}"),
                    InlineKeyboardButton(text=f"✅ Закрыть", callback_data=f"support_close:{sid}")
                ])
            # Закрытые диалоги не показываем кнопки
        
        buttons.append([InlineKeyboardButton(text="🔙 Назад", callback_data="support_back")])
        kb = InlineKeyboardMarkup(inline_keyboard=buttons)
        
        await callback.message.edit_text(text, reply_markup=kb)
    
    async def cb_support_back(callback: CallbackQuery) -> None:
        """Return to support management menu"""
        if not _is_admin(callback.from_user.id if callback.from_user else None):
            return
        
        try:
            await callback.answer()
        except Exception:
            pass
        
        open_count = await get_support_open_count()
        assigned_count = await get_support_assigned_count()
        
        buttons = [
            [InlineKeyboardButton(text=f"🆕 Открытые ({open_count})", callback_data="support_list:open")],
            [InlineKeyboardButton(text=f"💬 Взятые в работу ({assigned_count})", callback_data="support_list:assigned")],
            [InlineKeyboardButton(text="✅ Закрытые (последние 20)", callback_data="support_list:closed")],
            [InlineKeyboardButton(text="📊 Все (последние 30)", callback_data="support_list:all")],
        ]
        kb = InlineKeyboardMarkup(inline_keyboard=buttons)
        
        text = (
            "<b>📞 Управление диалогами поддержки</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🆕 <b>Открытых:</b> {open_count}\n"
            f"💬 <b>В работе:</b> {assigned_count}\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "<i>Выберите категорию для просмотра:</i>"
        )
        await callback.message.edit_text(text, reply_markup=kb)
    
    # Topups management callbacks
    async def cb_topups_list(callback: CallbackQuery) -> None:
        """Show list of topups filtered by status"""
        if not _is_admin(callback.from_user.id if callback.from_user else None):
            await callback.answer("Недостаточно прав", show_alert=True)
            return
        
        try:
            await callback.answer()
        except Exception:
            pass
        
        status = callback.data.split(":", 1)[1]
        
        # Get topups
        all_topups = await get_recent_topups(limit=100)
        
        if status == "all":
            topups = all_topups[:30]
            title = "📊 Все пополнения (последние 30)"
        else:
            topups = [t for t in all_topups if t.get('status') == status][:20]
            title_map = {
                "pending": "⏳ Ожидающие пополнения",
                "approved": "✅ Одобренные пополнения",
                "rejected": "❌ Отклонённые пополнения"
            }
            title = title_map.get(status, "Пополнения")
        
        if not topups:
            text = f"<b>{title}</b>\n\n<i>Заявок нет</i>"
            await callback.message.edit_text(text)
            return
        
        # Format list
        lines = [f"<b>{title}</b>\n━━━━━━━━━━━━━━━━━━━━\n"]
        total_gems = 0
        total_amount = 0
        
        for t in topups[:15]:  # Show max 15
            tid = t.get('id')
            user_id = t.get('user_id')
            gems = t.get('gems', 0)
            amount_cents = t.get('amount_cents', 0)
            topup_status = t.get('status', 'pending')
            approver_id = t.get('approver_id')
            
            total_gems += gems
            total_amount += amount_cents
            
            # Get user info
            user_info = await get_user(user_id)
            user_name = user_info.get('first_name') if user_info else f"ID {user_id}"
            
            # Status emoji
            status_emoji = {"pending": "⏳", "approved": "✅", "rejected": "❌", "cancelled": "🚫", "expired": "⌛"}.get(topup_status, "❓")
            
            # Approver info
            approver_info = f" | 👤 {approver_id}" if approver_id else ""
            
            lines.append(
                f"{status_emoji} <b>#{tid}</b> {html.escape(user_name)}\n"
                f"   💎 {gems} гемов за {amount_cents/100:.2f} ⭐{approver_info}"
            )
        
        lines.append(f"\n━━━━━━━━━━━━━━━━━━━━")
        lines.append(f"💎 <b>Всего гемов:</b> {total_gems}")
        lines.append(f"💰 <b>Сумма:</b> {total_amount/100:.2f} ⭐")
        lines.append(f"📊 <b>Заявок:</b> {len(topups[:15])}")
        
        # Add action buttons for pending topups
        buttons = []
        if status == "pending":
            for t in topups[:5]:  # Show buttons for first 5
                tid = t.get('id')
                gems = t.get('gems', 0)
                amount = t.get('amount_cents', 0)
                buttons.append([
                    InlineKeyboardButton(text=f"✅ #{tid} ({gems}💎 / {amount/100:.0f}⭐)", callback_data=f"topup_ok:{tid}"),
                    InlineKeyboardButton(text=f"❌ Откл", callback_data=f"topup_no:{tid}")
                ])
        
        buttons.append([InlineKeyboardButton(text="🔙 Назад", callback_data="topups_back")])
        kb = InlineKeyboardMarkup(inline_keyboard=buttons)
        
        await callback.message.edit_text("\n".join(lines), reply_markup=kb)
    
    async def cb_topups_back(callback: CallbackQuery) -> None:
        """Return to topups management menu"""
        if not _is_admin(callback.from_user.id if callback.from_user else None):
            return
        
        try:
            await callback.answer()
        except Exception:
            pass
        
        all_topups = await get_recent_topups(limit=100)
        pending_topups = [t for t in all_topups if t.get('status') == 'pending']
        pending_count = len(pending_topups)
        total_gems = sum(t.get('gems', 0) for t in pending_topups)
        total_amount = sum(t.get('amount_cents', 0) for t in pending_topups)
        
        buttons = [
            [InlineKeyboardButton(text=f"⏳ Ожидают ({pending_count})", callback_data="topups_list:pending")],
            [InlineKeyboardButton(text="✅ Одобренные (последние 20)", callback_data="topups_list:approved")],
            [InlineKeyboardButton(text="❌ Отклонённые (последние 20)", callback_data="topups_list:rejected")],
            [InlineKeyboardButton(text="📊 Все (последние 30)", callback_data="topups_list:all")],
        ]
        kb = InlineKeyboardMarkup(inline_keyboard=buttons)
        
        text = (
            "<b>💸 Управление пополнениями</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"⏳ <b>Ожидают обработки:</b> {pending_count}\n"
            f"💎 <b>Всего гемов:</b> {total_gems}\n"
            f"💰 <b>Общая сумма:</b> {total_amount/100:.2f} ⭐\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "<i>Выберите категорию для просмотра:</i>"
        )
        await callback.message.edit_text(text, reply_markup=kb)
    
    # Register new callbacks
    dp.callback_query.register(cb_support_list, F.data.startswith("support_list:"))
    dp.callback_query.register(cb_support_back, F.data == "support_back")
    dp.callback_query.register(cb_topups_list, F.data.startswith("topups_list:"))
    dp.callback_query.register(cb_topups_back, F.data == "topups_back")
    
    # Support callbacks
    dp.callback_query.register(cb_support_reply, F.data.startswith("support_reply:"))
    dp.callback_query.register(cb_support_close, F.data.startswith("support_close:"))
    dp.callback_query.register(cb_support_user_reply, F.data.startswith("support_user_reply:"))
    dp.callback_query.register(cb_support_user_close, F.data.startswith("support_user_close:"))
    dp.callback_query.register(cb_support_cancel_draft, F.data == "support_cancel_draft")
    # Lottery callbacks
    dp.callback_query.register(cb_lot_buy, F.data.startswith("lot_buy:"))
    dp.callback_query.register(cb_lot_stop, F.data.startswith("lot_stop:"))
    dp.callback_query.register(cb_lot_pick, F.data.startswith("lot_pick:"))
    dp.callback_query.register(cb_lot_refresh, F.data.startswith("lot_refresh:"))  # pyright: ignore[reportUndefinedVariable]
    dp.callback_query.register(cb_lot_my, F.data.startswith("lot_my:"))  # pyright: ignore[reportUndefinedVariable]
    # Task checks
    dp.callback_query.register(cb_task_check, F.data.startswith("task_check:"))
    # Topup approvals
    dp.callback_query.register(cb_topup_ok, F.data.startswith("topup_ok:"))
    dp.callback_query.register(cb_topup_no, F.data.startswith("topup_no:"))
    dp.callback_query.register(cb_topup_cancel, F.data.startswith("topup_cancel:"))
    dp.callback_query.register(cb_topup_paid, F.data.startswith("topup_paid:"))
    dp.callback_query.register(cb_buy_cancel, F.data == "buy_cancel")
    # Shop
    dp.callback_query.register(cb_shop_buy, F.data == "shop_buy_gems")
    
    async def cb_shop_buy_crypto(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        # Ask for amount in 💎 (we'll convert to fiat/asset later)
        msg = callback.message
        if not msg:
            return
        try:
            await callback.bot.edit_message_text(
                chat_id=msg.chat.id,
                message_id=msg.message_id,
                text=(
                    "<b>Покупка через CryptoBot</b>\n\n"
                    "<b>Введите сумму в 💎 (целое число):</b>\n"
                    "Например: 10"
                ),
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
        except Exception:
            pass
        _buy_state[callback.from_user.id] = {"state": "wait_crypto_amount"}

    dp.callback_query.register(cb_shop_buy_crypto, F.data == "shop_buy_crypto")
    dp.callback_query.register(cb_shop_back, F.data == "shop_back")
    dp.callback_query.register(cb_shop_back_profile, F.data == "shop_back_profile")
    
    # Cases callbacks
    import secrets, hashlib, random as _random

    async def cb_case_open(callback: CallbackQuery) -> None:
        uid = callback.from_user.id if callback.from_user else 0
        
        # Упрощенная проверка спама - только для критических случаев
        if is_user_spam_blocked(uid):
            return  # Просто игнорируем
        
        try:
            await callback.answer()
        except Exception:
            pass
        try:
            case_id = int(callback.data.split(":",1)[1])
        except Exception:
            return
        # Load case and rewards
        cases = await get_active_cases()
        c = next((x for x in cases if int(x.get('id')) == case_id), None)
        if not c:
            await callback.message.edit_text("<b>Кейс недоступен.</b>")
            return
        cost_gems = int(c.get('cost_gems') or 0)
        cost_cents = int(c.get('cost_cents') or 0)
        cost = cost_gems  # backward compat
        uid = callback.from_user.id if callback.from_user else 0
        # Check balances and deduct
        if cost_gems > 0:
            gems = await get_gems(uid)
            if gems < cost_gems:
                await callback.answer("Недостаточно 💎", show_alert=True)
                return
            await add_gems(uid, -cost_gems)
        elif cost_cents > 0:
            urec = await get_user(uid)
            bal = int((urec or {}).get('balance', 0))
            if bal < cost_cents:
                await callback.answer("Недостаточно ⭐️", show_alert=True)
                return
            await add_balance_cents(uid, -cost_cents)
        rewards = await get_case_rewards(case_id)
        # helper to sample a preview prize text (pure cosmetic, may differ from final)
        def _preview_text() -> str:
            try:
                tw = sum(int(r.get('weight') or 1) for r in rewards)
                r = _random.uniform(0, tw)
                u = 0
                chosen_prev = None
                for rr in rewards:
                    w = int(rr.get('weight') or 1)
                    if u + w >= r:
                        chosen_prev = rr
                        break
                    u += w
                if not chosen_prev:
                    chosen_prev = rewards[-1]
                rt = str(chosen_prev.get('reward_type'))
                if rt == 'stars':
                    mn = int(chosen_prev.get('amount_cents_min') or 0)
                    mx = int(chosen_prev.get('amount_cents_max') or mn)
                    amt = _random.randint(mn, mx)
                    return f"+{amt/100:.2f} ⭐️"
                if rt == 'gems':
                    g = int(chosen_prev.get('amount_gems') or 1)
                    return f"+{g} 💎"
                return "ничего"
            except Exception:
                return "…"
        # Animate 5 seconds of spinning emojis
        symbols = ["💎", "⭐", "7️⃣", "🍀", "🎁"]
        steps = 20
        bar_len = 12
        try:
            await callback.message.edit_text(
                f"<b>{c.get('name')}</b> — {cost} 💎\n\n<i>Крутится…</i>",
                reply_markup=None
            )
        except Exception:
            pass
        for i in range(steps):
            cur = [_random.choice(symbols) for _ in range(3)]
            filled = int((i + 1) / steps * bar_len)
            bar = "▰" * filled + "▱" * (bar_len - filled)
            price_label = f"{cost_gems} 💎" if cost_gems > 0 else f"{cost_cents/100:.2f} ⭐️"
            frame = (
                f"<b>{c.get('name')}</b> — {price_label}\n\n"
                + " ".join(cur) + "\n"
                + f"<i>Крутится…</i> [{bar}]\n"
                + f"🔮 <i>Возможный приз:</i> {_preview_text()}"
            )
            try:
                await callback.message.edit_text(frame)
            except Exception:
                pass
            await asyncio.sleep(0.25)
        # Weighted choice (final result) с лёгким «анти-ничего» и редкими бонус‑моментами
        now_ts = int(datetime.now().timestamp())
        happy_until_raw = await get_setting('cases_happy_until_ts')
        try:
            happy_until = int(happy_until_raw or '0')
        except Exception:
            happy_until = 0
        happy_active = now_ts < happy_until
        # шансы запуска «счастливой минуты» при открытии (если не активна)
        if not happy_active:
            try:
                happy_chance = float((await get_setting('cases_happy_chance_pct')) or '3')
                happy_dur = int((await get_setting('cases_happy_duration_sec')) or '60')
            except Exception:
                happy_chance, happy_dur = 3.0, 60
            if _random.random() < (happy_chance / 100.0):
                happy_until = now_ts + max(30, happy_dur)
                await set_setting('cases_happy_until_ts', str(happy_until))
                happy_active = True
        # множитель буста
        try:
            happy_boost = float((await get_setting('cases_happy_boost_pct')) or '25')
        except Exception:
            happy_boost = 25.0

        def _mod_weight(rr: dict) -> float:
            base = float(int(rr.get('weight') or 1))
            rt = str(rr.get('reward_type'))
            if rt == 'nothing':
                base *= 0.80  # меньше «ничего»
            else:
                base *= 1.05  # немного больше остальных
                if happy_active:
                    base *= (1.0 + happy_boost / 100.0)
            return base

        total_w = sum(_mod_weight(r) for r in rewards)
        roll = _random.uniform(0, total_w)
        upto = 0
        chosen = None
        for r in rewards:
            w = _mod_weight(r)
            if upto + w >= roll:
                chosen = r
                break
            upto += w
        if chosen is None:
            chosen = rewards[-1]
        # Подсчёт вероятностей для прозрачности
        try:
            by_type: dict[str, float] = {}
            for rr in rewards:
                by_type[str(rr.get('reward_type'))] = by_type.get(str(rr.get('reward_type')), 0.0) + _mod_weight(rr)
            labels = {
                'stars': '⭐️ звезды',
                'gems': '💎 кристаллы',
                'tg_premium': 'Telegram Premium',
                'nothing': 'ничего',
            }
            order = ['stars','gems','tg_premium','nothing']
            odds_lines = []
            for k in order:
                if by_type.get(k):
                    odds_lines.append(f"{labels.get(k,k)}: {by_type[k]/total_w*100:.1f}%")
            odds_text = " | ".join(odds_lines)
        except Exception:
            odds_text = ""
        # Determine reward amounts
        rtype = str(chosen.get('reward_type'))
        amount_cents = 0
        amount_gems = 0
        upgraded = False
        if rtype == 'stars':
            mn = int(chosen.get('amount_cents_min') or 0)
            mx = int(chosen.get('amount_cents_max') or mn)
            amount_cents = _random.randint(mn, mx)
            # Динамический расчет наград на основе текущей цены гема
            try:
                gem_price_cents = await get_gem_price_cents()  # 1💎 в центах
                rtp = (await get_case_rtp_percent()) / 100.0
                min_pct = (await get_case_min_pct()) / 100.0
                max_pct = (await get_case_max_pct()) / 100.0
                pool_pct = (await get_case_pool_percent()) / 100.0
                
                # Динамическая стоимость кейса в центах
                if cost > 0:  # Кейс за гемы
                    case_cents = cost * gem_price_cents  # гемы * текущая_цена_гема_в_центах
                else:  # Кейс за звезды
                    case_cents = int(chosen.get('case_price_cents') or 0)
                
                # Проверяем, нужно ли обновить награды в кейсе
                # Если базовая награда слишком мала по сравнению с стоимостью кейса
                if case_cents > 0 and amount_cents < case_cents * 0.1:  # Если награда меньше 10% от стоимости
                    # Пересчитываем награду пропорционально стоимости кейса
                    base_min = int(case_cents * min_pct)
                    base_max = int(case_cents * max_pct)
                    
                    if base_min > 0 and base_max > base_min:
                        scaled = _random.randint(base_min, base_max)
                        # Применяем RTP
                        scaled = int(scaled * rtp)
                        amount_cents = max(amount_cents, scaled)
                
                # Пополняем пул
                try:
                    pool_now = await get_case_pool_cents()
                    await set_case_pool_cents(pool_now + int(case_cents * pool_pct))
                except Exception:
                    pass
            except Exception:
                pass
            # Убрали "щедрость 5%" - теперь как в казино
            await add_balance_cents(uid, amount_cents)
        elif rtype == 'gems':
            amount_gems = int(chosen.get('amount_gems') or 1)
            await add_gems(uid, amount_gems)
        elif rtype == 'tg_premium':
            # Логируем как редкий приз: админам в канал/личку на обработку ручной выдачи
            try:
                admin_text = f"🎉 Пользователь {uid} выиграл Telegram Premium (1 месяц) в Premium Case. Требуется вручная выдача."
                ch = await get_payments_log_channel_id()
                if ch:
                    try:
                        await callback.bot.send_message(ch, admin_text)
                    except Exception:
                        pass
            except Exception:
                pass
        else:
            rtype = 'nothing'
        # No hidden post-bonus that contradicts "ничего"
        try:
            if rtype == 'stars' and amount_cents > 0 and _random.random() < 0.05:
                # редкий небольшой апгрейд
                bonus = max(1, int(amount_cents * 0.1))
                amount_cents += bonus
                await add_balance_cents(uid, bonus)
                upgraded = True
        except Exception:
            pass
        # Fairness proof (server seed + uid + nonce)
        server_seed = (await get_setting('cases_server_seed')) or secrets.token_hex(16)  # type: ignore
        await set_setting('cases_server_seed', server_seed)  # type: ignore
        nonce = secrets.token_hex(4)
        rnd_source = f"{server_seed}:{uid}:{nonce}:{roll}"
        rnd_hash = hashlib.sha256(rnd_source.encode()).hexdigest()
        await save_case_open(uid, case_id, rtype, amount_cents, amount_gems, rnd_hash, float(roll))
        # Render result
        prize_txt = ""
        if rtype == 'stars':
            prize_txt = f"+{amount_cents/100:.2f} ⭐️"
        elif rtype == 'gems':
            prize_txt = f"+{amount_gems} 💎"
        else:
            prize_txt = "ничего"
        # Fragment drop for crafting
        try:
            drop_pct_raw = await get_setting('craft_fragment_drop_pct')
            base_drop_pct = float(drop_pct_raw or '8')
            # Увеличиваем шанс выпадения фрагмента для дорогих кейсов:
            # каждый 1💎 цены кейса добавляет +0.8% к шансу, но не более +10%
            price_boost_pct = min(10.0, cost_gems * 0.8)
            # Для кейсов за звезды добавим небольшой эквивалентный буст
            if cost_gems == 0 and cost_cents > 0:
                try:
                    gp = await get_gem_price_cents()
                    price_boost_pct = min(10.0, (cost_cents / gp) * 0.8)
                except Exception:
                    pass
            drop_pct = max(0.0, base_drop_pct + price_boost_pct)
            if _random.random() < (drop_pct / 100.0):
                await add_item(uid, 'fragment', 1)
                try:
                    await callback.bot.send_message(uid, "🧩 Вы нашли фрагмент! Соберите несколько, чтобы скрафтить ключ (раздел Кейсы → Крафт).")
                except Exception:
                    pass
        except Exception:
            pass
        # Джекпот из пула
        try:
            if _random.random() < (await get_case_jackpot_chance_pct()) / 100.0:
                pool_now = await get_case_pool_cents()
                mult = await get_case_jackpot_multiplier()
                jp = int((cost * (await get_gem_price_cents())) * mult)
                jp = min(pool_now, jp)
                if jp > 0:
                    await add_balance_cents(uid, jp)
                    await set_case_pool_cents(max(0, pool_now - jp))
                    amount_cents += jp
                    rtype = 'stars'
                    upgraded = True
        except Exception:
            pass

        # Fancy result message
        price_label = f"{cost_gems} 💎" if cost_gems > 0 else f"{cost_cents/100:.2f} ⭐️"
        header = f"🎁 <b>{c.get('name')}</b> — {price_label}\n\n"
        if rtype == 'stars':
            body = f"🎉 <b>Приз:</b> +{amount_cents/100:.2f} ⭐️\n"
        elif rtype == 'gems':
            body = f"🎉 <b>Приз:</b> +{amount_gems} 💎\n"
        elif rtype == 'tg_premium':
            body = "🟦 <b>Приз:</b> Telegram Premium на 1 месяц!\n<i>Выдача админом в течение 24ч.</i>\n"
        else:
            body = "😶 <b>Приз:</b> ничего в этот раз. Удача рядом!\n"
        if upgraded:
            body += "✨ <i>Повышенный выигрыш!</i>\n"
        # добавим прозрачность по шансам/превью
        try:
            pool_info = await get_case_pool_cents()
        except Exception:
            pool_info = 0
        footer = (
            f"💳 <b>Списано:</b> {price_label}\n"
            f"🧾 <i>Пруф:</i> <code>{rnd_hash[:16]}...</code>\n"
            f"🏦 <i>Джекпот-пул:</i> {pool_info/100:.2f} ⭐️"
        )
        if odds_text:
            footer += f"\n🎯 <i>Шансы:</i> {odds_text}"
        if happy_active:
            left = max(0, happy_until - now_ts)
            footer += f"\n🔥 <i>Счастливая минута!</i> ещё {left}s — повышенные шансы"
        text = header + body + "\n" + footer
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🎯 Шансы", callback_data=f"case_odds:{case_id}"), InlineKeyboardButton(text="🎰 Крутить", callback_data=f"case_open:{case_id}")],
            [InlineKeyboardButton(text="◀️ К кейсам", callback_data="cases_menu")]
        ])
        try:
            await callback.message.edit_text(text, reply_markup=kb)
        except Exception:
            pass

    dp.callback_query.register(cb_case_open, F.data.startswith("case_open:"))
    
    async def cb_case_view(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        try:
            case_id = int(callback.data.split(":",1)[1])
        except Exception:
            return
        cases = await get_active_cases()
        c = next((x for x in cases if int(x.get('id')) == case_id), None)
        if not c:
            return
        cost_gems = int(c.get('cost_gems') or 0)
        cost_cents = int(c.get('cost_cents') or 0)
        price_label = f"{cost_gems} 💎" if cost_gems > 0 else f"{cost_cents/100:.2f} ⭐️"
        # Детали из наград
        rewards = await get_case_rewards(case_id)
        stars_mins, stars_maxs, gem_vals = [], [], []
        for r in rewards:
            rt = str(r.get('reward_type'))
            if rt == 'stars':
                try:
                    stars_mins.append(int(r.get('amount_cents_min') or 0))
                    stars_maxs.append(int(r.get('amount_cents_max') or r.get('amount_cents_min') or 0))
                except Exception:
                    pass
            elif rt == 'gems':
                try:
                    gem_vals.append(int(r.get('amount_gems') or 0))
                except Exception:
                    pass
        stars_min = min(stars_mins) / 100 if stars_mins else None
        stars_max = max(stars_maxs) / 100 if stars_maxs else None
        gem_vals = sorted({v for v in gem_vals if v > 0})
        desc = c.get('description') or ''
        lines = [f"<b>{c.get('name')}</b> — {price_label}"]
        if desc:
            lines.append(desc)
        if stars_min is not None and stars_max is not None:
            lines.append(f"⭐️ Возможные звезды: {stars_min:.2f}–{stars_max:.2f}")
        if gem_vals:
            lines.append("💎 Возможные кристаллы: " + ", ".join(str(x) for x in gem_vals))
        lines.append("\nНажмите 'Крутить', чтобы открыть кейс.")
        text = "\n".join(lines)
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎯 Шансы", callback_data=f"case_odds:{case_id}"), InlineKeyboardButton(text="🎰 Крутить", callback_data=f"case_open:{case_id}")],[InlineKeyboardButton(text="◀️ К кейсам", callback_data="cases_menu")]])
        try:
            await callback.message.edit_text(text, reply_markup=kb)
        except Exception:
            pass

    dp.callback_query.register(cb_case_view, F.data.startswith("case_view:"))
    
    async def cb_case_odds(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        try:
            case_id = int(callback.data.split(":",1)[1])
        except Exception:
            return
        rewards = await get_case_rewards(case_id)
        # Используем те же модификаторы, что и при расчёте
        def _mod_weight(rr: dict) -> float:
            base = float(int(rr.get('weight') or 1))
            rt = str(rr.get('reward_type'))
            if rt == 'nothing':
                base *= 0.80
            else:
                base *= 1.05
            return base
        total = sum(_mod_weight(r) for r in rewards) or 1.0
        groups: dict[str, float] = {}
        stars_mins, stars_maxs, gem_vals = [], [], []
        for r in rewards:
            rt = str(r.get('reward_type'))
            groups[rt] = groups.get(rt, 0.0) + _mod_weight(r)
            if rt == 'stars':
                try:
                    stars_mins.append(int(r.get('amount_cents_min') or 0))
                    stars_maxs.append(int(r.get('amount_cents_max') or r.get('amount_cents_min') or 0))
                except Exception:
                    pass
            if rt == 'gems':
                try:
                    gem_vals.append(int(r.get('amount_gems') or 0))
                except Exception:
                    pass
        labels = {'stars': '⭐️ звезды', 'gems': '💎 кристаллы', 'fragment': '🧩 фрагмент', 'tg_premium': 'Telegram Premium', 'nothing': 'ничего'}
        order = ['stars','gems','tg_premium','nothing']
        lines: list[str] = []
        for k in order:
            if k in groups:
                pct = groups[k]/total*100
                extra = ""
                if k == 'stars' and stars_mins and stars_maxs:
                    extra = f" (от {min(stars_mins)/100:.2f} до {max(stars_maxs)/100:.2f} ⭐️)"
                if k == 'gems' and gem_vals:
                    extra = " (" + ", ".join(str(x) for x in sorted({v for v in gem_vals if v > 0})) + ")"
                lines.append(f"— {labels.get(k,k)}: {pct:.1f}%{extra}")
        text = "<b>🎯 Шансы кейса</b>\n\n" + ("\n".join(lines) or "—") + "\n\n<i>Шанс выпадения фрагмента зависит от цены кейса и может быть выше в дорогих кейсах.</i>"
        try:
            await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="◀️ Назад", callback_data=f"case_view:{case_id}")]]))
        except Exception:
            pass

    dp.callback_query.register(cb_case_odds, F.data.startswith("case_odds:"))
    
    async def cb_cases_menu(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        msg = callback.message
        if msg:
            await show_cases(msg)

    dp.callback_query.register(cb_cases_menu, F.data == "cases_menu")
    
    async def cb_cases_craft(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        # Reuse existing craft menu flow
        msg = callback.message
        if msg:
            await show_craft_menu(msg)

    dp.callback_query.register(cb_cases_craft, F.data == "cases_craft")
    
    async def cb_cases_to_menu(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        fake = callback.message
        if fake and callback.from_user:
            is_admin = _is_admin(callback.from_user.id)
            active_event = await get_active_event()
            has_active_event = active_event is not None
            # Send a fresh message with the reply keyboard (cannot attach ReplyKeyboard via edit)
            await _edit_or_send_kb(
                callback.message,
                "<b>🚀 Добро пожаловать!</b>\nВыбирай раздел ниже — прокачай профиль, открой кейсы, забери бонус и участвуй в активности!\n\n<b>Меню:</b> выбери, с чего начнём?",
                build_main_menu(is_admin=is_admin, has_active_event=has_active_event)
            )

    dp.callback_query.register(cb_cases_to_menu, F.data == "cases_to_menu")

    # Back handler for lotteries/events
    dp.callback_query.register(cb_lot_back, F.data == "lot_back")

    async def cb_case_toggle(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        uid = callback.from_user.id if callback.from_user else None
        if not _is_admin(uid):
            try:
                await callback.answer("Только админам", show_alert=True)
            except Exception:
                pass
            return
        try:
            cid = int(callback.data.split(":",1)[1])
        except Exception:
            return
        try:
            all_cases = await get_all_cases()
            target = next((x for x in all_cases if int(x.get('id')) == cid), None)
            if not target:
                try:
                    await callback.answer("Кейс не найден", show_alert=True)
                except Exception:
                    pass
                return
            new_state = not bool(int(target.get('is_active') or 0))
            await set_case_active(cid, new_state)
            try:
                await callback.answer("Готово")
            except Exception:
                pass
            # refresh admin view
            try:
                await admin_button_handler(callback.message, "🎁 Кейсы — управление")
            except Exception:
                pass
        except Exception:
            pass

    async def cb_case_del(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        uid = callback.from_user.id if callback.from_user else None
        if not _is_admin(uid):
            try:
                await callback.answer("Только админам", show_alert=True)
            except Exception:
                pass
            return
        try:
            cid = int(callback.data.split(":",1)[1])
        except Exception:
            return
        try:
            await delete_case(cid)
            try:
                await callback.answer("Кейс удалён")
            except Exception:
                pass
            try:
                await admin_button_handler(callback.message, "🎁 Кейсы — управление")
            except Exception:
                pass
        except Exception:
            try:
                await callback.answer("Ошибка удаления", show_alert=True)
            except Exception:
                pass

    dp.callback_query.register(cb_case_toggle, F.data.startswith("case_toggle:"))
    dp.callback_query.register(cb_case_del, F.data.startswith("case_del:"))

    async def cb_craft_set(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        kind = (callback.data or '').split(':',1)[1] if ':' in (callback.data or '') else ''
        uid = callback.from_user.id if callback.from_user else None
        if not _is_admin(uid):
            return
        # ask for new value via admin text input
        if kind == 'need':
            _admin_set_state(uid, 'craft_wait_need')
            await _edit_or_send_kb(callback.message, "<b>🔑 Крафт</b>\n\nВведите количество фрагментов на 1 ключ (целое число):", build_admin_menu())
        elif kind == 'drop':
            _admin_set_state(uid, 'craft_wait_drop')
            await _edit_or_send_kb(callback.message, "<b>🔑 Крафт</b>\n\nВведите шанс дропа фрагмента в % (например 8):", build_admin_menu())

    dp.callback_query.register(cb_craft_set, F.data.startswith("craft_set:"))

    # ---- Crafting callbacks ----
    async def cb_craft_make(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        uid = callback.from_user.id if callback.from_user else 0
        # Pre-check to show clearer message if zero fragments
        need_raw = await get_setting('craft_fragments_per_key')
        try:
            need = int(need_raw or '5')
        except Exception:
            need = 5
        cur = await get_item_qty(uid, 'fragment')
        if cur < need:
            # Одно действие: алерт и мягкий ре-рендер меню крафта без лишних морганий
            try:
                await callback.answer("Недостаточно фрагментов", show_alert=True)
            except Exception:
                pass
            if callback.message:
                await show_craft_menu(callback.message)
            return
        ok = await craft_make_key(uid)
        if ok:
            try:
                await callback.answer("Ключ создан!", show_alert=False)
            except Exception:
                pass
        else:
            try:
                await callback.answer("Недостаточно фрагментов", show_alert=True)
            except Exception:
                pass
        # Refresh craft menu
        msg = callback.message
        if msg:
            await show_craft_menu(msg)

    async def cb_craft_back(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        fake = callback.message
        if fake and callback.from_user:
            is_admin = _is_admin(callback.from_user.id)
            active_event = await get_active_event()
            has_active_event = active_event is not None
            await _edit_or_send_kb(
                callback.message,
                "<b>🚀 Добро пожаловать!</b>\nВыбирай раздел ниже — прокачай профиль, открой кейсы, забери бонус и участвуй в активности!\n\n<b>Меню:</b> выбери, с чего начнём?",
                build_main_menu(is_admin=is_admin, has_active_event=has_active_event)
            )

    dp.callback_query.register(cb_craft_make, F.data == "craft_make")
    dp.callback_query.register(cb_craft_back, F.data == "craft_back")
    
    async def cb_cases_set(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        uid = callback.from_user.id if callback.from_user else None
        if not _is_admin(uid):
            return
        kind = (callback.data or '').split(':',1)[1]
        if kind == 'happy_chance':
            _admin_set_state(uid, 'cases_happy_chance_wait')
            await callback.message.edit_text("<b>🎁 Кейсы</b>\n\nВведите шанс запуска счастливой минуты в % (например 3):")
        elif kind == 'happy_dur':
            _admin_set_state(uid, 'cases_happy_dur_wait')
            await callback.message.edit_text("<b>🎁 Кейсы</b>\n\nВведите длительность счастливой минуты в секундах (например 60):")
        elif kind == 'happy_boost':
            _admin_set_state(uid, 'cases_happy_boost_wait')
            await callback.message.edit_text("<b>🎁 Кейсы</b>\n\nВведите буст наград во время счастливой минуты в % (например 25):")
        elif kind == 'fragment_drop':
            _admin_set_state(uid, 'cases_fragment_drop_wait')
            await callback.message.edit_text("<b>🎁 Кейсы</b>\n\nВведите шанс выпадения фрагмента в % (например 5):")

    dp.callback_query.register(cb_cases_set, F.data.startswith("cases_set:"))
    # Withdraw callbacks
    async def cb_withdraw_fast(callback: CallbackQuery) -> None:
        try:
            await callback.answer()
        except Exception:
            pass
        uid = callback.from_user.id if callback.from_user else 0
        try:
            amount = int(callback.data.split(":",1)[1])
        except Exception:
            return
        # Check balance first: do not create request if not enough
        user = await get_user(uid)
        bal = int((user or {}).get("balance", 0))
        amount_cents = int(amount) * 100
        if amount_cents > bal:
            try:
                await callback.answer("Недостаточно средств для этой суммы", show_alert=True)
            except Exception:
                pass
            # Fallback: send visible chat message so user definitely sees the reason
            try:
                if callback.message and callback.message.chat:
                    await callback.message.bot.send_message(callback.message.chat.id, "<b>Недостаточно средств для этой суммы.</b>", parse_mode=ParseMode.HTML)
            except Exception:
                pass
            return
        # Set amount directly and ask for method
        _withdraw_state[uid] = {"state": "wait_method", "amount_cents": amount_cents}
        fake = callback.message
        if fake:
            try:
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🌟 Звёзды — продолжить", callback_data="withdraw_stars")],
                    [InlineKeyboardButton(text="❌ Отменить", callback_data="withdraw_cancel")],
                ])
                await callback.message.edit_text(
                    f"<b>Вывод звёзд</b> — <i>шаг 2/3</i>\n\n<b>Сумма:</b> {amount_cents/100:.2f} ⭐️\n\nНажмите, чтобы продолжить:",
                    reply_markup=kb
                )
            except Exception:
                pass

    async def cb_withdraw_cancel(callback: CallbackQuery) -> None:
        try:
            await callback.answer("Отменено")
        except Exception:
            pass
        uid = callback.from_user.id if callback.from_user else 0
        _withdraw_state.pop(uid, None)
        if callback.message:
            await _edit_or_send(callback.message, "<b>Вывод отменён.</b>")

    dp.callback_query.register(cb_withdraw_fast, F.data.startswith("withdraw_fast:"))
    dp.callback_query.register(cb_withdraw_cancel, F.data == "withdraw_cancel")
    
    async def cb_withdraw_stars(callback: CallbackQuery) -> None:
        # Create withdrawal immediately without review
        try:
            await callback.answer()
        except Exception:
            pass
        uid = callback.from_user.id if callback.from_user else 0
        st = _withdraw_state.get(uid)
        if st and st.get("state") == "wait_method":
            amount_cents = int(st.get("amount_cents", 0))
            
            # ФИНАЛЬНАЯ ПРОВЕРКА БАЛАНСА перед созданием заявки
            user = await get_user(uid)
            bal = int((user or {}).get("balance", 0))
            if amount_cents <= 0 or amount_cents > bal:
                await callback.message.edit_text(f"<b>❌ Ошибка: недостаточно средств!</b>\n\n<b>Доступно:</b> {bal/100:.2f} ⭐️\n<b>Запрошено:</b> {amount_cents/100:.2f} ⭐️")
                _withdraw_state.pop(uid, None)
                return
            
            wid = await create_withdraw(uid, amount_cents, "stars", None)  # No review at creation
            # Reserve funds immediately
            try:
                await add_balance_cents(uid, -amount_cents)
            except Exception:
                pass
            _withdraw_state.pop(uid, None)
            
            # Create confirmation message with cancel button
            cancel_kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="❌ Отменить заявку", callback_data=f"withdraw_cancel:{wid}")]
            ])
            
            await callback.message.edit_text(
                f"🎉 <b>ЗАЯВКА НА ВЫВОД СОЗДАНА!</b> 🎉\n\n"
                f"🆔 <b>Номер заявки:</b> #{wid}\n"
                f"💰 <b>Сумма к выводу:</b> <b>{amount_cents/100:.2f} ⭐️</b>\n"
                f"⏰ <b>Время создания:</b> {datetime.now().strftime('%d.%m.%Y в %H:%M')}\n\n"
                f"🔔 <b>Статус:</b> <i>Ожидает подтверждения администратора</i>\n"
                f"📋 <b>Что дальше?</b> Администратор рассмотрит вашу заявку в ближайшее время\n\n"
                f"💡 <b>Совет:</b> Вы можете отменить заявку, если передумали",
                reply_markup=cancel_kb
            )
            
            # Publish to admin channel if configured
            admin_chat = await get_withdraw_channel_id()
            if admin_chat:
                fee = await get_withdraw_fee_percent()
                net = max(0, amount_cents - (amount_cents * fee // 100))
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"withdraw_appr:{wid}"), InlineKeyboardButton(text="❌ Отклонить", callback_data=f"withdraw_rej:{wid}")]
                ])
                user_link = await _user_mention(uid)
                # Get detailed user info
                user_info = await get_user(uid)
                user_stats = await get_user_withdraw_stats(uid)
                refs = await get_referral_count(uid)
                
                text_admin = (
                    f"🆕 <b>НОВАЯ ЗАЯВКА НА ВЫВОД #{wid}</b> 🆕\n\n"
                    f"👤 <b>👨‍💼 ИНФОРМАЦИЯ О ПОЛЬЗОВАТЕЛЕ:</b>\n"
                    f"🔗 <b>Пользователь:</b> {user_link}\n"
                    f"🆔 <b>ID:</b> <code>{uid}</code>\n"
                    f"💰 <b>Текущий баланс:</b> {int(user_info.get('balance', 0))/100:.2f} ⭐️\n"
                    f"💎 <b>Гемы:</b> {user_info.get('gems', 0)} 💎\n"
                    f"👥 <b>Рефералов:</b> {refs}\n\n"
                    f"💸 <b>📊 ДЕТАЛИ ЗАЯВКИ:</b>\n"
                    f"💰 <b>Сумма к выводу:</b> <b>{amount_cents/100:.2f} ⭐️</b>\n"
                    f"💸 <b>Комиссия:</b> {fee}% ({amount_cents * fee // 100:.2f} ⭐️)\n"
                    f"💵 <b>К выплате:</b> <b>{net/100:.2f} ⭐️</b>\n"
                    f"⏰ <b>Время создания:</b> {datetime.now().strftime('%d.%m.%Y в %H:%M')}\n\n"
                    f"📈 <b>📊 СТАТИСТИКА ПОЛЬЗОВАТЕЛЯ:</b>\n"
                    f"💎 <b>Всего выведено:</b> {user_stats['total_withdrawn']/100:.2f} ⭐️\n"
                    f"🎯 <b>Успешных выводов:</b> {user_stats['successful_count']}\n"
                    f"📅 <b>Последний вывод:</b> {user_stats['last_date'] or 'Никогда'}\n\n"
                    f"🧾 <b>Отзыв:</b> <i>Будет запрошен после подтверждения</i>"
                )
                try:
                    await callback.bot.send_message(admin_chat, text_admin, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
                except Exception:
                    # Fallback: отправить всем админам в личку
                    try:
                        for aid in _admin_ids():
                            try:
                                await callback.bot.send_message(aid, text_admin, reply_markup=kb, link_preview_options=LinkPreviewOptions(is_disabled=True))
                            except Exception:
                                pass
                    except Exception:
                        pass

    dp.callback_query.register(cb_withdraw_stars, F.data == "withdraw_stars")

    # Withdraw approve/reject in admin channel
    async def cb_withdraw_appr(callback: CallbackQuery) -> None:
        if not _is_admin(callback.from_user.id if callback.from_user else None):
            try:
                await callback.answer("Только для админов", show_alert=True)
            except Exception:
                pass
            return
        try:
            await callback.answer()
        except Exception:
            pass
        wid = int(callback.data.split(":",1)[1])
        data = await get_withdraw(wid)
        if not data or data.get('status') != 'pending':
            await callback.message.edit_text("<b>Заявка не найдена или уже обработана.</b>")
            return
        # Mark approved and (optionally) notify user
        await set_withdraw_status(wid, 'approved', approver_id=(callback.from_user.id if callback.from_user else None))
        # Balance already reserved at creation; nothing to do
        # Post success to success channel if configured
        success_chat = await get_withdraw_success_channel_id()
        if success_chat:
            # Более информативный текст + CTA + подпись админа
            ts = datetime.now().strftime('%d.%m.%Y %H:%M')
            try:
                me = await callback.bot.me()
                bot_link = f"https://t.me/{me.username}" if getattr(me, 'username', None) else ''
            except Exception:
                bot_link = ''
            cta_link = os.getenv("SUCCESS_FEED_CTA_LINK", bot_link)
            approver = (callback.from_user.username and ("@" + callback.from_user.username)) if callback.from_user else "Админ"
            if not approver and callback.from_user:
                approver = (callback.from_user.first_name or "Админ")
            user_link = await _user_mention(int(data.get('user_id')))
            # Получаем статистику выводов пользователя для канала
            user_id = int(data.get('user_id'))
            withdraw_stats = await get_user_withdraw_stats(user_id)
            total_withdrawn = withdraw_stats['total_withdrawn']
            successful_count = withdraw_stats['successful_count']
            
            text_succ = (
                f"<b>✅ Выплата #{wid} подтверждена</b>\n\n"
                f"👤 <b>Пользователь:</b> {user_link}\n"
                f"⭐️ <b>Сумма:</b> {int(data.get('amount_cents') or 0)/100:.2f} ⭐️\n"
                f"💬 <b>Отзыв:</b> {html.escape(data.get('details') or '—')}\n"
                f"🕒 <b>Время:</b> {ts}\n"
                f"👨‍💼 <b>Подтвердил:</b> {html.escape(approver or 'Админ')}\n\n"
                f"📊 <b>Статистика пользователя:</b>\n"
                f"💎 <b>Всего выведено:</b> {total_withdrawn/100:.2f} ⭐️\n"
                f"🎯 <b>Успешных выводов:</b> {successful_count}\n\n"
                + (f"🔔 <b>Больше активностей и розыгрышей:</b> {cta_link}\n" if cta_link else '')
                + "Спасибо, что участвуете!"
            )
            try:
                await callback.bot.send_message(success_chat, text_succ, link_preview_options=LinkPreviewOptions(is_disabled=True))
            except Exception:
                # Fallback: отправить всем админам
                try:
                    for aid in _admin_ids():
                        try:
                            await callback.bot.send_message(aid, text_succ, link_preview_options=LinkPreviewOptions(is_disabled=True))
                        except Exception:
                            pass
                except Exception:
                    pass
        try:
            await callback.message.edit_text(callback.message.html_text + "\n\n<b>✅ Одобрено.</b>")
        except Exception:
            pass
        try:
            # Улучшенное сообщение пользователю
            approver_name = "Админ"
            if callback.from_user:
                if callback.from_user.username:
                    approver_name = f"@{callback.from_user.username}"
                elif callback.from_user.first_name:
                    approver_name = callback.from_user.first_name
            
            ts = datetime.now().strftime('%d.%m.%Y в %H:%M')
            
            # Получаем общую статистику выводов пользователя
            user_id = int(data.get('user_id'))
            withdraw_stats = await get_user_withdraw_stats(user_id)
            total_withdrawn = withdraw_stats['total_withdrawn']
            successful_count = withdraw_stats['successful_count']
            
            txt_ok = (
                f"🎉 <b>ПОЗДРАВЛЯЕМ! ВЫПЛАТА ПОДТВЕРЖДЕНА!</b> 🎉\n\n"
                f"🆔 <b>Номер заявки:</b> #{wid}\n"
                f"💰 <b>Сумма выплаты:</b> <b>{int(data.get('amount_cents') or 0)/100:.2f} ⭐️</b>\n"
                f"👨‍💼 <b>Подтвердил:</b> {html.escape(approver_name)}\n"
                f"🕒 <b>Время подтверждения:</b> {ts}\n\n"
                f"📊 <b>📈 ВАША СТАТИСТИКА ВЫВОДОВ:</b>\n"
                f"💎 <b>Всего выведено:</b> <b>{total_withdrawn/100:.2f} ⭐️</b>\n"
                f"🎯 <b>Успешных выводов:</b> <b>{successful_count}</b>\n\n"
                f"🏆 <b>Спасибо за участие в нашем проекте!</b> 🏆\n\n"
                f"💬 <b>Поделитесь отзывом о получении выплаты!</b>\n"
                f"<i>Ваш отзыв поможет другим пользователям!</i>"
            )
            
            # Create review request keyboard
            review_kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="💬 Оставить отзыв", callback_data=f"withdraw_review:{wid}")],
                [InlineKeyboardButton(text="❌ Отказаться", callback_data=f"review_skip:{wid}")]
            ])
            
            # Send approval message and delete old withdrawal messages
            sent_msg = await callback.bot.send_message(data.get('user_id'), txt_ok, reply_markup=review_kb)
            
            # Try to delete old withdrawal creation messages (if they exist)
            try:
                # This would require message tracking - for now just send the new message
                pass
            except Exception:
                pass
        except Exception:
            pass

    async def cb_withdraw_rej(callback: CallbackQuery) -> None:
        if not _is_admin(callback.from_user.id if callback.from_user else None):
            try:
                await callback.answer("Только для админов", show_alert=True)
            except Exception:
                pass
            return
        try:
            await callback.answer()
        except Exception:
            pass
        wid = int(callback.data.split(":",1)[1])
        data = await get_withdraw(wid)
        if not data or data.get('status') != 'pending':
            await callback.message.edit_text("<b>Заявка не найдена или уже обработана.</b>")
            return
        
        # Show rejection reason templates
        templates_kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Недостаточно активности", callback_data=f"reject_reason:{wid}:insufficient_activity")],
            [InlineKeyboardButton(text="❌ Нарушение правил", callback_data=f"reject_reason:{wid}:rule_violation")],
            [InlineKeyboardButton(text="❌ Подозрительная активность", callback_data=f"reject_reason:{wid}:suspicious_activity")],
            [InlineKeyboardButton(text="✍️ Указать свою причину", callback_data=f"reject_reason:{wid}:custom")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"withdraw_rej:{wid}")]
        ])
        
        await callback.message.edit_text(
            f"<b>❌ Отклонение заявки #{wid}</b>\n\n"
            f"Выберите причину отклонения:",
            reply_markup=templates_kb
        )

    async def cb_withdraw_review(callback: CallbackQuery) -> None:
        """Обработка кнопки 'Написать отзыв' для заявки"""
        if not _is_admin(callback.from_user.id if callback.from_user else None):
            try:
                await callback.answer("Только для админов", show_alert=True)
            except Exception:
                pass
            return
        
        try:
            await callback.answer()
        except Exception:
            pass
        
        wid = int(callback.data.split(":",1)[1])
        data = await get_withdraw(wid)
        if not data:
            await callback.message.edit_text("<b>Заявка не найдена.</b>")
            return
        
        # Проверяем, что заявка одобрена
        if data.get('status') != 'approved':
            await callback.message.edit_text("<b>Отзыв можно написать только для одобренных заявок.</b>")
            return
        
        # Отправляем сообщение пользователю с просьбой написать отзыв
        user_id = int(data.get('user_id'))
        try:
            await callback.bot.send_message(
                user_id,
                f"<b>💬 Напишите отзыв о выплате #{wid}</b>\n\n"
                f"<b>Сумма:</b> {int(data.get('amount_cents') or 0)/100:.2f} ⭐️\n\n"
                f"Пожалуйста, напишите ваш отзыв о получении выплаты. Это поможет другим пользователям!",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="❌ Отказаться", callback_data=f"review_skip:{wid}")]
                ])
            )
            
            # Сохраняем состояние ожидания отзыва
            _review_states[user_id] = wid
            
            # Обновляем сообщение в админ-канале
            await callback.message.edit_text(
                f"<b>✅ Заявка #{wid} одобрена</b>\n"
                f"👤 <b>Пользователь:</b> {await _user_mention(user_id)}\n"
                f"⭐️ <b>Сумма:</b> {int(data.get('amount_cents') or 0)/100:.2f} ⭐️\n"
                f"🧾 <b>Отзыв:</b> <i>Ожидается от пользователя...</i>\n\n"
                f"<b>✅ Одобрено.</b>",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="💬 Написать отзыв", callback_data=f"withdraw_review:{wid}")]
                ])
            )
            
        except Exception as e:
            await callback.message.edit_text(f"<b>❌ Ошибка отправки сообщения пользователю: {str(e)}</b>")

    async def cb_review_skip(callback: CallbackQuery) -> None:
        """Обработка отказа от написания отзыва"""
        try:
            await callback.answer()
        except Exception:
            pass
        
        wid = int(callback.data.split(":",1)[1])
        user_id = callback.from_user.id if callback.from_user else None
        
        if user_id in _review_states:
            del _review_states[user_id]
        
        try:
            await callback.message.edit_text(
                f"<b>💬 Отзыв о выплате #{wid}</b>\n\n"
                f"<b>Сумма:</b> {int((await get_withdraw(wid)).get('amount_cents') or 0)/100:.2f} ⭐️\n\n"
                f"<i>Пользователь отказался написать отзыв.</i>"
            )
        except Exception:
            pass

    async def cb_withdraw_cancel_user(callback: CallbackQuery) -> None:
        """Handle user cancellation of withdrawal request"""
        try:
            await callback.answer()
        except Exception:
            pass
        
        try:
            wid = int(callback.data.split(":", 1)[1])
            user_id = callback.from_user.id if callback.from_user else 0
            
            # Cancel the withdrawal
            success = await cancel_withdraw(wid, user_id)
            
            if success:
                # Get withdrawal details for confirmation
                withdraw_data = await get_withdraw(wid)
                amount_cents = int(withdraw_data.get('amount_cents', 0)) if withdraw_data else 0
                
                # Update the message
                await callback.message.edit_text(
                    f"<b>✅ Заявка #{wid} отменена</b>\n\n"
                    f"💰 <b>Возвращено:</b> {amount_cents/100:.2f} ⭐️\n\n"
                    f"Средства возвращены на ваш баланс.",
                    reply_markup=None
                )
                
                # Notify user
                try:
                    await callback.bot.send_message(
                        user_id,
                        f"<b>✅ Заявка на вывод #{wid} отменена</b>\n\n"
                        f"💰 <b>Возвращено:</b> {amount_cents/100:.2f} ⭐️\n\n"
                        f"Средства возвращены на ваш баланс."
                    )
                except Exception:
                    pass
            else:
                await callback.message.edit_text(
                    "<b>❌ Не удалось отменить заявку</b>\n\n"
                    "Заявка не найдена, уже обработана или не принадлежит вам.",
                    reply_markup=None
                )
        except Exception as e:
            await callback.message.edit_text(
                f"<b>❌ Ошибка при отмене заявки:</b> {str(e)}",
                reply_markup=None
            )

    async def cb_reject_reason(callback: CallbackQuery) -> None:
        """Handle rejection reason selection"""
        if not _is_admin(callback.from_user.id if callback.from_user else None):
            try:
                await callback.answer("Только для админов", show_alert=True)
            except Exception:
                pass
            return
        
        try:
            await callback.answer()
        except Exception:
            pass
        
        parts = callback.data.split(":", 2)
        if len(parts) != 3:
            return
        
        wid = int(parts[1])
        reason_type = parts[2]
        
        data = await get_withdraw(wid)
        if not data or data.get('status') != 'pending':
            await callback.message.edit_text("<b>Заявка не найдена или уже обработана.</b>")
            return
        
        if reason_type == "custom":
            # Set admin to wait for custom reason
            admin_id = callback.from_user.id if callback.from_user else 0
            _rejection_reason_wait[admin_id] = wid
            
            await callback.message.edit_text(
                f"<b>✍️ Укажите причину отклонения заявки #{wid}</b>\n\n"
                f"Напишите причину отклонения в следующем сообщении:"
            )
        else:
            # Use template reason
            reason_map = {
                "insufficient_activity": "Недостаточно активности",
                "rule_violation": "Нарушение правил",
                "suspicious_activity": "Подозрительная активность"
            }
            reason_text = reason_map.get(reason_type, "Причина не указана")
            
            # Reject with reason
            await set_withdraw_status(wid, 'rejected', 
                                   approver_id=(callback.from_user.id if callback.from_user else None),
                                   rejection_reason=reason_text)
            
            # Refund reserved amount
            try:
                uid = int(data.get('user_id'))
                await add_balance_cents(uid, int(data.get('reserved_cents') or data.get('amount_cents') or 0))
            except Exception:
                pass
            
            # Update admin message
            await callback.message.edit_text(
                callback.message.html_text + f"\n\n<b>❌ Отклонено.</b>\n<b>Причина:</b> {reason_text}"
            )
            
            # Notify user with detailed statistics
            try:
                user_id = int(data.get('user_id'))
                
                # Get user statistics
                withdraw_stats = await get_user_withdraw_stats(user_id)
                user_info = await get_user(user_id)
                referrals_count = await get_referral_count(user_id)
                
                # Format statistics
                stats_text = ""
                if withdraw_stats['successful_count'] > 0:
                    stats_text += f"📊 <b>Ваша статистика:</b>\n"
                    stats_text += f"✅ <b>Успешных выводов:</b> {withdraw_stats['successful_count']}\n"
                    stats_text += f"💰 <b>Всего выведено:</b> {withdraw_stats['total_withdrawn']/100:.2f} ⭐️\n"
                    if withdraw_stats['last_date']:
                        stats_text += f"📅 <b>Последний вывод:</b> {withdraw_stats['last_date'][:10]}\n"
                    stats_text += f"👥 <b>Рефералов:</b> {referrals_count}\n"
                    if user_info and user_info.get('created_at'):
                        stats_text += f"📅 <b>Регистрация:</b> {user_info['created_at'][:10]}\n"
                    stats_text += "\n"
                
                await callback.bot.send_message(
                    user_id, 
                    f"😔 <b>ЗАЯВКА НА ВЫВОД ОТКЛОНЕНА</b> 😔\n\n"
                    f"🆔 <b>Номер заявки:</b> #{wid}\n"
                    f"💰 <b>Сумма:</b> {int(data.get('amount_cents') or 0)/100:.2f} ⭐️\n"
                    f"❌ <b>Причина отклонения:</b> <i>{reason_text}</i>\n"
                    f"🕒 <b>Время отклонения:</b> {datetime.now().strftime('%d.%m.%Y в %H:%M')}\n\n"
                    f"{stats_text}"
                    f"💡 <b>Что делать дальше?</b>\n"
                    f"• Проверьте соответствие требованиям\n"
                    f"• Попробуйте оформить заявку снова\n"
                    f"• Обратитесь в поддержку за разъяснениями\n\n"
                    f"🔄 <b>Средства возвращены на ваш баланс</b>"
                )
            except Exception:
                pass

    dp.callback_query.register(cb_withdraw_appr, F.data.startswith("withdraw_appr:"))
    dp.callback_query.register(cb_withdraw_rej, F.data.startswith("withdraw_rej:"))
    dp.callback_query.register(cb_reject_reason, F.data.startswith("reject_reason:"))
    dp.callback_query.register(cb_withdraw_review, F.data.startswith("withdraw_review:"))
    dp.callback_query.register(cb_review_skip, F.data.startswith("review_skip:"))
    dp.callback_query.register(cb_withdraw_cancel_user, F.data.startswith("withdraw_cancel:"))
    dp.callback_query.register(cb_toggle_flag, F.data.startswith("toggle_flag:"))
    
    # ---- Crypto Pay callbacks ----
    import aiohttp
    from urllib.parse import urljoin

    async def crypto_api_call(session: aiohttp.ClientSession, method: str, payload: dict | None = None) -> dict:
        base_url = os.getenv("CRYPTOPAY_BASE", "https://pay.crypt.bot/")
        api_token = os.getenv("CRYPTOPAY_TOKEN", "")
        if not api_token:
            raise RuntimeError("CryptoPay token is not configured")
        url = urljoin(base_url, f"api/{method}")
        headers = {"Crypto-Pay-API-Token": api_token}
        async with session.post(url, json=payload or {}, headers=headers) as resp:
            data = await resp.json()
            if not data.get("ok"):
                raise RuntimeError(f"CryptoPay error: {data}")
            return data["result"]

    async def cb_crypto_make(callback: CallbackQuery) -> None:
        # Immediately acknowledge to stop client spinner
        try:
            await callback.answer("Создаю счёт…")
        except Exception:
            pass
        try:
            local_id = int(callback.data.split(":",1)[1])
        except Exception:
            return
        inv = await get_crypto_invoice(local_id)
        if not inv:
            return
        grams = int(inv.get('grams') or 0)
        price = await get_gem_price_cents()
        amount_rub = grams * price / 100.0
        # Create invoice in RUB, allow multiple assets
        payload = {
            "amount": f"{amount_rub:.2f}",
            "currency_type": "fiat",
            "fiat": "RUB",
            "accepted_assets": "USDT,TON,BTC,ETH,LTC,BNB,TRX,USDC",
            # В описании кодируем локальный ID, чтобы исключить ложные совпадения
            "description": f"Gems x{grams} | local:{local_id}",
            "payload": str(local_id),
        }
        try:
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                res = await crypto_api_call(session, "createInvoice", payload)
            invoice_id = int(res.get("invoice_id")) if res.get("invoice_id") is not None else None
            hash_value = res.get("hash")
            bot_url = res.get("bot_invoice_url") or res.get("mini_app_invoice_url") or res.get("web_app_invoice_url")
            # save identifiers
            try:
                from db import update_crypto_invoice_identifiers
                await update_crypto_invoice_identifiers(local_id, invoice_id, hash_value)
            except Exception:
                pass
            await set_crypto_invoice_status(local_id, 'pending')
            # edit message with pay link
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔗 Оплатить в CryptoBot", url=bot_url)],
                [InlineKeyboardButton(text="🔄 Проверить оплату", callback_data=f"crypto_check:{local_id}")],
                [InlineKeyboardButton(text="❌ Отменить", callback_data="buy_cancel")]
            ])
            try:
                await callback.message.edit_text(
                    f"<b>Счёт создан</b> (#{local_id})\nСумма: {amount_rub:.2f} RUB\nНажмите кнопку ниже, чтобы оплатить.",
                    reply_markup=kb,
                )
            except Exception:
                pass
        except Exception as e:
            # Provide clear feedback in the chat message as well
            err_text = (
                "<b>❌ Не удалось создать счёт CryptoBot.</b>\n\n"
                "Возможные причины: токен не настроен на хостинге, временная сетевая ошибка, либо блокировка исходящих запросов.\n"
                f"<i>Техническая деталь:</i> {html.escape(str(e))}"
            )
            try:
                await callback.message.edit_text(
                    err_text,
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔄 Повторить", callback_data=f"crypto_make:{local_id}")],[InlineKeyboardButton(text="❌ Отменить", callback_data="buy_cancel")]])
                )
            except Exception:
                try:
                    await callback.answer("Ошибка создания счёта", show_alert=True)
                except Exception:
                    pass

    async def cb_crypto_check(callback: CallbackQuery) -> None:
        try:
            await callback.answer("Проверяю оплату…")
        except Exception:
            pass
        try:
            local_id = int(callback.data.split(":",1)[1])
        except Exception:
            return
        inv = await get_crypto_invoice(local_id)
        if not inv:
            return
        # If already processed
        if str(inv.get('status')) == 'paid':
            try:
                await callback.answer("Уже оплачено", show_alert=False)
            except Exception:
                pass
            return
        # Query getInvoices by saved invoice_id/hash
        try:
            async with aiohttp.ClientSession() as session:
                payload = {"count": 20}
                if inv.get('invoice_id') is not None:
                    payload = {"invoice_ids": [int(inv.get('invoice_id'))]}
                elif inv.get('hash'):
                    payload = {"hash": str(inv.get('hash'))}
                res = await crypto_api_call(session, "getInvoices", payload)
            # getInvoices: может вернуть массив или объект с items — поддержим оба
            items = res if isinstance(res, list) else (res.get('items') if isinstance(res, dict) else [])
            target = items[0] if items else None
            if not target:
                # Обновим сообщение, чтобы явно показать статус
                try:
                    await callback.message.edit_text(
                        "<b>Статус счёта:</b> оплата не найдена/ещё не проведена.\n\nПопробуйте снова через 5–15 секунд.",
                        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                            [InlineKeyboardButton(text="🔄 Проверить оплату", callback_data=f"crypto_check:{local_id}")],
                            [InlineKeyboardButton(text="❌ Отменить", callback_data="buy_cancel")]
                        ])
                    )
                except Exception:
                    try:
                        await callback.answer("Платёж не найден. Подождите пару секунд и повторите.", show_alert=False)
                    except Exception:
                        pass
                return
            # Жёсткая привязка к нашей заявке: payload == local_id или в description есть "local:<id>"
            try:
                invoice_payload = str(target.get('payload') or '')
                description = str(target.get('description') or '')
                if str(local_id) not in {invoice_payload} and f"local:{local_id}" not in description:
                    await callback.answer("Счёт не относится к этой заявке.", show_alert=True)
                    return
            except Exception:
                pass
            status = str(target.get('status'))
            if status == 'paid':
                grams = int(inv.get('grams') or 0)
                uid_for_credit = int(inv.get('user_id') or (callback.from_user.id if callback.from_user else 0))
                await add_gems(uid_for_credit, grams)
                await set_crypto_invoice_status(local_id, 'paid')
                # Admin log to payments channel if configured
                try:
                    ch = await get_payments_log_channel_id()
                    if ch:
                        uinfo = await get_user(uid_for_credit)
                        uname = ("@" + uinfo.get('username')) if (uinfo and uinfo.get('username')) else "—"
                        fullname = ((uinfo.get('first_name') or '') + ' ' + (uinfo.get('last_name') or '')).strip() if uinfo else ''
                        amount_rub = inv.get('amount') or '—'
                        asset = target.get('paid_asset') or target.get('asset') or '—'
                        asset_amt = target.get('paid_amount') or '—'
                        fiat = target.get('fiat') or 'RUB'
                        paid_fiat_rate = target.get('paid_fiat_rate') or target.get('fiat_rate') or '—'
                        paid_usd_rate = target.get('paid_usd_rate') or '—'
                        invoice_id = int(inv.get('invoice_id') or 0)
                        ts = datetime.now().strftime('%d.%m.%Y %H:%M')
                        text_admin = (
                            "<b>💳 Пополнение (CryptoBot)</b>\n\n"
                            f"👤 <b>Пользователь:</b> {uname} (ID <code>{uid_for_credit}</code>)\n"
                            + (f"   • {html.escape(fullname)}\n" if fullname else '') +
                            f"💎 <b>Зачислено:</b> {grams} 💎\n"
                            f"💰 <b>Счёт:</b> #{invoice_id}\n"
                            f"₽ <b>{fiat}:</b> {amount_rub}\n"
                            f"🪙 <b>Актив:</b> {asset} — {asset_amt}\n"
                            f"📈 <b>Курс:</b> {fiat}={paid_fiat_rate} | USD={paid_usd_rate}\n"
                            f"🕒 <b>Время:</b> {ts}"
                        )
                        await callback.bot.send_message(ch, text_admin, link_preview_options=LinkPreviewOptions(is_disabled=True))
                except Exception:
                    pass
                try:
                    await callback.message.edit_text(f"<b>✅ Оплата получена.</b> Зачислено: {grams} 💎")
                except Exception:
                    pass
                return
            if status in {'active','expired','cancelled'}:
                if status != str(inv.get('status')):
                    await set_crypto_invoice_status(local_id, status)
                try:
                    human = {'active': 'ещё не оплачено', 'expired': 'счёт истёк', 'cancelled': 'счёт отменён'}[status]
                except Exception:
                    human = status
                # Показать статус прямо в сообщении, чтобы было видно
                try:
                    await callback.message.edit_text(
                        f"<b>Статус счёта:</b> {human}\n\nНажмите 'Проверить оплату' через несколько секунд.",
                        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                            [InlineKeyboardButton(text="🔄 Проверить оплату", callback_data=f"crypto_check:{local_id}")],
                            [InlineKeyboardButton(text="❌ Отменить", callback_data="buy_cancel")]
                        ])
                    )
                except Exception:
                    pass
                return
        except Exception:
            try:
                await callback.answer("Ошибка проверки", show_alert=True)
            except Exception:
                pass

    dp.callback_query.register(cb_crypto_make, F.data.startswith("crypto_make:"))
    dp.callback_query.register(cb_crypto_check, F.data.startswith("crypto_check:"))
    dp.callback_query.register(cb_admin_back, F.data == "admin_back")
    dp.callback_query.register(cb_admin_profile, F.data.startswith("admin_profile:"))
    dp.callback_query.register(cb_admin_send_update, F.data == "admin_send_update")
    dp.callback_query.register(cb_task_prev, F.data.startswith("task_prev:"))
    dp.callback_query.register(cb_task_next, F.data.startswith("task_next:"))
    # Events callbacks
    dp.callback_query.register(cb_event_create, F.data == "event_create")
    dp.callback_query.register(cb_event_list, F.data == "event_list")
    dp.callback_query.register(cb_event_activate, F.data == "event_activate")
    dp.callback_query.register(cb_event_deactivate, F.data == "event_deactivate")
    dp.callback_query.register(cb_event_activate_id, F.data.startswith("event_activate_id:"))
    # Subscription gate
    dp.callback_query.register(cb_sub_check, F.data == "sub_check")
    
    # Lottery handlers
    dp.message.register(handle_lottery_sticker, F.sticker)
    dp.message.register(handle_lottery_comment, F.text)
    # dp.message.register(handle_lottery_reaction, F.reaction)  # Временно отключено

    # Dev panels (callbacks)
    async def cb_dev_feed(callback: CallbackQuery) -> None:
        if not _is_dev(callback.from_user.id if callback.from_user else None):
            await callback.answer("Доступно только разработчику", show_alert=True)
            return
        try:
            await callback.answer()
        except Exception:
            pass
        ci = await get_recent_crypto_invoices(10)
        tp = await get_recent_topups(10)
        wd = await get_recent_withdrawals(10)
        def line_ci(r):
            return f"🪙 CI#{r.get('id')} user={r.get('user_id')} grams={r.get('grams')} status={r.get('status')} upd={r.get('updated_at')}"
        def line_tp(r):
            return f"💎 TP#{r.get('id')} user={r.get('user_id')} gems={r.get('gems')} amount={int(r.get('amount_cents') or 0)/100:.2f} status={r.get('status')}"
        def line_wd(r):
            return f"💸 WD#{r.get('id')} user={r.get('user_id')} amount={int(r.get('amount_cents') or 0)/100:.2f} status={r.get('status')}"
        text = (
            "<b>🧷 Лента выплат/пополнений</b>\n\n"
            + ("<b>CryptoBot invoices:</b>\n" + ("\n".join(map(line_ci, ci)) or "—") + "\n\n")
            + ("<b>Topups:</b>\n" + ("\n".join(map(line_tp, tp)) or "—") + "\n\n")
            + ("<b>Withdrawals:</b>\n" + ("\n".join(map(line_wd, wd)) or "—"))
        )
        await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_back")]]))

    async def cb_dev_templates(callback: CallbackQuery) -> None:
        if not _is_dev(callback.from_user.id if callback.from_user else None):
            await callback.answer("Доступно только разработчику", show_alert=True)
            return
        try:
            await callback.answer()
        except Exception:
            pass
        cur = await get_template_services_text()
        cta = await get_success_feed_cta_link()
        text = (
            "<b>✍️ Быстрые тексты</b>\n\n"
            "<b>Мои услуги (текст):</b>\n" + html.escape(cur) + "\n\n"
            "<b>CTA ссылка для выплат:</b> " + (cta or "—") + "\n\n"
            "Отправьте: \n1) services: … — чтобы заменить текст\n2) cta: https://… — чтобы задать ссылку"
        )
        await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_back")]]))

    async def cb_dev_logs(callback: CallbackQuery) -> None:
        if not _is_dev(callback.from_user.id if callback.from_user else None):
            await callback.answer("Доступно только разработчику", show_alert=True)
            return
        await callback.answer()
        actions = await get_recent_actions(50)
        lines = []
        for a in actions:
            who = f"@{a.get('user_id')}"
            kind = a.get('kind')
            payload = html.escape(a.get('payload') or '')
            ts = a.get('created_at')
            lines.append(f"<code>{ts}</code> — <b>{kind}</b> — {who}: {payload}")
        text = "<b>🔍 Модерация логов</b> (50)\n\n" + ("\n".join(lines) or "—")
        await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_back")]]))

    dp.callback_query.register(cb_dev_feed, F.data == "dev_feed")
    dp.callback_query.register(cb_dev_templates, F.data == "dev_templates")
    dp.callback_query.register(cb_dev_logs, F.data == "dev_logs")
    
    # ---- Crypto Pay Webhook endpoint ----
    from aiohttp import web
    from hashlib import sha256
    import hmac
    import json

    secret_token = os.getenv("CRYPTOPAY_TOKEN", "")
    webhook_secret = os.getenv("CRYPTOPAY_WEBHOOK_SECRET", "")  # optional extra path secret

    async def verify_signature(request_body: bytes, headers: dict) -> bool:
        try:
            signature = headers.get("crypto-pay-api-signature") or headers.get("Crypto-Pay-Api-Signature")
            if not signature:
                return False
            secret = sha256(secret_token.encode()).digest()
            check = hmac.new(secret, request_body, 'sha256').hexdigest()
            return check == signature
        except Exception:
            return False
    async def crypto_webhook(request: web.Request):
        # Optional URL secret check
        if webhook_secret:
            if request.match_info.get('secret') != webhook_secret:
                return web.Response(status=403)
        raw = await request.read()
        if not await verify_signature(raw, request.headers):
            return web.Response(status=403)
        try:
            data = json.loads(raw.decode('utf-8'))
            upd_type = data.get('update_type')
            invoice = data.get('payload') or {}
            if upd_type == 'invoice_paid':
                inv_id = int(invoice.get('invoice_id')) if invoice.get('invoice_id') is not None else None
                # validate that this invoice belongs to a known local invoice
                local_id_in_payload = str(invoice.get('payload') or '')
                from db import get_crypto_invoice_by_invoice_id
                row = await get_crypto_invoice_by_invoice_id(inv_id) if inv_id is not None else None
                if row and local_id_in_payload and str(row.get('id')) != local_id_in_payload:
                    row = None
                if row:
                    grams = int(row.get('grams') or 0)
                    await add_gems(int(row.get('user_id')), grams)
                    await set_crypto_invoice_status(int(row.get('id')), 'paid')
                    try:
                        await bot.send_message(int(row.get('user_id')), f"<b>✅ Оплата получена.</b> Зачислено: {grams} 💎")
                    except Exception:
                        pass
        except Exception:
            # ignore malformed update
            pass
        return web.Response(status=200)

    app = web.Application()
    # Support both underscore and hyphen paths to satisfy validators that reject underscores
    app.router.add_post(f"/crypto_webhook/{{secret}}" if webhook_secret else "/crypto_webhook", crypto_webhook)
    app.router.add_post(f"/crypto-webhook/{{secret}}" if webhook_secret else "/crypto-webhook", crypto_webhook)

    # Start aiohttp server in background
    runner = web.AppRunner(app)
    await runner.setup()
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    site = web.TCPSite(runner, host=host, port=port)
    await site.start()

    logging.info("Бот успешно запущеный нажмите Ctrl+C для остановки, Разраб: TG: @palmaron")
    await dp.start_polling(bot)


if __name__ == "__main__":
    # Load environment variables
    load_dotenv()
    
    # Set up logging for production
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Убираем переопределение answer для стабильности
    # import aiogram
    # async def fast_answer(callback_self, **kwargs):
    #     return await callback_self.bot.answer_callback_query(callback_self.id, **kwargs)
    # aiogram.types.CallbackQuery.answer = fast_answer
    
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("Бот остановлен")
    except Exception as e:
        logging.error(f"Ошибка запуска: {e}")
        raise