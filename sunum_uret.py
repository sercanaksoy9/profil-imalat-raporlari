"""Aylık 'Pres Üretim Raporları' sunumu (üst yönetim).

sablon/pres_uretim_sunumu.pptx şablonunun tasarımı, slayt sırası ve grafik
biçimi korunur; yalnızca grafiklerin verisi seçilen ay için yeniden doldurulur.

Veri kaynakları (panodaki raporların aynısı):
  uretim_aylik       → slayt 2-7  (yıllara göre aylık / günlük / saatlik üretim)
  pres_rapor_ozet    → slayt 8-10 (ram hızı, kalıp değişimi, duruşlar) ve
                       aylık Excel'e henüz girilmemiş ay için geçici üretim
  pres_rapor_gunluk  → geçici ayın çalışılan gün sayısı (kg/gün için)
  enerji             → slayt 11-14, 18-20
  tozboya_aylik      → slayt 15-17

Formüller (ENERJİ SARFİYATLAR Excel'iyle aynı):
  pres kWh/ton        = pres sayacı kWh ÷ pres hammaddesi × 1000
  hat kWh/ton         = (ana pano − 12.000 + kompresör) ÷ pres üretimi × 1000
  elektrik $/ton      = hat kWh × (fatura TL ÷ fabrika kWh) ÷ kur ÷ üretim ton
  doğalgaz m³/ton     = (6" + 8" + termik gaz) ÷ pres üretimi × 1000
  doğalgaz $/ton      = gaz m³ × (fatura TL ÷ fabrika m³) ÷ kur ÷ üretim ton

Komut satırı:  python sunum_uret.py 2026-11 [çıktı.pptx]
(bulut özetleri veri/*.parquet'ten okunur)
"""
from __future__ import annotations

import datetime as dt
import io
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
from pptx import Presentation
from pptx.chart.data import CategoryChartData

KLASOR = Path(__file__).resolve().parent
SABLON = KLASOR / "sablon" / "pres_uretim_sunumu.pptx"
GEREKEN = ["uretim_aylik", "pres_rapor_ozet", "pres_rapor_gunluk", "enerji", "tozboya_aylik"]

AY_BUYUK = ["OCAK", "ŞUBAT", "MART", "NISAN", "MAYIS", "HAZIRAN", "TEMMUZ", "AĞUSTOS",
            "EYLÜL", "EKIM", "KASIM", "ARALIK"]
AY_ADI = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
          "Eylül", "Ekim", "Kasım", "Aralık"]
HAT_SABIT_KWH = 12000          # ana panodan düşülen pres dışı yük
DURUSLAR = [("ARIZA", "ariza"), ("İŞLETME", "isletme"), ("ELEKTRİK KESİNTİSİ", "elektrik"),
            ("PLANLI DURUŞ", "planli"), ("İFTAR DURUŞ", "iftar")]


def _sayi(v):
    return None if v is None or pd.isna(v) else float(v)


def _ort(degerler):
    d = [v for v in degerler if v is not None]
    return sum(d) / len(d) if d else None


def _top(degerler):
    d = [v for v in degerler if v is not None]
    return sum(d) if d else None


# ---------------------------------------------------------------- veri hazırlığı
def _aylik_tablo(veriler, ay):
    """{(kaynak, ölçü): {ay_başı: değer}}; aylık Excel'de olmayan rapor ayı
    için günlük pres raporundan geçici değer. Dönen ikinci değer: geçici aylar."""
    u = veriler["uretim_aylik"].copy()
    u["tarih"] = pd.to_datetime(u["tarih"])
    tablo = {}
    for r in u.itertuples():
        tablo.setdefault((r.kaynak, r.olcu), {})[r.tarih.date()] = _sayi(r.deger)

    gecici = []
    o = veriler["pres_rapor_ozet"].copy()
    o["ay"] = pd.to_datetime(o["ay"])
    g = veriler["pres_rapor_gunluk"].copy()
    g["ay"] = pd.to_datetime(g["ay"])
    yil_basi = dt.date(ay.year, 1, 1)
    for a in sorted({x.date() for x in o["ay"]}):
        if not (yil_basi <= a <= ay) or tablo.get(('6"', "kg/ay"), {}).get(a) is not None:
            continue
        top = {"kg/ay": 0.0, "kg/gün": 0.0, "kg/saat": 0.0}
        for pres in ('6"', '8"'):
            s = o[(o["pres"] == pres) & (o["ay"].dt.date == a)]
            if s.empty or not s["testere"].iloc[0]:
                continue
            kg = float(s["testere"].iloc[0])
            gun = g[(g["pres"] == pres) & (g["ay"].dt.date == a) & (g["testere"] > 0)]["tarih"].nunique()
            d = {"kg/ay": kg, "kg/gün": kg / gun if gun else None, "kg/saat": _sayi(s["kg_saat"].iloc[0])}
            for olcu, v in d.items():
                tablo.setdefault((pres, olcu), {})[a] = v
                top[olcu] += v or 0
        for olcu, v in top.items():
            tablo.setdefault(("Toplam", olcu), {})[a] = v or None
        son = pd.to_datetime(g[g["ay"].dt.date == a]["tarih"]).max()
        gecici.append((a, son.date() if pd.notna(son) else a))
    return tablo, gecici


