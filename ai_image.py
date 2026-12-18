"""Nano Banana (Gemini image) bilan OpenRouter orqali rasm yaratish."""
import base64
import random

import httpx

URL = "https://openrouter.ai/api/v1/chat/completions"


class AIError(Exception):
    pass


async def generate(images: list[tuple[bytes, str]], prompt: str, model: str, api_key: str) -> bytes:
    content = [{"type": "text", "text": prompt}]
    for data, mime in images:
        b64 = base64.b64encode(data).decode()
        content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "modalities": ["image", "text"],
    }
    async with httpx.AsyncClient(timeout=300) as client:
        r = await client.post(URL, headers={"Authorization": f"Bearer {api_key}"}, json=payload)
        if r.status_code != 200:
            raise AIError(f"OpenRouter {r.status_code}: {r.text[:400]}")
        j = r.json()
        try:
            msg = j["choices"][0]["message"]
        except (KeyError, IndexError):
            raise AIError(f"Kutilmagan javob: {str(j)[:400]}")
        imgs = msg.get("images") or []
        if not imgs:
            raise AIError(f"Model rasm qaytarmadi: {str(msg.get('content'))[:300]}")
        url = imgs[0]["image_url"]["url"]
        if url.startswith("data:"):
            return base64.b64decode(url.split(",", 1)[1])
        r2 = await client.get(url)
        r2.raise_for_status()
        return r2.content


TYPE_EN = {
    "bukva": "sign made of individual separate letters mounted on the wall (no backing box)",
    "banner": "printed flex banner stretched on a thin metal frame",
    "oracal": "printed vinyl (Oracal) window film applied to the glass of the windows",
    "lightbox": "rectangular illuminated lightbox sign (aluminium frame, backlit translucent face)",
}
PLACE_EN = {
    "devor": "directly on the facade wall, above the entrance, centered",
    "parapet": "on the top edge (parapet / fascia) of the facade",
    "tom": "on the roof, standing on a metal frame above the building",
    "oyna": "on the glass of the windows / shop windows",
}
LIGHT_EN = {
    "yassi_kontrajur": "Letter construction: FLAT letters (thin sheet, 5-10 mm) mounted on spacers 3-5 cm off the "
                       "wall, with LEDs hidden behind. Soft halo on the wall; letter faces stay dark and flat.",
    "old_yuz": "Letter construction: 3D letters with a glowing translucent acrylic face and opaque non-luminous PVC "
               "side walls, 6-10 cm deep. Only the faces glow.",
    "kontrajur": "Letter construction: deep 3D letters with opaque face and sides, standing 3-5 cm off the wall. "
                 "Light goes only backwards, forming a soft halo on the wall; faces stay dark.",
    "toliq": "Letter construction: 3D light letters where both the acrylic face and the side walls glow evenly "
             "from inside.",
    "yoritishsiz": "Letter construction: 3D PVC letters, 3-6 cm deep, solid side walls casting real shadows. "
                   "No illumination.",
}
PERSPECTIVE = (
    "Perspective is critical. First find the plane of the target wall from its horizontal and vertical edges "
    "(roofline, door and window frames, floor and ceiling lines) and their vanishing points. Build the sign on that "
    "exact plane: its baseline and top follow the same converging lines, letters get smaller with distance, and side "
    "depth is visible from the same viewpoint. The sign must never look like a flat sticker facing the camera. "
    "Do not rotate, straighten, crop or zoom the photo: same camera position, framing and aspect ratio. "
    "If the photo has a hand-drawn marker box or lines, put the sign exactly there and erase the marking. "
    "If there is an old sign at that spot, remove it first."
)
# tayyor stil: kalit -> (tugma matni, prompt)
STYLE_PRESETS = {
    "minimal": ("Minimalizm", "minimalist geometric sans-serif, thin even strokes, wide letter spacing, lots of calm space"),
    "bold": ("Yirik va yorqin", "extra-bold condensed uppercase sans-serif, high contrast, readable from far away"),
    "premium": ("Premium", "elegant high-contrast serif, refined spacing, luxury boutique mood"),
    "script": ("Qo'lyozma", "flowing connected handwritten script lettering, cafe or beauty salon mood; keep it legible"),
    "friendly": ("Do'stona", "soft rounded sans-serif, playful and warm, family or kids shop mood"),
    "tech": ("Zamonaviy tech", "futuristic squared sans-serif with clean cut corners, electronics store mood"),
    "retro": ("Retro", "vintage 1950s signage lettering with classic proportions, nostalgic mood"),
    "milliy": ("Milliy", "lettering with tasteful Central Asian ornamental accents (islimi patterns) around, not inside, the letters"),
}
STYLES = [
    "modern minimalist sans-serif",
    "bold geometric",
    "elegant premium",
    "friendly rounded",
    "classic strong serif",
]


