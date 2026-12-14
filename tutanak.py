"""Günlük değerlendirme toplantısı tutanağı.

Sanal ofisin agentları her akşam toplantı odasında toplanır; bu modül o
toplantının tutanağını üretir: katılımcılar, bölüm durumu (KPI + sapma),
görev sonuçları, alarmlar, kararlar/aksiyonlar (sorumlu + termin) ve
izlenecek maddeler. Aksiyonlar bulgulardan kuralla türetilir (AKSIYON tablosu).

Çıktılar: `metin()` (sohbet / e-posta), `pdf()` (indirilebilir A4 PDF).
"""
import io
import re
from pathlib import Path

import pandas as pd

import ajanlar
import mudur

# (agent kodu, bulgu metninde aranan desen, aksiyon, termin: iş günü)
AKSIYON = [
    ("pres", r"kayıtsız", "{pres} pres üretim kaydını rapora işle; çalışmadıysa duruş nedenini bildir", 1),
    ("pres", r"sınırının üstünde", "Yüksek fireli kalıpları, biyet boyunu ve kalıp sıcaklığını kontrol et", 1),
    ("pres", r"fire", "Fire artışının kök nedenini (kalıp, biyet, operatör) incele", 2),
    ("pres", r"hız", "Hız düşüşünün nedenini (kalıp, biyet sıcaklığı, duruş) incele", 2),
    ("pres", r"duruş", "En büyük duruş kalemini analiz et, önleyici aksiyon öner", 2),
    ("fire", r"Veri eksik", "Pres sonrası hurda, iade ve stok tartımlarını Excel'e gir", 1),
    ("fire", r"hiç girilmemiş", "Pres sonrası hurda girişini günlük rutine bağla (sorumlu ata)", 3),
    ("fire", r"kalıplar", "İlk 3 kalıp için kalıphane kontrolü (tashih / nitrasyon) planla", 2),
    ("fire", r"fire", "Fire artışının kök nedenini incele", 2),
    ("fire", r"giriş yok", "Fire listesine eksik günleri gir", 1),
    ("planlama", r"tahmini", "Kalan iş günleri için sipariş / kalıp planını gözden geçir, ay sonu açığını kapatma planı çıkar", 2),
    ("planlama", r"Kapanan ay|aynı ayı", "Aylık üretim düşüşünün nedenlerini (sipariş, duruş, kapasite) raporla", 5),
    ("planlama", r"Verim", "kg/saat düşüşünü pres bazında incele", 3),
    ("enerji", r"Şüpheli", "Sayaç okumalarını (ana pano, kompresör) ve üretim tonajını doğrula, Excel'i düzelt", 2),
    ("enerji", r"Boyahane", "Boyahane enerji tüketimini (fırın, kompresör) ton başına incele", 5),
    ("enerji", r".", "kWh/ton artışının nedenini (boşta çalışma, kaçak, tarife) incele", 5),
    ("tozboya", r"boyanan", "Boyahane yükleme planını ve sipariş akışını gözden geçir", 3),
    ("tozboya", r"sarfiyat", "Tabanca ayarları ve toz geri kazanım verimini kontrol et", 2),
    ("tozboya", r"şüpheli", "Toz boya Excel'inde saat girişlerini düzelt", 3),
    ("tozboya", r"verimi", "Hat hızı ve askı doluluğunu kontrol et", 2),
    ("ik", r"devamsızlık", "Devamsızlığı yüksek personelle görüşme yap, vardiya takviyesini planla", 2),
    ("ik", r"kadro", "Açık pozisyonlar için işe alım talebini güncelle", 5),
    ("ik", r"avans", "Avans izindeki personelin izin planını netleştir", 5),
    ("teknik", r"Termini geçen", "Gecikmiş yeni kalıplar için tedarikçiden kesin teslim tarihi al", 1),
    ("teknik", r"Numune NOK", "NOK numune için kalıpçıyla düzeltme planı yap, yeni test tarihi ver", 2),
    ("teknik", r"numune onayı bekleyen", "Testteki kalıpların numune onayını müşteriyle kapat", 3),
    ("teknik", r"ilk basışta", "Yeni kalıbın ilk basış firesini kalıpçıyla değerlendir (düzeltme / garanti)", 2),
    ("teknik", r"revizyon", "Revizyon adayı kalıbı kalıphaneye çek; revizyon ya da yeni kalıp kararını ver", 3),
    ("teknik", r"Tashih adayları|tashih adayı", "Tashih adayı kalıpları kalıphanede kontrol et (tashih / nitrasyon)", 2),
    ("teknik", r"hız düşüşü", "Hızı düşen kalıpta yatak ve köprü aşınmasını ölç", 3),
    ("teknik", r"sorunlu kalıp daha", "Kalan sorunlu kalıpları haftalık kalıphane toplantısında gözden geçir", 5),
    ("teknik", r"fire", "Yüksek fireli kalıpta biyet boyu, kalıp sıcaklığı ve çıkış hızını kontrol et", 2),
]
TOPLANTI_SAATI = "19:00"


