"""TOGO reklama boti: fasad rasmi -> savollar -> AI dizayn -> narx -> buyurtma -> eslatmalar."""
import asyncio
import html
import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatAction, ParseMode
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (BufferedInputFile, CallbackQuery, FSInputFile, InlineKeyboardButton,
                           KeyboardButton, Message,
                           ReplyKeyboardMarkup, ReplyKeyboardRemove)
from aiogram.utils.keyboard import InlineKeyboardBuilder

import ai_image
import db
import pricing
from pricing import LIGHT_NAMES, PLACE_NAMES, TYPE_NAMES, money


# ---------- sozlamalar (.env yoki muhit o'zgaruvchilari) ----------
def load_env(path=".env"):
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


load_env()
BOT_TOKEN = os.environ["BOT_TOKEN"]
OPENROUTER_KEY = os.environ["OPENROUTER_API_KEY"]
IMAGE_MODEL = os.getenv("IMAGE_MODEL", "google/gemini-3-pro-image")
MANAGER_CHAT_ID = int(os.getenv("MANAGER_CHAT_ID", "0") or 0)
MANAGER_APPROVAL = os.getenv("MANAGER_APPROVAL", "1") == "1"
MANUAL_MODE = os.getenv("MANUAL_MODE", "0") == "1"
TZ = ZoneInfo(os.getenv("TZ_NAME", "Asia/Tashkent"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("togo")

bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())
r = Router()
dp.include_router(r)
PRICES = pricing.load_prices()
SAMPLES = Path(__file__).with_name("samples")  # samples/<tur kaliti>.jpg yoki .png


class S(StatesGroup):
    photo = State()
    dims = State()
    type_ = State()
    place = State()
    has_logo = State()
    logo = State()
    text = State()
    size = State()
    light = State()
    style = State()
    color = State()
    confirm = State()
    review = State()
    edit = State()
    contact = State()


def kb(*rows):
    """kb(('Matn','data'), ...) -> inline klaviatura; har bir argument - bitta qator."""
    b = InlineKeyboardBuilder()
    for row in rows:
        b.row(*[InlineKeyboardButton(text=t, callback_data=c) for t, c in row])
    return b.as_markup()


def user_ctx(uid: int) -> FSMContext:
    return FSMContext(storage=dp.storage, key=StorageKey(bot_id=bot.id, chat_id=uid, user_id=uid))


async def download(file_id: str) -> bytes:
    buf = await bot.download(file_id)
    return buf.getvalue()


def esc(x) -> str:
    return html.escape(str(x))


def summary(d: dict) -> str:
    lines = [
        f"🏢 Fasad: {d['facade_w']} × {d['facade_h']} m",
        f"📌 Tur: {TYPE_NAMES[d['type']]}",
        f"📍 Joyi: {PLACE_NAMES[d['place']]}",
        f"🖼 Logotip: {'bor' if d.get('logo_id') else 'yoq'}",
        f"🔤 Yozuv: {esc(d.get('text') or '—')}",
    ]
    if d["type"] == "bukva":
        lines.append(f"📏 Harf balandligi: {d['letter_h_cm']} sm")
        lines.append(f"💡 Bukva turi: {LIGHT_NAMES[d.get('light', 'yoritishsiz')]}")
    else:
        lines.append(f"📏 O'lchami: {d['sign_w']} × {d['sign_h']} m")
    if d.get("style") in ai_image.STYLE_PRESETS:
        lines.append(f"✍️ Stil: {ai_image.STYLE_PRESETS[d['style']][0]}")
    c = d.get("color")
    lines.append(f"🎨 Rang: {'logotipdagidek' if c == 'logo' else esc(c or '—')}")
    return "\n".join(lines)


# ======================= MIJOZ OQIMI =======================
@r.message(CommandStart())
@r.message(Command("yangi"))
async def start(m: Message, state: FSMContext):
    await state.clear()
    await state.set_state(S.photo)
    await m.answer(
        "Assalomu alaykum! 👋 Men <b>TOGO</b> reklama yordamchisiman.\n\n"
        "Fasadingizga reklama dizaynini chizib, narxini hisoblab beraman.\n\n"
        "📸 <b>Binoning fasad rasmini yuboring.</b>\n"
        "Maslahat: kunduzi, iloji boricha to'g'ridan, butun devor ko'rinadigan qilib oling.\n"
        "✏️ Reklama turadigan joyni rasm ustiga to'rtburchak chizib belgilasangiz, natija aniqroq chiqadi.",
        reply_markup=ReplyKeyboardRemove(),
    )


def image_from_message(m: Message):
    if m.photo:
        return m.photo[-1].file_id, "image/jpeg"
    if m.document and (m.document.mime_type or "").startswith("image/"):
        return m.document.file_id, m.document.mime_type
    return None, None


@r.message(S.photo)
async def got_photo(m: Message, state: FSMContext):
    fid, mime = image_from_message(m)
    if not fid:
        return await m.answer("Iltimos, fasad <b>rasmini</b> yuboring 📸")
    await state.update_data(facade_id=fid, facade_mime=mime)
    await state.set_state(S.dims)
    await m.answer("✅ Rasm qabul qilindi.\n\n📐 Fasadning <b>eni va balandligi</b> necha metr?\nMasalan: <code>8.4 x 3.2</code>")


@r.message(S.dims)
async def got_dims(m: Message, state: FSMContext):
    size = pricing.parse_size(m.text or "")
    if not size:
        return await m.answer("Tushunmadim 🙂 Shunday yozing: <code>8.4 x 3.2</code> (eni x balandligi, metrda)")
    await state.update_data(facade_w=size[0], facade_h=size[1])
    await state.set_state(S.type_)
    await m.answer(
        f"✅ Fasad: {size[0]} × {size[1]} m — eslab qoldim.\n\n<b>Qanday reklama kerak?</b>",
        reply_markup=kb(
            [("🔠 Hajmli harflar (bukva)", "t:bukva")],
            [("🖼 Banner", "t:banner"), ("💡 Lightbox", "t:lightbox")],
            [("🪟 Oynaga oracal", "t:oracal")],
        ),
    )


PLACES_FOR = {
    "bukva": ["devor", "parapet", "tom"],
    "banner": ["devor", "parapet", "tom"],
    "lightbox": ["devor", "parapet"],
    "oracal": ["oyna"],
}
PLACE_BTN = {"devor": "🧱 Fasad devorida", "parapet": "⬆️ Fasad tepasida", "tom": "🏠 Tom ustida", "oyna": "🪟 Oynalarda"}


@r.callback_query(S.type_, F.data.startswith("t:"))
async def got_type(c: CallbackQuery, state: FSMContext):
    t = c.data[2:]
    await state.update_data(type=t)
    await c.message.edit_text(f"✅ {TYPE_NAMES[t]}")
    places = PLACES_FOR[t]
    if len(places) == 1:
        await state.update_data(place=places[0])
        return await ask_logo(c.message, state)
    await state.set_state(S.place)
    await c.message.answer("<b>Qayerga o'rnatamiz?</b>", reply_markup=kb(*[[(PLACE_BTN[p], f"p:{p}")] for p in places]))
    await c.answer()


@r.callback_query(S.place, F.data.startswith("p:"))
async def got_place(c: CallbackQuery, state: FSMContext):
    p = c.data[2:]
    await state.update_data(place=p)
    await c.message.edit_text(f"✅ Joyi: {PLACE_NAMES[p]}")
    await ask_logo(c.message, state)
    await c.answer()


async def ask_logo(m: Message, state: FSMContext):
    await state.set_state(S.has_logo)
    await m.answer("<b>Logotipingiz bormi?</b>", reply_markup=kb([("✅ Ha, bor", "l:yes"), ("❌ Yo'q", "l:no")]))


@r.callback_query(S.has_logo, F.data.startswith("l:"))
async def got_has_logo(c: CallbackQuery, state: FSMContext):
    await c.answer()
    if c.data == "l:yes":
        await state.set_state(S.logo)
        await c.message.edit_text("✅ Logotip bor")
        await c.message.answer("🖼 Logotipni yuboring — <b>PNG yoki JPG</b> (sifatini saqlash uchun fayl qilib yuborgan yaxshi).")
    else:
        await state.update_data(logo_id=None)
        await c.message.edit_text("Logotip yo'q")
        await state.set_state(S.text)
        await c.message.answer("🔤 <b>Reklamada nima deb yozamiz?</b>\nMasalan: <code>TOGO</code> yoki <code>Dilnoza Market</code>")


@r.message(S.logo)
async def got_logo(m: Message, state: FSMContext):
    if m.document and "svg" in (m.document.mime_type or ""):
        return await m.answer("SVG'ni hozircha qabul qila olmayman 🙏 Iltimos, <b>PNG</b> qilib yuboring.")
    fid, mime = image_from_message(m)
    if not fid:
        return await m.answer("Iltimos, logotip <b>rasmini</b> yuboring (PNG/JPG).")
    await state.update_data(logo_id=fid, logo_mime=mime)
    await state.set_state(S.text)
    await m.answer(
        "✅ Logotip qabul qilindi.\n\n🔤 <b>Logotip yonida yozuv ham bo'lsinmi?</b> Matnni yozing yoki tugmani bosing.",
        reply_markup=kb([("Faqat logotip, yozuvsiz", "txt:none")]),
    )


@r.callback_query(S.text, F.data == "txt:none")
async def text_none(c: CallbackQuery, state: FSMContext):
    await c.answer()
    await state.update_data(text="")
    await c.message.edit_text("✅ Faqat logotip")
    await ask_size(c.message, state)


@r.message(S.text)
async def got_text(m: Message, state: FSMContext):
    text = (m.text or "").strip()
    if not text or len(text) > 60:
        return await m.answer("Matnni yozing (60 belgigacha).")
    await state.update_data(text=text)
    await m.answer(f"✅ Yozuv: <b>{esc(text)}</b>\n<i>Imlosini tekshiring — reklamada aynan shunday bo'ladi.</i>")
    await ask_size(m, state)


async def ask_size(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.set_state(S.size)
    if d["type"] == "bukva":
        await m.answer(
            "📏 <b>Harflar balandligi necha sm bo'lsin?</b>\nTugmani bosing yoki raqam yozing.",
            reply_markup=kb([("30 sm", "s:30"), ("40 sm", "s:40"), ("50 sm", "s:50")],
                            [("60 sm", "s:60"), ("80 sm", "s:80"), ("100 sm", "s:100")]),
        )
    else:
        await m.answer(
            "📏 <b>Reklama o'lchami qancha?</b> (eni x balandligi, metrda)\nMasalan: <code>4 x 1</code>",
            reply_markup=kb([("Butun fasad bo'ylab", "s:full")]),
        )


async def apply_size(m: Message, state: FSMContext, value: str):
    d = await state.get_data()
    p = PRICES["bukva"]
    if d["type"] == "bukva":
        try:
            h = int(float(value.replace(",", ".")))
        except ValueError:
            return await m.answer("Raqam yozing, masalan: <code>45</code>")
        if not p["min_height_cm"] <= h <= p["max_height_cm"]:
            return await m.answer(f"Balandlik {p['min_height_cm']}–{p['max_height_cm']} sm oralig'ida bo'lsin.")
        width = pricing.bukva_width_m(d.get("text", ""), h)
        if width > d["facade_w"]:
            fit = int(d["facade_w"] * 100 / max(pricing.count_letters(d.get("text", "")), 1) / 0.75 * 0.9)
            return await m.answer(
                f"⚠️ {h} sm harflar bilan yozuv ~{width:.1f} m bo'ladi, fasad esa {d['facade_w']} m. Sig'maydi.\n"
                f"Taxminan <b>{fit} sm</b> yoki kichikroq tanlang."
            )
        await state.update_data(letter_h_cm=h)
        await m.answer(f"✅ Harf balandligi: {h} sm" + (f" (yozuv eni ~{width:.1f} m)" if width else ""))
        await state.set_state(S.light)
        return await send_templates(m)
    # banner / oracal / lightbox
    if value == "full":
        w, h = d["facade_w"], d["facade_h"]
    else:
        size = pricing.parse_size(value)
        if not size:
            return await m.answer("Shunday yozing: <code>4 x 1</code>")
        w, h = size
        if w > d["facade_w"] * 1.05 or h > d["facade_h"] * 1.05:
            return await m.answer(f"⚠️ Bu fasaddan ({d['facade_w']} × {d['facade_h']} m) katta. Qayta yozing.")
    await state.update_data(sign_w=w, sign_h=h)
    await m.answer(f"✅ O'lchami: {w} × {h} m")
    await ask_style(m, state)


def sample_caption(key: str, name: str) -> str:
    """Internetdan olingan erkin litsenziyali suratda muallif ko'rsatilishi shart (samples/credits.json)."""
    f = SAMPLES / "credits.json"
    c = json.loads(f.read_text(encoding="utf-8")).get(key) if f.exists() else None
    return name + (f"\n<i>Foto: <a href='{esc(c['url'])}'>{esc(c['by'])}, {esc(c['lic'])}</a></i>" if c else "")


async def send_templates(m: Message):
    """Har bir bukva shabloni: surati va tagida 'Tanlash' tugmasi. Surati yo'q turlar oddiy tugma bo'lib chiqadi."""
    await m.answer("💡 <b>Bukva turini tanlang:</b>")
    rest = []
    for key, name in LIGHT_NAMES.items():
        photo = next((p for e in ("jpg", "jpeg", "png") if (p := SAMPLES / f"{key}.{e}").exists()), None)
        if photo:
            try:
                await m.answer_photo(FSInputFile(photo), caption=sample_caption(key, name),
                                     reply_markup=kb([("✅ Shuni tanlash", f"li:{key}")]))
                continue
            except Exception:
                log.exception("Shablon suratini yuborib bo'lmadi: %s", photo)
        rest.append([(name, f"li:{key}")])
    if rest:
        await m.answer("Boshqa turlar:", reply_markup=kb(*rest))


@r.callback_query(S.size, F.data.startswith("s:"))
async def size_btn(c: CallbackQuery, state: FSMContext):
    await c.answer()
    await apply_size(c.message, state, c.data[2:])


@r.message(S.size)
async def size_text(m: Message, state: FSMContext):
    await apply_size(m, state, m.text or "")


@r.callback_query(S.light, F.data.startswith("li:"))
async def got_light(c: CallbackQuery, state: FSMContext):
    await c.answer()
    li = c.data[3:]
    await state.update_data(light=li)
    if c.message.photo:  # rasmli shablon: matn emas, izoh tahrirlanadi
        await c.message.edit_caption(caption=f"✅ Tanlandi: {LIGHT_NAMES[li]}")
    else:
        await c.message.edit_text(f"✅ {LIGHT_NAMES[li]}")
    await ask_style(c.message, state)


async def ask_style(m: Message, state: FSMContext):
    if not (await state.get_data()).get("text"):  # faqat logotip: shrift tanlashga hojat yo'q
        return await ask_color(m, state)
    await state.set_state(S.style)
    btns = [(name, f"st:{key}") for key, (name, _) in ai_image.STYLE_PRESETS.items()]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    await m.answer("✍️ <b>Qaysi stilda bo'lsin?</b>", reply_markup=kb(*rows, [("🤷 Dizayner tanlasin", "st:auto")]))


@r.callback_query(S.style, F.data.startswith("st:"))
async def got_style(c: CallbackQuery, state: FSMContext):
    await c.answer()
    key = c.data[3:]
    await state.update_data(style=key)
    preset = ai_image.STYLE_PRESETS.get(key)
    await c.message.edit_text(f"✅ Stil: {preset[0] if preset else 'dizayner tanlaydi'}")
    await ask_color(c.message, state)


async def ask_color(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.set_state(S.color)
    rows = []
    if d.get("logo_id"):
        rows.append([("🎨 Logotipdagi ranglar", "c:logo")])
    rows += [[("⚪ Oq", "c:white"), ("🔴 Qizil", "c:red"), ("🔵 Ko'k", "c:blue")],
             [("⚫ Qora", "c:black"), ("🟡 Oltin", "c:gold"), ("🤷 Siz tanlang", "c:auto")]]
    await m.answer("🎨 <b>Qaysi rangda bo'lsin?</b> Tugmani bosing yoki o'zingiz yozing.", reply_markup=kb(*rows))


COLOR_EN = {"white": "white", "red": "red", "blue": "blue", "black": "black", "gold": "gold",
            "auto": "", "logo": "logo"}
COLOR_UZ = {"white": "oq", "red": "qizil", "blue": "ko'k", "black": "qora", "gold": "oltin", "auto": "dizayner tanlaydi",
            "logo": "logotipdagidek"}


@r.callback_query(S.color, F.data.startswith("c:"))
async def color_btn(c: CallbackQuery, state: FSMContext):
    await c.answer()
    key = c.data[2:]
    await state.update_data(color=COLOR_EN[key])
    await c.message.edit_text(f"✅ Rang: {COLOR_UZ[key]}")
    await show_confirm(c.message, state)


@r.message(S.color)
async def color_text(m: Message, state: FSMContext):
    await state.update_data(color=(m.text or "").strip()[:60])
    await show_confirm(m, state)


async def show_confirm(m: Message, state: FSMContext):
    d = await state.get_data()
    q = pricing.calc(d, PRICES)
    await state.set_state(S.confirm)
    await m.answer(
        "📋 <b>Buyurtma ma'lumotlari:</b>\n\n" + summary(d) +
        "\n\n<b>Narx hisobi:</b>\n" + pricing.quote_text(q, PRICES["vat_percent"]),
        reply_markup=kb([("🎨 Dizayn yaratish", "gen")], [("🔁 Boshidan boshlash", "restart")]),
    )


@r.callback_query(F.data == "restart")
async def restart(c: CallbackQuery, state: FSMContext):
    await c.answer()
    await start(c.message, state)


@r.callback_query(F.data == "gen")
async def gen_btn(c: CallbackQuery, state: FSMContext):
    await c.answer()
    await c.message.edit_reply_markup(reply_markup=None)
    await state.set_state(S.review)
    asyncio.create_task(run_generation(c.from_user.id, "new"))


# ======================= RASM YARATISH =======================
def review_kb():
    return kb([("✅ Buyurtma beraman", "ord")],
              [("🔄 Boshqa variant", "var"), ("✏️ O'zgartirish", "edit")],
              [("👤 Menejer bilan gaplashish", "mgr")])


async def run_generation(uid: int, mode: str, extra: str = ""):
    ctx = user_ctx(uid)
    d = await ctx.get_data()
    if MANUAL_MODE:
        return await send_manual(uid, d, mode)
    if d.get("busy"):
        return await bot.send_message(uid, "⏳ Oldingi dizayn hali tayyorlanmoqda, biroz kuting...")
    await ctx.update_data(busy=True)
    await bot.send_message(uid, "⏳ Dizayn tayyorlanmoqda... (30–90 soniya)")
    await bot.send_chat_action(uid, ChatAction.UPLOAD_PHOTO)
    try:
        if mode == "edit" and d.get("last_image_id"):
            images = [(await download(d["last_image_id"]), "image/jpeg")]
        else:
            images = [(await download(d["facade_id"]), d.get("facade_mime", "image/jpeg"))]
        if d.get("logo_id"):
            images.append((await download(d["logo_id"]), d.get("logo_mime", "image/png")))
        prompt = ai_image.build_prompt(d, mode, extra)
        img = await ai_image.generate(images, prompt, IMAGE_MODEL, OPENROUTER_KEY)
    except Exception as e:
        log.exception("Generatsiya xatosi")
        await ctx.update_data(busy=False)
        if MANAGER_CHAT_ID:
            await bot.send_message(MANAGER_CHAT_ID, f"⚠️ Dizayn xatosi (mijoz {uid}): {esc(e)[:500]}")
        return await bot.send_message(uid, "😔 Dizayn chiqmadi. Qayta urinib ko'ring.",
                                      reply_markup=kb([("🔄 Qayta urinish", "var")], [("👤 Menejer", "mgr")]))

    q = pricing.calc(d, PRICES)
    if MANAGER_APPROVAL and MANAGER_CHAT_ID:
        caption = (f"🆕 <b>Yangi dizayn — tekshiring</b>\nMijoz: <a href='tg://user?id={uid}'>{uid}</a>\n\n"
                   f"{summary(d)}\n\n💰 Jami: {money(q['total'])}")
        msg = await bot.send_photo(MANAGER_CHAT_ID, BufferedInputFile(img, "dizayn.jpg"), caption=caption[:1024],
                                   reply_markup=kb([("✅ Mijozga yuborish", f"ok:{uid}"), ("🔄 Qayta", f"re:{uid}")]))
        await ctx.update_data(pending_id=msg.photo[-1].file_id, busy=False)
        await bot.send_message(uid, "✅ Dizayn tayyor! Dizaynerimiz tekshirib, bir necha daqiqada yuboradi.")
    else:
        await ctx.update_data(busy=False)
        await deliver(uid, BufferedInputFile(img, "dizayn.jpg"))


async def send_manual(uid: int, d: dict, mode: str):
    """AI chaqirilmaydi: rasmlar va tayyor prompt beriladi, ChatGPT'ga qo'lda tashlanadi."""
    if not d.get("facade_id"):
        return await bot.send_message(uid, "Ma'lumotlar o'chib ketgan. /yangi bosib qaytadan boshlang.")
    # fayl qilib yuboriladi: rasm yoki hujjat ko'rinishida kelganidan qat'i nazar ishlaydi, sifat saqlanadi
    for key, label in (("facade", "1-rasm: fasad"), ("logo", "2-rasm: logotip")):
        if d.get(f"{key}_id"):
            ext = "png" if d.get(f"{key}_mime") == "image/png" else "jpg"
            file = BufferedInputFile(await download(d[f"{key}_id"]), f"{key}.{ext}")
            await bot.send_document(uid, file, caption=label)
    await bot.send_message(uid, "👇 Rasm(lar)ni shu tartibda ChatGPT'ga yuklab, promptni qo'ying:")
    await bot.send_message(uid, f"<pre>{esc(ai_image.build_prompt(d, mode))}</pre>",
                           reply_markup=kb([("✅ Buyurtma beraman", "ord")],
                                           [("🔄 Boshqa variant", "var"), ("👤 Menejer", "mgr")]))


async def deliver(uid: int, photo):
    ctx = user_ctx(uid)
    d = await ctx.get_data()
    q = pricing.calc(d, PRICES)
    msg = await bot.send_photo(uid, photo, caption=f"🎨 Sizning dizayningiz\n💰 Taxminiy narx: <b>{money(q['total'])}</b>",
                               reply_markup=review_kb())
    await ctx.update_data(last_image_id=msg.photo[-1].file_id)
    await ctx.set_state(S.review)
    db.lead_sent(uid)


@r.callback_query(F.data == "var")
async def variant(c: CallbackQuery):
    await c.answer()
    asyncio.create_task(run_generation(c.from_user.id, "variant"))


@r.callback_query(F.data == "edit")
async def edit_btn(c: CallbackQuery, state: FSMContext):
    await c.answer()
    await state.set_state(S.edit)
    await c.message.answer("✏️ Nimani o'zgartiramiz? Yozing.\nMasalan: <i>harflarni kattaroq qiling, rangini ko'k qiling</i>")


@r.message(S.edit)
async def edit_text(m: Message, state: FSMContext):
    await state.set_state(S.review)
    asyncio.create_task(run_generation(m.from_user.id, "edit", (m.text or "")[:300]))


# ---- menejer tasdiqlashi ----
@r.callback_query(F.data.startswith("ok:"))
async def mgr_ok(c: CallbackQuery):
    uid = int(c.data[3:])
    d = await user_ctx(uid).get_data()
    if not d.get("pending_id"):
        return await c.answer("Bu dizayn allaqachon yuborilgan yoki eskirgan", show_alert=True)
    await deliver(uid, d["pending_id"])
    await user_ctx(uid).update_data(pending_id=None)
    await c.message.edit_reply_markup(reply_markup=None)
    await c.message.reply(f"✅ Mijozga yuborildi ({esc(c.from_user.full_name)})")
    await c.answer("Yuborildi")


@r.callback_query(F.data.startswith("re:"))
async def mgr_redo(c: CallbackQuery):
    uid = int(c.data[3:])
    await c.message.edit_reply_markup(reply_markup=None)
    await c.message.reply("🔄 Qayta yaratilmoqda...")
    await c.answer()
    asyncio.create_task(run_generation(uid, "variant"))


# ---- menejer chaqirish ----
@r.callback_query(F.data == "mgr")
async def call_manager(c: CallbackQuery):
    await c.answer()
    u = c.from_user
    if MANAGER_CHAT_ID:
        await bot.send_message(MANAGER_CHAT_ID,
                               f"📞 Mijoz menejer so'rayapti: <a href='tg://user?id={u.id}'>{esc(u.full_name)}</a>"
                               + (f" @{u.username}" if u.username else ""))
    await c.message.answer("👤 Menejerimiz tez orada siz bilan bog'lanadi!")


# ---- buyurtma ----
@r.callback_query(F.data == "ord")
async def order_btn(c: CallbackQuery, state: FSMContext):
    await c.answer()
    await state.set_state(S.contact)
    await c.message.answer(
        "Ajoyib! 🎉 Buyurtmani rasmiylashtirish uchun <b>telefon raqamingizni</b> yuboring 👇",
        reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)]],
                                         resize_keyboard=True, one_time_keyboard=True),
    )


