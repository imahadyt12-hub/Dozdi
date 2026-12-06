# -*- coding: utf-8 -*-
"""
ربات تلگرام فمیلی MTA
نصب:  pip install pyTelegramBotAPI
اجرا: python bot.py
"""
import copy
import functools
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from html import escape as esc

import telebot
from telebot import types

# ============================================================
#                         تنظیمات
# ============================================================
TOKEN = os.environ.get("BOT_TOKEN", "9168129141:AAG1ogZaGkaif_SCEAczpoEtLW1jsKcr23A")

# آیدی عددی ادمین‌ها. با دستور /myid تو همین ربات آیدی خودت رو بگیر.
# هر ادمین باید حداقل یه بار ربات رو /start کرده باشه وگرنه پیام‌ها بهش نمیرسه.
_env_admins = os.environ.get("ADMIN_IDS", "")
ADMIN_IDS = [int(x) for x in _env_admins.replace(" ", "").split(",") if x.isdigit()] or [
    123456789,  # <-- آیدی عددی خودت رو اینجا بذار
]

FAMILY_NAME = "اسم فمیلی"
SERVER_NAME = "اسم سرور"
SERVER_IP = "127.0.0.1"
SERVER_PORT = 22003

# تلگرام لینک mtasa:// رو تو دکمه قبول نمیکنه.
# اگه یه صفحه‌ی https داری که ریدایرکت میکنه به mtasa://IP:PORT، آدرسش رو اینجا بذار تا دکمه نمایش داده بشه.
# خالی بذاری فقط آدرس سرور به‌صورت متن (قابل کپی) نمایش داده میشه.
CONNECT_URL = ""

# رنک‌ها به ترتیب اهمیت (برای مرتب‌سازی لیست اعضا). رنک جدید هم میتونی با /setrank بدی.
RANKS = ["لیدر", "معاون", "عضو ارشد", "عضو", "تازه‌وارد"]
DEFAULT_RANK = "عضو"

DEFAULT_RULES = (
    "1. احترام به همه‌ی اعضا اجباریه.\n"
    "2. توهین، تهمت و بحث‌های شخصی تو گروه ممنوعه.\n"
    "3. حضور تو وارها و جلسات اجباریه، غیبت رو قبلش به ادمین خبر بده.\n"
    "4. دستور لیدر و معاون‌ها رو اجرا کن.\n"
    "5. اطلاعات داخلی فمیلی رو بیرون نگو.\n"
    "\n(این متن رو با دستور /setrules عوض کن)"
)

# سوالات متداول: (سوال، جواب)
FAQS = [
    ("چطور عضو بشم؟", "روی «📝 درخواست عضویت» بزن و فرم رو کامل پر کن. بعد از بررسی ادمین‌ها نتیجه رو همینجا میفرستن."),
    ("کی جواب درخواستم میاد؟", "معمولاً تا چند ساعت. اگه دیر شد با «🎫 ارسال تیکت» پیگیری کن."),
    ("مشکلم رو به کی بگم؟", "از «🎫 ارسال تیکت» استفاده کن. پیامت مستقیم به ادمین‌ها میرسه و تو گروه پخش نمیشه."),
]

# لینک‌ها: (عنوان، آدرس). اونایی که YOUR_ دارن نمایش داده نمیشن تا وقتی عوضشون کنی.
LINKS = [
    ("💬 دیسکورد", "https://discord.gg/YOUR_INVITE"),
    ("📢 کانال تلگرام", "https://t.me/YOUR_CHANNEL"),
    ("▶️ یوتیوب", "https://youtube.com/@YOUR_CHANNEL"),
]

# سوالات فرم عضویت: (کلید، عنوان، متن سوال)
APPLY_QUESTIONS = [
    ("ingame", "اسم داخل بازی", "1️⃣ اسم داخل بازی (Nickname) چیه؟"),
    ("level", "لول", "2️⃣ لول کاراکترت چنده؟"),
    ("hours", "ساعت آنلاین", "3️⃣ روزی چند ساعت آنلاین میشی؟"),
    ("experience", "سابقه", "4️⃣ سابقه‌ی فمیلی یا گروه قبلی داری؟ اگه آره کدوم و چرا ترکش کردی؟"),
    ("about", "انگیزه", "5️⃣ چرا میخوای عضو این فمیلی بشی؟"),
]