def _enerji(veriler, ay):
    e = veriler["enerji"].copy()
    e["tarih"] = pd.to_datetime(e["tarih"]).dt.date
    e = e[(e["tarih"] >= dt.date(ay.year, 1, 1)) & (e["tarih"] <= ay)].sort_values("tarih")
    e = e[e["pres_uretim"].fillna(0) > 0].reset_index(drop=True)
    ton = e["pres_uretim"] / 1000
    elk_birim = e["fab_elk_tl"] / e["fab_kwh"]
    gaz_birim = e["fab_gaz_tl"] / e["fab_gaz_m3"]
    hat_kwh = e["ana_pano_kwh"] - HAT_SABIT_KWH + e["komp_kwh"].fillna(0)
    pres_gaz = e["p6_gaz"].fillna(0) + e["p8_gaz"].fillna(0) + e["termik_gaz"].fillna(0)
    boya_ton = e["boya_uretim"] / 1000
    return {
        "ay": [AY_BUYUK[a.month - 1] for a in e["tarih"]],
        "p6_kwh_ton": e["p6_kwh"] / e["p6_hammadde"] * 1000,
        "p8_kwh_ton": e["p8_kwh"] / e["p8_hammadde"] * 1000,
        "p6_gaz_ton": e["p6_gaz"] / e["p6_hammadde"] * 1000,
        "p8_gaz_ton": e["p8_gaz"] / e["p8_hammadde"] * 1000,
        "termik_gaz_ton": e["termik_gaz"] / e["termik_uretim"] * 1000,
        "hat_kwh_ton": hat_kwh / ton,
        "pres_elk_usd_ton": hat_kwh * elk_birim / e["dolar"] / ton,
        "pres_gaz_ton": pres_gaz / ton,
        "pres_gaz_usd_ton": pres_gaz * gaz_birim / e["dolar"] / ton,
        "boya_gaz_ton": e["boya_gaz"] / boya_ton,
        "boya_kwh_ton": e["boya_kwh"] / boya_ton,
        "boya_elk_usd_ton": e["boya_kwh"] * elk_birim / e["dolar"] / boya_ton,
        "boya_gaz_usd_ton": e["boya_gaz"] * gaz_birim / e["dolar"] / boya_ton,
        "son_ay": e["tarih"].iloc[-1] if len(e) else None,
    }


# ---------------------------------------------------------------- grafik yazma
def _bicim(chart):
    """Şablon grafiğinde en çok kullanılan sayı biçimi (General → #,##0)."""
    kodlar = Counter()
    for el in chart._chartSpace.iter():
        if el.tag.endswith("}formatCode") and el.text and el.text != "General":
            kodlar[el.text] += 1
    return kodlar.most_common(1)[0][0] if kodlar else "#,##0"


def _doldur(chart, kategoriler, seriler):
    """seriler: [(ad, [değerler])] — şablonun seri sırası ve biçimi korunur."""
    bicim = _bicim(chart)
    cd = CategoryChartData(number_format=bicim)
    cd.categories = kategoriler
    for ad, degerler in seriler:
        cd.add_series(ad, [_sayi(v) for v in degerler], number_format=bicim)
    _dis_baglantiyi_kes(chart)
    chart.replace_data(cd)


def _dis_baglantiyi_kes(chart):
    """Şablondaki grafikler dışarıdaki Excel'e bağlı; bağlantı kaldırılır,
    python-pptx veriyi sunumun içine gömülü çalışma kitabı olarak yazar."""
    cs = chart._chartSpace
    for el in list(cs):
        if el.tag.endswith("}externalData"):
            rid = el.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            cs.remove(el)
            if rid in chart.part.rels:
                chart.part.rels.pop(rid)


def _yillik(chart, tablo, kaynak, olcu, ad, yillar, ay, toplam):
    kat = AY_BUYUK + ["Ortalama"] + (["TOPLAM"] if toplam else [])
    seriler = []
    for y in yillar:
        d = tablo.get((kaynak, olcu), {})
        ay_deg = [d.get(dt.date(y, m, 1)) if dt.date(y, m, 1) <= ay else None for m in range(1, 13)]
        satir = ay_deg + [_ort(ay_deg)] + ([_top(ay_deg)] if toplam else [])
        seriler.append((f"{ad} {y}", satir))
    _doldur(chart, kat, seriler)