@r.message(S.contact)
async def got_contact(m: Message, state: FSMContext):
    if m.contact:
        phone, name = m.contact.phone_number, m.contact.first_name or m.from_user.full_name
    else:
        digits = "".join(ch for ch in (m.text or "") if ch.isdigit())
        if len(digits) < 9:
            return await m.answer("Raqamni tugma orqali yuboring yoki yozing: <code>+998 90 123 45 67</code>")
        phone, name = "+" + digits if len(digits) == 12 else digits, m.from_user.full_name
    d = await state.get_data()
    q = pricing.calc(d, PRICES)
    params = {k: v for k, v in d.items() if k not in ("busy", "pending_id")}
    oid = db.add_order(m.from_user.id, m.from_user.username, name, phone, params, q["total"],
                       pricing.quote_text(q, PRICES["vat_percent"]), d.get("last_image_id"))
    await m.answer(
        f"✅ <b>Buyurtma №{oid} qabul qilindi!</b>\n\nMenejerimiz tez orada qo'ng'iroq qilib, o'lchov va "
        f"to'lov bo'yicha kelishadi.\n\nYangi dizayn uchun: /yangi",
        reply_markup=ReplyKeyboardRemove(),
    )
    if MANAGER_CHAT_ID:
        cap = (f"🛒 <b>YANGI BUYURTMA №{oid}</b>\n👤 {esc(name)} | 📱 {esc(phone)}"
               + (f" | @{m.from_user.username}" if m.from_user.username else "") +
               f"\n\n{summary(d)}\n\n💰 Jami: <b>{money(q['total'])}</b>\n\n"
               f"Montaj sanasi: <code>/montaj {oid} 2026-12-20</code>")
        if d.get("last_image_id"):
            await bot.send_photo(MANAGER_CHAT_ID, d["last_image_id"], caption=cap[:1024])
        else:
            await bot.send_message(MANAGER_CHAT_ID, cap)
        await bot.send_message(MANAGER_CHAT_ID, f"Buyurtma №{oid} narx hisobi:\n" + pricing.quote_text(q, PRICES["vat_percent"]))
    await state.clear()