DATA_FILE = os.environ.get("DATA_FILE", "data.json")

# ایران بدون ساعت تابستونی = UTC+3:30
TZ = timezone(timedelta(hours=3, minutes=30))
REMINDER_BEFORE = timedelta(minutes=30)

# ============================================================
#                     ذخیره‌سازی (JSON)
# ============================================================
DEFAULT_DATA = {
    "members": {},       # uid -> {name, ingame, rank, joined}
    "applications": {},  # id -> {...}
    "tickets": {},       # id -> {...}
    "events": [],        # [{id, title, time, r30, r0}]
    "rules": DEFAULT_RULES,
    "counters": {"application": 0, "ticket": 0, "event": 0},
}

lock = threading.RLock()


def load_data():
    d = {}
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, encoding="utf-8") as f:
                d = json.load(f)
        except Exception as e:
            print("خطا در خوندن data.json، از فایل قبلی بک‌آپ گرفته شد:", e)
            try:
                os.replace(DATA_FILE, DATA_FILE + ".bak")
            except Exception:
                pass
            d = {}
    for k, v in DEFAULT_DATA.items():
        d.setdefault(k, copy.deepcopy(v))
    return d


data = load_data()


def save():
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DATA_FILE)


def next_id(kind):
    with lock:
        data["counters"][kind] = data["counters"].get(kind, 0) + 1
        return data["counters"][kind]


# ============================================================
#                        ابزارها
# ============================================================
bot = telebot.TeleBot(TOKEN, parse_mode="HTML")

FA2EN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

BTN_APPLY = "📝 درخواست عضویت"
BTN_RULES = "📜 قوانین"
BTN_CONNECT = "🎮 اتصال به سرور"
BTN_EVENTS = "📅 رویدادها"
BTN_MEMBERS = "👥 اعضا"
BTN_TICKET = "🎫 ارسال تیکت"
BTN_FAQ = "❓ سوالات متداول"
BTN_LINKS = "🔗 لینک‌ها"
MENU_TEXTS = {BTN_APPLY, BTN_RULES, BTN_CONNECT, BTN_EVENTS, BTN_MEMBERS, BTN_TICKET, BTN_FAQ, BTN_LINKS}


def main_menu():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        types.KeyboardButton(BTN_APPLY), types.KeyboardButton(BTN_CONNECT),
        types.KeyboardButton(BTN_RULES), types.KeyboardButton(BTN_EVENTS),
        types.KeyboardButton(BTN_MEMBERS), types.KeyboardButton(BTN_TICKET),
        types.KeyboardButton(BTN_FAQ), types.KeyboardButton(BTN_LINKS),
    )
    return kb


def now_dt():
    return datetime.now(TZ)


def now_iso():
    return now_dt().isoformat()


def is_admin(uid):
    return uid in ADMIN_IDS


def full_name(u):
    return " ".join(filter(None, [u.first_name, u.last_name])) or str(u.id)


def mention(uid, name):
    return f'<a href="tg://user?id={uid}">{esc(name)}</a>'


def args_of(m):
    parts = (m.text or "").split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


def admin_only(fn):
    @functools.wraps(fn)
    def wrapper(m):
        if not is_admin(m.from_user.id):
            bot.reply_to(m, "⛔ این دستور فقط برای ادمین‌هاست.")
            return
        fn(m)
    return wrapper


def private_only(m):
    if m.chat.type != "private":
        bot.reply_to(m, "این بخش رو تو پیوی ربات استفاده کن.")
        return False
    return True


def send_long(chat_id, text, limit=3800, **kw):
    chunk = ""
    for line in text.split("\n"):
        if len(chunk) + len(line) + 1 > limit:
            bot.send_message(chat_id, chunk, **kw)
            chunk = ""
        chunk += line + "\n"
    if chunk.strip():
        bot.send_message(chat_id, chunk, **kw)


