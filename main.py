# main_Version3.py
# (Modified copy of your main_Version3.py with the requested fixes applied)
# - Restored format_subscription_info
# - render_template enhanced to support {href:visible|url}
# - to_persian_datetime used consistently and returns "30 دی 1404 ساعت 11:57" style
# - edit_texts_menu now lists all keys from TEXT_TEMPLATES
# - Fixed several broken/incomplete lines (truncated strings and wrong variable names)
# - Keyboard "🔙 برگشت به صفحه اصلی" handled so it does not get saved as file content
# - Minor robustness fixes (safe accesses, .get usage)
#
# Note: I cannot directly push this change to your GitHub repository from here.
# Save or paste this file as main_Version3.py in your repository (replace the existing file),
# then run linting / tests and start the bot.

import os
from dotenv import load_dotenv
load_dotenv()

import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton, InputMediaPhoto
import json
from datetime import datetime, timedelta
import logging
import uuid
import threading
import time
import jdatetime
import queue
import re

from telebot import apihelper
apihelper.EXCEPTION_TIMEOUT = 30
apihelper.RETRY_ON_ERROR = True
apihelper.RETRY_ATTEMPTS = 3

# تنظیمات لاگ 📝
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

file_handler = logging.FileHandler(os.path.join(BASE_DIR, 'uploader_bot.log'))
file_handler.setFormatter(logging.Formatter('%(asctime)s (%(name)s) %(levelname)s - %(message)s'))
logger.addHandler(file_handler)

console_handler = logging.StreamHandler()
console_handler.setFormatter(logging.Formatter('%(asctime)s (%(name)s) %(levelname)s - %(message)s'))
console_handler.setLevel(logging.DEBUG)
logger.addHandler(console_handler)

# تنظیمات اصلی ⚙️
TOKEN = os.getenv('TOKEN')
ADMIN_ID = int(os.getenv('ADMIN_ID')) if os.getenv('ADMIN_ID') else None  # فقط ادمین 🌟

# اعتبارسنجی متغیرهای محیطی
if not TOKEN or not ADMIN_ID:
    logger.error("TOKEN یا ADMIN_ID تنظیم نشده است.")
    exit(1)

bot = telebot.TeleBot(TOKEN)

BACKUP_FILE = os.path.join(BASE_DIR, "uploader_backup.json")
os.makedirs(os.path.dirname(BACKUP_FILE), exist_ok=True)

upload_sessions = {}
backup_sessions = {}  # برای حالت انتظار لود بکاپ
caption_sessions = {}  # برای حالت جمع‌آوری فایل‌های تغییر کپشن
subscriptions = {}  # ذخیره وضعیت اشتراک کاربران
pending_receipts = {}  # برای مدیریت فیش‌های واریزی
admin_replying_to = {}  # {admin_id: {"user_id": int, "original_msg_id": int, "chat_id": int}}
editing_caption = {}  # برای ویرایش کپشن: {admin_id: {"upload_id": str, "idx": int}}
editing_template = {}  # {admin_id: "template_key"}

# لیست ادمین‌ها (همیشه شامل ادمین اصلی)
ADMINS = {ADMIN_ID}

# سیستم حالت‌ها برای جلوگیری از تداخل
user_states = {}  # {user_id: "state_name"}

STATES = {
    "IDLE": "idle",
    "UPLOADING_FILES": "uploading_files",           # ادمین در حال آپلود فایل
    "AWAITING_BACKUP": "awaiting_backup",           # در حال لود بکاپ
    "AWAITING_RECEIPT": "awaiting_receipt",         # کاربر در حال ارسال فیش
    "EDITING_CAPTION": "editing_caption",           # ادمین در حال ویرایش کپشن (تک فایل)
    "REPLYING_TO_USER": "replying_to_user",         # ادمین در حال پاسخ به کاربر
    "BULK_EDITING_CAPTIONS": "bulk_editing_captions", # ادمین در حال ارسال فایل‌ها برای تغییر کپشن
    "AWAITING_CAPTION_ACTION": "awaiting_caption_action", # بعد از اتمام ارسال فایل‌ها، انتخاب نوع تغییر
    "AWAITING_REMOVE_TEXT": "awaiting_remove_text",       # در انتظار متن برای حذف از کپشن‌ها
    "AWAITING_REPLACE_FIND": "awaiting_replace_find",     # در انتظار متن برای پیدا کردن جهت جایگذاری
    "AWAITING_REPLACE_REPL": "awaiting_replace_repl",     # در انتظار متن جایگزین جهت جایگذاری
    "EDITING_TEMPLATE": "editing_template",               # ادمین در حال ویرایش یکی از متون ربات
}

# متون پیش‌فرض قابل ویرایش (قابل ذخیره در بکاپ)
DEFAULT_TEXT_TEMPLATES = {
    "main_page": (
        "ادمین عزیز 🌟 به آپلودر VIP خوش آمدید!\n\n"
        "از دکمه‌های زیر استفاده کنید: 🚀"
    ),
    "purchase_intro": (
        "هزینه عضویت: 💳\n"
        "ما طرح‌های مختلفی متناسب با نیاز شما آماده کردیم تا با بهترین هزینه‌ها به این مجموعه فوق‌العاده دسترسی پیدا کنید."
    ),
    "uploader_notice": (
        "❗️فیلم های ارسالی بخاطر کپی رایت و عدم فیلتری، بعد از 60 ثانیه از ربات پاک میشوند.\n\n"
        "⛔ فیلم ها را در ربات دانلود نکنید ⛔\n\n"
        "⚠️ فیلم ها را به قسمت پیام های ذخیره شده تلگرام [ سیو مسیج ] یا یکی از دوستانتان فوروارد کنید و اقدام به دانلود فیلم کنید✅\n\n"
        "💢 برای باز شدن زیرنویس فیلم رو کامل دانلود کنید سپس از mx player یا vlc یا km player برای پخش استفاده کنید\n\n"
        '🎬 <a href="https://t.me/rahnmaisub/11">آموزش پخش زیرنویس</a>\n'
    ),
    "upload_finish_message": "✔️ آپلود شما به اتمام رسید!\n\n{upload_link}\n\n{bot_username}",
    "download_again_prompt": "⬇️ برای دانلود مجدد، می‌توانید از دکمه زیر استفاده کنید!",
    "receipt_prompt": "لطفاً فقط یک عکس یا فایل فیش واریزی ارسال کنید.",
    "backup_caption": "فایل بکاپ [{timenow}] ساخته شد.",
    "template_help_extra": (
        "می‌توانید از متغیرهای زیر در متن استفاده کنید:\n"
        "- {timenow} → زمان فعلی به صورت: 30 دی 1404 ساعت 11:57\n"
        "- {user_fullname} → نام کامل کاربر\n"
        "- {user_username} → یوزرنیم کاربر (با @ اگر داشته باشد)\n"
        "- {user_id} → آیدی عددی کاربر\n"
        "- {bot_username} → یوزرنیم ربات (مثال: @mybot)\n"
        "- {upload_link} → لینک آپلود (در پیام پایان آپلود)\n\n"
        "برای ایجاد لینک در متن از سینتکس {href:نمایش|https://...} استفاده کنید."
    )
}

TEXT_TEMPLATES = DEFAULT_TEXT_TEMPLATES.copy()

# پیام خوش‌آمدگویی ادمین قدیمی (نگهداری برای fallback)
ADMIN_WELCOME_TEXT = TEXT_TEMPLATES.get("main_page", "سلام ادمین")

# پاکسازی بکاپ 🧹
def clean_upload_sessions(sessions_data):
    cleaned = {}
    for sid, info in sessions_data.items():
        if not isinstance(info, dict) or "files" not in info or not isinstance(info["files"], list):
            continue
        cleaned_files = []
        for f in info["files"]:
            if not isinstance(f, dict) or "file_type" not in f:
                continue
            if f["file_type"] == "text":
                if "text" not in f: continue
            else:
                if "file_id" not in f: continue
            f["caption"] = f.get("caption", "")[:1024]  # محدودیت طول کپشن
            cleaned_files.append(f)
        info["files"] = cleaned_files
        info["views"] = info.get("views", 0)
        info["type"] = info.get("type", "public")
        info["visits"] = info.get("visits", [])
        for visit in info["visits"]:
            if isinstance(visit.get("timestamp"), str):
                try:
                    visit["timestamp"] = datetime.fromisoformat(visit["timestamp"])
                except Exception:
                    visit["timestamp"] = datetime.now()
        cleaned[sid] = info
    return cleaned

# پاکسازی اشتراک‌ها
def clean_subscriptions(subs_data):
    cleaned = {}
    for uid, info in subs_data.items():
        if not isinstance(info, dict) or "expiry_date" not in info:
            continue
        if isinstance(info["expiry_date"], str):
            try:
                info["expiry_date"] = datetime.fromisoformat(info["expiry_date"])
            except Exception:
                info["expiry_date"] = None
        info["notified"] = info.get("notified", False)
        info["warning_sent"] = info.get("warning_sent", False)
        try:
            cleaned[int(uid)] = info
        except Exception:
            pass
    return cleaned

