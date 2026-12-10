# TOGO reklama boti

Mijoz fasad rasmini yuboradi, bot savollar beradi, Nano Banana bilan dizayn chizadi, narxni hisoblaydi, buyurtmani bazaga yozadi va eslatmalarni yuboradi.

## Mijoz nima ko'radi

1. Fasad rasmini yuboradi
2. O'lchamini yozadi: `8.4 x 3.2`
3. Tugmalar orqali tanlaydi: turi (bukva / banner / lightbox / oracal), joyi, logotip bor-yo'qligi, yozuv, o'lchami, yoritish, rang
4. Narx hisobini ko'radi va **🎨 Dizayn yaratish** tugmasini bosadi
5. Dizayn keladi. Ostida tugmalar: **Buyurtma beraman / Boshqa variant / O'zgartirish / Menejer**
6. Buyurtma berganda telefonini yuboradi, buyurtma bazaga yoziladi va menejerlar guruhiga xabar ketadi

## Menejerlar guruhi

- Har bir dizayn avval guruhga keladi: **✅ Mijozga yuborish** yoki **🔄 Qayta** (AI harfni xato yozgan bo'lsa).
- Buyruqlar:
  - `/buyurtmalar` — oxirgi buyurtmalar
  - `/status 12 tayyor` — statusni o'zgartiradi, mijozga xabar boradi. Statuslar: `qabul`, `ishlab_chiqarish`, `tayyor`, `ornatildi`, `bekor`
  - `/montaj 12 2026-12-20` — montaj sanasi. Bir kun oldin mijozga ham, guruhga ham eslatma ketadi
  - `/narxlar` — `prices.json` ni qayta yuklaydi va narxlarni ko'rsatadi
- Avtomatik eslatma: mijoz dizaynni olib, 24 soat ichida buyurtma bermasa, unga bitta eslatma ketadi.

## O'rnatish (5 daqiqa)

1. **Bot yarating:** @BotFather → `/newbot` → tokenni oling.
2. **AI kalit:** https://openrouter.ai/keys → kalit yarating, hisobga $5–10 tashlang.
3. **Menejerlar guruhi:** Telegram guruh oching, botni qo'shing (admin qiling), guruhda `/id` yozing va chiqqan raqamni oling.
4. Sozlamalar:
   ```
   cp .env.example .env
   ```
   `.env` faylga token, kalit va guruh ID'sini yozing.
5. **Narxlar:** `prices.json` ni oching. `O'ZGARTIRING` deb belgilangan narxlarni (bukva, lightbox, karkas, montaj) o'zingiznikiga almashtiring. Banner va oracal narxlari CRM'dan olingan.
6. Ishga tushiring:
   ```
   pip install -r requirements.txt
   python bot.py
   ```

## Serverda doimiy ishlatish (Ubuntu VPS)

`/etc/systemd/system/togo-bot.service`:
```
[Unit]
Description=TOGO bot
After=network.target

[Service]
WorkingDirectory=/opt/togo-bot
ExecStart=/usr/bin/python3 /opt/togo-bot/bot.py
Restart=always

[Install]
WantedBy=multi-user.target
```
Keyin:
```
systemctl enable --now togo-bot
journalctl -u togo-bot -f
```
`journalctl` loglarni ko'rish uchun.

## Xarajat

Bitta dizayn Nano Banana Pro bilan taxminan $0.13–0.24 turadi. Arzonroq variant kerak bo'lsa, `.env` ga `IMAGE_MODEL=google/gemini-nano-banana-2.1` yozing (~3–4 barobar arzon, sifati biroz past).

## Bilish kerak

- Bot qayta ishga tushsa, mijozlarning **yarim qolgan suhbati** o'chadi (buyurtmalar bazada saqlanib qoladi). Mijoz `/yangi` bosib qaytadan boshlaydi.
- Buyurtmalar `togo.db` (SQLite) faylida turadi. Uni vaqti-vaqti bilan nusxalab qo'ying.
- AI ba'zan harfni xato yozadi, shuning uchun `MANAGER_APPROVAL=1` qoldiring.