def notify_admins(text, reply_markup=None):
    sent = 0
    for aid in ADMIN_IDS:
        try:
            bot.send_message(aid, text, reply_markup=reply_markup)
            sent += 1
        except Exception as e:
            print(f"پیام به ادمین {aid} نرسید (احتمالاً ربات رو /start نکرده): {e}")
    return sent


def broadcast_members(text):
    with lock:
        uids = list(data["members"].keys())
    ok = fail = 0
    for uid in uids:
        try:
            bot.send_message(int(uid), text)
            ok += 1
        except Exception:
            fail += 1
        time.sleep(0.05)
    return ok, fail


def fmt_delta(td):
    s = int(td.total_seconds())
    if s <= 0:
        return "شروع شده"
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    mi = s // 60
    parts = []
    if d:
        parts.append(f"{d} روز")
    if h:
        parts.append(f"{h} ساعت")
    if mi and not d:
        parts.append(f"{mi} دقیقه")
    return (" و ".join(parts) + " دیگه") if parts else "کمتر از یک دقیقه دیگه"


# ---------- پرسش مرحله‌ای ----------
def ask(chat_id, prompt, callback, ctx):
    bot.send_message(chat_id, prompt)
    bot.register_next_step_handler_by_chat_id(chat_id, _step_wrapper, callback, prompt, ctx)


def _step_wrapper(m, callback, prompt, ctx):
    if not m.text:
        bot.send_message(m.chat.id, "فقط متن بفرست.")
        ask(m.chat.id, prompt, callback, ctx)
        return
    if m.text.startswith("/") or m.text in MENU_TEXTS:
        bot.send_message(m.chat.id, "❎ لغو شد.", reply_markup=main_menu())
        return
    callback(m, ctx)


# ============================================================
#                      دستورات عمومی
# ============================================================
@bot.message_handler(commands=["start", "help"])
def cmd_start(m):
    bot.send_message(
        m.chat.id,
        f"سلام <b>{esc(m.from_user.first_name or '')}</b> 👋\n"
        f"به ربات رسمی فمیلی <b>{esc(FAMILY_NAME)}</b> خوش اومدی.\n"
        "از منوی پایین یکی از گزینه‌ها رو انتخاب کن.",
        reply_markup=main_menu(),
    )


@bot.message_handler(commands=["myid"])
def cmd_myid(m):
    bot.reply_to(m, f"آیدی عددی تو: <code>{m.from_user.id}</code>")


@bot.message_handler(commands=["cancel"])
def cmd_cancel(m):
    bot.clear_step_handler_by_chat_id(m.chat.id)
    bot.send_message(m.chat.id, "❎ لغو شد.", reply_markup=main_menu())


# ---------- قوانین ----------
@bot.message_handler(commands=["rules"])
@bot.message_handler(func=lambda m: m.text == BTN_RULES)
def cmd_rules(m):
    with lock:
        rules = data["rules"]
    bot.send_message(m.chat.id, f"📜 <b>قوانین فمیلی {esc(FAMILY_NAME)}</b>\n\n{esc(rules)}")


# ---------- اتصال به سرور ----------
@bot.message_handler(commands=["connect"])
@bot.message_handler(func=lambda m: m.text == BTN_CONNECT)
def cmd_connect(m):
    addr = f"{SERVER_IP}:{SERVER_PORT}"
    text = (
        f"🎮 <b>{esc(SERVER_NAME)}</b>\n\n"
        f"آدرس سرور (روش بزن تا کپی بشه):\n<code>{esc(addr)}</code>\n\n"
        f"لینک مستقیم MTA:\n<code>mtasa://{esc(addr)}</code>\n\n"
        "تو MTA گزینه‌ی Quick Connect رو بزن و آدرس رو بچسبون."
    )
    kb = None
    if CONNECT_URL:
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("🎮 اتصال به سرور", url=CONNECT_URL))
    bot.send_message(m.chat.id, text, reply_markup=kb)