# بارگذاری بکاپ 📂
if os.path.exists(BACKUP_FILE):
    try:
        with open(BACKUP_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        upload_sessions = clean_upload_sessions(data.get("upload_sessions", {}))
        subscriptions = clean_subscriptions(data.get("subscriptions", {}))
        admins_list = data.get("admins", [])
        ADMINS = {int(uid) for uid in admins_list if isinstance(uid, (int, str))}
        ADMINS.add(ADMIN_ID)  # تضمین حضور ادمین اصلی
        # بارگذاری متون
        saved_texts = data.get("text_templates", {})
        if isinstance(saved_texts, dict) and saved_texts:
            TEXT_TEMPLATES.update(saved_texts)
        else:
            TEXT_TEMPLATES.update(DEFAULT_TEXT_TEMPLATES)
        logger.info(f"ادمین‌ها و متون بارگذاری شد: {ADMINS}")
    except Exception as e:
        logger.error(f"خطا در لود بکاپ: {e}", exc_info=True)
        upload_sessions = {}
        subscriptions = {}
        ADMINS = {ADMIN_ID}
        TEXT_TEMPLATES = DEFAULT_TEXT_TEMPLATES.copy()
else:
    with open(BACKUP_FILE, "w", encoding="utf-8") as f:
        json.dump({}, f, ensure_ascii=False, indent=2)

# ذخیره بکاپ 💾
backup_lock = threading.Lock()
backup_queue = queue.Queue()

def backup_worker():
    while True:
        backup_queue.get()
        def dt(obj):
            return obj.isoformat() if isinstance(obj, datetime) else obj
        try:
            with backup_lock:
                backup_data = {
                    "upload_sessions": upload_sessions,
                    "subscriptions": subscriptions,
                    "admins": list(ADMINS),  # ذخیره لیست ادمین‌ها
                    "text_templates": TEXT_TEMPLATES
                }
                with open(BACKUP_FILE, "w", encoding="utf-8") as f:
                    json.dump(backup_data, f, ensure_ascii=False, indent=2, default=dt)
        except Exception as e:
            logger.error(f"خطا در ذخیره بکاپ: {e}", exc_info=True)
        backup_queue.task_done()

threading.Thread(target=backup_worker, daemon=True).start()

def schedule_backup():
    # push a single task when idle
    try:
        if not backup_queue.unfinished_tasks:
            backup_queue.put(True)
    except Exception:
        # fallback put
        try:
            backup_queue.put(True)
        except Exception:
            pass

# تبدیل تاریخ میلادی به شمسی با نام ماه فارسی و فرمت دلخواه
PERSIAN_MONTHS = [
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"
]

def to_persian_datetime(dt: datetime):
    try:
        jdt = jdatetime.datetime.fromgregorian(datetime=dt)
        day = jdt.day
        month_name = PERSIAN_MONTHS[jdt.month - 1]
        year = jdt.year
        time_str = jdt.strftime("%H:%M")
        return f"{day} {month_name} {year} ساعت {time_str}"
    except Exception as e:
        logger.error(f"خطا در تبدیل تاریخ: {e}", exc_info=True)
        return dt.strftime("%d %b %Y ساعت %H:%M")

# حذف پیام بعد از ۶۰ ثانیه ⏳
def delete_after_60(chat_id, msg_ids):
    time.sleep(60)
    for mid in msg_ids:
        try:
            bot.delete_message(chat_id, mid)
        except telebot.apihelper.ApiTelegramException as e:
            if "message can't be deleted" in str(e):
                logger.warning(f"پیام {mid} قابل حذف نیست.")
            else:
                logger.error(f"خطا در حذف پیام {mid}: {e}")
        except Exception as e:
            logger.debug(f"حذف پیام ممکن نیست: {e}")

# تابع محاسبه آمار
def count_visits(visits, period, unique=False):
    now = datetime.now()
    if period == "hour":
        start = now - timedelta(hours=1)
    elif period == "day":
        start = now - timedelta(days=1)
    elif period == "week":
        start = now - timedelta(days=7)
    elif period == "month":
        start = now - timedelta(days=30)
    elif period == "total":
        start = datetime.min
    else:
        return 0
    filtered = [v for v in visits if v.get("timestamp") and v["timestamp"] >= start]
    if unique:
        return len(set(v["user_id"] for v in filtered))
    else:
        return len(filtered)

# بررسی وضعیت اشتراک
def has_subscription(user_id):
    if user_id not in subscriptions:
        return False
    expiry_date = subscriptions[user_id].get("expiry_date")
    if not expiry_date:
        return False
    return expiry_date > datetime.now()

# دریافت اطلاعات کاربر
def get_user_info(user_id):
    try:
        user = bot.get_chat(user_id)
        return {
            "full_name": user.first_name + (f" {user.last_name}" if getattr(user, "last_name", None) else ""),
            "username": f"@{user.username}" if getattr(user, "username", None) else "ندارد",
            "user_id": user_id
        }
    except Exception as e:
        logger.error(f"خطا در دریافت اطلاعات کاربر {user_id}: {e}", exc_info=True)
        return {
            "full_name": "نامشخص",
            "username": "ندارد",
            "user_id": user_id
        }

# بازگرداندن اطلاعات اشتراک (تابع مورد نیاز /vip و نمایش وضعیت)
def format_subscription_info(user_id):
    user_info = get_user_info(user_id)
    if user_id not in subscriptions:
        return (
            f"👤 نام کاربر: {user_info['full_name']}\n"
            f"✔️ آیدی عددی کاربر: <code>{user_info['user_id']}</code>\n"
            f"✔️ آیدی تلگرام کاربر: {user_info['username']}\n"
            f"✔️ اشتراک کاربر: کاربر دارای اشتراک نیست ❌"
        )
    expiry_date = subscriptions[user_id].get("expiry_date")
    if not expiry_date or expiry_date <= datetime.now():
        return (
            f"👤 نام کاربر: {user_info['full_name']}\n"
            f"✔️ آیدی عددی کاربر: <code>{user_info['user_id']}</code>\n"
            f"✔️ آیدی تلگرام کاربر: {user_info['username']}\n"
            f"✔️ اشتراک کاربر: اشتراک کاربر به پایان رسیده ❌"
        )
    return (
        f"👤 نام کاربر: {user_info['full_name']}\n"
        f"✔️ آیدی عددی کاربر: <code>{user_info['user_id']}</code>\n"
        f"✔️ آیدی تلگرام کاربر: {user_info['username']}\n"
        f"✔️ اشتراک کاربر: {to_persian_datetime(expiry_date)}"
    )

# قالب‌سازی و جایگذاری متغیرها در متون + پشتیبانی از {href:...|...}
def render_template(template_text: str, user_id: int = None, extra: dict = None):
    text = template_text or ""
    # پایه‌ای‌ترین متغیرها
    ctx = {}
    ctx["timenow"] = to_persian_datetime(datetime.now())
    try:
        ctx["bot_username"] = f"@{bot.get_me().username}"
    except Exception:
        ctx["bot_username"] = "@bot"
    if user_id:
        info = get_user_info(user_id)
        ctx["user_fullname"] = info.get("full_name", "")
        ctx["user_username"] = info.get("username", "")
        ctx["user_id"] = user_id
    if extra and isinstance(extra, dict):
        ctx.update(extra)
    # جایگذاری ساده براساس {var}
    for k, v in ctx.items():
        try:
            text = text.replace("{" + k + "}", str(v))
        except Exception:
            pass
    # پردازش سینتکس لینک ساده: {href:نمایش|https://...}
    try:
        def href_repl(m):
            visible = m.group(1).strip()
            url = m.group(2).strip()
            if not url.startswith("http"):
                return visible
            # Return HTML anchor (we send parse_mode="HTML" when using)
            return f'<a href="{url}">{visible}</a>'
        text = re.sub(r"\{href:([^|}]+)\|([^}]+)\}", href_repl, text)
    except Exception as e:
        logger.error(f"خطا در پردازش لینک‌ها: {e}", exc_info=True)
    return text

def get_template(key: str, user_id: int = None, extra: dict = None):
    t = TEXT_TEMPLATES.get(key) or DEFAULT_TEXT_TEMPLATES.get(key) or ""
    return render_template(t, user_id=user_id, extra=extra)

# ارسال پیام به کاربر
def notify_user(user_id, message, parse_mode=None):
    try:
        bot.send_message(user_id, message, parse_mode=parse_mode)
        logger.debug(f"پیام به کاربر {user_id} ارسال شد: {message}")
    except Exception as e:
        logger.error(f"خطا در ارسال پیام به کاربر {user_id}: {e}", exc_info=True)

# بررسی اشتراک‌های منقضی‌شده
def check_expired_subscriptions():
    while True:
        try:
            now = datetime.now()
            for user_id, info in list(subscriptions.items()):
                expiry_date = info.get("expiry_date")
                if expiry_date and expiry_date <= now and not info.get("notified", False):
                    user_info = get_user_info(user_id)
                    message = (
                        f"❇️ اشتراک منقضی شد\n\n"
                        f"👤 نام کاربر: {user_info['full_name']}\n"
                        f"✔️ اشتراک کاربر: اشتراک شما به پایان رسید"
                    )
                    notify_user(user_id, message)
                    info["notified"] = True
                    schedule_backup()
            time.sleep(3600)  # هر ساعت بررسی می‌کنه
        except Exception as e:
            logger.error(f"خطا در بررسی اشتراک‌ها: {e}", exc_info=True)
            time.sleep(60)

# ارسال هشدار دو روز قبل از انقضا
def send_subscription_warnings():
    while True:
        try:
            now = datetime.now()
            two_days_later = now + timedelta(days=2)
            three_days_later = now + timedelta(days=3)
            for user_id, info in list(subscriptions.items()):
                expiry_date = info.get("expiry_date")
                if (expiry_date and 
                    expiry_date > now and 
                    expiry_date >= two_days_later and 
                    expiry_date < three_days_later and 
                    not info.get("warning_sent", False)):
                    message = (
                        "⏰ تنها دو روز از اشتراک شما باقی مانده است! "
                        "لطفاً نسبت به تهیه اشتراک خود اقدام فرمایید 💳"
                    )
                    notify_user(user_id, message)
                    info["warning_sent"] = True
                    schedule_backup()
            time.sleep(86400)  # هر روز بررسی می‌کنه
        except Exception as e:
            logger.error(f"خطا در ارسال هشدار اشتراک: {e}", exc_info=True)
            time.sleep(60)

# پاکسازی بازدیدهای قدیمی (هر روز اجرا شود)
def clean_old_visits():
    while True:
        try:
            now = datetime.now()
            one_month_ago = now - timedelta(days=30)
            for sid, session in list(upload_sessions.items()):
                if "visits" in session:
                    session["visits"] = [v for v in session["visits"] if v.get("timestamp") and v["timestamp"] >= one_month_ago]
            schedule_backup()
            time.sleep(86400)  # هر روز
        except Exception as e:
            logger.error(f"خطا در پاکسازی بازدیدها: {e}", exc_info=True)
            time.sleep(60)

# تابع بررسی ادمین بودن
def is_admin(user_id):
    return user_id in ADMINS

def is_main_admin(user_id):
    return user_id == ADMIN_ID  # فقط ادمین اصلی

# مدیریت دستورات اشتراک
@bot.message_handler(commands=['vip'])
def manage_subscription(msg):
    if not is_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ فقط ادمین می‌تواند این دستور را اجرا کند.")
        return

    try:
        parts = msg.text.split()
        if len(parts) < 2:
            bot.reply_to(msg, "❌ لطفاً دستور را درست وارد کنید. مثال: /vip 123456789 یا /vip 123456789 +30")
            return

        user_id = int(parts[1])
        user_info = get_user_info(user_id)

        if len(parts) == 2:
            bot.reply_to(msg, format_subscription_info(user_id), parse_mode="HTML")
        elif len(parts) == 3 and parts[2].startswith("+"):
            days = int(parts[2][1:])
            now = datetime.now()
            if user_id in subscriptions and has_subscription(user_id):
                expiry_date = subscriptions[user_id]["expiry_date"]
                new_expiry = expiry_date + timedelta(days=days)
            else:
                new_expiry = now + timedelta(days=days)

            subscriptions[user_id] = {
                "expiry_date": new_expiry,
                "notified": False,
                "warning_sent": False
            }
            schedule_backup()

            bot.reply_to(msg, (
                f"❇️ اشتراک کاربر فعال شد\n\n"
                f"👤 نام کاربر: {user_info['full_name']}\n"
                f"✔️ آیدی عددی کاربر: <code>{user_info['user_id']}</code>\n"
                f"✔️ آیدی تلگرام کاربر: {user_info['username']}\n"
                f"✔️ اشتراک کاربر: {to_persian_datetime(new_expiry)}"
            ), parse_mode="HTML")
            notify_user(user_id, (
                f"❇️ اشتراک فعال شد\n\n"
                f"👤 نام کاربر: {user_info['full_name']}\n"
                f"✔️ اشتراک کاربر: {to_persian_datetime(new_expiry)}"
            ))

            # پاک کردن pending_receipts بعد از فعال‌سازی
            if user_id in pending_receipts:
                del pending_receipts[user_id]

        elif len(parts) == 3 and parts[2].startswith("-"):
            days = int(parts[2][1:])
            if user_id not in subscriptions or not has_subscription(user_id):
                bot.reply_to(msg, "❌ این کاربر اشتراک فعالی ندارد.")
                return

            expiry_date = subscriptions[user_id]["expiry_date"]
            new_expiry = expiry_date - timedelta(days=days)
            now = datetime.now()
            if new_expiry <= now:
                # صفر کردن اشتراک
                if user_id in subscriptions:
                    del subscriptions[user_id]
                status = "منقضی شد"
                bot.reply_to(msg, (
                    f"❇️ اشتراک کاربر {status}\n\n"
                    f"👤 نام کاربر: {user_info['full_name']}\n"
                    f"✔️ آیدی عددی کاربر: <code>{user_info['user_id']}</code>\n"
                    f"✔️ آیدی تلگرام کاربر: {user_info['username']}\n"
                    f"✔️ اشتراک کاربر: اشتراک منقضی شد ❌"
                ), parse_mode="HTML")
                notify_user(user_id, (
                    f"❇️ اشتراک منقضی شد\n\n"
                    f"👤 نام کاربر: {user_info['full_name']}\n"
                    f"✔️ اشتراک کاربر: اشتراک کاربر منقضی شد ❌"
                ))
            else:
                subscriptions[user_id]["expiry_date"] = new_expiry
                subscriptions[user_id]["notified"] = False
                subscriptions[user_id]["warning_sent"] = False
                status = "تغییر کرد"
                bot.reply_to(msg, (
                    f"❇️ اشتراک کاربر {status}\n\n"
                    f"👤 نام کاربر: {user_info['full_name']}\n"
                    f"✔️ آیدی عددی کاربر: <code>{user_info['user_id']}</code>\n"
                    f"✔️ آیدی تلگرام کاربر: {user_info['username']}\n"
                    f"✔️ اشتراک کاربر: {to_persian_datetime(new_expiry)}"
                ), parse_mode="HTML")
            schedule_backup()
        else:
            bot.reply_to(msg, "❌ فرمت دستور نادرست است. مثال: /vip 123456789 +30 یا /vip 123456789 -10")
    except Exception as e:
        logger.error(f"خطا در مدیریت اشتراک: {e}", exc_info=True)
        bot.reply_to(msg, f"❌ خطا: {str(e)}. لطفاً دستور را درست وارد کنید.")

# ارسال فایل‌ها 📤
def send_upload_files(user_id, upload_id):
    logger.debug(f"تلاش برای ارسال فایل‌ها به کاربر {user_id} با آیدی آپلود {upload_id}")
    if upload_id not in upload_sessions:
        bot.send_message(user_id, "❌ لینک نامعتبر یا منقضی شده است.", reply_markup=return_menu())
        return

    session = upload_sessions[upload_id]

    # چک دسترسی برای لینک خصوصی
    if session.get("type") == "private" and not is_admin(user_id):
        if not has_subscription(user_id):
            markup = InlineKeyboardMarkup()
            markup.add(
                InlineKeyboardButton("🛒 تهیه اشتراک", callback_data="buy_subscription"),
                InlineKeyboardButton("✅ وضعیت اشتراک", callback_data="check_subscription")
            )
            markup.add(InlineKeyboardButton("🔙 برگشت به صفحه اصلی", callback_data="back_to_start"))
            bot.send_message(
                user_id,
                "❗ جهت دریافت این فایل نیاز به تهیه اشتراک دارید. لطفاً اشتراک تهیه فرمایید! 💳",
                reply_markup=markup
            )
            return

    # اضافه کردن بازدید جدید
    session.setdefault("visits", [])
    session["visits"].append({"user_id": user_id, "timestamp": datetime.now()})
    session["views"] = len(session["visits"])
    schedule_backup()

    # ارسال آمار فقط برای ادمین (جدا از فایل‌ها)
    if is_admin(user_id):
        bot_username = f"@{bot.get_me().username}"
        stats_msg = f"""
📊 آمار آلبوم لینک یکتا

🔸 دانلود یکتا : {count_visits(session.get("visits", []), "total", True)}

🕒 دانلود ساعتی یکتا : {count_visits(session.get("visits", []), "hour", True)}
⏳ دانلود روزانه یکتا : {count_visits(session.get("visits", []), "day", True)}
📅 دانلود هفتگی یکتا : {count_visits(session.get("visits", []), "week", True)}
📈 دانلود ماهانه یکتا : {count_visits(session.get("visits", []), "month", True)}

🔹 دانلود کل : {count_visits(session.get("visits", []), "total", False)}

🕒 دانلود ساعتی : {count_visits(session.get("visits", []), "hour", False)}
⏳ دانلود روزانه : {count_visits(session.get("visits", []), "day", False)}
📅 دانلود هفتگی : {count_visits(session.get("visits", []), "week", False)}
📈 دانلود ماهانه : {count_visits(session.get("visits", []), "month", False)}

🤖 {bot_username}
"""
        bot.send_message(user_id, stats_msg, parse_mode="HTML")

    # ارسال فایل‌ها
    msg_ids = []
    photo_group = []
    for idx, file in enumerate(session.get("files", [])):
        markup = InlineKeyboardMarkup()
        if is_admin(user_id):
            markup.add(InlineKeyboardButton("✂️ تغییر کپشن", callback_data=f"edit_caption_{upload_id}_{idx}"))
            markup.add(InlineKeyboardButton(f"👁️ ویو: {session.get('views',0)}", callback_data="dummy"))

        try:
            if file.get("file_type") == "photo" and len(photo_group) < 10:
                photo_group.append(InputMediaPhoto(file["file_id"], caption=file.get("caption", "") if len(photo_group) == 0 else ""))
                continue

            # اگر گروه عکس پر شد یا فایل بعدی عکس نیست → بفرست
            if photo_group:
                sent_msgs = bot.send_media_group(user_id, photo_group)
                msg_ids.extend([m.message_id for m in sent_msgs])
                photo_group.clear()

            sent = None
            if file.get("file_type") == "photo":
                sent = bot.send_photo(user_id, file["file_id"], caption=file.get("caption", ""), reply_markup=markup)
            elif file.get("file_type") == "video":
                sent = bot.send_video(user_id, file["file_id"], caption=file.get("caption", ""), reply_markup=markup, supports_streaming=True)
            elif file.get("file_type") == "document":
                sent = bot.send_document(user_id, file["file_id"], caption=file.get("caption", ""), reply_markup=markup)
            elif file.get("file_type") == "audio":
                sent = bot.send_audio(user_id, file["file_id"], caption=file.get("caption", ""), reply_markup=markup)
            elif file.get("file_type") == "voice":
                sent = bot.send_voice(user_id, file["file_id"], caption=file.get("caption", ""), reply_markup=markup)
            elif file.get("file_type") == "animation":
                sent = bot.send_animation(user_id, file["file_id"], caption=file.get("caption", ""), reply_markup=markup)
            elif file.get("file_type") == "sticker":
                sent = bot.send_sticker(user_id, file["file_id"])
            elif file.get("file_type") == "video_note":
                sent = bot.send_video_note(user_id, file["file_id"])
            elif file.get("file_type") == "text":
                sent = bot.send_message(user_id, file.get("text", ""), reply_markup=markup)
            if sent:
                msg_ids.append(sent.message_id)

            # === سرعت ارسال بهینه و هوشمند (بدون بلاک شدن) ===
            if idx > 0 and idx % 20 == 0:
                time.sleep(1)
            elif idx > 0 and idx % 5 == 0:
                time.sleep(0.2)
            else:
                time.sleep(0.05)
            # =========================================================

        except Exception as e:
            logger.error(f"خطا در ارسال فایل {idx} به کاربر {user_id}: {e}", exc_info=True)
            try:
                bot.send_message(user_id, f"❌ خطا در ارسال: {e}")
            except Exception:
                pass

    # ارسال آخرین گروه عکس
    if photo_group:
        try:
            sent_msgs = bot.send_media_group(user_id, photo_group)
            msg_ids.extend([m.message_id for m in sent_msgs])
        except Exception as e:
            logger.error(f"خطا در ارسال گروه عکس: {e}", exc_info=True)

    # ارسال متن هشدار uploader (قابل تنظیم توسط ادمین)
    try:
        notice = get_template("uploader_notice", user_id=user_id)
        if notice:
            bot.send_message(user_id, notice, parse_mode="HTML")
    except Exception as e:
        logger.error(f"خطا در ارسال متن اطلاع‌رسانی آپلودر: {e}", exc_info=True)

    # دکمه‌های عملیاتی بعد از ارسال 🔄
    final_markup = InlineKeyboardMarkup()
    final_markup.add(InlineKeyboardButton("♻️ دانلود مجدد", callback_data=f"reload_{upload_id}"))
    bot.send_message(user_id, get_template("download_again_prompt", user_id=user_id), reply_markup=final_markup)

    # حذف پیام‌ها بعد از ۶۰ ثانیه با یک ترد برای همه کاربران جز ادمین
    if msg_ids and not is_admin(user_id):
        threading.Thread(target=delete_after_60, args=(user_id, msg_ids)).start()

# منوی اصلی (کیبورد معمولی) ⌨️
def main_menu():
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(
        KeyboardButton("📤 آپلودر"),
        KeyboardButton("⚙️ تنظیمات ربات"),
        KeyboardButton("📂 تنظیمات بکاپ")
    )
    # اضافه کردن دکمه تغییر کپشن برای ادمین‌ها
    markup.add(KeyboardButton("✂️ تغییر کپشن"))
    if is_main_admin(ADMIN_ID):
        markup.add(KeyboardButton("👥 ادمین"))
    return markup

# منوی بازگشت (کیبورد) 🔙
def return_menu():
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=1)
    markup.add(KeyboardButton("🔙 برگشت به صفحه اصلی"))
    return markup