def _grafikler(slayt):
    return [sh.chart for sh in slayt.shapes if sh.has_chart]


def _yil_degistir(slayt, eski, yeni):
    for sh in slayt.shapes:
        if not sh.has_text_frame:
            continue
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                if eski in r.text:
                    r.text = r.text.replace(eski, yeni)


def _not(slayt, metin):
    tf = slayt.notes_slide.notes_text_frame
    tf.text = (tf.text + "\n" if tf.text.strip() else "") + metin


# ---------------------------------------------------------------- ana fonksiyon
def sunum_uret(veriler: dict, ay: dt.date, sablon: Path = SABLON) -> tuple[bytes, list[str]]:
    """Seçilen ayın sunumu (pptx baytları) ve sunumla ilgili notlar."""
    ay = dt.date(ay.year, ay.month, 1)
    Y = ay.year
    notlar = []
    prs = Presentation(str(sablon))
    s = list(prs.slides)
    sablon_yili = "2026"

    # 2-7: yıllara göre pres üretimi
    tablo, gecici = _aylik_tablo(veriler, ay)
    yillar = list(range(Y - 3, Y + 1))
    for no, kaynaklar, olcu, ad, toplam in [
        (2, ('6"', '8"'), "kg/ay", "Pres Üretim (Kg/ay)", True),
        (3, ('6"', '8"'), "kg/saat", "Pres Üretim (Kg/Saat)", False),
        (4, ('6"', '8"'), "kg/gün", "Pres Üretim (Kg/Gün)", False),
        (5, ("Toplam",), "kg/ay", "Pres Üretim (Kg/Ay)", True),
        (6, ("Toplam",), "kg/gün", "Pres Üretim (Kg/Gün) Ort.", False),
        (7, ("Toplam",), "kg/saat", "Pres Üretim (Kg/Saat)", False),
    ]:
        for chart, kaynak in zip(_grafikler(s[no - 1]), kaynaklar):
            _yillik(chart, tablo, kaynak, olcu, ad, yillar, ay, toplam)
    for a, son in gecici:
        metin = (f"{AY_ADI[a.month - 1]} {a.year} pres üretimi aylık Excel'e henüz girilmediği "
                 f"için günlük pres raporundan alındı ({son:%d.%m.%Y} tarihine kadar, geçici).")
        notlar.append(metin)
        for no in range(2, 8):
            _not(s[no - 1], metin)

    # 8-10: ram hızı, setup, duruş (günlük pres raporu özeti)
    o = veriler["pres_rapor_ozet"].copy()
    o["ay"] = pd.to_datetime(o["ay"]).dt.date
    o = o[(o["ay"] >= dt.date(Y, 1, 1)) & (o["ay"] <= ay)]
    aylar = [dt.date(Y, m, 1) for m in range(1, ay.month + 1)]

    def deger(pres, a, sutun):
        r = o[(o["pres"] == pres) & (o["ay"] == a)]
        return _sayi(r[sutun].iloc[0]) if len(r) else None

    for chart, pres in zip(_grafikler(s[7]), ('6"', '8"')):
        _doldur(chart, AY_ADI, [("ORT. BASKI HIZI (MM/SN)",
                                 [deger(pres, dt.date(Y, m, 1), "hiz") if m <= ay.month else None
                                  for m in range(1, 13)])])
    for chart, pres in zip(_grafikler(s[8]), ('6"', '8"')):
        _doldur(chart, [AY_ADI[a.month - 1] for a in aylar],
                [(ad, [deger(pres, a, sut) for a in aylar]) for ad, sut in
                 [("KALIP DEĞİŞİM SAYISI", "setup"), ("DENEME SAYISI", "deneme"),
                  ("ÇALIŞMAYAN KALIP SAYISI", "calismayan_kalip")]])
    for chart, pres in zip(_grafikler(s[9]), ('6"', '8"')):
        seriler = []
        for m in range(1, 13):
            a = dt.date(Y, m, 1)
            brut = deger(pres, a, "brut_dk") if a <= ay else None
            seriler.append((AY_ADI[m - 1], [((deger(pres, a, sut) or 0) / brut) if brut else None
                                             for _, sut in DURUSLAR]))
        _doldur(chart, [ad for ad, _ in DURUSLAR], seriler)

    # 11-14, 18-20: enerji
    e = _enerji(veriler, ay)
    k = e["ay"]
    g = _grafikler
    _doldur(g(s[10])[0], k, [("TON BAŞINA ELEKTRİK TÜKETİMİ(KWh/TON)", e["p6_kwh_ton"])])
    _doldur(g(s[10])[1], k, [("TON BAŞINA ELEKTRİK TÜKETİMİ(KWh/TON)", e["p8_kwh_ton"])])
    _doldur(g(s[11])[0], k, [("TON BAŞINA DOĞALGAZ TÜKETİMİ(M3/TON)", e["p6_gaz_ton"])])
    _doldur(g(s[11])[1], k, [("TON BAŞINA DOĞALGAZ TÜKETİMİ(M3/TON)", e["p8_gaz_ton"])])
    _doldur(g(s[12])[0], k, [("m3/ton", e["termik_gaz_ton"])])
    _doldur(g(s[13])[0], k, [("ELEKTRİK MALİYETİ ($/Ton)", e["pres_elk_usd_ton"]),
                             ("HAT ELEKTRİK TÜKETİM (Kwh/Ton)", e["hat_kwh_ton"])])
    _doldur(g(s[13])[1], k, [("DOĞALGAZ MALİYETİ ($/Ton)", e["pres_gaz_usd_ton"]),
                             ("DOĞALGAZ TÜKETİM (M3/Ton)", e["pres_gaz_ton"])])
    _doldur(g(s[17])[0], k, [("DOĞALGAZ TÜKETİMİ (M3/TON)", e["boya_gaz_ton"])])
    _doldur(g(s[18])[0], k, [("TON BAŞINA ELEKTRİK TÜKETİMİ(KWh/TON)", e["boya_kwh_ton"])])
    _doldur(g(s[19])[0], k, [("ELEKTRİK MALİYETİ ($/Ton)", e["boya_elk_usd_ton"]),
                             ("DOĞALGAZ MALİYETİ ($/Ton)", e["boya_gaz_usd_ton"])])
    if e["son_ay"] is None or e["son_ay"] < ay:
        son = f"{AY_ADI[e['son_ay'].month - 1]} {e['son_ay'].year}" if e["son_ay"] else "yok"
        metin = f"Enerji Excel'inde {AY_ADI[ay.month - 1]} {Y} verisi yok; enerji slaytları {son} sonuna kadar."
        notlar.append(metin)
        for no in (11, 12, 13, 14, 18, 19, 20):
            _not(s[no - 1], metin)

    # 15-17: boyahane (fire dahil toplam üretim)
    t = veriler["tozboya_aylik"].copy()
    t["tarih"] = pd.to_datetime(t["tarih"]).dt.date
    t = t[t["kaynak"] == "Toz Boya Toplam"]
    tb = {(r.olcu, r.tarih): _sayi(r.deger) for r in t.itertuples()}
    for no, olcu, toplam in [(15, "kg/ay", True), (16, "kg/gün", False), (17, "kg/saat", False)]:
        seriler = []
        for y in (Y - 1, Y):
            d = [tb.get((olcu, dt.date(y, m, 1))) if dt.date(y, m, 1) <= ay else None for m in range(1, 13)]
            seriler.append((str(y), d + [_ort(d)] + ([_top(d)] if toplam else [])))
        _doldur(g(s[no - 1])[0], AY_BUYUK + ["Ortalama"] + (["TOPLAM"] if toplam else []), seriler)
    tb_son = max((a for (ol, a), v in tb.items() if ol == "kg/ay" and v and a <= ay), default=None)
    if tb_son is None or tb_son < ay:
        metin = (f"Toz boya aylık Excel'inde {AY_ADI[ay.month - 1]} {Y} verisi yok; boyahane "
                 f"üretim slaytları {AY_ADI[tb_son.month - 1] if tb_son else '-'} sonuna kadar.")
        notlar.append(metin)
        for no in (15, 16, 17):
            _not(s[no - 1], metin)

    if str(Y) != sablon_yili:
        for sl in s:
            _yil_degistir(sl, sablon_yili, str(Y))

    cikti = io.BytesIO()
    prs.save(cikti)
    return cikti.getvalue(), notlar


def parquetten_veriler(klasor: Path = KLASOR / "veri") -> dict:
    return {ad: pd.read_parquet(klasor / f"{ad}.parquet") for ad in GEREKEN}


def dosya_adi(ay: dt.date) -> str:
    return f"PRES ÜRETİM RAPORLARI {AY_BUYUK[ay.month - 1]} {ay.year}.pptx"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Kullanım: python sunum_uret.py YYYY-AA [çıktı.pptx]")
    yil, ay_no = map(int, sys.argv[1].split("-"))
    hedef_ay = dt.date(yil, ay_no, 1)
    icerik, aciklama = sunum_uret(parquetten_veriler(), hedef_ay)
    cikti_yolu = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(dosya_adi(hedef_ay))
    cikti_yolu.write_bytes(icerik)
    print(cikti_yolu)
    for n in aciklama:
        print("-", n)