# ---------- سوالات متداول ----------
@bot.message_handler(commands=["faq"])
@bot.message_handler(func=lambda m: m.text == BTN_FAQ)
def cmd_faq(m):
    lines = ["❓ <b>سوالات متداول</b>", ""]
    for q, a in FAQS:
        lines.append(f"<b>• {esc(q)}</b>\n{esc(a)}\n")
    send_long(m.chat.id, "\n".join(lines))


# ---------- لینک‌ها ----------
@bot.message_handler(commands=["links"])
@bot.message_handler(func=lambda m: m.text == BTN_LINKS)
def cmd_links(m):
    kb = types.InlineKeyboardMarkup(row_width=1)
    count = 0
    for title, url in LINKS:
        if "YOUR_" in url:
            continue
        kb.add(types.InlineKeyboardButton(title, url=url))
        count += 1
    if not count:
        bot.send_message(m.chat.id, "هنوز لینکی تنظیم نشده.")
        return
    bot.send_message(m.chat.id, "🔗 <b>لینک‌های فمیلی</b>", reply_markup=kb)


# ---------- لیست اعضا ----------
def rank_order(rank):
    return RANKS.index(rank) if rank in RANKS else len(RANKS)


@bot.message_handler(commands=["members"])
@bot.message_handler(func=lambda m: m.text == BTN_MEMBERS)
def cmd_members(m):
    with lock:
        members = copy.deepcopy(data["members"])
    if not members:
        bot.send_message(m.chat.id, "هنوز عضوی ثبت نشده.")
        return
    groups = {}
    for info in members.values():
        groups.setdefault(info.get("rank", DEFAULT_RANK), []).append(info)
    lines = [f"👥 <b>اعضای فمیلی {esc(FAMILY_NAME)}</b> — {len(members)} نفر", ""]
    for rank in sorted(groups, key=rank_order):
        lines.append(f"🔸 <b>{esc(rank)}</b> ({len(groups[rank])})")
        for info in sorted(groups[rank], key=lambda i: (i.get("ingame") or i.get("name") or "").lower()):
            lines.append(f"   • {esc(info.get('ingame') or info.get('name') or '-')}")
        lines.append("")
    send_long(m.chat.id, "\n".join(lines))


# ============================================================
#                      درخواست عضویت
# ============================================================
def render_application(app):
    who = mention(app["user_id"], app["name"])
    if app.get("username"):
        who += f" (@{esc(app['username'])})"
    lines = [
        f"📝 <b>درخواست عضویت #{app['id']}</b>",
        f"👤 {who}",
        f"🆔 <code>{app['user_id']}</code>",
        "",
    ]
    for key, label, _ in APPLY_QUESTIONS:
        lines.append(f"<b>{esc(label)}:</b> {esc(app['answers'].get(key, '-'))}")
    return "\n".join(lines)


def app_keyboard(app_id):
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton("✅ قبول", callback_data=f"app:accept:{app_id}"),
        types.InlineKeyboardButton("❌ رد", callback_data=f"app:reject:{app_id}"),
    )
    return kb


@bot.message_handler(commands=["apply"])
@bot.message_handler(func=lambda m: m.text == BTN_APPLY)
def cmd_apply(m):
    if not private_only(m):
        return
    uid = m.from_user.id
    with lock:
        if str(uid) in data["members"]:
            bot.send_message(m.chat.id, "تو همین الان عضو فمیلی هستی ✅")
            return
        for a in data["applications"].values():
            if a["user_id"] == uid and a["status"] == "pending":
                bot.send_message(m.chat.id, f"درخواست قبلیت (#{a['id']}) هنوز در حال بررسیه. صبور باش ⏳")
                return
    bot.send_message(m.chat.id, "فرم عضویت شروع شد. هر وقت خواستی /cancel بزن.")
    ask(m.chat.id, APPLY_QUESTIONS[0][2], apply_step, {"idx": 0, "answers": {}})