def _is_gunu_sonra(gun, n):
    t = pd.Timestamp(gun)
    while n > 0:
        t += pd.Timedelta(days=1)
        if t.dayofweek != 6:
            n -= 1
    return t


def aksiyonlar(ekip, tarih):
    satirlar = []
    for a in ekip:
        for b in a.bulgular:
            if b.durum not in ("alarm", "dikkat"):
                continue
            for kod, desen, metin, gun in AKSIYON:
                if kod == a.kod and re.search(desen, b.metin, re.I):
                    pres = re.match(r'(\d+")', b.metin)
                    is_ = metin.format(pres=pres.group(1) if pres else "")
                    satirlar.append({"aksiyon": is_.strip(), "sorumlu": a.ad, "bolum": a.oda,
                                     "termin": _is_gunu_sonra(tarih, gun if b.durum == "dikkat" else min(gun, 1)),
                                     "oncelik": "Yüksek" if b.durum == "alarm" else "Orta",
                                     "dayanak": b.metin})
                    break
    # aynı sorumluya aynı aksiyon bir kez
    gorulen, tek = set(), []
    for s in sorted(satirlar, key=lambda s: (s["oncelik"] != "Yüksek", s["termin"])):
        if (s["sorumlu"], s["aksiyon"]) not in gorulen:
            gorulen.add((s["sorumlu"], s["aksiyon"]))
            tek.append(s)
    return tek


GENEL = {"alarm": "KRİTİK", "dikkat": "İZLEMEDE", "normal": "NORMAL"}


def sonuc(ekip, tarih, sayim, aks, senkron=None):
    """Toplantı sonucu (akşam özeti şablonu): genel karar, bölüm bazlı tek satır
    sonuç, açık aksiyon özeti, bir sonraki toplantı ve veri durumu."""
    genel = "alarm" if sayim["alarm"] else "dikkat" if sayim["dikkat"] else "normal"
    alarm = [a.oda for a in ekip if a.durum == "alarm"]
    dikkat = [a.oda for a in ekip if a.durum == "dikkat"]
    parca = []
    if alarm:
        parca.append(f"{len(alarm)} bölüm alarmda ({', '.join(alarm)})")
    if dikkat:
        parca.append(f"{len(dikkat)} bölüm dikkatte ({', '.join(dikkat)})")
    yuksek = sum(a["oncelik"] == "Yüksek" for a in aks)
    if aks:
        parca.append(f"{len(aks)} aksiyon açıldı, {yuksek} tanesi yüksek öncelikli, "
                     f"ilk termin {min(a['termin'] for a in aks):%d.%m.%Y}")
    bolum = []
    for a in ekip:
        sapma = next((b.metin for b in sorted(a.bulgular, key=lambda b: -ajanlar.DURUMLAR.index(b.durum)
                                               if b.durum in ajanlar.DURUMLAR else 0)
                      if b.durum in ("alarm", "dikkat")), "")
        bolum.append({"oda": a.oda, "durum": a.durum,
                      "sonuc": a.gorev_sonuc or f"{a.kpi_ad} {a.kpi_deger}", "sapma": sapma})
    return {"genel": genel, "genel_ad": GENEL[genel],
            "karar": ("; ".join(parca) + ".") if parca else "Tüm bölümler normal, aksiyon gerekmiyor.",
            "bolum": bolum,
            "sonraki": f"{_is_gunu_sonra(tarih, 1):%d.%m.%Y} {TOPLANTI_SAATI}",
            "senkron": senkron or "–"}