# ======================= MENEJER BUYRUQLARI =======================
def is_manager(m: Message) -> bool:
    return MANAGER_CHAT_ID != 0 and m.chat.id == MANAGER_CHAT_ID


@r.message(Command("id"))
async def cmd_id(m: Message):
    await m.answer(f"Bu chat ID: <code>{m.chat.id}</code>")


@r.message(Command("buyurtmalar"))
async def cmd_orders(m: Message):
    if not is_manager(m):
        return
    rows = db.last_orders()
    if not rows:
        return await m.answer("Hali buyurtma yo'q.")
    out = [f"№{o['id']} | {esc(o['name'])} {esc(o['phone'])} | {money(o['total'])} | {o['status']}"
           + (f" | montaj {o['install_date']}" if o["install_date"] else "") for o in rows]
    await m.answer("📦 <b>Oxirgi buyurtmalar:</b>\n" + "\n".join(out))


STATUS_TEXT = {
    "qabul": "Buyurtmangiz qabul qilindi ✅",
    "ishlab_chiqarish": "Reklamangiz ishlab chiqarilmoqda 🛠",
    "tayyor": "Reklamangiz tayyor! Tez orada o'rnatamiz 🎉",
    "ornatildi": "Reklamangiz o'rnatildi! Bizni tanlaganingiz uchun rahmat 🙏",
    "bekor": "Buyurtmangiz bekor qilindi.",
}


