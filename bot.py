import os
import re
import html
import feedparser
import requests

TOKEN = os.environ["TELEGRAM_TOKEN"]
KANAL = os.environ["KANAL"]

KAYNAKLAR = [
    "https://feeds.bbci.co.uk/turkce/rss.xml",
    "https://www.webtekno.com/rss.xml",
]
AZAMI = 3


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


def gonder(haber):
    baslik = temizle(haber.title)
    ozet = temizle(haber.get("summary", ""))
    if len(ozet) > 500:
        ozet = ozet[:500].rsplit(" ", 1)[0] + "..."
    metin = f"📰 {baslik}\n\n{ozet}\n\n🔗 {haber.link}"
    metin = metin[:1000]

    resim = resim_bul(haber)
    if resim:
        r = requests.post(
            f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
            data={"chat_id": KANAL, "photo": resim, "caption": metin},
            timeout=30,
        )
        if r.ok:
            return True
        print("Resimli gonderim olmadi:", r.text)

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
