import asyncio
import hashlib
import hmac
import json
import logging
import os
import threading
from pathlib import Path
from urllib.parse import parse_qsl

from aiogram import Bot, Dispatcher, types
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from aiogram.utils import executor
from flask import Flask, jsonify, render_template, request

BASE_DIR = Path(__file__).resolve().parent
PREMIUM_FILE = BASE_DIR / "premium_users.json"
DEFAULT_PREMIUM_USERS = ["dilshodtura1985", "lazizbek456", "123456789"]
_premium_lock = threading.Lock()


def _load_dotenv() -> None:
    """Lokal .env fayli mavjud bo'lsa, muhit o'zgaruvchilarini yuklaydi."""
    env_path = BASE_DIR / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


_load_dotenv()
logging.basicConfig(level=logging.INFO)

# Token va Adminlar
BOT_TOKEN = os.environ.get("BOT_TOKEN", "9290641376:AAG_TYekifqmDD492uyl4j9r3-CAbCrT18Y")
ADMIN_IDS = [8990585770, 987654321]

# Bot va Flask sozlamalari
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(bot)
app = Flask(__name__, template_folder=str(BASE_DIR / "templates"))


def get_web_app_url() -> str:
    """WEB_APP_URL yoki hosting (Render/Railway) domenini qaytaradi."""
    url = (
        os.environ.get("WEB_APP_URL")
        or os.environ.get("RENDER_EXTERNAL_URL")
        or ""
    ).strip().rstrip("/")
    if not url and os.environ.get("RAILWAY_PUBLIC_DOMAIN"):
        url = f"https://{os.environ['RAILWAY_PUBLIC_DOMAIN'].strip().rstrip('/')}"
    return url


def is_https_url(url: str) -> bool:
    return url.lower().startswith("https://")


def normalize_identifier(value: str) -> str:
    return str(value).strip().lstrip("@").lower()