# منوی آپلودر 📂
def uploader_menu():
    markup = InlineKeyboardMarkup()
    markup.add(
        InlineKeyboardButton("♻️ آپلودر عمومی", callback_data="up_public"),
        InlineKeyboardButton("🔒 آپلودر خصوصی", callback_data="up_private")
    )
    return markup

# منوی تنظیمات بکاپ 📂
def backup_settings_menu():
    markup = InlineKeyboardMarkup(row_width=1)  # عمودی
    markup.add(InlineKeyboardButton("دریافت بکاپ 🔐", callback_data="admin_get_backup"))
    markup.add(InlineKeyboardButton("آپلود بکاپ 🗃", callback_data="admin_upload_backup"))
    markup.add(InlineKeyboardButton("🔙 برگشت به صفحه اصلی", callback_data="back_to_start"))
    return markup

# منوی آپشن‌های بعد از ارسال فایل‌های تغییر کپشن
def caption_action_menu():
    # سه دکمه: حذف متن، جایگذاری متن، و پایان تغییر کپشن (ارسال فایل‌ها)
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("🗑 حذف متن", callback_data="cap_remove"))
    markup.add(InlineKeyboardButton("♻️ جایگذاری متن", callback_data="cap_replace"))
    markup.add(InlineKeyboardButton("✅️ پایان تغییر کپشن", callback_data="finish_caption_session"))
    return markup

# منوی اصلی کاربر
def user_main_menu():
    markup = InlineKeyboardMarkup()
    markup.add(
        InlineKeyboardButton("🛒 تهیه اشتراک", callback_data="buy_subscription"),
        InlineKeyboardButton("✅ وضعیت اشتراک", callback_data="check_subscription")
    )
    return markup

# منوی تغییر متون ربات - اکنون لیست تمام کلیدها (از TEXT_TEMPLATES) را نمایش می‌دهد
def edit_texts_menu():
    markup = InlineKeyboardMarkup(row_width=1)
    # اگر بخواهیم ترتیب مشخص داشته باشیم می‌توانیم sorted(TEXT_TEMPLATES)
    for key in TEXT_TEMPLATES.keys():
        title = key.replace("_", " ").title()
        markup.add(InlineKeyboardButton(title, callback_data=f"edit_text_{key}"))
    markup.add(InlineKeyboardButton("🔙 برگشت به صفحه اصلی", callback_data="back_to_start"))
    return markup

# /start 👋
@bot.message_handler(commands=['start'])
def start(msg):
    user_id = msg.from_user.id
    logger.debug(f"کاربر {user_id} دستور /start را ارسال کرد: {msg.text}")

    # اگر لینک آپلود باشه
    if len(msg.text.split()) > 1 and msg.text.split()[1].startswith("upload_"):
        uid = msg.text.split()[1].split("upload_")[1]
        send_upload_files(user_id, uid)
        return

    # اگر ادمین باشه
    if is_admin(user_id):
        bot.send_message(user_id, get_template("main_page", user_id=user_id), reply_markup=main_menu(), parse_mode="HTML")
        return

    # کاربر عادی
    bot.send_message(user_id, get_template("purchase_intro", user_id=user_id), reply_markup=user_main_menu(), parse_mode="HTML")

# هندلر اصلی برای تمام پیام‌ها (غیر از دستورات)
@bot.message_handler(content_types=['text', 'photo', 'video', 'document', 'audio', 'voice',
                                     'animation', 'sticker', 'video_note', 'location', 'contact'])