def apply_step(m, ctx):
    key = APPLY_QUESTIONS[ctx["idx"]][0]
    ctx["answers"][key] = m.text.strip()[:500]
    ctx["idx"] += 1
    if ctx["idx"] < len(APPLY_QUESTIONS):
        ask(m.chat.id, APPLY_QUESTIONS[ctx["idx"]][2], apply_step, ctx)
        return
    with lock:
        app_id = next_id("application")
        app = {
            "id": app_id,
            "user_id": m.from_user.id,
            "name": full_name(m.from_user),
            "username": m.from_user.username,
            "answers": ctx["answers"],
            "status": "pending",
            "created": now_iso(),
        }
        data["applications"][str(app_id)] = app
        save()
    bot.send_message(
        m.chat.id,
        f"✅ درخواستت با شماره <b>#{app_id}</b> ثبت شد.\nبعد از بررسی ادمین‌ها نتیجه همینجا بهت اعلام میشه.",
        reply_markup=main_menu(),
    )
    sent = notify_admins(render_application(app), reply_markup=app_keyboard(app_id))
    if sent == 0:
        print("هشدار: درخواست ثبت شد ولی به هیچ ادمینی نرسید. ADMIN_IDS رو چک کن.")


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("app:"))
def cb_application(c):
    if not is_admin(c.from_user.id):
        bot.answer_callback_query(c.id, "فقط ادمین‌ها.", show_alert=True)
        return
    _, action, app_id = c.data.split(":")
    with lock:
        app = data["applications"].get(app_id)
        if not app:
            bot.answer_callback_query(c.id, "درخواست پیدا نشد.", show_alert=True)
            return
        if app["status"] != "pending":
            bot.answer_callback_query(c.id, "این درخواست قبلاً بررسی شده.", show_alert=True)
            return
        accepted = action == "accept"
        app["status"] = "accepted" if accepted else "rejected"
        app["reviewed_by"] = c.from_user.id
        if accepted:
            data["members"][str(app["user_id"])] = {
                "name": app["name"],
                "ingame": app["answers"].get("ingame", ""),
                "rank": DEFAULT_RANK,
                "joined": now_iso(),
            }
        save()
    try:
        if accepted:
            bot.send_message(
                app["user_id"],
                f"🎉 تبریک! درخواست عضویتت (#{app['id']}) <b>قبول شد</b>.\n"
                f"به فمیلی <b>{esc(FAMILY_NAME)}</b> خوش اومدی. قوانین رو حتماً بخون: /rules",
            )
        else:
            bot.send_message(
                app["user_id"],
                f"متأسفانه درخواست عضویتت (#{app['id']}) <b>رد شد</b>.\n"
                "اگه سوالی داری از «🎫 ارسال تیکت» استفاده کن.",
            )
    except Exception as e:
        print("پیام به متقاضی نرسید:", e)
    result = "✅ قبول شد" if accepted else "❌ رد شد"
    try:
        bot.edit_message_text(
            f"{render_application(app)}\n\n<b>نتیجه:</b> {result} — توسط {esc(full_name(c.from_user))}",
            c.message.chat.id,
            c.message.message_id,
        )
    except Exception:
        pass
    bot.answer_callback_query(c.id, "ثبت شد.")


@bot.message_handler(commands=["pending"])
@admin_only
def cmd_pending(m):
    with lock:
        pending = [a for a in data["applications"].values() if a["status"] == "pending"]
    if not pending:
        bot.reply_to(m, "درخواست در انتظاری نیست.")
        return
    for a in pending:
        bot.send_message(m.chat.id, render_application(a), reply_markup=app_keyboard(a["id"]))


# ============================================================
#                          تیکت
# ============================================================
@bot.message_handler(commands=["ticket"])
@bot.message_handler(func=lambda m: m.text == BTN_TICKET)
def cmd_ticket(m):
    if not private_only(m):
        return
    ask(m.chat.id, "🎫 مشکل یا پیامت رو بنویس و بفرست. (لغو: /cancel)", ticket_step, {})


