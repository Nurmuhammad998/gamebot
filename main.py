import asyncio
import html
import logging
import os
import urllib.parse
import uuid

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    Message,
)
from dotenv import load_dotenv
from duckduckgo_search import DDGS

load_dotenv()

BOT_NAME = "Gambot"
router = Router()

# Uzun o'yin nomlari Telegram callback_data (64 bayt) limitidan oshmasligi uchun vaqtinchalik xotira
QUERY_CACHE: dict[str, str] = {}
MAX_CACHE_SIZE = 500

SHORT_ALIASES: dict[str, str] = {
    "pubg": "PUBG Mobile",
    "clash": "Clash of Clans",
    "coc": "Clash of Clans",
    "cr": "Clash Royale",
    "brawl": "Brawl Stars",
    "mc": "Minecraft",
    "mineckraft": "Minecraft",
    "gta": "Grand Theft Auto",
    "cod": "Call of Duty Mobile",
    "ml": "Mobile Legends",
    "ff": "Free Fire",
}

PLATFORMS: dict[str, tuple[str, str, str]] = {
    "pc": ("PC (Steam)", "🖥", "site:store.steampowered.com"),
    "android": ("Android", "🤖", "site:play.google.com/store/apps"),
    "ios": ("iOS (App Store)", "🍎", "site:apps.apple.com"),
}

GUIDE_TEXT = (
    f"⚡ <b>{BOT_NAME}</b> — <i>Zamonaviy o'yin qidiruv yordamchisi</i>\n\n"
    "<blockquote>"
    "<b>1. Bot ichida qidirish:</b>\n"
    "O'yin nomini yozing va kerakli platformani tanlang.\n\n"
    "<b>2. Istalgan chatda (Inline):</b>\n"
    "<code>@gambot o'yin_nomi</code> deb yozing va natijani chatga yuboring."
    "</blockquote>"
)


def expand_short_query(game_name: str) -> str:
    """Qisqa yoki tez-tez uchraydigan nomni to'liqroq shaklga keltiradi."""
    normalized = " ".join(game_name.lower().strip().split())
    return SHORT_ALIASES.get(normalized, game_name.strip())


def register_query_token(game_name: str) -> str:
    """Callback tugmalari uchun xavfsiz token qaytaradi."""
    quoted = urllib.parse.quote(game_name, safe="")
    # "plat:android:" = 13 bayt; umumiy uzunlik 64 baytdan oshmasligi kerak
    if len(quoted) <= 45:
        return f"q:{quoted}"

    token = uuid.uuid4().hex[:10]
    if len(QUERY_CACHE) >= MAX_CACHE_SIZE:
        oldest_key = next(iter(QUERY_CACHE))
        QUERY_CACHE.pop(oldest_key, None)
    QUERY_CACHE[token] = game_name
    return f"k:{token}"


def resolve_query_token(raw_payload: str) -> str:
    """Token yoki URL-kodlangan matndan asl o'yin nomini tiklaydi."""
    if raw_payload.startswith("k:"):
        token = raw_payload[2:]
        return QUERY_CACHE.get(token, "")
    if raw_payload.startswith("q:"):
        return urllib.parse.unquote(raw_payload[2:])
    return urllib.parse.unquote(raw_payload)


def build_platform_keyboard(
    payload: str, active_platform: str | None = None
) -> InlineKeyboardMarkup:
    """Zamonaviy platforma tanlash klaviaturasi."""

    def btn_label(key: str, icon: str, text: str) -> str:
        return f"✦ {icon} {text}" if active_platform == key else f"{icon} {text}"

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=btn_label("pc", "🖥", "PC (Steam)"),
                    callback_data=f"plat:pc:{payload}",
                ),
                InlineKeyboardButton(
                    text=btn_label("android", "🤖", "Android"),
                    callback_data=f"plat:android:{payload}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text=btn_label("ios", "🍎", "iOS"),
                    callback_data=f"plat:ios:{payload}",
                ),
                InlineKeyboardButton(
                    text=btn_label("all", "🌐", "Barchasi"),
                    callback_data=f"plat:all:{payload}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📖 Yo'riqnoma",
                    callback_data="ui:help",
                ),
            ],
        ]
    )