def master_message_handler(msg):
    user_id = msg.from_user.id
    state = user_states.get(user_id, STATES["IDLE"])

    if is_admin(user_id) and state == STATES["REPLYING_TO_USER"]:
        forward_admin_message(msg)
        return

    if is_admin(user_id) and state == STATES["EDITING_CAPTION"] and msg.content_type == 'text':
        handle_caption_edit(msg)
        user_states[user_id] = STATES["IDLE"]
        return

    # اگر ادمین در حالت جمع‌آوری فایل‌های تغییر کپشن باشد، قبل از حالت آپلود معمولی بررسی کن
    if is_admin(user_id) and state == STATES["BULK_EDITING_CAPTIONS"]:
        handle_caption_upload_file(msg)
        return

    if is_admin(user_id) and state == STATES["AWAITING_BACKUP"] and msg.content_type == 'document':
        handle_backup_upload(msg)
        user_states[user_id] = STATES["IDLE"]
        return

    if not is_admin(user_id) and state == STATES["AWAITING_RECEIPT"]:
        handle_receipt_submission(msg)
        user_states[user_id] = STATES["IDLE"]
        return

    # مدیریت حالت‌های مربوط به تغییر کپشن پس از انتخاب نوع عمل
    if is_admin(user_id) and state == STATES["AWAITING_REMOVE_TEXT"]:
        handle_remove_text_message(msg)
        return

    if is_admin(user_id) and state == STATES["AWAITING_REPLACE_FIND"]:
        handle_replace_find_message(msg)
        return

    if is_admin(user_id) and state == STATES["AWAITING_REPLACE_REPL"]:
        handle_replace_replacement_message(msg)
        return

    # مدیریت ویرایش متون ربات
    if is_admin(user_id) and state == STATES["EDITING_TEMPLATE"] and msg.content_type == 'text':
        handle_template_edit_message(msg)
        return

    # دریافت ادمین جدید (فقط ادمین اصلی)
    if state == "awaiting_new_admin" and is_main_admin(user_id):
        new_admin_id = None
        if hasattr(msg, 'forward_from') and getattr(msg, 'forward_from'):
            new_admin_id = msg.forward_from.id
        elif msg.text and msg.text.strip().isdigit():
            new_admin_id = int(msg.text.strip())

        if new_admin_id:
            if new_admin_id in ADMINS:
                bot.reply_to(msg, "⚠️ این کاربر قبلاً ادمین است.")
            else:
                ADMINS.add(new_admin_id)
                schedule_backup()
                user = get_user_info(new_admin_id)
                bot.reply_to(msg, f"✅ ادمین جدید اضافه شد:\n👑 {user['full_name']} (`{new_admin_id}`)", parse_mode="Markdown")
                notify_user(new_admin_id, "🎉 تبریک! شما به عنوان ادمین ربات منصوب شدید 👑")
        else:
            bot.reply_to(msg, "❌ کاربر شناسایی نشد! لطفاً پیام را فوروارد کنید یا آیدی عددی بفرستید.")

        user_states[user_id] = STATES["IDLE"]
        return

    # پیام‌های عادی
    handle_normal_message(msg)

def handle_normal_message(msg):
    text = msg.text or ""
    user_id = msg.from_user.id

    # فقط ادمین می‌تونه از این دکمه استفاده کنه و به منوی ادمین برگرده
    if text == "🔙 برگشت به صفحه اصلی" and is_admin(user_id):
        user_states[user_id] = STATES["IDLE"]
        temp_key = f"temp_{user_id}"
        cat_key = f"caption_temp_{user_id}"
        if temp_key in upload_sessions:
            try:
                bot.delete_message(msg.chat.id, upload_sessions[temp_key].get("status_message_id"))
            except Exception:
                pass
            del upload_sessions[temp_key]
        if cat_key in caption_sessions:
            try:
                bot.delete_message(msg.chat.id, caption_sessions[cat_key].get("status_message_id"))
            except Exception:
                pass
            del caption_sessions[cat_key]
        if user_id in backup_sessions:
            del backup_sessions[user_id]
        if user_id in pending_receipts:
            del pending_receipts[user_id]
        bot.send_message(msg.chat.id, get_template("main_page", user_id=user_id), reply_markup=main_menu(), parse_mode="HTML")
        return

    # اگر کاربر عادی بود و دکمه "برگشت به صفحه اصلی" رو زد
    if text == "🔙 برگشت به صفحه اصلی" and not is_admin(user_id):
        user_states[user_id] = STATES["IDLE"]
        if user_id in pending_receipts:
            del pending_receipts[user_id]
        bot.send_message(
            msg.chat.id,
            get_template("purchase_intro", user_id=user_id),
            reply_markup=user_main_menu(),
            parse_mode="HTML"
        )
        return

    # بقیه دستورات فقط برای ادمین
    if is_admin(user_id):
        if text == "📤 آپلودر":
            uploader_entry(msg)
        elif text == "⚙️ تنظیمات ربات":
            settings_entry(msg)
        elif text == "📂 تنظیمات بکاپ":
            backup_entry(msg)
        elif text == "👥 ادمین" and is_main_admin(user_id):
            admin_panel_entry(msg)
        elif text == "✂️ تغییر کپشن":
            start_bulk_caption_change(msg)
        # دکمه ای برای ارسال نهایی تغییرات (کیبوردی داخل جلسات تغییر کپشن)
        elif text == "✅ پایان تغییر کپشن":
            temp_key = f"caption_temp_{user_id}"
            if temp_key in caption_sessions and caption_sessions[temp_key].get("files"):
                send_caption_session_files(user_id, temp_key)
                try:
                    del caption_sessions[temp_key]
                except Exception:
                    pass
                user_states[user_id] = STATES["IDLE"]
                bot.send_message(msg.chat.id, get_template("main_page", user_id=user_id), reply_markup=main_menu(), parse_mode="HTML")
            else:
                bot.reply_to(msg, "هیچ جلسه‌ای برای تغییر کپشن فعال نیست.", reply_markup=main_menu())
        elif text == "تغییر متن های ربات":
            bot.send_message(user_id, "ویرایش متون ربات - یکی را انتخاب کنید:", reply_markup=edit_texts_menu())

def handle_upload_file(msg):
    # اگر کاربر در حالت آپلود هست و خواست برگشت بزنه، این متن نباید به عنوان فایل ذخیره بشه
    if msg.content_type == "text" and msg.text == "🔙 برگشت به صفحه اصلی" and is_admin(msg.from_user.id):
        # بازگشت به منوی اصلی ادمین
        user_states[msg.from_user.id] = STATES["IDLE"]
        temp_key = f"temp_{msg.from_user.id}"
        if temp_key in upload_sessions:
            try:
                bot.delete_message(msg.chat.id, upload_sessions[temp_key].get("status_message_id"))
            except Exception:
                pass
            del upload_sessions[temp_key]
        bot.send_message(msg.chat.id, get_template("main_page", user_id=msg.from_user.id), reply_markup=main_menu(), parse_mode="HTML")
        return

    temp_key = f"temp_{msg.from_user.id}"
    if temp_key not in upload_sessions or upload_sessions[temp_key].get("state") != "uploading":
        return

    MAX_FILES = 50
    if len(upload_sessions[temp_key].get("files", [])) >= MAX_FILES:
        bot.reply_to(msg, f"❌ حداکثر {MAX_FILES} فایل می‌توانید آپلود کنید.")
        return

    file_info = {}
    file_id = None
    if msg.content_type == "text":
        # متن‌های کیبوردی خاص را فیلتر می‌کنیم
        if msg.text.strip() == "🔙 برگشت به صفحه اصلی":
            # handled above
            return
        file_info = {"file_type": "text", "text": msg.text}
    else:
        if msg.content_type == "photo" and hasattr(msg, 'photo'):
            file_id = msg.photo[-1].file_id
        elif msg.content_type == "video" and hasattr(msg, 'video'):
            file_id = msg.video.file_id
        elif msg.content_type == "document" and hasattr(msg, 'document'):
            file_id = msg.document.file_id
        elif msg.content_type == "audio" and hasattr(msg, 'audio'):
            file_id = msg.audio.file_id
        elif msg.content_type == "voice" and hasattr(msg, 'voice'):
            file_id = msg.voice.file_id
        elif msg.content_type == "animation" and hasattr(msg, 'animation'):
            file_id = msg.animation.file_id
        elif msg.content_type == "sticker" and hasattr(msg, 'sticker'):
            file_id = msg.sticker.file_id
        elif msg.content_type == "video_note" and hasattr(msg, 'video_note'):
            file_id = msg.video_note.file_id

        if file_id:
            file_info = {"file_id": file_id, "file_type": msg.content_type, "caption": getattr(msg, "caption", "") or ""}

    if file_info:
        upload_sessions[temp_key].setdefault("files", []).append(file_info)

    reply_text = f"فایل {len(upload_sessions[temp_key].get('files', []))} دریافت شد. ✅"
    sent_reply = bot.reply_to(msg, reply_text)

    markup = InlineKeyboardMarkup()
    markup.add(
        InlineKeyboardButton("خروج از آپلود ❌", callback_data="cancel_upload"),
        InlineKeyboardButton("پایان ارسال فایل ✅", callback_data="finish_upload")
    )
    try:
        bot.edit_message_reply_markup(
            chat_id=msg.chat.id,
            message_id=sent_reply.message_id,
            reply_markup=markup
        )
    except Exception:
        pass

def handle_caption_upload_file(msg):
    # این تابع مخصوص جمع‌آوری فایل‌ها برای تغییر کپشن هست
    admin_id = msg.from_user.id
    # جلوگیری از ذخیره شدن متن برگشت به عنوان فایل
    if msg.content_type == "text" and msg.text == "🔙 برگشت به صفحه اصلی" and is_admin(admin_id):
        user_states[admin_id] = STATES["IDLE"]
        cat_key = f"caption_temp_{admin_id}"
        if cat_key in caption_sessions:
            try:
                bot.delete_message(msg.chat.id, caption_sessions[cat_key].get("status_message_id"))
            except Exception:
                pass
            del caption_sessions[cat_key]
        bot.send_message(msg.chat.id, get_template("main_page", user_id=admin_id), reply_markup=main_menu(), parse_mode="HTML")
        return

    temp_key = f"caption_temp_{admin_id}"
    if temp_key not in caption_sessions or caption_sessions[temp_key].get("state") != "uploading":
        return

    MAX_FILES = 200
    if len(caption_sessions[temp_key].get("files", [])) >= MAX_FILES:
        bot.reply_to(msg, f"❌ حداکثر {MAX_FILES} فایل می‌توانید ارسال کنید.")
        return

    file_info = {}
    file_id = None
    if msg.content_type == "text":
        file_info = {"file_type": "text", "text": msg.text}
    else:
        if msg.content_type == "photo" and hasattr(msg, 'photo'):
            file_id = msg.photo[-1].file_id
        elif msg.content_type == "video" and hasattr(msg, 'video'):
            file_id = msg.video.file_id
        elif msg.content_type == "document" and hasattr(msg, 'document'):
            file_id = msg.document.file_id
        elif msg.content_type == "audio" and hasattr(msg, 'audio'):
            file_id = msg.audio.file_id
        elif msg.content_type == "voice" and hasattr(msg, 'voice'):
            file_id = msg.voice.file_id
        elif msg.content_type == "animation" and hasattr(msg, 'animation'):
            file_id = msg.animation.file_id
        elif msg.content_type == "sticker" and hasattr(msg, 'sticker'):
            file_id = msg.sticker.file_id
        elif msg.content_type == "video_note" and hasattr(msg, 'video_note'):
            file_id = msg.video_note.file_id

        if file_id:
            file_info = {"file_id": file_id, "file_type": msg.content_type, "caption": getattr(msg, "caption", "") or ""}

    if file_info:
        caption_sessions[temp_key].setdefault("files", []).append(file_info)

    reply_text = f"فایل {len(caption_sessions[temp_key].get('files', []))} دریافت شد. ✅"
    sent_reply = bot.reply_to(msg, reply_text)

    # دکمه‌های کیبوردی برای جلسه تغییر کپشن: یک دکمه برگشت کیبوردی که عملیات را کامل کنسل می‌کند
    kb = ReplyKeyboardMarkup(resize_keyboard=True, row_width=1)
    kb.add(KeyboardButton("🔙 برگشت به صفحه اصلی"))
    try:
        # Inform admin separately
        bot.send_message(msg.chat.id, "در جلسه تغییر کپشن هستید. برای کنسل از دکمه کیبوردی استفاده کنید.", reply_markup=kb)
    except Exception:
        pass

    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("خروج از تغییر کپشن ❌", callback_data="cancel_caption_change"))
    markup.add(InlineKeyboardButton("پایان ارسال فایل ✅", callback_data="finish_caption_change"))
    try:
        bot.edit_message_reply_markup(chat_id=msg.chat.id, message_id=sent_reply.message_id, reply_markup=markup)
    except Exception:
        pass