def olustur(ekip, tarih=None, senkron=None):
    """senkron: son veri güncellemesi (metin, İstanbul saati)."""
    tarih = pd.Timestamp(tarih or pd.Timestamp.now(tz="Europe/Istanbul").date())
    sayim = {d: sum(a.durum == d for a in ekip) for d in ("alarm", "dikkat", "normal")}
    aks = aksiyonlar(ekip, tarih)
    return {
        "tarih": tarih, "saat": TOPLANTI_SAATI, "yer": "Sanal Ofis · Toplantı odası",
        "yoneten": "Pres Master (Üretim Müdürü)",
        "katilimcilar": [f"{a.ad} ({a.oda})" for a in ekip],
        "sayim": sayim,
        "bolumler": [{"oda": a.oda, "ad": a.ad, "durum": a.durum, "kpi_ad": a.kpi_ad,
                      "kpi": a.kpi_deger, "not": a.kpi_not, "veri": a.veri_tarihi,
                      "gorev": a.gorev, "sonuc": a.gorev_sonuc} for a in ekip],
        "alarmlar": [(a.oda, b.durum, b.metin) for a in ekip for b in
                     sorted(a.bulgular, key=lambda b: -ajanlar.DURUMLAR.index(b.durum)
                            if b.durum in ajanlar.DURUMLAR else 0) if b.durum in ("alarm", "dikkat")],
        "aksiyonlar": aks,
        "sonuc": sonuc(ekip, tarih, sayim, aks, senkron),
        "mudur": mudur.rapor(ekip, tarih),
        # olumlu gelişmeler: kıyası olan ve normal kalan bulgular
        "izlenecek": [(a.oda, b.metin) for a in ekip for b in a.bulgular
                      if b.durum == "normal" and "→" in b.metin][:6],
    }


DURUM_ADI = {"alarm": "Alarm", "dikkat": "Dikkat", "normal": "Normal", "veri yok": "Veri yok"}
ISARET = {"alarm": "🔴", "dikkat": "🟡", "normal": "🟢", "veri yok": "⚪"}


def metin(t):
    """Sohbet / e-posta için Markdown tutanak."""
    s = [f"**Günlük Değerlendirme Toplantısı Tutanağı · {t['tarih']:%d.%m.%Y} {t['saat']}**",
         f"Yer: {t['yer']} · Yöneten: {t['yoneten']}",
         f"Katılımcılar: {', '.join(t['katilimcilar'])}",
         f"Genel durum: {t['sayim']['alarm']} alarm, {t['sayim']['dikkat']} dikkat, {t['sayim']['normal']} normal",
         "", "**1. Bölüm durumu**"]
    for b in t["bolumler"]:
        s.append(f"{ISARET[b['durum']]} {b['oda']}: {b['kpi_ad']} {b['kpi']} ({b['not']}) · veri {b['veri'] or '–'}")
    s += ["", "**2. Görev sonuçları**"]
    s += [f"• {b['ad']}: {b['sonuc']}" for b in t["bolumler"] if b["sonuc"]]
    s += ["", "**3. Alarmlar ve sapmalar**"]
    s += [f"{ISARET[d]} {oda}: {m}" for oda, d, m in t["alarmlar"]] or ["Sapma yok."]
    s += ["", "**4. Kararlar ve aksiyonlar**"]
    s += [f"{i}. {a['aksiyon']} · Sorumlu: {a['sorumlu']} · Termin: {a['termin']:%d.%m} · {a['oncelik']}"
          for i, a in enumerate(t["aksiyonlar"], 1)] or ["Aksiyon yok."]
    if t["izlenecek"]:
        s += ["", "**5. Normal seyreden göstergeler**"] + [f"• {oda}: {m}" for oda, m in t["izlenecek"]]
    s += ["", sonuc_metin(t["sonuc"])]
    if t.get("mudur"):
        s += ["", "**7. " + mudur.metin(t["mudur"], kisa=True).lstrip("*")]
    return "\n".join(s)