def search_game_by_platform(
    game_name: str, platform: str = "all", max_results: int = 5
) -> list[dict[str, str]]:
    """Kengaytirilgan nom bilan, chiqmasa asl matn bilan qidiradi."""
    expanded = expand_short_query(game_name)
    candidates = (
        [expanded] if expanded.lower() == game_name.lower() else [expanded, game_name]
    )

    with DDGS() as ddgs:
        for candidate in candidates:
            if platform in PLATFORMS:
                _, _, site_filter = PLATFORMS[platform]
                query = f'"{candidate}" {site_filter}'
            else:
                query = f'"{candidate}" game steam play.google.com apps.apple.com itch.io'

            results = list(ddgs.text(query, max_results=max_results))
            if results:
                return results

    return []


def format_results(
    game_name: str, label: str, icon: str, results: list[dict[str, str]]
) -> str:
    """Qidiruv natijalarini zamonaviy HTML formatda qaytaradi."""
    expanded = expand_short_query(game_name)
    header_name = (
        f"{game_name} → {expanded}"
        if expanded.lower() != game_name.lower()
        else game_name
    )

    if not results:
        return (
            f"⚡ <b>{BOT_NAME}</b> · {icon} <b>{html.escape(label)}</b>\n\n"
            f"<blockquote>"
            f"<b>{html.escape(header_name)}</b> bo'yicha mos havola topilmadi.\n"
            f"Boshqa platformani sinab ko'ring yoki nomni aniqroq yozing."
            f"</blockquote>"
        )

    link_lines: list[str] = []
    count = 0
    for item in results:
        title = (item.get("title") or "Havola").strip()
        href = (item.get("href") or "").strip()
        if href.startswith(("http://", "https://")):
            count += 1
            safe_title = html.escape(title)
            safe_href = html.escape(href, quote=True)
            link_lines.append(f'<b>{count}.</b> <a href="{safe_href}">{safe_title}</a>')

    if count == 0:
        return (
            f"⚡ <b>{BOT_NAME}</b> · {icon} <b>{html.escape(label)}</b>\n\n"
            f"<blockquote><b>{html.escape(header_name)}</b> bo'yicha yaroqli havola topilmadi.</blockquote>"
        )

    links_block = "\n".join(link_lines)
    return (
        f"⚡ <b>{BOT_NAME}</b> · {icon} <b>{html.escape(label)}</b>\n"
        f"🎮 <b>{html.escape(header_name)}</b>\n\n"
        f"<blockquote>{links_block}</blockquote>\n"
        f"<i>Boshqa platformani ko'rish uchun pastdagi tugmalardan foydalaning.</i>"
    )


@router.inline_query()
async def handle_inline_query(inline_query: InlineQuery) -> None:
    """@gambot o'yin deb yozilganda natijalarni chiqaradi; ustiga bosilsa chatga yuboradi."""
    raw_query = (inline_query.query or "").strip()
    if len(raw_query) < 2:
        await inline_query.answer(
            results=[],
            cache_time=1,
            is_personal=True,
            switch_pm_text=f"{BOT_NAME}: o'yin nomini yozing",
            switch_pm_parameter="help",
        )
        return

    try:
        search_results = await asyncio.to_thread(
            search_game_by_platform, raw_query, "all", 5
        )
    except Exception as exc:
        logging.exception("Inline qidiruvda xatolik: %s", exc)
        await inline_query.answer(results=[], cache_time=1, is_personal=True)
        return

    articles: list[InlineQueryResultArticle] = []
    for item in search_results:
        href = (item.get("href") or "").strip()
        if not href.startswith(("http://", "https://")):
            continue
        title = (item.get("title") or raw_query).strip()
        safe_title = html.escape(title)
        safe_href = html.escape(href, quote=True)
        safe_query = html.escape(raw_query)

        message_html = (
            f"⚡ <b>{BOT_NAME}</b> · 🎮 <b>{safe_query}</b>\n"
            f'<blockquote>🔗 <a href="{safe_href}">{safe_title}</a></blockquote>'
        )
        articles.append(
            InlineQueryResultArticle(
                id=str(uuid.uuid4()),
                title=f"🎮 {title[:75]}",
                description=href[:100],
                url=href,
                input_message_content=InputTextMessageContent(
                    message_text=message_html,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                ),
            )
        )

    await inline_query.answer(results=articles, cache_time=30, is_personal=True)


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(GUIDE_TEXT, disable_web_page_preview=True)


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(GUIDE_TEXT, disable_web_page_preview=True)