@r.message(Command("status"))
async def cmd_status(m: Message):
    if not is_manager(m):
        return
    parts = (m.text or "").split()
    if len(parts) != 3 or not parts[1].isdigit() or parts[2] not in STATUS_TEXT:
        return await m.answer("Format: <code>/status 12 tayyor</code>\nStatuslar: " + ", ".join(STATUS_TEXT))
    o = db.get_order(int(parts[1]))
    if not o:
        return await m.answer("Bunday buyurtma yo'q.")
    db.set_status(o["id"], parts[2])
    await bot.send_message(o["user_id"], f"📦 Buyurtma №{o['id']}: {STATUS_TEXT[parts[2]]}")
    await m.answer(f"✅ №{o['id']} → {parts[2]} (mijozga xabar ketdi)")


@r.message(Command("montaj"))
async def cmd_montaj(m: Message):
    if not is_manager(m):
        return
    parts = (m.text or "").split()
    try:
        oid = int(parts[1])
        date = datetime.strptime(parts[2], "%Y-%m-%d").date()
    except Exception:
        return await m.answer("Format: <code>/montaj 12 2026-12-20</code>")
    o = db.get_order(oid)
    if not o:
        return await m.answer("Bunday buyurtma yo'q.")
    db.set_install_date(oid, date.isoformat())
    await bot.send_message(o["user_id"], f"📅 Buyurtma №{oid}: montaj sanasi — <b>{date.strftime('%d.%m.%Y')}</b>")
    await m.answer(f"✅ №{oid} montaj: {date.isoformat()}. Bir kun oldin eslatma ketadi.")