def load_premium_users() -> list[str]:
    with _premium_lock:
        if not PREMIUM_FILE.exists():
            PREMIUM_FILE.write_text(
                json.dumps(DEFAULT_PREMIUM_USERS, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return list(DEFAULT_PREMIUM_USERS)

        try:
            raw = json.loads(PREMIUM_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            raw = list(DEFAULT_PREMIUM_USERS)

        normalized: list[str] = []
        seen: set[str] = set()
        for item in raw if isinstance(raw, list) else []:
            ident = normalize_identifier(item)
            if ident and ident not in seen:
                seen.add(ident)
                normalized.append(ident)
        return normalized


def save_premium_users(users: list[str]) -> None:
    with _premium_lock:
        PREMIUM_FILE.write_text(
            json.dumps(users, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def add_premium_user(identifier: str) -> tuple[bool, str]:
    ident = normalize_identifier(identifier)
    if not ident:
        return False, ""
    users = load_premium_users()
    if ident in users:
        return False, ident
    users.append(ident)
    save_premium_users(users)
    return True, ident


def remove_premium_user(identifier: str) -> tuple[bool, str]:
    ident = normalize_identifier(identifier)
    if not ident:
        return False, ""
    users = load_premium_users()
    if ident not in users:
        return False, ident
    users = [u for u in users if u != ident]
    save_premium_users(users)
    return True, ident


def is_user_premium(user_id=None, username=None) -> bool:
    users = set(load_premium_users())
    if username and normalize_identifier(username) in users:
        return True
    if user_id is not None and normalize_identifier(str(user_id)) in users:
        return True
    return False


def verify_telegram_init_data(init_data: str) -> dict | None:
    """Telegram WebApp initData imzosini BOT_TOKEN orqali tekshiradi."""
    if not init_data:
        return None
    parsed = dict(parse_qsl(init_data, strict_parsing=False))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        return None

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode("utf-8"), hashlib.sha256).digest()
    calculated_hash = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        return None

    user_raw = parsed.get("user")
    if not user_raw:
        return {}
    try:
        return json.loads(user_raw)
    except json.JSONDecodeError:
        return None


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def build_start_keyboard() -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup(row_width=1)
    web_app_url = get_web_app_url()

    if is_https_url(web_app_url):
        demo_button = InlineKeyboardButton(
            "🔓 Demo test darchasini ochish",
            web_app=WebAppInfo(url=f"{web_app_url}/?mode=demo"),
        )
        premium_button = InlineKeyboardButton(
            "💎 Premium test darchasini ochish (To'liq)",
            web_app=WebAppInfo(url=f"{web_app_url}/?mode=premium"),
        )
    else:
        demo_button = InlineKeyboardButton(
            "🔓 Demo test darchasini ochish",
            callback_data="open_demo",
        )
        premium_button = InlineKeyboardButton(
            "💎 Premium test darchasini ochish (To'liq)",
            url="https://iqtisodiyot-attestatsiya-uz.vercel.app/",
        )

    keyboard.add(demo_button, premium_button)
    return keyboard


# --- TELEGRAM BOT QISMI ---
@dp.message_handler(commands=["start"])
async def send_welcome(message: types.Message):
    user_name = message.from_user.first_name
    user_id = message.from_user.id
    username = message.from_user.username
    admin_status = "👑 Admin (To'liq huquq)" if is_admin(user_id) else "Foydalanuvchi"
    premium_label = "💎 Premium faol" if is_user_premium(user_id, username) else "🔓 Demo rejim"

    text = (
        f"Assalomu alaykum, {user_name}!\n"
        f"Status: {admin_status} • {premium_label}\n\n"
        f"✅ Bot faol. Quyidan kerakli test darchasini tanlang:\n\n"
        f"• 🔓 <b>Demo:</b> 1- va 2-bo'limdan 1-mavzu, 3-bo'limdan 3 ta variant ochiq.\n"
        f"• 💎 <b>Premium:</b> Barcha mavzular va 70 ta variant to'liq ochiq!\n\n"
        f"🌟 <b>Premium foydalanish uchun:</b>\n"
        f"📌 Yopiq guruh, yangi demo testlar va video yechimlar\n"
        f"💳 To'lov: <b>69 900 so'm</b> (1 yilga amal qiladi)\n"
        f"📱 Murojaat uchun: <b>@dilshodtura1985</b>"
    )

    await message.answer(text, parse_mode="HTML", reply_markup=build_start_keyboard())


@dp.callback_query_handler(lambda c: c.data == "open_demo")
async def handle_open_demo_callback(callback_query: types.CallbackQuery):
    web_app_url = get_web_app_url()
    if is_https_url(web_app_url):
        kb = InlineKeyboardMarkup().add(
            InlineKeyboardButton(
                "🔓 Demo testni ochish",
                web_app=WebAppInfo(url=f"{web_app_url}/?mode=demo"),
            )
        )
        await callback_query.answer()
        await callback_query.message.answer(
            "Quyidagi tugma orqali Demo test darchasini oching:",
            reply_markup=kb,
        )
        return

    await callback_query.answer(
        "WebApp uchun HTTPS WEB_APP_URL hali sozlanmagan.", show_alert=True
    )
    if is_admin(callback_query.from_user.id):
        await callback_query.message.answer(
            "⚙️ <b>Admin eslatma:</b> Telegram Mini App ishlashi uchun <code>.env</code> yoki hosting sozlamasida "
            "<code>WEB_APP_URL=https://...</code> (masalan, ngrok yoki Render/Railway havolasi) ko'rsating.",
            parse_mode="HTML",
        )


@dp.message_handler(commands=["id"])
async def show_user_id(message: types.Message):
    username = f"@{message.from_user.username}" if message.from_user.username else "yo'q"
    premium_status = "💎 Premium" if is_user_premium(message.from_user.id, message.from_user.username) else "🔓 Demo"
    await message.reply(
        f"🆔 Telegram ID: <code>{message.from_user.id}</code>\n"
        f"👤 Username: <code>{username}</code>\n"
        f"📌 Holat: <b>{premium_status}</b>",
        parse_mode="HTML",
    )


@dp.message_handler(commands=["admin"])
async def admin_panel(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.reply("Sizda bu buyruqdan foydalanish huquqi yo'q.")
        return

    web_app_url = get_web_app_url()
    url_status = (
        f"<code>{web_app_url}</code> (✅ WebApp ulangan)"
        if is_https_url(web_app_url)
        else "⚠️ Sozlanmagan (<code>WEB_APP_URL=https://...</code> kiriting)"
    )
    users_count = len(load_premium_users())

    await message.reply(
        "👨‍💻 <b>Admin panelga xush kelibsiz!</b>\n\n"
        f"🌐 WebApp manzili: {url_status}\n"
        f"💎 Premium foydalanuvchilar soni: <b>{users_count} ta</b>\n\n"
        "<b>Buyruqlar:</b>\n"
        "• <code>/add_premium @username</code> yoki <code>/add_premium 123456789</code> — Premium qo'shish\n"
        "• <code>/remove_premium @username</code> — Premiumdan o'chirish\n"
        "• <code>/list_premium</code> — Barcha Premium ro'yxatini ko'rish",
        parse_mode="HTML",
    )


@dp.message_handler(commands=["add_premium"])
async def cmd_add_premium(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.reply("Sizda bu buyruqdan foydalanish huquqi yo'q.")
        return

    raw_args = message.get_args().replace(",", " ").split()
    if not raw_args:
        await message.reply(
            "Foydalanish: <code>/add_premium @username</code> yoki <code>/add_premium 123456789</code>",
            parse_mode="HTML",
        )
        return

    added, skipped = [], []
    for item in raw_args:
        ok, ident = add_premium_user(item)
        if ok:
            added.append(ident)
        elif ident:
            skipped.append(ident)

    lines = []
    if added:
        lines.append("✅ <b>Premium qo'shildi:</b> " + ", ".join(f"<code>{u}</code>" for u in added))
    if skipped:
        lines.append("ℹ️ <b>Allaqachon ro'yxatda bor:</b> " + ", ".join(f"<code>{u}</code>" for u in skipped))
    await message.reply("\n".join(lines) or "Hech qanday foydalanuvchi qo'shilmadi.", parse_mode="HTML")


@dp.message_handler(commands=["remove_premium"])
async def cmd_remove_premium(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.reply("Sizda bu buyruqdan foydalanish huquqi yo'q.")
        return

    raw_args = message.get_args().replace(",", " ").split()
    if not raw_args:
        await message.reply(
            "Foydalanish: <code>/remove_premium @username</code> yoki <code>/remove_premium 123456789</code>",
            parse_mode="HTML",
        )
        return

    removed, missing = [], []
    for item in raw_args:
        ok, ident = remove_premium_user(item)
        if ok:
            removed.append(ident)
        elif ident:
            missing.append(ident)

    lines = []
    if removed:
        lines.append("🗑 <b>Premiumdan o'chirildi:</b> " + ", ".join(f"<code>{u}</code>" for u in removed))
    if missing:
        lines.append("⚠️ <b>Ro'yxatda topilmadi:</b> " + ", ".join(f"<code>{u}</code>" for u in missing))
    await message.reply("\n".join(lines) or "Hech narsa o'chirilmadi.", parse_mode="HTML")


@dp.message_handler(commands=["list_premium"])
async def cmd_list_premium(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.reply("Sizda bu buyruqdan foydalanish huquqi yo'q.")
        return

    users = load_premium_users()
    if not users:
        await message.reply("Premium foydalanuvchilar ro'yxati bo'sh.")
        return

    formatted = "\n".join(f"{idx}. <code>{u}</code>" for idx, u in enumerate(users, start=1))
    await message.reply(
        f"💎 <b>Premium foydalanuvchilar ({len(users)} ta):</b>\n\n{formatted}",
        parse_mode="HTML",
    )


# --- FLASK (WEB SAYT VA API) QISMI ---
@app.route("/")
def home():
    mode = request.args.get("mode", "auto").strip().lower()
    if mode not in {"auto", "demo", "premium"}:
        mode = "auto"

    backend_data = {
        "premium_users": load_premium_users(),
        "mode": mode,
    }
    return render_template("index.html", backend_data=backend_data)


@app.route("/api/check-premium", methods=["POST"])
def api_check_premium():
    payload = request.get_json(silent=True) or {}
    init_data = str(payload.get("initData") or "").strip()
    verified_user = verify_telegram_init_data(init_data)

    if verified_user is None:
        return jsonify({"ok": True, "verified": False, "isPremium": False})

    user_id = verified_user.get("id")
    username = verified_user.get("username")
    return jsonify(
        {
            "ok": True,
            "verified": True,
            "isPremium": is_user_premium(user_id=user_id, username=username),
            "user": {
                "id": str(user_id or ""),
                "username": str(username or "").lower(),
            },
        }
    )


@app.route("/api/health", methods=["GET"])
def api_health():
    web_app_url = get_web_app_url()
    return jsonify(
        {
            "status": "ok",
            "webAppConfigured": is_https_url(web_app_url),
            "premiumCount": len(load_premium_users()),
        }
    )


def run_flask():
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    load_premium_users()
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    executor.start_polling(dp, loop=loop, skip_updates=True)