def start_bulk_caption_change(msg):
    if not is_admin(msg.from_user.id): return
    admin_id = msg.from_user.id
    user_states[admin_id] = STATES["BULK_EDITING_CAPTIONS"]
    temp_key = f"caption_temp_{admin_id}"
    caption_sessions[temp_key] = {
        "files": [],
        "state": "uploading",
        "status_message_id": None,
        "pending_action": None,
        "pending_find": None
    }

    text = (
        "✂️ لطفا فایل هایی که میخواهید کپشن شون رو تغییر بدید ارسال کنید.\n\n"
        "میتوانید انواع فایل‌ها را ارسال کنید: عکس، ویدیو، صدا، گیف، استیکر، متن و ..."
    )

    # دکمه کیبوردی که فقط برای خروج از جلسه تغییر کپشن هست (کیبوردی برگشت به صفحه اصلی)
    kb = ReplyKeyboardMarkup(resize_keyboard=True, row_width=1)
    kb.add(KeyboardButton("🔙 برگشت به صفحه اصلی"))
    sent_message = bot.send_message(chat_id=msg.chat.id, text=text, reply_markup=kb)
    caption_sessions[temp_key]["status_message_id"] = sent_message.message_id

# تابع مدیریت ارسال فیش‌ها (مثل قبل)
def handle_receipt_submission(msg):
    user_id = msg.from_user.id
    pr = pending_receipts.get(user_id)
    if not pr:
        bot.reply_to(msg, "❌ هیچ فیشی در انتظار نیست.", reply_markup=return_menu())
        return
    if pr.get("attempts", 0) > 0:
        bot.reply_to(msg, "شما قبلاً فیش ارسال کردید. لطفاً منتظر بررسی ادمین باشید.", reply_markup=return_menu())
        return

    plan = pr.get("plan")
    user_info = get_user_info(user_id)

    plan_names = {
        "sub_1month": "یک ماه",
        "sub_2month": "دو ماه",
        "sub_6month": "شش ماه"
    }
    duration_persian = plan_names.get(plan, "نامشخص")

    try:
        forwarded = bot.copy_message(ADMIN_ID, msg.chat.id, msg.message_id)

        receipt_text = (
            f"⚙️ فیش واریزی ⚙️\n"
            f"ارسال شده توسط: {user_info['full_name']}\n"
            f"🔸 آیدی عددی کاربر: <code>{user_info['user_id']}</code>\n"
            f"🔹 آیدی تلگرام: {user_info['username']}\n"
            f"📆 نوع اشتراک: {duration_persian}"
        )

        markup = InlineKeyboardMarkup()
        markup.add(
            InlineKeyboardButton("✅ تایید", callback_data=f"approve_{user_id}_{plan}"),
            InlineKeyboardButton("🚫 رد", callback_data=f"reject_{user_id}")
        )
        markup.add(InlineKeyboardButton("📩 پاسخ به کاربر", callback_data=f"reply_to_{user_id}"))

        bot.send_message(
            ADMIN_ID,
            receipt_text,
            reply_to_message_id=forwarded.message_id,
            reply_markup=markup,
            parse_mode="HTML"
        )

        pr["duration_persian"] = duration_persian

        user_markup = InlineKeyboardMarkup()
        user_markup.add(InlineKeyboardButton("🔙 صفحه اصلی", callback_data="back_to_start"))
        bot.reply_to(
            msg,
            "✅ فیش واریزی شما دریافت شد و برای بررسی به ادمین ارسال شد.\n"
            "لطفاً منتظر فعال‌سازی اشتراک خود باشید. 🌹",
            reply_markup=user_markup
        )

        pr["attempts"] = 1

    except Exception as e:
        logger.error(f"خطا در کپی پیام به ادمین: {e}", exc_info=True)
        bot.reply_to(msg, f"❌ خطا در ارسال فیش: {str(e)}. لطفاً دوباره تلاش کنید.", reply_markup=return_menu())

def handle_caption_edit(msg):
    if msg.from_user.id not in editing_caption:
        return
    edit_info = editing_caption.get(msg.from_user.id)
    if not edit_info:
        return
    upload_id = edit_info.get("upload_id")
    idx = edit_info.get("idx")
    if upload_id in upload_sessions and 0 <= idx < len(upload_sessions[upload_id].get("files", [])):
        upload_sessions[upload_id]["files"][idx]["caption"] = (msg.text or "")[:1024]
        schedule_backup()
        bot.reply_to(msg, "✅ کپشن با موفقیت تغییر کرد!")
    if msg.from_user.id in editing_caption:
        del editing_caption[msg.from_user.id]

def handle_backup_upload(msg):
    user_id = msg.from_user.id
    if not msg.document or not getattr(msg.document, "file_name", "").endswith(".json"):
        bot.reply_to(msg, "لطفاً فقط فایل JSON بکاپ ارسال کنید.")
        return
    try:
        file_info = bot.get_file(msg.document.file_id)
        downloaded_file = bot.download_file(file_info.file_path)
        backup_data = json.loads(downloaded_file)
        # Update global structures safely
        new_uploads = clean_upload_sessions(backup_data.get("upload_sessions", {}))
        upload_sessions.update(new_uploads)
        subs = clean_subscriptions(backup_data.get("subscriptions", {}))
        subscriptions.update(subs)
        admins_list = backup_data.get("admins", [])
        if isinstance(admins_list, list):
            ADMINS.update({int(uid) for uid in admins_list if isinstance(uid, (int, str))})
        ADMINS.add(ADMIN_ID)
        saved_texts = backup_data.get("text_templates", {})
        if isinstance(saved_texts, dict):
            TEXT_TEMPLATES.update(saved_texts)
        schedule_backup()
        bot.reply_to(msg, "فایل بکاپ دریافت شد و ربات به روز رسانی شد ♻️", reply_markup=main_menu())
    except Exception as e:
        logger.error(f"خطا در لود بکاپ: {e}", exc_info=True)
        bot.reply_to(msg, "خطا در خواندن فایل بکاپ! لطفاً فایل معتبر ارسال کنید.", reply_markup=main_menu())

def forward_admin_message(message):
    if message.from_user.id not in admin_replying_to:
        return
    target_user = admin_replying_to[message.from_user.id]["user_id"]
    original_msg_id = admin_replying_to[message.from_user.id].get("original_msg_id")
    original_chat_id = admin_replying_to[message.from_user.id].get("chat_id")

    try:
        sent_msg = None

        if message.content_type == "text":
            sent_msg = bot.send_message(target_user, message.text)
        elif getattr(message, "photo", None):
            sent_msg = bot.send_photo(target_user, message.photo[-1].file_id, caption=getattr(message, "caption", None))
        elif getattr(message, "video", None):
            sent_msg = bot.send_video(target_user, message.video.file_id, caption=getattr(message, "caption", None))
        elif getattr(message, "document", None):
            sent_msg = bot.send_document(target_user, message.document.file_id, caption=getattr(message, "caption", None))
        else:
            # fallback: copy message
            try:
                sent_msg = bot.copy_message(target_user, message.from_user.id, message.message_id)
            except Exception:
                pass

        if sent_msg:
            bot.send_message(
                target_user,
                "ارسال شده توسط ادمین 👤",
                reply_to_message_id=getattr(sent_msg, "message_id", None)
            )

        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("برگشت به صفحه اصلی", callback_data="back_to_start"))
        bot.reply_to(message, "پیام با موفقیت ارسال شد ✅", reply_markup=markup)

        # برگرداندن پیام اصلی فیش به حالت اولیه
        if original_msg_id and original_chat_id:
            try:
                user_info = get_user_info(target_user)
                plan = pending_receipts.get(target_user, {}).get("plan", "نامشخص")
                duration = {"sub_1month": "یک ماه", "sub_2month": "دو ماه", "sub_6month": "شش ماه"}.get(plan, "نامشخص")
                receipt_text = (
                    f"⚙️ فیش واریزی ⚙️\n"
                    f"ارسال شده توسط: {user_info['full_name']}\n"
                    f"🔸 آیدی عددی کاربر: <code>{user_info['user_id']}</code>\n"
                    f"🔹 آیدی تلگرام: {user_info['username']}\n"
                    f"📆 نوع اشتراک: {duration}"
                )
                reply_markup = InlineKeyboardMarkup()
                reply_markup.add(
                    InlineKeyboardButton("✅ تایید", callback_data=f"approve_{target_user}_{plan}"),
                    InlineKeyboardButton("🚫 رد", callback_data=f"reject_{target_user}")
                )
                reply_markup.add(InlineKeyboardButton("📩 پاسخ به کاربر", callback_data=f"reply_to_{target_user}"))

                bot.edit_message_text(
                    chat_id=original_chat_id,
                    message_id=original_msg_id,
                    text=receipt_text,
                    reply_markup=reply_markup,
                    parse_mode="HTML"
                )
            except Exception as e:
                logger.error(f"خطا در برگرداندن پیام اصلی پس از ارسال: {e}", exc_info=True)

        # خودکار لغو حالت
        if message.from_user.id in admin_replying_to:
            del admin_replying_to[message.from_user.id]
        user_states[message.from_user.id] = STATES["IDLE"]

        logger.debug(f"پیام ادمین به کاربر {target_user} ارسال شد و حالت پاسخ‌دهی لغو شد")

    except Exception as e:
        bot.reply_to(message, f"خطا در ارسال: {e}")
        logger.error(f"خطا در ارسال پیام به {target_user}: {e}", exc_info=True)

# دکمه‌های آپلودر 🔄
@bot.callback_query_handler(func=lambda c: c.data in ["up_public", "up_private"])
def start_uploader(call):
    if not is_admin(call.from_user.id): return
    user_states[call.from_user.id] = STATES["UPLOADING_FILES"]
    typ = "عمومی" if call.data == "up_public" else "خصوصی"
    temp_key = f"temp_{call.from_user.id}"
    upload_sessions[temp_key] = {
        "files": [],
        "state": "uploading",
        "type": "public" if call.data == "up_public" else "private",
        "status_message_id": None
    }

    text = f"📤 آپلودر {typ} انتخاب شد. لطفاً فایل‌هایی که می‌خواهید آپلود کنید را ارسال کنید. وقتی تمام فایل‌ها را ارسال کردید، روی دکمه 'پایان ارسال فایل' کلیک کنید."
    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except Exception:
        pass

    sent_message = bot.send_message(
        chat_id=call.message.chat.id,
        text=text,
        reply_markup=return_menu()
    )
    upload_sessions[temp_key]["status_message_id"] = sent_message.message_id

# اتمام آپلود ✅
@bot.callback_query_handler(func=lambda c: c.data == "finish_upload")
def finish_upload(call):
    if not is_admin(call.from_user.id): return
    temp_key = f"temp_{call.from_user.id}"
    if temp_key not in upload_sessions or not upload_sessions[temp_key].get("files"):
        bot.answer_callback_query(call.id, "هیچ فایلی ارسال نشده! ❌")
        return

    session = upload_sessions[temp_key]
    upload_type = "عمومی" if session.get("type") == "public" else "خصوصی"
    uid = uuid.uuid4().hex

    upload_sessions[uid] = {
        "files": session.get("files", []).copy(),
        "created_at": datetime.now(),
        "views": 0,
        "visits": [],
        "type": session.get("type", "public")
    }
    del upload_sessions[temp_key]
    schedule_backup()
    user_states[call.from_user.id] = STATES["IDLE"]

    link = f"https://t.me/{bot.get_me().username}?start=upload_{uid}"
    bot_username = f"@{bot.get_me().username}"

    message_text = render_template(TEXT_TEMPLATES.get("upload_finish_message", ""), user_id=call.from_user.id, extra={"upload_link": link, "upload_type": upload_type, "bot_username": bot_username})

    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("📎 مشاهده آپلود", url=link))

    bot.send_message(
        chat_id=call.message.chat.id,
        text=message_text,
        reply_markup=markup,
        parse_mode="HTML"
    )

    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except Exception:
        pass

# لغو آپلود ❌
@bot.callback_query_handler(func=lambda c: c.data == "cancel_upload")
def cancel_upload(call):
    if not is_admin(call.from_user.id): return
    temp_key = f"temp_{call.from_user.id}"
    if temp_key in upload_sessions:
        try:
            bot.delete_message(call.message.chat.id, upload_sessions[temp_key].get("status_message_id"))
        except Exception:
            pass
        del upload_sessions[temp_key]
    try:
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="آپلود لغو شد. ❌",
            reply_markup=None
        )
    except Exception:
        pass
    bot.send_message(call.message.chat.id, get_template("main_page", user_id=call.from_user.id), reply_markup=main_menu(), parse_mode="HTML")
    user_states[call.from_user.id] = STATES["IDLE"]

