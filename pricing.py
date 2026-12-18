"""Narx hisoblash. LLM emas - oddiy formula. Narxlar prices.json faylida."""
import json
import math
import re
from pathlib import Path

PRICES_FILE = Path(__file__).with_name("prices.json")


def load_prices() -> dict:
    return json.loads(PRICES_FILE.read_text(encoding="utf-8"))


def money(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ") + " so'm"


def parse_size(text: str):
    """'8.4x3.2', '8,4 x 3,2', '8.4 3.2', '8.4*3.2' -> (8.4, 3.2). Xato bo'lsa None."""
    t = text.lower().replace(",", ".")
    nums = re.findall(r"\d+(?:\.\d+)?", t)
    if len(nums) != 2:
        return None
    w, h = float(nums[0]), float(nums[1])
    if w <= 0 or h <= 0 or w > 200 or h > 100:
        return None
    return w, h


def count_letters(text: str) -> int:
    return sum(1 for c in (text or "") if c.isalnum())


def area_m2(w: float, h: float) -> float:
    # 0.1 m2 ga yuqoriga yaxlitlash
    return math.ceil(w * h * 10) / 10


def bukva_width_m(text: str, height_cm: int) -> float:
    """Yozuvning taxminiy eni (harf eni ~ balandlikning 0.75 qismi)."""
    return count_letters(text) * height_cm * 0.75 / 100


def calc(d: dict, p: dict) -> dict:
    """d - bot yig'gan ma'lumotlar. Natija: qatorlar, summa, QQS, jami."""
    lines = []
    t = d["type"]

    if t == "bukva":
        h = int(d["letter_h_cm"])
        n = count_letters(d.get("text", ""))
        light = d.get("light", "yoritishsiz")
        rate = p["bukva"]["rate_per_cm_per_letter"][light]
        if n:
            lines.append((f"Hajmli harflar: {n} ta × {h} sm", n * h * rate))
        if d.get("logo_id"):
            lines.append((f"Logotip (hajmli), {h} sm", h * p["bukva"]["logo_rate_per_cm"]))
    else:
        w, h = d["sign_w"], d["sign_h"]
        a = area_m2(w, h)
        if t == "banner":
            lines.append((f"Banner {w}×{h} m = {a} m²", a * p["banner"]["rate_per_m2"]))
            lines.append((f"Karkas {a} m²", a * p["banner"]["karkas_per_m2"]))
        elif t == "oracal":
            lines.append((f"Oracal (oynaga) {a} m²", a * p["oracal"]["rate_per_m2"]))
        elif t == "lightbox":
            lines.append((f"Lightbox {w}×{h} m = {a} m²", a * p["lightbox"]["rate_per_m2"]))

    lines.append((f"Montaj ({PLACE_NAMES.get(d['place'], d['place'])})", p["montaj"][d["place"]]))

    subtotal = sum(x for _, x in lines)
    if subtotal < p["min_order"]:
        lines.append(("Minimal buyurtma summasigacha", p["min_order"] - subtotal))
        subtotal = p["min_order"]
    vat = subtotal * p["vat_percent"] / 100
    return {"lines": lines, "subtotal": subtotal, "vat": vat, "total": subtotal + vat}


def quote_text(q: dict, vat_percent: int) -> str:
    rows = [f"• {name}: <b>{money(sum_)}</b>" for name, sum_ in q["lines"]]
    rows.append(f"\nQQSsiz: {money(q['subtotal'])}")
    rows.append(f"QQS {vat_percent}%: {money(q['vat'])}")
    rows.append(f"💰 <b>JAMI: {money(q['total'])}</b>")
    rows.append("\n<i>Taxminiy narx. Yakuniy narx o'lchovchi kelib o'lchagandan keyin aniqlanadi.</i>")
    return "\n".join(rows)


TYPE_NAMES = {
    "bukva": "Hajmli harflar (bukva)",
    "banner": "Banner",
    "oracal": "Oynaga oracal",
    "lightbox": "Lightbox (yorug'lik qutisi)",
}
PLACE_NAMES = {
    "devor": "fasad devorida",
    "parapet": "fasad tepasida",
    "tom": "tom ustida",
    "oyna": "oynalarda",
}
LIGHT_NAMES = {
    "yassi_kontrajur": "Yassi harf + kontrajur",
    "old_yuz": "Yuzi yonadi, yoni PVX",
    "kontrajur": "Hajmli + kontrajur",
    "toliq": "Yuzi va yoni yonadi",
    "yoritishsiz": "Yoritishsiz",
}