@r.message(Command("narxlar"))
async def cmd_prices(m: Message):
    if not is_manager(m):
        return
    global PRICES
    PRICES = pricing.load_prices()  # prices.json o'zgargan bo'lsa qayta o'qiladi
    b = PRICES["bukva"]["rate_per_cm_per_letter"]
    await m.answer(
        "💲 <b>Narxlar (prices.json dan qayta yuklandi):</b>\n"
        "Bukva 1 sm/harf: " + ", ".join(f"{LIGHT_NAMES[k]} {money(v)}" for k, v in b.items()) + "\n"
        f"Logotip 1 sm: {money(PRICES['bukva']['logo_rate_per_cm'])}\n"
        f"Banner m²: {money(PRICES['banner']['rate_per_m2'])} + karkas {money(PRICES['banner']['karkas_per_m2'])}\n"
        f"Oracal m²: {money(PRICES['oracal']['rate_per_m2'])}\n"
        f"Lightbox m²: {money(PRICES['lightbox']['rate_per_m2'])}\n"
        f"Montaj: " + ", ".join(f"{k} {money(v)}" for k, v in PRICES["montaj"].items() if not k.startswith("_")) +
        f"\nMinimal buyurtma: {money(PRICES['min_order'])} | QQS {PRICES['vat_percent']}%"
    )