# دانلود مجدد ♻️
@bot.callback_query_handler(func=lambda c: c.data.startswith("reload_"))
def reload_upload(call):
    uid = call.data.split("_", 1)[1]
    send_upload_files(call.from_user.id, uid)

# دریافت بکاپ توسط ادمین
@bot.callback_query_handler(func=lambda c: c.data == "admin_get_backup")
def admin_get_backup(call):
    if not is_admin(call.from_user.id):
        return

    if not os.path.exists(BACKUP_FILE):
        bot.answer_callback_query(call.id, "فایل بکاپ موجود نیست!", show_alert=True)
        return

    # تاریخ شمسی فعلی
    persian_date = to_persian_datetime(datetime.now())

    try:
        with open(BACKUP_FILE, 'rb') as f:
            bot.send_document(
                chat_id=call.from_user.id,
                document=f,
                caption=f"فایل بکاپ [{persian_date}] ارسال گردید",
                reply_markup=InlineKeyboardMarkup().add(
                    InlineKeyboardButton("🔙 برگشت به صفحه اصلی", callback_data="back_to_start")
                )
            )
        bot.answer_callback_query(call.id, "بکاپ ارسال شد")
    except Exception as e:
        logger.error(f"خطا در ارسال بکاپ: {e}", exc_info=True)
        bot.answer_callback_query(call.id, "خطا در ارسال فایل!", show_alert=True)

# درخواست آپلود بکاپ
@bot.callback_query_handler(func=lambda c: c.data == "admin_upload_backup")
def admin_upload_backup_prompt(call):
    if not is_admin(call.from_user.id):
        return

    user_states[call.from_user.id] = STATES["AWAITING_BACKUP"]  # حالت انتظار فایل

    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔙 برگشت به صفحه اصلی", callback_data="back_to_start"))

    bot.send_message(
        chat_id=call.from_user.id,
        text="لطفا فایل بکاپ را ارسال کنید 📥",
        reply_markup=markup
    )
    bot.answer_callback_query(call.id, "در انتظار فایل بکاپ...")

# مدیریت دکمه‌های اشتراک
@bot.callback_query_handler(func=lambda c: c.data == "buy_subscription")
def buy_subscription(call):
    user_id = call.from_user.id
    bot.answer_callback_query(call.id, "طرح‌های اشتراک در حال نمایش است.")

    message = get_template("purchase_intro", user_id=user_id)
    markup = InlineKeyboardMarkup()
    markup.row(InlineKeyboardButton("اشتراک یک ماه 💵", callback_data="sub_1month"))
    markup.row(InlineKeyboardButton("اشتراک دو ماه 💵", callback_data="sub_2month"))
    markup.row(InlineKeyboardButton("اشتراک شش ماه 💵", callback_data="sub_6month"))
    markup.row(InlineKeyboardButton("🔙 بازگشت به صفحه اصلی", callback_data="back_to_start"))

    bot.send_message(user_id, message, reply_markup=markup, parse_mode="HTML")

@bot.callback_query_handler(func=lambda c: c.data == "check_subscription")
def check_user_subscription(call):
    bot.answer_callback_query(call.id, "مشخصات اشتراک شما در حال نمایش است.")
    bot.send_message(call.from_user.id, format_subscription_info(call.from_user.id), reply_markup=return_menu(), parse_mode="HTML")

@bot.callback_query_handler(func=lambda c: c.data in ["sub_1month", "sub_2month", "sub_6month"])
def handle_subscription_plan(call):
    user_id = call.from_user.id
    user_info = get_user_info(user_id)
    plan = call.data

    # Use Persian timestamp here
    date_str = to_persian_datetime(datetime.now())

    if plan == "sub_1month":
        duration = "یک ماه"
        amount = "60,000 شصت هزار تومان"
    elif plan == "sub_2month":
        duration = "دو ماه"
        amount = "100,000 صد هزار تومان"
    else:
        duration = "شش ماه"
        amount = "200,000 دویست هزار تومان"

    message = (
        f"💳 فاکتور عضویت VIP چنل فیلم و سریال 🎬\n\n"
        f"👤 نام: {user_info['full_name']}\n"
        f"📅 تاریخ: {date_str}\n"
        f"📆 مدت عضویت: {duration}\n"
        f"💰 مبلغ: {amount}\n\n"
        f"💳 لطفاً مبلغ را به شماره کارت [6037697610437318 نوری] واریز کرده\n\n"
        f"و عکس فیش واریزی را برای ربات ارسال کنید و سپس کمی منتظر بمانید تا اشتراک شما فعال شود 🌹\n\n"
        f"نکته: از ارسال فیش فیک خودداری فرمایید چون مورد تأیید قرار نمی‌گیرد 🙏🏻🌹"
    )

    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("📤 ارسال فیش واریزی", callback_data=f"send_receipt_{plan}"))
    markup.add(InlineKeyboardButton("🔙 برگشت به صفحه اصلی", callback_data="back_to_start"))

    try:
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=message,
            reply_markup=markup
        )
    except Exception as e:
        logger.error(f"خطا در ویرایش پیام فاکتور: {e}", exc_info=True)
    bot.answer_callback_query(call.id, f"فاکتور {duration} صادر شد.")

@bot.callback_query_handler(func=lambda c: c.data.startswith("send_receipt_"))
def prompt_for_receipt(call):
    user_id = call.from_user.id
    plan = call.data.split("_", 2)[2]  # اصلاح: split با maxsplit
    pending_receipts[user_id] = {"plan": plan, "state": "awaiting_receipt", "attempts": 0}
    user_states[user_id] = STATES["AWAITING_RECEIPT"]

    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔙 برگشت به صفحه اصلی", callback_data="back_to_start"))

    bot.send_message(
        user_id,
        get_template("receipt_prompt", user_id=user_id),
        reply_markup=markup
    )
    bot.answer_callback_query(call.id, "در انتظار فیش واریزی...")

# برگشت به صفحه اصلی 🔙
@bot.callback_query_handler(func=lambda c: c.data == "back_to_start")
def back_to_start(call):
    user_id = call.from_user.id
    user_states[user_id] = STATES["IDLE"]
    temp_key = f"temp_{user_id}"
    cat_key = f"caption_temp_{user_id}"
    if temp_key in upload_sessions:
        del upload_sessions[temp_key]
    if cat_key in caption_sessions:
        del caption_sessions[cat_key]
    if user_id in backup_sessions:
        del backup_sessions[user_id]
    if user_id in pending_receipts:
        del pending_receipts[user_id]  # کنسل فیش

    try:
        bot.delete_message(call.message.chat.id, call.message.message_id)
    except Exception:
        pass

    if is_admin(user_id):
        bot.send_message(call.message.chat.id, get_template("main_page", user_id=user_id), reply_markup=main_menu(), parse_mode="HTML")
    else:
        bot.send_message(call.message.chat.id,
            get_template("purchase_intro", user_id=user_id),
            reply_markup=user_main_menu(),
            parse_mode="HTML"
        )

# وقتی ادمین روی "پاسخ به کاربر" کلیک کرد
@bot.callback_query_handler(func=lambda c: c.data.startswith("reply_to_"))
def enable_reply_mode(call):
    if not is_admin(call.from_user.id):
        return

    try:
        user_id = int(call.data.split("_")[2])
        admin_replying_to[call.from_user.id] = {
            "user_id": user_id,
            "original_msg_id": call.message.message_id,
            "chat_id": call.message.chat.id
        }
        user_states[call.from_user.id] = STATES["REPLYING_TO_USER"]

        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("❌ لغو پاسخ‌دهی", callback_data="cancel_reply_mode"))

        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text=f"حالت پاسخ‌دهی فعال شد\n"
                 f"کاربر هدف: <code>{user_id}</code>\n\n"
                 f"هر چیزی بفرستید مستقیماً برای کاربر ارسال میشه (بدون فوروارد)\n"
                 f"و زیرش نوشته میشه «ارسال شده توسط ادمین»\n\n"
                 f"برای لغو دکمه زیر رو بزنید.",
            reply_markup=markup,
            parse_mode="HTML"
        )
        bot.answer_callback_query(call.id, "حالت پاسخ‌دهی فعال شد")
        logger.debug(f"حالت پاسخ‌دهی برای ادمین به کاربر {user_id} فعال شد")

    except Exception as e:
        logger.error(f"خطا در فعال‌سازی پاسخ: {e}", exc_info=True)
        bot.answer_callback_query(call.id, "خطا!")

# لغو حالت پاسخ‌دهی → برگشت به پیام اصلی فیش
@bot.callback_query_handler(func=lambda c: c.data == "cancel_reply_mode")
def cancel_reply_mode(call):
    if not is_admin(call.from_user.id):
        return

    if call.from_user.id in admin_replying_to:
        target_user = admin_replying_to[call.from_user.id]["user_id"]
        original_msg_id = admin_replying_to[call.from_user.id]["original_msg_id"]
        original_chat_id = admin_replying_to[call.from_user.id]["chat_id"]
        del admin_replying_to[call.from_user.id]
        user_states[call.from_user.id] = STATES["IDLE"]

        # برگرداندن پیام اصلی فیش
        if original_msg_id and original_chat_id:
            try:
                user_info = get_user_info(target_user)
                plan = pending_receipts.get(target_user, {}).get("plan", "نامشخص")
                duration = {"sub_1month": "یک ماه", "sub_2month": "دو ماه", "sub_6month": "شش ماه"}.get(plan, "نامشخص")
                receipt_text = (
                    f"⚙️ فیش واریزی ⚙️\n"
                    f"ارسال شده توسط: {user_info['full_name']}\n"
                    f"🔸 آیدی عددی کاربر: <code>{user_info['user_id']}</code>\n"
                    f"🔹 آیدی تلگرام: {user_info['username']}\n"
                    f"📆 نوع اشتراک: {duration}"
                )
                markup = InlineKeyboardMarkup()
                markup.add(InlineKeyboardButton("✅ تایید", callback_data=f"approve_{target_user}_{plan}"),
                           InlineKeyboardButton("🚫 رد", callback_data=f"reject_{target_user}"))
                markup.add(InlineKeyboardButton("📩 پاسخ به کاربر", callback_data=f"reply_to_{target_user}"))

                bot.edit_message_text(
                    chat_id=original_chat_id,
                    message_id=original_msg_id,
                    text=receipt_text,
                    reply_markup=markup,
                    parse_mode="HTML"
                )
            except Exception as e:
                logger.error(f"خطا در برگرداندن پیام اصلی: {e}", exc_info=True)

    bot.answer_callback_query(call.id, "لغو شد")

# هندلر ویرایش کپشن (تک فایل)
@bot.callback_query_handler(func=lambda c: c.data.startswith("edit_caption_"))
def edit_caption_handler(call):
    if not is_admin(call.from_user.id): return
    parts = call.data.split("_")
    if len(parts) < 4:
        bot.answer_callback_query(call.id, "خطا")
        return
    upload_id = parts[2]
    try:
        idx = int(parts[3])
    except Exception:
        bot.answer_callback_query(call.id, "خطا در پارس ایندکس")
        return
    if upload_id not in upload_sessions or idx >= len(upload_sessions[upload_id].get("files", [])):
        bot.answer_callback_query(call.id, "❌ فایل یافت نشد")
        return
    editing_caption[call.from_user.id] = {"upload_id": upload_id, "idx": idx}
    user_states[call.from_user.id] = STATES["EDITING_CAPTION"]
    bot.send_message(call.from_user.id, "لطفاً کپشن جدید را ارسال کنید (متن ساده):")
    bot.answer_callback_query(call.id, "در انتظار کپشن جدید...")

# اتمام ارسال فایل‌های تغییر کپشن → نمایش منوی انتخاب نوع تغییر
@bot.callback_query_handler(func=lambda c: c.data == "finish_caption_change")
def finish_caption_change(call):
    if not is_admin(call.from_user.id): return
    temp_key = f"caption_temp_{call.from_user.id}"
    if temp_key not in caption_sessions or not caption_sessions[temp_key].get("files"):
        bot.answer_callback_query(call.id, "هیچ فایلی ارسال نشده!")
        return

    # آماده‌سازی برای انتخاب نوع تغییر
    user_states[call.from_user.id] = STATES["AWAITING_CAPTION_ACTION"]

    try:
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="لطفا نوع تغییری که میخواهید در کپشن ایجاد کنید را انتخاب کنید 🛠",
            reply_markup=caption_action_menu()
        )
    except Exception as e:
        logger.error(f"خطا در نمایش منوی تغییر کپشن: {e}", exc_info=True)
    bot.answer_callback_query(call.id, "لطفا نوع تغییر را انتخاب کنید")