def build_prompt(d: dict, mode: str = "new", extra: str = "") -> str:
    """mode: new | variant | edit"""
    text = (d.get("text") or "").strip()
    has_logo = bool(d.get("logo_id"))

    if mode == "edit":
        parts = [
            "Edit the FIRST image (a realistic photo of a building facade with a sign).",
            f"Requested change: {extra}",
        ]
        if text:
            parts.append(f'The sign text must still read exactly "{text}" - same letters, same spelling.')
        if has_logo:
            parts.append("The SECOND image is the client's logo: keep it exactly identical, do not alter it.")
        parts.append("Change ONLY what was requested. Keep everything else in the photo unchanged. "
                     "Photorealistic result, no watermarks, no captions, no extra text.")
        return "\n".join(parts)

    parts = [
        "You are a professional outdoor signage designer. Edit the FIRST image: it is a real photo of a building facade.",
        f"Add a realistic {TYPE_EN[d['type']]}, placed {PLACE_EN[d['place']]}.",
        f"Real-world facade size: {d['facade_w']} m wide × {d['facade_h']} m high. Keep the sign to scale.",
    ]
    if d["type"] == "bukva":
        parts.append(f"Letter height: {d['letter_h_cm']} cm in real life (scale it relative to the facade size).")
    else:
        parts.append(f"Sign size in real life: {d['sign_w']} m wide × {d['sign_h']} m high.")

    if text:
        parts.append(
            f'The sign text must read EXACTLY: "{text}". Copy every character exactly as written '
            "(including special letters like Ў Қ Ғ Ҳ Ә Ө Ү Ң or apostrophes), no spelling changes, "
            "no missing or extra letters, no other words."
        )
    if has_logo:
        parts.append(
            "The SECOND image is the client's logo. Place it on the sign and reproduce it EXACTLY: "
            "same shape, colors and proportions. Do not redraw, stylize or change it."
        )
    color = d.get("color", "")
    if color == "logo":
        parts.append("Colors: use the colors of the client's logo.")
    elif color:
        parts.append(f"Main color of the sign: {color}.")
    if d["type"] == "bukva":
        parts.append(LIGHT_EN.get(d.get("light", "yoritishsiz"), ""))
    if d["type"] == "lightbox":
        parts.append("The lightbox face is illuminated from inside.")

    preset = STYLE_PRESETS.get(d.get("style"))
    if preset:
        style = preset[1]
    else:
        style = random.choice(STYLES) if mode == "variant" else "clean, modern, professional"
    parts.append(f"Design style: {style}.")
    if mode == "variant":
        parts.append("Make a noticeably different design variation (font, layout or composition) from a typical one.")

    parts.append(
        "Keep everything else in the photo unchanged: the building, windows, doors, surroundings. "
        "Match lighting, shadows and materials so the result looks like a real "
        "photograph of the installed sign. No watermarks, no captions, no extra text."
    )
    parts.append(PERSPECTIVE)
    return "\n".join(p for p in parts if p)