@r.message(StateFilter(None))
async def fallback(m: Message, state: FSMContext):
    if m.chat.type != "private":
        return
    await start(m, state)


# ======================= ESLATMALAR =======================
async def reminder_loop():
    while True:
        try:
            for row in db.leads_for_followup():
                uid = row["user_id"]
                try:
                    await bot.send_message(uid, "👋 Kecha tayyorlagan dizayn yoqdimi? Buyurtma berish yoki o'zgartirish "
                                                "kiritish uchun dizayn ostidagi tugmalarni bosing. Savol bo'lsa — menejerimiz yordam beradi.",
                                           reply_markup=kb([("👤 Menejer bilan gaplashish", "mgr")]))
                except Exception:
                    pass
                db.mark_followed(uid)

            now = datetime.now(TZ)
            if now.hour >= 9:
                tomorrow = (now + timedelta(days=1)).date().isoformat()
                for o in db.orders_install_on(tomorrow):
                    try:
                        await bot.send_message(o["user_id"], f"🔔 Eslatma: ertaga buyurtma №{o['id']} reklamangizni o'rnatamiz!")
                    except Exception:
                        pass
                    if MANAGER_CHAT_ID:
                        await bot.send_message(MANAGER_CHAT_ID, f"🔔 Ertaga montaj: №{o['id']} — {esc(o['name'])}, {esc(o['phone'])}")
                    db.mark_install_reminded(o["id"])
        except Exception:
            log.exception("Eslatma xatosi")
        await asyncio.sleep(600)


async def main():
    asyncio.create_task(reminder_loop())
    log.info("Bot ishga tushdi. Model: %s", IMAGE_MODEL)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