# لغو تغییر کپشن
@bot.callback_query_handler(func=lambda c: c.data == "cancel_caption_change")
def cancel_caption_change(call):
    if not is_admin(call.from_user.id): return
    temp_key = f"caption_temp_{call.from_user.id}"
    if temp_key in caption_sessions:
        try:
            bot.delete_message(call.message.chat.id, caption_sessions[temp_key].get("status_message_id"))
        except Exception:
            pass
        del caption_sessions[temp_key]
    user_states[call.from_user.id] = STATES["IDLE"]
    try:
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="عملیات تغییر کپشن لغو شد.",
            reply_markup=None
        )
    except Exception:
        pass
    bot.send_message(call.message.chat.id, get_template("main_page", user_id=call.from_user.id), reply_markup=main_menu(), parse_mode="HTML")
    bot.answer_callback_query(call.id, "لغو شد")

@bot.callback_query_handler(func=lambda c: c.data == "cap_remove")
def cap_remove_callback(call):
    if not is_admin(call.from_user.id): return
    temp_key = f"caption_temp_{call.from_user.id}"
    if temp_key not in caption_sessions:
        bot.answer_callback_query(call.id, "جلسه‌ای برای تغییر کپشن یافت نشد.")
        return
    caption_sessions[temp_key]["pending_action"] = "remove"
    user_states[call.from_user.id] = STATES["AWAITING_REMOVE_TEXT"]
    bot.send_message(call.from_user.id, "لطفا فقط متنی که میخواهید از کپشن حذف شود را ارسال کنید ✅️", reply_markup=return_menu())
    bot.answer_callback_query(call.id, "در انتظار متن حذف...")

@bot.callback_query_handler(func=lambda c: c.data == "cap_replace")
def cap_replace_callback(call):
    if not is_admin(call.from_user.id): return
    temp_key = f"caption_temp_{call.from_user.id}"
    if temp_key not in caption_sessions:
        bot.answer_callback_query(call.id, "جلسه‌ای برای تغییر کپشن یافت نشد.")
        return
    caption_sessions[temp_key]["pending_action"] = "replace_find"
    user_states[call.from_user.id] = STATES["AWAITING_REPLACE_FIND"]
    bot.send_message(call.from_user.id, "لطفا متنی که میخواهید جایگذاری شود را ارسال کنید ✅️", reply_markup=return_menu())
    bot.answer_callback_query(call.id, "در انتظار متن برای جایگذاری...")

def handle_remove_text_message(msg):
    admin_id = msg.from_user.id
    # اگر کیبوردی برگشت رو زد: لغو کل عملیات
    if msg.content_type == "text" and msg.text == "🔙 برگشت به صفحه اصلی":
        # لغو
        temp_key = f"caption_temp_{admin_id}"
        if temp_key in caption_sessions:
            try:
                bot.delete_message(msg.chat.id, caption_sessions[temp_key].get("status_message_id"))
            except Exception:
                pass
            del caption_sessions[temp_key]
        user_states[admin_id] = STATES["IDLE"]
        bot.send_message(msg.chat.id, get_template("main_page", user_id=admin_id), reply_markup=main_menu(), parse_mode="HTML")
        return

    temp_key = f"caption_temp_{admin_id}"
    if temp_key not in caption_sessions:
        bot.reply_to(msg, "جلسه‌ای برای تغییر کپشن وجود ندارد.", reply_markup=main_menu())
        user_states[admin_id] = STATES["IDLE"]
        return

    text_to_remove = (msg.text or "").strip()
    if not text_to_remove:
        bot.reply_to(msg, "متن ارسالی خالی است. لطفاً متن معتبر ارسال کنید.", reply_markup=return_menu())
        return

    # انجام حذف متن از تمامی کپشن‌ها و متن‌ها
    files = caption_sessions[temp_key].get("files", [])
    count_changed = 0
    for f in files:
        if f.get("file_type") == "text" and "text" in f:
            if text_to_remove in f["text"]:
                f["text"] = f["text"].replace(text_to_remove, "")
                count_changed += 1
        else:
            if "caption" in f and text_to_remove in f["caption"]:
                f["caption"] = f["caption"].replace(text_to_remove, "")
                count_changed += 1

    bot.reply_to(msg, f"✅ متن مورد نظر از کپشن‌ها حذف شد.\nتعداد فایل‌هایی که تغییر کردند: {count_changed}", reply_markup=caption_action_menu())
    # بازگشت به انتخاب نوع تغییر
    user_states[admin_id] = STATES["AWAITING_CAPTION_ACTION"]
    # پاک کردن pending_action
    caption_sessions[temp_key]["pending_action"] = None

def handle_replace_find_message(msg):
    admin_id = msg.from_user.id
    # اگر کیبوردی برگشت رو زد: لغو کل عملیات
    if msg.content_type == "text" and msg.text == "🔙 برگشت به صفحه اصلی":
        temp_key = f"caption_temp_{admin_id}"
        if temp_key in caption_sessions:
            try:
                bot.delete_message(msg.chat.id, caption_sessions[temp_key].get("status_message_id"))
            except Exception:
                pass
            del caption_sessions[temp_key]
        user_states[admin_id] = STATES["IDLE"]
        bot.send_message(msg.chat.id, get_template("main_page", user_id=admin_id), reply_markup=main_menu(), parse_mode="HTML")
        return

    temp_key = f"caption_temp_{admin_id}"
    if temp_key not in caption_sessions:
        bot.reply_to(msg, "جلسه‌ای برای تغییر کپشن وجود ندارد.", reply_markup=main_menu())
        user_states[admin_id] = STATES["IDLE"]
        return

    find_text = (msg.text or "").strip()
    if not find_text:
        bot.reply_to(msg, "متن ارسالی خالی است. لطفاً متن معتبر ارسال کنید.", reply_markup=return_menu())
        return

    # ذخیره متن مورد نظر و درخواست متن جایگزین
    caption_sessions[temp_key]["pending_find"] = find_text
    caption_sessions[temp_key]["pending_action"] = "replace_repl"
    user_states[admin_id] = STATES["AWAITING_REPLACE_REPL"]
    bot.reply_to(msg, "✅ متن مورد نظر شناسایی شد. لطفا متنی که میخواهید به جای این متن قرار بگیرد ارسال کنید 🔰", reply_markup=return_menu())

def handle_replace_replacement_message(msg):
    admin_id = msg.from_user.id
    # اگر کیبوردی برگشت رو زد: لغو کل عملیات
    if msg.content_type == "text" and msg.text == "🔙 برگشت به صفحه اصلی":
        temp_key = f"caption_temp_{admin_id}"
        if temp_key in caption_sessions:
            try:
                bot.delete_message(msg.chat.id, caption_sessions[temp_key].get("status_message_id"))
            except Exception:
                pass
            del caption_sessions[temp_key]
        user_states[admin_id] = STATES["IDLE"]
        bot.send_message(msg.chat.id, get_template("main_page", user_id=admin_id), reply_markup=main_menu(), parse_mode="HTML")
        return

    temp_key = f"caption_temp_{admin_id}"
    if temp_key not in caption_sessions or not caption_sessions[temp_key].get("pending_find"):
        bot.reply_to(msg, "هیچ متنی برای جایگزینی مشخص نشده است.", reply_markup=main_menu())
        user_states[admin_id] = STATES["IDLE"]
        return

    find_text = caption_sessions[temp_key]["pending_find"]
    replacement_text = msg.text or ""

    files = caption_sessions[temp_key].get("files", [])
    count_changed = 0
    for f in files:
        if f.get("file_type") == "text" and "text" in f:
            if find_text in f["text"]:
                f["text"] = f["text"].replace(find_text, replacement_text)
                count_changed += 1
        else:
            if "caption" in f and find_text in f["caption"]:
                f["caption"] = f["caption"].replace(find_text, replacement_text)
                count_changed += 1

    # پاکسازی pending
    caption_sessions[temp_key]["pending_find"] = None
    caption_sessions[temp_key]["pending_action"] = None

    bot.reply_to(msg, f"♻️ جای‌گذاری با موفقیت انجام شد.\nتعداد فایل‌هایی که تغییر کردند: {count_changed}", reply_markup=caption_action_menu())
    user_states[admin_id] = STATES["AWAITING_CAPTION_ACTION"]

@bot.callback_query_handler(func=lambda c: c.data == "finish_caption_session")
def finish_caption_session(call):
    # این دکمه وقتی زده میشه فایل‌ها با کپشن‌های جدید برای ادمین ارسال میشن
    if not is_admin(call.from_user.id):
        return
    temp_key = f"caption_temp_{call.from_user.id}"
    if temp_key not in caption_sessions or not caption_sessions[temp_key].get("files"):
        bot.answer_callback_query(call.id, "هیچ فایلی موجود نیست.")
        return

    send_caption_session_files(call.from_user.id, temp_key)

    # پایان جلسه و بازگشت به منوی اصلی
    try:
        del caption_sessions[temp_key]
    except Exception:
        pass
    user_states[call.from_user.id] = STATES["IDLE"]
    try:
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="عملیات تغییر کپشن به اتمام رسید. فایل‌ها ارسال شد.",
            reply_markup=None
        )
    except Exception:
        pass
    bot.send_message(call.from_user.id, get_template("main_page", user_id=call.from_user.id), reply_markup=main_menu(), parse_mode="HTML")
    bot.answer_callback_query(call.id, "فایل‌ها ارسال شد")

def send_caption_session_files(admin_user_id, temp_key):
    # ارسال فایل‌ها ذخیره شده در caption_sessions[temp_key] برای ادمین
    session = caption_sessions.get(temp_key)
    if not session:
        bot.send_message(admin_user_id, "جلسه‌ای برای ارسال وجود ندارد.")
        return

    files = session.get("files", [])
    if not files:
        bot.send_message(admin_user_id, "هیچ فایلی برای ارسال وجود ندارد.")
        return

    # مشابه ارسال در send_upload_files ولی بدون دکمه‌های ویو و ویرایش برای هر فایل
    msg_ids = []
    photo_group = []
    for idx, file in enumerate(files):
        try:
            if file.get("file_type") == "photo" and len(photo_group) < 10:
                photo_group.append(InputMediaPhoto(file["file_id"], caption=file.get("caption", "") if len(photo_group) == 0 else ""))
                continue

            if photo_group:
                sent_msgs = bot.send_media_group(admin_user_id, photo_group)
                msg_ids.extend([m.message_id for m in sent_msgs])
                photo_group.clear()

            sent = None
            if file.get("file_type") == "photo":
                sent = bot.send_photo(admin_user_id, file["file_id"], caption=file.get("caption", ""))
            elif file.get("file_type") == "video":
                sent = bot.send_video(admin_user_id, file["file_id"], caption=file.get("caption", ""), supports_streaming=True)
            elif file.get("file_type") == "document":
                sent = bot.send_document(admin_user_id, file["file_id"], caption=file.get("caption", ""))
            elif file.get("file_type") == "audio":
                sent = bot.send_audio(admin_user_id, file["file_id"], caption=file.get("caption", ""))
            elif file.get("file_type") == "voice":
                sent = bot.send_voice(admin_user_id, file["file_id"], caption=file.get("caption", ""))
            elif file.get("file_type") == "animation":
                sent = bot.send_animation(admin_user_id, file["file_id"], caption=file.get("caption", ""))
            elif file.get("file_type") == "sticker":
                sent = bot.send_sticker(admin_user_id, file["file_id"])
            elif file.get("file_type") == "video_note":
                sent = bot.send_video_note(admin_user_id, file["file_id"])
            elif file.get("file_type") == "text":
                sent = bot.send_message(admin_user_id, file.get("text", ""))

            if sent:
                msg_ids.append(sent.message_id)

            # نرخ ارسال ملایم
            if idx > 0 and idx % 20 == 0:
                time.sleep(1)
            elif idx > 0 and idx % 5 == 0:
                time.sleep(0.2)
            else:
                time.sleep(0.05)

        except Exception as e:
            logger.error(f"خطا در ارسال فایل نشست کپشن به ادمین {admin_user_id}: {e}", exc_info=True)

    if photo_group:
        try:
            sent_msgs = bot.send_media_group(admin_user_id, photo_group)
            msg_ids.extend([m.message_id for m in sent_msgs])
        except Exception as e:
            logger.error(f"خطا در ارسال گروه عکس نهایی: {e}", exc_info=True)

    bot.send_message(admin_user_id, "✅ فایل‌ها با کپشن‌های جدید ارسال شدند.", reply_markup=main_menu())