@router.callback_query(F.data == "ui:help")
async def handle_help_button(callback: CallbackQuery) -> None:
    await callback.answer()
    if callback.message:
        await callback.message.answer(GUIDE_TEXT, disable_web_page_preview=True)


@router.message(F.text)
async def handle_game_name(message: Message) -> None:
    game_name = (message.text or "").strip()
    if not game_name:
        await message.answer(
            f"⚡ <b>{BOT_NAME}:</b> Iltimos, o'yin nomini yuboring. Yo'riqnoma uchun /help bosing."
        )
        return

    clean_name = game_name[:80]
    expanded = expand_short_query(clean_name)
    payload = register_query_token(clean_name)

    alias_line = (
        f"\n✨ Aniqlangan nom: <i>{html.escape(expanded)}</i>"
        if expanded.lower() != clean_name.lower()
        else ""
    )

    await message.answer(
        f"⚡ <b>{BOT_NAME}</b>\n\n"
        f"<blockquote>🎮 O'yin: <b>{html.escape(clean_name)}</b>{alias_line}</blockquote>\n"
        f"Qaysi platforma uchun havola izlaylik?",
        reply_markup=build_platform_keyboard(payload),
    )


@router.callback_query(F.data.startswith("plat:"))
async def handle_platform_click(callback: CallbackQuery) -> None:
    data = callback.data or ""
    parts = data.split(":", maxsplit=2)
    if len(parts) != 3 or not callback.message:
        await callback.answer("Noto'g'ri tugma ma'lumoti.", show_alert=True)
        return

    _, platform, payload = parts
    game_name = resolve_query_token(payload)
    if not game_name:
        await callback.answer(
            "So'rov eskirgan. Iltimos, o'yin nomini qayta yuboring.", show_alert=True
        )
        return

    if platform in PLATFORMS:
        label, icon, _ = PLATFORMS[platform]
    else:
        label, icon = "Barcha manbalar", "🌐"

    await callback.answer(f"{icon} {label} bo'yicha qidirilmoqda...")
    await callback.message.edit_text(
        f"⚡ <b>{BOT_NAME}</b>\n\n"
        f"<blockquote>🔎 <b>{html.escape(game_name)}</b> ({icon} {html.escape(label)}) qidirilmoqda...</blockquote>"
    )

    try:
        results = await asyncio.to_thread(
            search_game_by_platform, game_name, platform, 5
        )
    except Exception as exc:
        logging.exception("Platforma qidiruvida xatolik: %s", exc)
        await callback.message.edit_text(
            f"⚡ <b>{BOT_NAME}</b>\n\n"
            f"<blockquote>⚠️ Qidiruv vaqtida vaqtinchalik xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring.</blockquote>",
            reply_markup=build_platform_keyboard(payload, active_platform=platform),
        )
        return

    text = format_results(game_name, label, icon, results)
    await callback.message.edit_text(
        text,
        disable_web_page_preview=True,
        reply_markup=build_platform_keyboard(payload, active_platform=platform),
    )


async def main() -> None:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "BOT_TOKEN topilmadi! .env fayl ichiga BOT_TOKEN=sizning_tokeningiz deb yozing."
        )

    bot = Bot(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(router)

    logging.info("%s ishga tushdi...", BOT_NAME)
    await dp.start_polling(bot)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())