def sonuc_metin(r):
    """6. bölüm: toplantı sonucu (Markdown)."""
    s = ["**6. Toplantı sonucu**",
         f"{ISARET[r['genel']]} Genel değerlendirme: **{r['genel_ad']}**. {r['karar']}"]
    for b in r["bolum"]:
        s.append(f"{ISARET[b['durum']]} {b['oda']}: {b['sonuc']}" + (f" · Sapma: {b['sapma']}" if b["sapma"] else ""))
    s.append(f"Bir sonraki toplantı: {r['sonraki']} · Son veri güncellemesi: {r['senkron']}")
    return "\n".join(s)


# --------------------------------------------------------------------- PDF
FONT_KLASORU = Path(__file__).with_name("fonts")


def _fontlar():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "TN" in pdfmetrics.getRegisteredFontNames():
        return
    pdfmetrics.registerFont(TTFont("TN", str(FONT_KLASORU / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("TNB", str(FONT_KLASORU / "DejaVuSans-Bold.ttf")))


def pdf(t, renk):
    """A4 tutanak PDF'i (bytes). renk: durum → hex (ortak.DURUM_RENK)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape as x

    _fontlar()
    INK, MUTED, CIZGI, ZEMIN = "#232b37", "#5f6978", "#dde1e6", "#f4f5f2"
    st = {
        "baslik": ParagraphStyle("b", fontName="TNB", fontSize=15, leading=19, textColor=INK),
        "alt": ParagraphStyle("a", fontName="TN", fontSize=8.5, leading=11, textColor=MUTED),
        "h": ParagraphStyle("h", fontName="TNB", fontSize=10.5, leading=14, textColor=INK, spaceBefore=8,
                            spaceAfter=4),
        "p": ParagraphStyle("p", fontName="TN", fontSize=8.5, leading=11.5, textColor=INK),
        "pb": ParagraphStyle("pb", fontName="TNB", fontSize=8.5, leading=11.5, textColor=INK),
        "k": ParagraphStyle("k", fontName="TN", fontSize=7.5, leading=10, textColor=MUTED),
    }
    P = lambda m, s="p": Paragraph(x(str(m)), st[s])

    def acik(hex_, k=0.78):                 # durum rengini açık zemin tonuna çevir
        h = (renk.get(hex_) or "#a3abb8").lstrip("#")
        r_, g_, b_ = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        return colors.Color(*((c + (255 - c) * k) / 255 for c in (r_, g_, b_)))
    G = 180 * mm
    taban = [("FONTNAME", (0, 0), (-1, -1), "TN"), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(CIZGI)),
             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
             ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5)]
    bas_stil = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(ZEMIN)),
                ("FONTNAME", (0, 0), (-1, 0), "TNB")]

    hikaye = [P("ALBOND · PROFİL İMALAT", "k"), P("Günlük Değerlendirme Toplantısı Tutanağı", "baslik"),
              Spacer(1, 3 * mm)]
    meta = [[P("Tarih / saat", "pb"), P(f"{t['tarih']:%d.%m.%Y} · {t['saat']}"),
             P("Yer", "pb"), P(t["yer"])],
            [P("Yöneten", "pb"), P(t["yoneten"]), P("Genel durum", "pb"),
             P(f"{t['sayim']['alarm']} alarm · {t['sayim']['dikkat']} dikkat · {t['sayim']['normal']} normal")],
            [P("Katılımcılar", "pb"), P(", ".join(t["katilimcilar"])), "", ""]]
    m = Table(meta, colWidths=[24 * mm, 66 * mm, 24 * mm, 66 * mm])
    m.setStyle(TableStyle(taban + [("SPAN", (1, 2), (3, 2)),
                                   ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor(CIZGI)),
                                   ("BACKGROUND", (0, 0), (0, -1), colors.HexColor(ZEMIN)),
                                   ("BACKGROUND", (2, 0), (2, 1), colors.HexColor(ZEMIN))]))
    hikaye += [m, P("1. Bölüm durumu", "h")]

    satir = [[P("Bölüm", "pb"), P("Durum", "pb"), P("KPI", "pb"), P("Değer", "pb"), P("Kıyas / not", "pb"),
              P("Veri", "pb")]]
    renkli = []
    for i, b in enumerate(t["bolumler"], 1):
        satir.append([P(b["oda"]), P(DURUM_ADI[b["durum"]], "pb"), P(b["kpi_ad"]), P(b["kpi"], "pb"),
                      P(b["not"]), P(b["veri"] or "–")])
        renkli.append(("BACKGROUND", (1, i), (1, i), acik(b["durum"])))
    tb = Table(satir, colWidths=[27 * mm, 17 * mm, 32 * mm, 22 * mm, 60 * mm, 22 * mm], repeatRows=1)
    tb.setStyle(TableStyle(taban + bas_stil + renkli))
    hikaye += [tb, P("2. Görev sonuçları", "h")]

    gs = [[P("Agent", "pb"), P("Görev", "pb"), P("Sonuç", "pb")]] + [
        [P(b["ad"]), P(b["gorev"]), P(b["sonuc"])] for b in t["bolumler"] if b["sonuc"]]
    tg = Table(gs, colWidths=[30 * mm, 50 * mm, 100 * mm], repeatRows=1)
    tg.setStyle(TableStyle(taban + bas_stil))
    hikaye += [tg, P("3. Alarmlar ve sapmalar", "h")]

    al = [[P("", "pb"), P("Bölüm", "pb"), P("Bulgu", "pb")]]
    renkli = []
    for i, (oda, d, mt) in enumerate(t["alarmlar"], 1):
        al.append([P(DURUM_ADI[d], "pb"), P(oda), P(mt)])
        renkli.append(("BACKGROUND", (0, i), (0, i), acik(d)))
    if len(al) == 1:
        al.append([P("–"), P("–"), P("Sapma yok.")])
    ta = Table(al, colWidths=[16 * mm, 28 * mm, 136 * mm], repeatRows=1)
    ta.setStyle(TableStyle(taban + bas_stil + renkli))
    hikaye += [ta, P("4. Kararlar ve aksiyonlar", "h")]

    ak = [[P("No", "pb"), P("Aksiyon", "pb"), P("Sorumlu", "pb"), P("Termin", "pb"), P("Öncelik", "pb"),
           P("Durum", "pb")]]
    for i, a in enumerate(t["aksiyonlar"], 1):
        ak.append([P(i), P(a["aksiyon"]), P(a["sorumlu"]), P(f"{a['termin']:%d.%m.%Y}"), P(a["oncelik"]),
                   P("Açık")])
    if len(ak) == 1:
        ak.append([P("–"), P("Aksiyon yok."), "", "", "", ""])
    tk = Table(ak, colWidths=[9 * mm, 81 * mm, 30 * mm, 23 * mm, 19 * mm, 18 * mm], repeatRows=1)
    tk.setStyle(TableStyle(taban + bas_stil))
    hikaye.append(tk)

    if t["izlenecek"]:
        hikaye.append(P("5. Normal seyreden göstergeler", "h"))
        ti = Table([[P(oda), P(mt)] for oda, mt in t["izlenecek"]], colWidths=[28 * mm, 152 * mm])
        ti.setStyle(TableStyle(taban))
        hikaye.append(ti)

    r = t["sonuc"]
    hikaye.append(P("6. Toplantı sonucu", "h"))
    ts = [[P("Genel değerlendirme", "pb"), P(r["genel_ad"], "pb"), P(r["karar"])]]
    renkli = [("BACKGROUND", (1, 0), (1, 0), acik(r["genel"]))]
    for i, b in enumerate(r["bolum"], 1):
        ts.append([P(b["oda"]), P(DURUM_ADI[b["durum"]], "pb"),
                   P(b["sonuc"] + (f" · Sapma: {b['sapma']}" if b["sapma"] else ""))])
        renkli.append(("BACKGROUND", (1, i), (1, i), acik(b["durum"])))
    ts.append([P("Sonraki toplantı", "pb"), P(r["sonraki"]), P(f"Son veri güncellemesi: {r['senkron']}")])
    tsn = Table(ts, colWidths=[30 * mm, 22 * mm, 128 * mm])
    tsn.setStyle(TableStyle(taban + renkli + [("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor(INK))]))
    hikaye.append(tsn)

    mr = t.get("mudur")
    if mr:
        hikaye.append(P("7. Müdür özet raporu", "h"))
        for il in mr["iliskiler"]:
            hikaye.append(P("• " + il))
        for i, g in enumerate(mr["problemler"], 1):
            k = g["kural"]
            hikaye.append(P(f"{i}. {k['baslik']} · {g['ajan'].oda} · {DURUM_ADI[g['durum']]}", "pb"))
            satirlar = [("Problem", "; ".join(g["bulgular"][:3]) + (f" (+{len(g['bulgular']) - 3})"
                                                                     if len(g["bulgular"]) > 3 else "")),
                        ("Kök nedenler", "; ".join(k["kok"])), ("Ölçülebilir değişkenler", ", ".join(k["degisken"])),
                        ("Veri ihtiyacı", ", ".join(k["veri"])), ("Çözüm", "; ".join(k["cozum"])),
                        ("Finansal etki", g["finans"]), ("Otomasyon", k["otomasyon"]), ("Agent", k["agent"])]
            tp = Table([[P(ba, "pb"), P(de)] for ba, de in satirlar], colWidths=[36 * mm, 144 * mm])
            tp.setStyle(TableStyle(taban + [("BACKGROUND", (0, 0), (0, -1), acik(g["durum"], 0.88))]))
            hikaye.append(tp)
        if mr["veri"]:
            hikaye.append(P("Veri disiplini", "pb"))
            hikaye += [P(f"• {g['kural']['baslik']} ({g['ajan'].oda}): {g['bulgular'][0]}") for g in mr["veri"]]
        hikaye.append(P("Sonuç ve eylem planı", "pb"))
        ep = [[P("No", "pb"), P("İş", "pb"), P("Sorumlu", "pb"), P("Termin", "pb"), P("Öncelik", "pb")]] + [
            [P(i), P(p_["is"]), P(p_["sorumlu"]), P(f"{p_['termin']:%d.%m.%Y}"), P(p_["oncelik"])]
            for i, p_ in enumerate(mr["plan"], 1)]
        te = Table(ep, colWidths=[9 * mm, 95 * mm, 38 * mm, 21 * mm, 17 * mm], repeatRows=1)
        te.setStyle(TableStyle(taban + bas_stil))
        hikaye.append(te)

    hikaye += [Spacer(1, 10 * mm)]
    imza = Table([[P("Hazırlayan", "k"), P("Onaylayan", "k")],
                  [P("Sanal Ofis · Pres Master (agent)"), P("Üretim Müdürü")],
                  [P("\n"), P("İmza: ..............................")]], colWidths=[G / 2, G / 2])
    imza.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "TN"), ("TOPPADDING", (0, 0), (-1, -1), 2)]))
    hikaye.append(imza)

    def alt_bilgi(c, d):
        c.saveState()
        c.setFont("TN", 7)
        c.setFillColor(colors.HexColor(MUTED))
        c.drawString(15 * mm, 10 * mm, "Sanal Ofis agentları tarafından ALBOND RAPORLAR verisinden otomatik "
                                       "oluşturuldu. Eşikler ajanlar.py, aksiyon kuralları tutanak.py.")
        c.drawRightString(195 * mm, 10 * mm, f"Sayfa {d.page}")
        c.restoreState()

    tampon = io.BytesIO()
    doc = SimpleDocTemplate(tampon, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=14 * mm, bottomMargin=16 * mm,
                            title=f"Günlük Değerlendirme Toplantısı {t['tarih']:%d.%m.%Y}", author="Sanal Ofis")
    doc.build(hikaye, onFirstPage=alt_bilgi, onLaterPages=alt_bilgi)
    return tampon.getvalue()