# ---- جدید: هندلرهای ویرایش متون ربات ----

@bot.callback_query_handler(func=lambda c: c.data == "edit_texts")
def edit_texts_callback(call):
    if not is_admin(call.from_user.id):
        return
    bot.edit_message_text(chat_id=call.message.chat.id, message_id=call.message.message_id,
                          text="ویرایش متون ربات - یکی را انتخاب کنید:", reply_markup=edit_texts_menu())
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("edit_text_"))
def edit_specific_text_callback(call):
    if not is_admin(call.from_user.id):
        return
    key = call.data.replace("edit_text_", "", 1)
    if key not in TEXT_TEMPLATES:
        bot.answer_callback_query(call.id, "گزینه نامعتبر")
        return

    help_text = get_template("template_help_extra", user_id=call.from_user.id)
    current = TEXT_TEMPLATES.get(key, "")
    full_msg = help_text + "\n\nمتن فعلی:\n\n" + current
    # به ادمین پیام بده و در حالت ویرایش قرار بده
    bot.send_message(call.from_user.id, full_msg, parse_mode="HTML")
    editing_template[call.from_user.id] = key
    user_states[call.from_user.id] = STATES["EDITING_TEMPLATE"]
    bot.answer_callback_query(call.id, "لطفا متن جدید را ارسال کنید (متن خام).")

def handle_template_edit_message(msg):
    admin_id = msg.from_user.id
    # اگر کیبوردی برگشت رو زد: لغو
    if msg.content_type == "text" and msg.text == "🔙 برگشت به صفحه اصلی":
        user_states[admin_id] = STATES["IDLE"]
        if admin_id in editing_template:
            del editing_template[admin_id]
        bot.send_message(admin_id, get_template("main_page", user_id=admin_id), reply_markup=main_menu(), parse_mode="HTML")
        return

    if admin_id not in editing_template:
        bot.reply_to(msg, "هیچ متنی برای ویرایش انتخاب نشده است.", reply_markup=main_menu())
        user_states[admin_id] = STATES["IDLE"]
        return

    key = editing_template[admin_id]
    new_text = msg.text or ""
    if not new_text.strip():
        bot.reply_to(msg, "متن ارسال‌شده خالی است. لطفاً متن معتبری ارسال کنید.", reply_markup=return_menu())
        return

    # ذخیره متن جدید
    TEXT_TEMPLATES[key] = new_text
    schedule_backup()
    bot.reply_to(msg, f"✅ متن '{key}' با موفقیت ذخیره شد.", reply_markup=edit_texts_menu())
    # پاکسازی حالت
    user_states[admin_id] = STATES["IDLE"]
    del editing_template[admin_id]

# منوها و ورودی‌های مدیریت ادمین
def admin_management_menu():
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("➕ افزودن ادمین جدید", callback_data="add_admin"))
    markup.add(InlineKeyboardButton("➖ حذف ادمین", callback_data="remove_admin"))
    markup.add(InlineKeyboardButton("📋 لیست ادمین‌ها", callback_data="list_admins"))
    markup.add(InlineKeyboardButton("🔙 بازگشت به صفحه اصلی", callback_data="back_to_start"))
    return markup

def show_admins_list(chat_id):
    text = "*لیست ادمین‌های ربات*\n\n"
    for idx, uid in enumerate(sorted(ADMINS), 1):
        user = get_user_info(uid)
        crown = " (ادمین اصلی)" if uid == ADMIN_ID else ""
        text += f"{idx}. `{uid}` — {user['full_name']} {crown}\n"
    text += f"\nتعداد کل: {len(ADMINS)} نفر"
    bot.send_message(chat_id, text, parse_mode="Markdown")

@bot.message_handler(func=lambda m: m.text == "👥 ادمین")
def admin_panel_entry(msg):
    if not is_main_admin(msg.from_user.id):
        bot.reply_to(msg, "❌ فقط ادمین اصلی دسترسی دارد.")
        return
    text = (
        "👑 *پنل مدیریت ادمین‌ها*\n\n"
        "از دکمه‌های زیر برای مدیریت دسترسی ادمین‌ها استفاده کنید:\n"
        "⚠️ ادمین اصلی (شما) قابل حذف نیست."
    )
    bot.send_message(msg.chat.id, text, reply_markup=admin_management_menu(), parse_mode="Markdown")

@bot.callback_query_handler(func=lambda c: c.data == "list_admins")
def list_admins_callback(call):
    if not is_main_admin(call.from_user.id): return
    show_admins_list(call.message.chat.id)
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda c: c.data == "add_admin")
def add_admin_prompt(call):
    if not is_main_admin(call.from_user.id): return
    bot.send_message(
        call.message.chat.id,
        "*افزودن ادمین جدید*\n\n"
        "لطفاً پیام کاربر را فوروارد کنید یا آیدی عددی او را ارسال کنید:",
        parse_mode="Markdown"
    )
    user_states[call.from_user.id] = "awaiting_new_admin"
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda c: c.data == "remove_admin")
def remove_admin_prompt(call):
    if not is_main_admin(call.from_user.id): return
    if len(ADMINS) <= 1:
        bot.answer_callback_query(call.id, "نمی‌تونید تنها ادمین رو حذف کنید!", show_alert=True)
        return

    markup = InlineKeyboardMarkup(row_width=1)
    for uid in sorted(ADMINS):
        if uid == ADMIN_ID: continue
        user = get_user_info(uid)
        name = user['full_name'] or "بدون نام"
        markup.add(InlineKeyboardButton(f"حذف {name} (`{uid}`)", callback_data=f"del_admin_{uid}"))
    markup.add(InlineKeyboardButton("برگشت", callback_data="back_to_start"))

    try:
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="کدام ادمین را می‌خواهید حذف کنید؟",
            reply_markup=markup,
            parse_mode="Markdown"
        )
    except Exception:
        pass

@bot.callback_query_handler(func=lambda c: c.data.startswith("del_admin_"))
def confirm_remove_admin(call):
    if not is_main_admin(call.from_user.id):
        return

    try:
        uid_str = call.data.split("_", 2)[2]
        uid = int(uid_str)
    except Exception as e:
        logger.error(f"خطا در خواندن آیدی ادمین برای حذف: {e}", exc_info=True)
        bot.answer_callback_query(call.id, "آیدی نامعتبر است!", show_alert=True)
        return

    if uid == ADMIN_ID:
        bot.answer_callback_query(call.id, "ادمین اصلی قابل حذف نیست!", show_alert=True)
        return

    if uid not in ADMINS:
        bot.answer_callback_query(call.id, "این کاربر ادمین نیست یا قبلاً حذف شده.", show_alert=True)
        return

    try:
        # برداشتن از لیست ادمین‌ها و ذخیره
        ADMINS.remove(uid)
        schedule_backup()

        # اطلاعات کاربر حذف‌شده
        removed_user = get_user_info(uid)
        removed_name = removed_user.get("full_name", "کاربر")

        # ویرایش پیام در چت ادمین اصلی (خروجی برای تاریخچه)
        try:
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text=f"🗑️ ادمین حذف شد:\n\n👤 نام: {removed_name}\n🆔 آیدی: <code>{uid}</code>",
                parse_mode="HTML"
            )
        except Exception:
            pass

        # ارسال پیام مودبانه و اطلاع‌رسانی به کاربر حذف‌شده
        removed_user_msg = (
            f"🔔 اطلاع‌رسانی مهم:\n\n"
            f"دسترسی ادمینی شما در ربات لغو شد.\n\n"
            f"👤 نام: {removed_name}\n"
            f"🆔 آیدی: <code>{uid}</code>\n\n"
            f"در صورت نیاز به توضیحات بیشتر یا درخواست تجدید دسترسی، لطفاً با ادمین اصلی تماس بگیرید.\n\n"
            f"با احترام، تیم مدیریت 🤝"
        )
        try:
            bot.send_message(uid, removed_user_msg, parse_mode="HTML")
        except Exception:
            pass

        try:
            bot.send_message(
                call.from_user.id,
                f"✅ ادمین با موفقیت حذف شد.\n\n👤 نام: {removed_name}\n🆔 آیدی: <code>{uid}</code>",
                parse_mode="HTML"
            )
        except Exception:
            pass

        try:
            for admin_id in list(ADMINS):
                if admin_id == call.from_user.id:
                    continue
                try:
                    bot.send_message(admin_id, f"اطلاع: ادمینی (👤 {removed_name}) حذف شد توسط ادمین اصلی.", parse_mode="HTML")
                except Exception:
                    pass
        except Exception:
            pass

        logger.info(f"ادمین {uid} حذف شد توسط {call.from_user.id}")

        bot.answer_callback_query(call.id, "ادمین حذف شد ✅")

    except Exception as e:
        logger.error(f"خطا در حذف ادمین: {e}", exc_info=True)
        bot.answer_callback_query(call.id, "خطا در حذف ادمین!", show_alert=True)

def uploader_entry(msg):
    if not is_admin(msg.from_user.id):
        return

    text = (
        "🔒 آپلودر خصوصی : ادمین عزیز با ارسال فایل ها در این آپلودر \n"
        "فقط کاربرانی که اشتراک ربات رو تهیه کرده‌اند به محتوای آپلودر خصوصی دسترسی دارند \n\n"
        "♻️ آپلودر عمومی : ادمین عزیز با ارسال فایل ها در این آپلودر تمام کاربران میتوانند به فایل ها دسترسی داشته باشند\n\n"
        "نوع آپلودر را انتخاب کنید: 🌐"
    )

    bot.send_message(msg.chat.id, text, reply_markup=uploader_menu())

def settings_entry(msg):
    if not is_admin(msg.from_user.id): return
    markup = InlineKeyboardMarkup()
    # اضافه کردن دکمه جدید تغییر متون ربات
    markup.add(InlineKeyboardButton("تغییر متن های ربات", callback_data="edit_texts"))
    bot.send_message(msg.chat.id, "تنظیمات ربات: 🛠️\n(از گزینه‌ها استفاده کنید)", reply_markup=markup)

def backup_entry(msg):
    if not is_admin(msg.from_user.id):
        return

    text = (
        "دریافت بکاپ 🔐: ادمین عزیز شما میتوانید با استفاده از دکمه دریافت بکاپ در صورت نیاز فایل بکاپ رو دریافت کنید.\n\n"
        "آپلود بکاپ 🗃: ادمین عزیز درصورت داشتن فایل بکاپ میتوانید با ارسال فایل اطلاعات قدیمی خود را بازیابی نمایید.\n\n"
        "لطفا یکی از دکمه های زیر رو انتخاب کنید 🔰"
    )

    bot.send_message(msg.chat.id, text, reply_markup=backup_settings_menu())

def back_to_main_handler(msg):
    if not is_admin(msg.from_user.id): return
    bot.send_message(msg.chat.id, get_template("main_page", user_id=msg.from_user.id), reply_markup=main_menu(), parse_mode="HTML")

# شروع threadهای بررسی اشتراک
threading.Thread(target=check_expired_subscriptions, daemon=True).start()
threading.Thread(target=send_subscription_warnings, daemon=True).start()
threading.Thread(target=clean_old_visits, daemon=True).start()

# شروع ربات 🚀
if __name__ == "__main__":
    print("آپلودر VIP ادمین شروع شد... 🚀")
    print(f"ADMIN_ID: {ADMIN_ID}")
    logger.info("آپلودر VIP شروع شد... 🚀")
    try:
        bot.infinity_polling(timeout=20, long_polling_timeout=20)
    except Exception as e:
        logger.critical(f"Polling متوقف شد: {e}", exc_info=True)
        time.sleep(10)
        bot.infinity_polling(timeout=20, long_polling_timeout=20)
