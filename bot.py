import os
import re
import io
import html
import subprocess
import feedparser
import requests
from PIL import Image, ImageDraw, ImageFont, ImageFilter

TOKEN = os.environ["TELEGRAM_TOKEN"]
KANAL = os.environ["KANAL"]

KAYNAKLAR = [
    "https://feeds.bbci.co.uk/turkce/rss.xml",
    "https://www.webtekno.com/rss.xml",
]
AZAMI = 3

EN, BOY = 1080, 1920
FONT_YOLU = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def gonderilenleri_oku():
    if not os.path.exists("sent.txt"):
        return set()
    with open("sent.txt", encoding="utf-8") as f:
        return set(x.strip() for x in f if x.strip())


def temizle(metin):
    metin = re.sub(r"<[^>]+>", "", metin or "")
    return html.unescape(metin).strip()


def resim_bul(haber):
    for m in haber.get("media_content", []):
        if m.get("url"):
            return m["url"]
    for m in haber.get("media_thumbnail", []):
        if m.get("url"):
            return m["url"]
    for l in haber.get("links", []):
        if l.get("type", "").startswith("image"):
            return l.get("href")
    try:
        r = requests.get(
            haber.link, timeout=15, headers={"User-Agent": "Mozilla/5.0"}
        )
        m = re.search(
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
            r.text,
        )
        if m:
            return html.unescape(m.group(1))
    except Exception:
        pass
    return None


def font_al(boyut):
    try:
        return ImageFont.truetype(FONT_YOLU, boyut)
    except Exception:
        return ImageFont.load_default()


def satirlara_bol(metin, font, genislik):
    satirlar = []
    satir = ""
    for kelime in metin.split():
        deneme = (satir + " " + kelime).strip()
        if font.getlength(deneme) <= genislik:
            satir = deneme
        else:
            if satir:
                satirlar.append(satir)
            satir = kelime
    if satir:
        satirlar.append(satir)
    return satirlar


def kart_yap(resim_url, baslik, dosya):
    r = requests.get(
        resim_url, timeout=20, headers={"User-Agent": "Mozilla/5.0"}
    )
    r.raise_for_status()
    img = Image.open(io.BytesIO(r.content)).convert("RGB")

    # arka plan: resmi buyut, kirp, bulaniklastir, karart
    oran = max(EN / img.width, BOY / img.height)
    arka = img.resize((int(img.width * oran) + 1, int(img.height * oran) + 1))
    sol = (arka.width - EN) // 2
    tepe = (arka.height - BOY) // 2
    arka = arka.crop((sol, tepe, sol + EN, tepe + BOY))
    arka = arka.filter(ImageFilter.GaussianBlur(30))
    arka = Image.blend(arka, Image.new("RGB", (EN, BOY), (0, 0, 0)), 0.5)

    # on plan: net resim
    h = int(img.height * EN / img.width)
    on = img.resize((EN, h))
    if h > 1000:
        kes = (h - 1000) // 2
        on = on.crop((0, kes, EN, kes + 1000))
        h = 1000
    y = 300
    arka.paste(on, (0, y))

    cizim = ImageDraw.Draw(arka)
    cizim.text((60, 120), KANAL, font=font_al(52), fill=(255, 255, 255))

    font = font_al(64)
    satirlar = satirlara_bol(baslik, font, EN - 120)[:6]
    yazi_y = y + h + 80
    for s in satirlar:
        cizim.text((60, yazi_y), s, font=font, fill=(255, 255, 255))
        yazi_y += 85

    arka.save(dosya, quality=90)


def video_yap(kart, cikti):
    komut = [
        "ffmpeg", "-y", "-i", kart,
        "-vf",
        "zoompan=z='min(zoom+0.0006,1.15)':"
        "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        "d=300:s=720x1280:fps=25,format=yuv420p",
        "-frames:v", "300",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
        "-movflags", "+faststart", "-an", cikti,
    ]
    s = subprocess.run(komut, capture_output=True, text=True)
    if s.returncode != 0:
        print("FFmpeg hatasi:", s.stderr[-800:])
        return False
    return True


def gonder(haber):
    baslik = temizle(haber.title)
    ozet = temizle(haber.get("summary", ""))
    if len(ozet) > 500:
        ozet = ozet[:500].rsplit(" ", 1)[0] + "..."
    metin = f"📰 {baslik}\n\n{ozet}\n\n🔗 {haber.link}"
    metin = metin[:1000]

    resim = resim_bul(haber)
    if resim:
        # 1) video dene
        try:
            kart_yap(resim, baslik, "kart.jpg")
            if video_yap("kart.jpg", "haber.mp4"):
                with open("haber.mp4", "rb") as f:
                    r = requests.post(
                        f"https://api.telegram.org/bot{TOKEN}/sendVideo",
                        data={
                            "chat_id": KANAL,
                            "caption": metin,
                            "supports_streaming": "true",
                            "width": 720,
                            "height": 1280,
                        },
                        files={"video": f},
                        timeout=120,
                    )
                if r.ok:
                    return True
                print("Video gonderilemedi:", r.text)
        except Exception as e:
            print("Video hazirlanamadi:", e)

        # 2) olmazsa resimli mesaj
        r = requests.post(
            f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
            data={"chat_id": KANAL, "photo": resim, "caption": metin},
            timeout=30,
        )
        if r.ok:
            return True
        print("Resimli gonderim olmadi:", r.text)

    # 3) en son duz mesaj
    r = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        data={"chat_id": KANAL, "text": metin},
        timeout=30,
    )
    if not r.ok:
        print("Mesaj gonderilemedi:", r.text)
    return r.ok


def main():
    gonderilenler = gonderilenleri_oku()
    atilan = 0
    for adres in KAYNAKLAR:
        akis = feedparser.parse(adres)
        print(adres, "->", len(akis.entries), "haber bulundu")
        for haber in akis.entries[:5]:
            if atilan >= AZAMI:
                break
            if haber.link in gonderilenler:
                continue
            if gonder(haber):
                with open("sent.txt", "a", encoding="utf-8") as f:
                    f.write(haber.link + "\n")
                gonderilenler.add(haber.link)
                atilan += 1
    print("Toplam atilan haber:", atilan)


main()