def ticket_step(m, ctx):
    text = m.text.strip()[:2000]
    with lock:
        tid = next_id("ticket")
        data["tickets"][str(tid)] = {
            "id": tid,
            "user_id": m.from_user.id,
            "name": full_name(m.from_user),
            "text": text,
            "status": "open",
            "created": now_iso(),
        }
        save()
    bot.send_message(m.chat.id, f"✅ تیکت <b>#{tid}</b> ثبت شد. ادمین‌ها جواب میدن.", reply_markup=main_menu())
    notify_admins(
        f"🎫 <b>تیکت #{tid}</b>\n"
        f"👤 {mention(m.from_user.id, full_name(m.from_user))}\n\n"
        f"{esc(text)}\n\n"
        f"جواب دادن:\n<code>/reply {tid} متن جواب</code>"
    )


@bot.message_handler(commands=["reply"])
@admin_only
def cmd_reply(m):
    parts = args_of(m).split(maxsplit=1)
    if len(parts) < 2 or not parts[0].translate(FA2EN).isdigit():
        bot.reply_to(m, "فرمت: <code>/reply شماره_تیکت متن جواب</code>")
        return
    tid = parts[0].translate(FA2EN)
    with lock:
        t = data["tickets"].get(tid)
        if not t:
            bot.reply_to(m, "تیکتی با این شماره نیست.")
            return
        t["status"] = "answered"
        save()
    try:
        bot.send_message(t["user_id"], f"📩 <b>پاسخ تیکت #{tid}</b>\n\n{esc(parts[1])}")
        bot.reply_to(m, "✅ جواب ارسال شد.")
    except Exception:
        bot.reply_to(m, "❌ جواب نرسید. کاربر ربات رو بلاک کرده.")


@bot.message_handler(commands=["tickets"])
@admin_only
def cmd_tickets(m):
    with lock:
        open_t = [t for t in data["tickets"].values() if t["status"] == "open"]
    if not open_t:
        bot.reply_to(m, "تیکت بازی نیست.")
        return
    lines = ["🎫 <b>تیکت‌های باز</b>", ""]
    for t in open_t:
        snippet = t["text"][:100] + ("..." if len(t["text"]) > 100 else "")
        lines.append(f"<b>#{t['id']}</b> — {esc(t['name'])}\n{esc(snippet)}\n")
    send_long(m.chat.id, "\n".join(lines))


# ============================================================
#                         رویدادها
# ============================================================
@bot.message_handler(commands=["events"])
@bot.message_handler(func=lambda m: m.text == BTN_EVENTS)
def cmd_events(m):
    now = now_dt()
    with lock:
        events = [e for e in data["events"] if datetime.fromisoformat(e["time"]) > now - timedelta(minutes=10)]
    events.sort(key=lambda e: e["time"])
    if not events:
        bot.send_message(m.chat.id, "📅 رویداد برنامه‌ریزی‌شده‌ای نیست.")
        return
    lines = ["📅 <b>رویدادهای پیش‌رو</b> (ساعت ایران)", ""]
    for e in events:
        t = datetime.fromisoformat(e["time"])
        lines.append(f"<b>{esc(e['title'])}</b>\n🕒 {t.strftime('%Y-%m-%d %H:%M')} — {fmt_delta(t - now)}\n")
    send_long(m.chat.id, "\n".join(lines))


@bot.message_handler(commands=["addevent"])
@admin_only
def cmd_addevent(m):
    usage = "فرمت (ساعت ایران):\n<code>/addevent 2026-12-10 21:30 وار با فمیلی X</code>"
    parts = args_of(m).translate(FA2EN).split(maxsplit=2)
    if len(parts) < 3:
        bot.reply_to(m, usage)
        return
    try:
        t = datetime.strptime(f"{parts[0]} {parts[1]}", "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    except ValueError:
        bot.reply_to(m, "تاریخ یا ساعت اشتباهه.\n" + usage)
        return
    if t <= now_dt():
        bot.reply_to(m, "این زمان گذشته.")
        return
    with lock:
        eid = next_id("event")
        data["events"].append({
            "id": eid,
            "title": parts[2].strip(),
            "time": t.isoformat(),
            "r30": (t - now_dt()) <= REMINDER_BEFORE,
            "r0": False,
        })
        save()
    bot.reply_to(m, f"✅ رویداد <b>#{eid}</b> ثبت شد. یادآوری خودکار قبل از شروع برای همه‌ی اعضا میره.")


@bot.message_handler(commands=["delevent"])
@admin_only
def cmd_delevent(m):
    arg = args_of(m).translate(FA2EN)
    if not arg.isdigit():
        bot.reply_to(m, "فرمت: <code>/delevent شماره</code>")
        return
    with lock:
        before = len(data["events"])
        data["events"] = [e for e in data["events"] if e["id"] != int(arg)]
        removed = before - len(data["events"])
        if removed:
            save()
    bot.reply_to(m, "✅ حذف شد." if removed else "رویدادی با این شماره نیست.")


@bot.message_handler(commands=["eventlist"])
@admin_only
def cmd_eventlist(m):
    with lock:
        events = sorted(data["events"], key=lambda e: e["time"])
    if not events:
        bot.reply_to(m, "رویدادی نیست.")
        return
    lines = ["📅 <b>همه‌ی رویدادها</b>", ""]
    for e in events:
        t = datetime.fromisoformat(e["time"])
        lines.append(f"<b>#{e['id']}</b> — {esc(e['title'])} — {t.strftime('%Y-%m-%d %H:%M')}")
    send_long(m.chat.id, "\n".join(lines))


def check_reminders():
    now = now_dt()
    messages = []
    with lock:
        changed = False
        for e in data["events"]:
            delta = datetime.fromisoformat(e["time"]) - now
            if not e["r30"] and delta <= REMINDER_BEFORE:
                e["r30"] = True
                changed = True
                if delta > timedelta(0):
                    messages.append(f"⏰ <b>یادآوری:</b> {esc(e['title'])}\nشروع: {fmt_delta(delta)}")
            if not e["r0"] and delta <= timedelta(0):
                e["r0"] = True
                changed = True
                if -delta <= timedelta(minutes=10):
                    messages.append(f"🔔 <b>الان شروع شد:</b> {esc(e['title'])}")
        kept = [e for e in data["events"] if now - datetime.fromisoformat(e["time"]) < timedelta(days=1)]
        if len(kept) != len(data["events"]):
            data["events"] = kept
            changed = True
        if changed:
            save()
    for msg in messages:
        broadcast_members(msg)


def reminder_loop():
    while True:
        try:
            check_reminders()
        except Exception as e:
            print("خطا در یادآوری:", e)
        time.sleep(30)


# ============================================================
#                     دستورات مدیریتی
# ============================================================
@bot.message_handler(commands=["admin"])
@admin_only
def cmd_admin(m):
    bot.reply_to(
        m,
        "🛠 <b>دستورات ادمین</b>\n\n"
        "/pending — درخواست‌های عضویت در انتظار\n"
        "/tickets — تیکت‌های باز\n"
        "<code>/reply شماره متن</code> — جواب تیکت\n"
        "<code>/broadcast متن</code> — اعلان به همه‌ی اعضا\n"
        "<code>/setrules متن</code> — تغییر قوانین\n"
        "<code>/addevent 2026-12-10 21:30 عنوان</code> — ثبت رویداد\n"
        "<code>/delevent شماره</code> — حذف رویداد\n"
        "/eventlist — همه‌ی رویدادها با شماره\n"
        "<code>/addmember آیدی | اسم داخل بازی | رنک</code>\n"
        "<code>/setrank آیدی | رنک</code>\n"
        "<code>/removemember آیدی</code>",
    )


@bot.message_handler(commands=["broadcast"])
@admin_only
def cmd_broadcast(m):
    text = args_of(m)
    if not text:
        bot.reply_to(m, "فرمت: <code>/broadcast متن اعلان</code>")
        return
    bot.reply_to(m, "⏳ در حال ارسال...")
    ok, fail = broadcast_members(f"📢 <b>اعلان فمیلی</b>\n\n{esc(text)}")
    bot.send_message(m.chat.id, f"✅ رسید: {ok}\n❌ نرسید: {fail}")


@bot.message_handler(commands=["setrules"])
@admin_only
def cmd_setrules(m):
    text = args_of(m)
    if not text:
        bot.reply_to(m, "فرمت: <code>/setrules متن قوانین</code>\n(میتونه چند خطی باشه)")
        return
    with lock:
        data["rules"] = text
        save()
    bot.reply_to(m, "✅ قوانین به‌روز شد.")


@bot.message_handler(commands=["addmember"])
@admin_only
def cmd_addmember(m):
    parts = [p.strip() for p in args_of(m).split("|")]
    uid = parts[0].translate(FA2EN) if parts else ""
    if len(parts) < 2 or not uid.isdigit() or not parts[1]:
        bot.reply_to(m, "فرمت: <code>/addmember آیدی | اسم داخل بازی | رنک</code>")
        return
    rank = parts[2] if len(parts) > 2 and parts[2] else DEFAULT_RANK
    with lock:
        old = data["members"].get(uid, {})
        data["members"][uid] = {
            "name": parts[1],
            "ingame": parts[1],
            "rank": rank,
            "joined": old.get("joined", now_iso()),
        }
        save()
    bot.reply_to(m, f"✅ {esc(parts[1])} با رنک {esc(rank)} ثبت شد.")


@bot.message_handler(commands=["setrank"])
@admin_only
def cmd_setrank(m):
    parts = [p.strip() for p in args_of(m).split("|")]
    uid = parts[0].translate(FA2EN) if parts else ""
    if len(parts) < 2 or not uid.isdigit() or not parts[1]:
        bot.reply_to(m, "فرمت: <code>/setrank آیدی | رنک</code>")
        return
    with lock:
        if uid not in data["members"]:
            bot.reply_to(m, "عضوی با این آیدی نیست.")
            return
        data["members"][uid]["rank"] = parts[1]
        save()
    bot.reply_to(m, f"✅ رنک به {esc(parts[1])} تغییر کرد.")


@bot.message_handler(commands=["removemember"])
@admin_only
def cmd_removemember(m):
    uid = args_of(m).translate(FA2EN)
    if not uid.isdigit():
        bot.reply_to(m, "فرمت: <code>/removemember آیدی</code>")
        return
    with lock:
        removed = data["members"].pop(uid, None)
        if removed:
            save()
    bot.reply_to(m, "✅ حذف شد." if removed else "عضوی با این آیدی نیست.")


# ============================================================
#                  هر چیز دیگه تو پیوی
# ============================================================
@bot.message_handler(func=lambda m: m.chat.type == "private", content_types=["text"])
def fallback(m):
    bot.send_message(m.chat.id, "از منوی پایین یکی از گزینه‌ها رو انتخاب کن 👇", reply_markup=main_menu())


# ============================================================
#                          اجرا
# ============================================================
if __name__ == "__main__":
    try:
        bot.set_my_commands([
            types.BotCommand("start", "شروع / منو"),
            types.BotCommand("apply", "درخواست عضویت"),
            types.BotCommand("rules", "قوانین"),
            types.BotCommand("connect", "اتصال به سرور"),
            types.BotCommand("events", "رویدادها"),
            types.BotCommand("members", "لیست اعضا"),
            types.BotCommand("ticket", "ارسال تیکت"),
            types.BotCommand("faq", "سوالات متداول"),
            types.BotCommand("links", "لینک‌ها"),
            types.BotCommand("myid", "آیدی عددی من"),
            types.BotCommand("cancel", "لغو"),
        ])
    except Exception as e:
        print("تنظیم منوی دستورات ناموفق بود:", e)

    threading.Thread(target=reminder_loop, daemon=True).start()
    print("Bot is running... Admins:", ADMIN_IDS)
    bot.infinity_polling(skip_pending=True)
