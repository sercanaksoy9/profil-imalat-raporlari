"""Aylık 'Pres Üretim Raporları' sunumu (üst yönetim).

sablon/pres_uretim_sunumu.pptx şablonunun slaytları, başlıkları, logo ve
arka planı korunur; grafikler seçilen ayın verisiyle kurumsal görünümde
(ALBOND kırmızısı + gri tonlar, veri etiketleri, ortalama çizgisi, sağda KPI
kartı) yeniden çizilir. Grafikler PowerPoint'in kendi grafikleridir.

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
from pathlib import Path

import pandas as pd
from pptx import Presentation
from lxml import etree
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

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


# ---------------------------------------------------------------- görünüm
KIRMIZI, KOYU, GRI1, GRI2, GRI3 = "D2232A", "3C3C3B", "8C8C8C", "BFBFBF", "E4E4E4"
YESIL, AMBER = "2E8B57", "E8A33D"
YAZI = "404040"
YIL_RENK = [GRI3, GRI2, GRI1, KIRMIZI]          # eski yıllar gri, rapor yılı kırmızı
FONT = "Calibri"
VERI_TABLOSU = True        # rakamlar grafiğin altında tablo; çubuk üstü etiket yok
KPI_EN = 1.85                                    # sağdaki KPI kartının genişliği (inç)
KUTU_1 = [(0.3, 1.08, 9.4, 5.22)]                # tek grafikli slayt
KUTU_2 = [(0.3, 1.04, 9.4, 2.6), (0.3, 3.72, 9.4, 2.6)]


def _rgb(h):
    return RGBColor.from_string(h)


def _tr(v, ondalik=0):
    """Türkçe sayı yazımı: 1.234.567,8"""
    if v is None:
        return "–"
    m = f"{v:,.{ondalik}f}"
    return m.replace(",", "X").replace(".", ",").replace("X", ".")


def _yuzde(a, b):
    return None if a is None or not b else (a / b - 1) * 100


def _eski_grafikleri_sil(slayt):
    for sh in [sh for sh in slayt.shapes if sh.has_chart]:
        el = sh._element
        rid = el.find(".//" + qn("c:chart")).get(qn("r:id"))
        el.getparent().remove(el)
        slayt.part.drop_rel(rid)


def _kutular(n):
    return KUTU_1 if n == 1 else KUTU_2


def _ortak_bicim(chart, baslik, bicim, eksen_bicim=None, lejant=True, tablo=True):
    chart.font.name = FONT
    chart.font.size = Pt(9)
    chart.font.color.rgb = _rgb(YAZI)
    chart.has_title = True
    tf = chart.chart_title.text_frame
    tf.text = baslik
    r = tf.paragraphs[0].runs[0]
    r.font.size, r.font.bold, r.font.color.rgb, r.font.name = Pt(12), True, _rgb(KIRMIZI), FONT
    va = chart.value_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = _rgb("EDEDED")
    va.major_gridlines.format.line.width = Pt(0.75)
    va.format.line.fill.background()
    va.tick_labels.number_format = eksen_bicim or bicim
    va.tick_labels.number_format_is_linked = False
    va.tick_labels.font.size = Pt(8)
    va.tick_labels.font.color.rgb = _rgb(GRI1)
    ca = chart.category_axis
    ca.format.line.color.rgb = _rgb(GRI2)
    ca.tick_labels.font.size = Pt(8)
    ca.tick_labels.font.color.rgb = _rgb(YAZI)
    ca.has_major_gridlines = False
    if VERI_TABLOSU and tablo:
        _veri_tablosu_ekle(chart)
        lejant = False                    # tablo satırları seri rengini gösterir
    chart.has_legend = lejant
    if lejant:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(8)
    # grafik alanı: beyaz, ince gri çerçeve
    cs = chart._chartSpace
    sp = cs.find(qn("c:spPr"))
    if sp is None:
        sp = etree.SubElement(cs, qn("c:spPr"))
        cs.insert(cs.index(cs.find(qn("c:chart"))) + 1, sp)
    sp.clear()
    sp.append(etree.fromstring(
        '<a:solidFill xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<a:srgbClr val="FFFFFF"/></a:solidFill>'))
    sp.append(etree.fromstring(
        '<a:ln xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" w="9525">'
        f'<a:solidFill><a:srgbClr val="{GRI3}"/></a:solidFill></a:ln>'))


def _veri_tablosu_ekle(chart):
    """Şablondaki gibi grafiğin altında veri tablosu (seri renk anahtarlı)."""
    pa = chart._chartSpace.find(qn("c:chart")).find(qn("c:plotArea"))
    a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    tablo = parse_xml(
        '<c:dTable xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart">'
        '<c:showHorzBorder val="1"/><c:showVertBorder val="1"/><c:showOutline val="1"/>'
        '<c:showKeys val="1"/>'
        f'<c:spPr><a:ln {a} w="6350"><a:solidFill><a:srgbClr val="{GRI2}"/></a:solidFill></a:ln></c:spPr>'
        f'<c:txPr><a:bodyPr {a}/><a:lstStyle {a}/><a:p {a}><a:pPr><a:defRPr sz="700">'
        f'<a:solidFill><a:srgbClr val="{YAZI}"/></a:solidFill></a:defRPr></a:pPr>'
        '<a:endParaRPr lang="tr-TR"/></a:p></c:txPr></c:dTable>')
    eksenler = [el for el in pa if el.tag in (qn("c:valAx"), qn("c:catAx"), qn("c:dateAx"), qn("c:serAx"))]
    pa.insert(pa.index(eksenler[-1]) + 1, tablo)


def _etiket(seri, bicim, konum=None, renk=YAZI, boyut=7.5, kalin=False):
    if VERI_TABLOSU:
        return
    dl = seri.data_labels
    dl.show_value = True
    dl.number_format = bicim
    dl.number_format_is_linked = False
    dl.font.size = Pt(boyut)
    dl.font.bold = kalin
    dl.font.color.rgb = _rgb(renk)
    if konum is not None:
        dl.position = konum


def _veri(kategoriler, seriler, bicim):
    cd = CategoryChartData(number_format=bicim)
    cd.categories = kategoriler
    for ad, degerler in seriler:
        cd.add_series(ad, [_sayi(v) for v in degerler])
    return cd


def _grafik_ekle(slayt, kutu, tur, kategoriler, seriler, bicim, kpi=True):
    x, y, w, h = kutu
    if kpi:
        w -= KPI_EN + 0.1
    gf = slayt.shapes.add_chart(tur, Inches(x), Inches(y), Inches(w), Inches(h),
                                _veri(kategoriler, seriler, "0.0%" if '"' in bicim else bicim))
    return gf.chart


def _sutun_pptx(slayt, kutu, baslik, kategoriler, seriler, renkler, bicim, eksen_bicim=None,
          etiketli=None, yigin=False, kpi=True):
    """seriler: [(ad, değerler)]; etiketli: veri etiketi gösterilecek seri sıraları."""
    tur = XL_CHART_TYPE.COLUMN_STACKED if yigin else XL_CHART_TYPE.COLUMN_CLUSTERED
    ch = _grafik_ekle(slayt, kutu, tur, kategoriler, seriler, bicim, kpi)
    _ortak_bicim(ch, baslik, bicim, eksen_bicim, lejant=len(seriler) > 1)
    plot = ch.plots[0]
    plot.gap_width = 55 if not yigin else 70
    plot.overlap = 100 if yigin else -5
    etiketli = range(len(seriler)) if etiketli is None else etiketli
    for i, (se, renk) in enumerate(zip(plot.series, renkler)):
        se.format.fill.solid()
        se.format.fill.fore_color.rgb = _rgb(renk)
        se.format.line.fill.background()
        if i in etiketli:
            if yigin:
                _etiket(se, bicim, XL_LABEL_POSITION.CENTER,
                        "FFFFFF" if renk in (KIRMIZI, KOYU, GRI1) else YAZI, 7)
            else:
                _etiket(se, bicim, XL_LABEL_POSITION.OUTSIDE_END,
                        KIRMIZI if renk == KIRMIZI else YAZI, 7.5, renk == KIRMIZI)
    return ch


def _cizgi_pptx(slayt, kutu, baslik, kategoriler, ad, degerler, bicim, renk=KIRMIZI, ortalama=True,
          kpi=True):
    """Tek ölçü + kesikli ortalama çizgisi."""
    seriler = [(ad, degerler)]
    ort = _ort([_sayi(v) for v in degerler])
    if ortalama and ort is not None:
        seriler.append((f"Ortalama ({_tr(ort, 1 if ort < 100 else 0)})", [ort] * len(degerler)))
    ch = _grafik_ekle(slayt, kutu, XL_CHART_TYPE.LINE_MARKERS, kategoriler, seriler, bicim, kpi)
    _ortak_bicim(ch, baslik, bicim, lejant=True)
    ana = ch.plots[0].series[0]
    ana.smooth = False
    ana.format.line.color.rgb = _rgb(renk)
    ana.format.line.width = Pt(2.5)
    ana.marker.style = XL_MARKER_STYLE.CIRCLE
    ana.marker.size = 7
    ana.marker.format.fill.solid()
    ana.marker.format.fill.fore_color.rgb = _rgb("FFFFFF")
    ana.marker.format.line.color.rgb = _rgb(renk)
    ana.marker.format.line.width = Pt(2)
    _etiket(ana, bicim, XL_LABEL_POSITION.ABOVE, KOYU, 8, True)
    if len(seriler) > 1:
        o = ch.plots[0].series[1]
        o.smooth = False
        o.format.line.color.rgb = _rgb(GRI1)
        o.format.line.width = Pt(1.25)
        o.format.line.dash_style = MSO_LINE_DASH_STYLE.DASH
        o.marker.style = XL_MARKER_STYLE.NONE
    return ch


def _bicimle(v, bicim):
    if v is None:
        return ""
    ondalik = len(bicim.split(".")[1]) if "." in bicim else 0
    return _tr(v, ondalik)


def _alt_tablo(slayt, kutu, kategoriler, satirlar):
    """satirlar: [((ad, değerler), biçim, renk)] — grafiğin altındaki rakam tablosu."""
    x, y, w, h = kutu
    n = len(kategoriler) + 1
    tb = slayt.shapes.add_table(len(satirlar) + 1, n, Inches(x), Inches(y), Inches(w), Inches(h))
    tb.name = "Veri tablosu"
    t = tb.table
    t.first_row = False
    t.horz_banding = False
    ilk = 1.75
    t.columns[0].width = Inches(ilk)
    for j in range(1, n):
        t.columns[j].width = Inches((w - ilk) / (n - 1))
    for i in range(len(satirlar) + 1):
        t.rows[i].height = Inches(h / (len(satirlar) + 1))

    def yaz(hucre, metin, renk=YAZI, kalin=False, hiza=PP_ALIGN.CENTER):
        hucre.fill.solid()
        hucre.fill.fore_color.rgb = _rgb("FFFFFF")
        hucre.margin_left = hucre.margin_right = Inches(0.03)
        hucre.margin_top = hucre.margin_bottom = 0
        hucre.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = hucre.text_frame
        tf.text = metin
        p = tf.paragraphs[0]
        p.alignment = hiza
        for r in p.runs:
            r.font.size, r.font.bold, r.font.color.rgb, r.font.name = Pt(7), kalin, _rgb(renk), FONT

    yaz(t.cell(0, 0), "")
    for j, k in enumerate(kategoriler, 1):
        yaz(t.cell(0, j), str(k))
    for i, ((ad, degerler), bicim, renk) in enumerate(satirlar, 1):
        yaz(t.cell(i, 0), "■ " + ad, renk, True, PP_ALIGN.LEFT)
        for j, v in enumerate(degerler, 1):
            yaz(t.cell(i, j), _bicimle(_sayi(v), bicim))


def _kombo_pptx(slayt, kutu, baslik, kategoriler, sutun_ser, cizgi_ser, sutun_bicim, cizgi_bicim,
          kpi=True):
    """Sütun (sol eksen, $/ton) + çizgi (sağ eksen, tüketim)."""
    # İkincil eksenli grafikte gömülü veri tablosu bazı programlarda bozuk
    # çiziliyor; rakamlar grafiğin altına ayrı bir PowerPoint tablosu olarak konur.
    if VERI_TABLOSU:
        x, y, w, h = kutu
        tablo_h = 0.62
        _alt_tablo(slayt, (x, y + h - tablo_h, w - (KPI_EN + 0.1 if kpi else 0), tablo_h), kategoriler,
                   [(sutun_ser, sutun_bicim, KIRMIZI), (cizgi_ser, cizgi_bicim, KOYU)])
        kutu = (x, y, w, h - tablo_h)
    ch = _grafik_ekle(slayt, kutu, XL_CHART_TYPE.COLUMN_CLUSTERED, kategoriler,
                      [sutun_ser, cizgi_ser], sutun_bicim, kpi)
    _ortak_bicim(ch, baslik, sutun_bicim, lejant=True, tablo=False)
    pa = ch._chartSpace.find(qn("c:chart")).find(qn("c:plotArea"))
    bar = pa.find(qn("c:barChart"))
    ser2 = bar.findall(qn("c:ser"))[1]
    bar.remove(ser2)
    inv = ser2.find(qn("c:invertIfNegative"))
    if inv is not None:
        ser2.remove(inv)
    ns = 'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"'
    line = parse_xml(f'<c:lineChart {ns}><c:grouping val="standard"/><c:varyColors val="0"/>'
                            f'<c:marker val="1"/><c:axId val="70001"/><c:axId val="70002"/></c:lineChart>')
    line.insert(2, ser2)
    pa.insert(pa.index(bar) + 1, line)
    son_eksen = pa.findall(qn("c:valAx"))[-1]
    cat2 = parse_xml(
        f'<c:catAx {ns}><c:axId val="70001"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
        '<c:delete val="1"/><c:axPos val="b"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/>'
        '<c:tickLblPos val="nextTo"/><c:crossAx val="70002"/><c:crosses val="autoZero"/>'
        '<c:auto val="1"/><c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>')
    val2 = parse_xml(
        f'<c:valAx {ns}><c:axId val="70002"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
        '<c:delete val="0"/><c:axPos val="r"/>'
        f'<c:numFmt formatCode="{cizgi_bicim}" sourceLinked="0"/><c:majorTickMark val="none"/>'
        '<c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
        '<c:spPr><a:ln xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:noFill/></a:ln></c:spPr>'
        '<c:txPr><a:bodyPr xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"/>'
        '<a:lstStyle xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"/>'
        '<a:p xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:pPr><a:defRPr sz="800">'
        f'<a:solidFill><a:srgbClr val="{KOYU}"/></a:solidFill></a:defRPr></a:pPr>'
        '<a:endParaRPr lang="tr-TR"/></a:p></c:txPr>'
        '<c:crossAx val="70001"/><c:crosses val="max"/><c:crossBetween val="between"/></c:valAx>')
    pa.insert(pa.index(son_eksen) + 1, cat2)
    pa.insert(pa.index(cat2) + 1, val2)
    b = ch.plots[0]
    b.gap_width = 70
    se = b.series[0]
    se.format.fill.solid()
    se.format.fill.fore_color.rgb = _rgb(KIRMIZI)
    se.format.line.fill.background()
    _etiket(se, sutun_bicim, XL_LABEL_POSITION.INSIDE_END, "FFFFFF", 8, True)
    c = ch.plots[1].series[0]
    c.smooth = False
    c.format.line.color.rgb = _rgb(KOYU)
    c.format.line.width = Pt(2.25)
    c.marker.style = XL_MARKER_STYLE.CIRCLE
    c.marker.size = 6
    c.marker.format.fill.solid()
    c.marker.format.fill.fore_color.rgb = _rgb(KOYU)
    c.marker.format.line.color.rgb = _rgb(KOYU)
    _etiket(c, cizgi_bicim, XL_LABEL_POSITION.ABOVE, KOYU, 7.5)
    return ch


def _kpi_kart_pptx(slayt, kutu, satirlar, baslik="ÖZET"):
    """Sağda KPI kartı. satirlar: [(etiket, değer metni, renk)]."""
    x, y, w, h = kutu
    kx = x + w - KPI_EN
    kart = slayt.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(kx), Inches(y),
                                  Inches(KPI_EN), Inches(h))
    kart.adjustments[0] = 0.06
    kart.fill.solid()
    kart.fill.fore_color.rgb = _rgb("F7F7F7")
    kart.line.color.rgb = _rgb(GRI3)
    kart.line.width = Pt(0.75)
    kart.shadow.inherit = False
    kart.name = "KPI kartı"
    ust = slayt.shapes.add_textbox(Inches(kx + 0.12), Inches(y + 0.08), Inches(KPI_EN - 0.24),
                                   Inches(0.28))
    p = ust.text_frame.paragraphs[0]
    r = p.add_run()
    r.text = baslik
    r.font.size, r.font.bold, r.font.color.rgb, r.font.name = Pt(9), True, _rgb(KIRMIZI), FONT
    ust.text_frame.margin_left = ust.text_frame.margin_right = 0
    alan = h - 0.42
    sat_h = alan / max(len(satirlar), 1)
    for i, (etiket, deger, renk) in enumerate(satirlar):
        tb = slayt.shapes.add_textbox(Inches(kx + 0.12), Inches(y + 0.36 + i * sat_h),
                                      Inches(KPI_EN - 0.24), Inches(sat_h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = 0
        tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p1 = tf.paragraphs[0]
        r1 = p1.add_run()
        r1.text = etiket
        r1.font.size, r1.font.color.rgb, r1.font.name = Pt(8), _rgb(GRI1), FONT
        p2 = tf.add_paragraph()
        r2 = p2.add_run()
        r2.text = deger
        buyuk = sat_h >= 0.7
        r2.font.size = Pt(17 if buyuk else 13)
        r2.font.bold, r2.font.color.rgb, r2.font.name = True, _rgb(renk), FONT


def _degisim(yuzde, iyi_yon=1):
    """'+5,2%' ve renk (iyi yön yeşil, kötü yön kırmızı)."""
    if yuzde is None:
        return "–", GRI1
    renk = YESIL if yuzde * iyi_yon >= 0 else KIRMIZI
    return ("+" if yuzde >= 0 else "") + _tr(yuzde, 1) + "%", renk


def _not(slayt, metin):
    tf = slayt.notes_slide.notes_text_frame
    tf.text = (tf.text + "\n" if tf.text.strip() else "") + metin


def _yil_degistir(slayt, eski, yeni):
    for sh in slayt.shapes:
        if not sh.has_text_frame:
            continue
        for p in sh.text_frame.paragraphs:
            for r in p.runs:
                if eski in r.text:
                    r.text = r.text.replace(eski, yeni)


# ---------------------------------------------------------------- çizim yönlendirme
# HTML sürümü (sunum_html.py) aynı hesapları kullanır: kayıt açıkken grafik ve
# kartlar PowerPoint'e çizilmez, tarif olarak listeye yazılır.
_KAYIT = None


def _cagri(tur, cizici):
    def fonk(slayt, *args, **kwargs):
        if _KAYIT is not None:
            _KAYIT.append({"tur": tur, "slayt": slayt, "args": args, "kwargs": kwargs})
            return None
        return cizici(slayt, *args, **kwargs)
    fonk.__name__ = tur
    return fonk


sutun = _cagri("sutun", _sutun_pptx)
cizgi = _cagri("cizgi", _cizgi_pptx)
kombo = _cagri("kombo", _kombo_pptx)
kpi_kart = _cagri("kpi_kart", _kpi_kart_pptx)


# ---------------------------------------------------------------- slayt grupları
def _yillik_slayt(slayt, kutu, baslik, tablo, kaynak, olcu, yillar, ay, toplam_mi, ton=False):
    d = tablo.get((kaynak, olcu), {})
    seriler = []
    for y in yillar:
        seriler.append((str(y), [d.get(dt.date(y, m, 1)) if dt.date(y, m, 1) <= ay else None
                                 for m in range(1, 13)]))
    # tonaj yuvarlanmaz: tabloda ton, virgülden sonra 3 basamak (kg hassasiyeti)
    bicim = '#,##0.000,' if ton else "#,##0"
    sutun(slayt, kutu, baslik + (" (ton)" if ton else ""), AY_BUYUK, seriler, YIL_RENK[-len(yillar):],
          bicim, eksen_bicim='#,##0,' if ton else None, etiketli=[len(yillar) - 1])
    Y = ay.year
    donem = [dt.date(Y, m, 1) for m in range(1, ay.month + 1)]
    # kıyas yalnızca iki yılda da verisi olan aylar üzerinden (eksik aylar yanıltmasın)
    ortak_ay = [a for a in donem if d.get(a) is not None and d.get(a.replace(year=Y - 1)) is not None]
    cur = [d.get(a) for a in donem]
    k_cur = [d.get(a) for a in ortak_ay]
    onc = [d.get(a.replace(year=Y - 1)) for a in ortak_ay]
    tam = len(ortak_ay) == len([v for v in cur if v is not None])
    ad_donem = f"Oca–{AY_ADI[ay.month - 1][:3]}"
    # kıyaslanan ayların adı: ardışıksa "Şub–Kas", değilse "Oca, Mar, Nis"
    if tam:
        ad_kiyas = ad_donem
    elif ortak_ay and [a.month for a in ortak_ay] == list(range(ortak_ay[0].month, ortak_ay[-1].month + 1)):
        ad_kiyas = f"{AY_ADI[ortak_ay[0].month - 1][:3]}–{AY_ADI[ortak_ay[-1].month - 1][:3]}"
    else:
        ad_kiyas = ", ".join(AY_ADI[a.month - 1][:3] for a in ortak_ay) or "–"
    # iki yıl da aynı aylarla gösterilir: ekrandaki iki sayı ile değişim oranı birbirini tutar
    if toplam_mi:
        a, b = _top(k_cur), _top(onc)
        deg, renk = _degisim(_yuzde(a, b))
        son = ((f"{Y} aylık ortalama", f"{_tr((_ort(cur) or 0) / 1000, 3)} ton", KOYU) if tam else
               (f"{Y} {ad_donem} toplam", f"{_tr((_top(cur) or 0) / 1000, 3)} ton", KOYU))
        satir = [(f"{Y} {ad_kiyas} toplam", f"{_tr((a or 0) / 1000, 3)} ton", KOYU),
                 (f"{Y - 1} {ad_kiyas} toplam", f"{_tr((b or 0) / 1000, 3)} ton", GRI1),
                 (f"Değişim ({ad_kiyas})", deg, renk),
                 son]
    else:
        a, b = _ort(k_cur), _ort(onc)
        deg, renk = _degisim(_yuzde(a, b))
        birim = olcu
        enyi = max(((v, i) for i, v in enumerate(cur) if v is not None), default=(None, None))
        satir = [(f"{Y} {ad_kiyas} ort. ({birim})", _tr(a), KOYU),
                 (f"{Y - 1} {ad_kiyas} ort.", _tr(b), GRI1),
                 (f"Değişim ({ad_kiyas})", deg, renk),
                 ("En yüksek ay", f"{AY_ADI[enyi[1]]} · {_tr(enyi[0])}" if enyi[0] else "–", KOYU)]
    kpi_kart(slayt, kutu, satir)


def _cizgi_slayt(slayt, kutu, baslik, kategoriler, ad, degerler, bicim, ondalik, birim, iyi_yon):
    degerler = [_sayi(v) for v in degerler]
    cizgi(slayt, kutu, baslik, kategoriler, ad, degerler, bicim)
    dolu = [(k, v) for k, v in zip(kategoriler, degerler) if v is not None]
    if not dolu:
        return
    son_k, son = dolu[-1]
    ort = _ort([v for _, v in dolu])
    deg, renk = _degisim(_yuzde(son, ort), iyi_yon)
    eniyi = (max if iyi_yon > 0 else min)(dolu, key=lambda t: t[1])
    kpi_kart(slayt, kutu, [
        (f"{son_k.capitalize()} ({birim})", _tr(son, ondalik), KOYU),
        ("Yıl ortalaması", _tr(ort, ondalik), GRI1),
        ("Son ay / ortalama", deg, renk),
        ("En iyi ay", f"{eniyi[0].capitalize()} · {_tr(eniyi[1], ondalik)}", KOYU),
    ])


# ---------------------------------------------------------------- ana fonksiyon
def sunum_uret(veriler: dict, ay: dt.date, sablon: Path = SABLON) -> tuple[bytes, list[str]]:
    """Seçilen ayın sunumu (pptx baytları) ve sunumla ilgili notlar."""
    ay = dt.date(ay.year, ay.month, 1)
    Y = ay.year
    notlar = []
    prs = Presentation(str(sablon))
    s = list(prs.slides)
    sablon_yili = "2026"
    for sl in s[1:20]:
        _eski_grafikleri_sil(sl)

    # 2-7: yıllara göre pres üretimi
    tablo, gecici = _aylik_tablo(veriler, ay)
    yillar = list(range(Y - 3, Y + 1))
    for no, basliklar, kaynaklar, olcu, toplam_mi in [
        (2, ('Yıllara Göre 6" Aylık Üretim Grafiği', 'Yıllara Göre 8" Aylık Üretim Grafiği'),
         ('6"', '8"'), "kg/ay", True),
        (3, ('Yıllara Göre 6" Saatlik Ort. Üretim Grafiği (kg/saat)',
             'Yıllara Göre 8" Saatlik Ort. Üretim Grafiği (kg/saat)'), ('6"', '8"'), "kg/saat", False),
        (4, ('Yıllara Göre 6" Gün Ort. Üretim Grafiği (kg/gün)',
             'Yıllara Göre 8" Gün Ort. Üretim Grafiği (kg/gün)'), ('6"', '8"'), "kg/gün", False),
        (5, ("Yıllara Göre Presler Toplam Aylık Üretim Grafiği",), ("Toplam",), "kg/ay", True),
        (6, ("Yıllara Göre Presler Toplam Günlük Ort. Üretim Grafiği (kg/gün)",), ("Toplam",),
         "kg/gün", False),
        (7, ("Yıllara Göre Presler Toplam Saatlik Ort. Üretim Grafiği (kg/saat)",), ("Toplam",),
         "kg/saat", False),
    ]:
        for kutu, baslik, kaynak in zip(_kutular(len(kaynaklar)), basliklar, kaynaklar):
            _yillik_slayt(s[no - 1], kutu, baslik, tablo, kaynak, olcu, yillar, ay, toplam_mi,
                          ton=(olcu == "kg/ay"))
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
    kat = [AY_ADI[a.month - 1] for a in aylar]

    def deger(pres, a, sutun_):
        r = o[(o["pres"] == pres) & (o["ay"] == a)]
        return _sayi(r[sutun_].iloc[0]) if len(r) else None

    for kutu, pres, baslik in zip(KUTU_2, ('6"', '8"'),
                                  ("6 INC ORT. BASKI HIZI (MM/SN)", "8 INC ORT. BASKI HIZI (MM/SN)")):
        _cizgi_slayt(s[7], kutu, baslik, kat, "Ort. baskı hızı (mm/sn)",
                     [deger(pres, a, "hiz") for a in aylar], "0.00", 2, "mm/sn", +1)

    for kutu, pres, baslik in zip(KUTU_2, ('6"', '8"'),
                                  ("6 INC AYLARA GÖRE SETUPLAR", "8 INC AYLARA GÖRE SETUPLAR")):
        kalemler = [("Kalıp değişim", "setup", KOYU), ("Deneme", "deneme", KIRMIZI),
                    ("Çalışmayan kalıp", "calismayan_kalip", GRI2)]
        sutun(s[8], kutu, baslik, kat, [(ad, [deger(pres, a, c) for a in aylar]) for ad, c, _ in kalemler],
              [r for *_, r in kalemler], "#,##0;;;")
        top = {c: _top([deger(pres, a, c) for a in aylar]) or 0 for _, c, _ in kalemler}
        deneme_oran = top["deneme"] / top["setup"] * 100 if top["setup"] else None
        calismayan = top["calismayan_kalip"] / top["setup"] * 100 if top["setup"] else None
        kpi_kart(s[8], kutu, [
            (f"{Y} kalıp değişimi", _tr(top["setup"]), KOYU),
            ("Aylık ortalama", _tr(top["setup"] / len(aylar)), GRI1),
            ("Deneme / değişim", f"%{_tr(deneme_oran, 1)}", KIRMIZI),
            ("Çalışmayan / değişim", f"%{_tr(calismayan, 1)}", KOYU),
        ])

    renk_durus = [KIRMIZI, KOYU, AMBER, GRI1, GRI2]
    for kutu, pres, baslik in zip(KUTU_2, ('6"', '8"'),
                                  ("6 INC AYLARA GÖRE DURUŞLAR (brüt sürenin %'si)",
                                   "8 INC AYLARA GÖRE DURUŞLAR (brüt sürenin %'si)")):
        seriler = []
        for ad, sut in DURUSLAR:
            seriler.append((ad.capitalize() if ad != "İŞLETME" else "İşletme",
                            [((deger(pres, a, sut) or 0) / deger(pres, a, "brut_dk"))
                             if deger(pres, a, "brut_dk") else None for a in aylar]))
        ch = sutun(s[9], kutu, baslik, kat, seriler, renk_durus, '[<0.015]"";0.0%', eksen_bicim="0%",
                   yigin=True)
        brut = _top([deger(pres, a, "brut_dk") for a in aylar]) or 0
        kalem_top = {ad: _top([deger(pres, a, sut) for a in aylar]) or 0 for ad, sut in DURUSLAR}
        toplam = sum(kalem_top.values())
        en = max(kalem_top, key=kalem_top.get)
        son_brut = deger(pres, ay, "brut_dk")
        son = sum((deger(pres, ay, sut) or 0) for _, sut in DURUSLAR) / son_brut if son_brut else None
        kpi_kart(s[9], kutu, [
            (f"{Y} duruş oranı", f"%{_tr(toplam / brut * 100 if brut else None, 1)}", KOYU),
            (f"{AY_ADI[ay.month - 1]} duruş oranı", f"%{_tr(son * 100 if son is not None else None, 1)}",
             KIRMIZI if son and brut and son > toplam / brut else YESIL),
            ("Toplam duruş", f"{_tr(toplam / 60, 0)} saat", GRI1),
            ("En büyük kalem", en.capitalize() if toplam else "–", KOYU),
        ])

    # 11-14, 18-20: enerji
    e = _enerji(veriler, ay)
    k = e["ay"]
    for kutu, anahtar, baslik in zip(KUTU_2, ("p6_kwh_ton", "p8_kwh_ton"),
                                     ('6" PRES TON BAŞINA ELEKTRİK TÜKETİMİ (KWh/TON)',
                                      '8" PRES TON BAŞINA ELEKTRİK TÜKETİMİ (KWh/TON)')):
        _cizgi_slayt(s[10], kutu, baslik, k, "kWh/ton", e[anahtar], "#,##0", 0, "kWh/ton", -1)
    for kutu, anahtar, baslik in zip(KUTU_2, ("p6_gaz_ton", "p8_gaz_ton"),
                                     ('6" PRES TON BAŞINA DOĞALGAZ TÜKETİMİ (M3/TON)',
                                      '8" PRES TON BAŞINA DOĞALGAZ TÜKETİMİ (M3/TON)')):
        _cizgi_slayt(s[11], kutu, baslik, k, "m³/ton", e[anahtar], "#,##0.0", 1, "m³/ton", -1)
    _cizgi_slayt(s[12], KUTU_1[0], "TERMİKLER DOĞALGAZ SARFİYATI M3/TON", k, "m³/ton",
                 e["termik_gaz_ton"], "#,##0.0", 1, "m³/ton", -1)

    def maliyet_slayt(slayt, kutu, baslik, usd, tuketim, ad_usd, ad_tuk, birim_tuk, tuk_bicim):
        kombo(slayt, kutu, baslik, k, (ad_usd, list(usd)), (ad_tuk, list(tuketim)), "#,##0.0",
              tuk_bicim)
        usd = [_sayi(v) for v in usd]
        tuketim = [_sayi(v) for v in tuketim]
        deg, renk = _degisim(_yuzde(usd[-1], _ort(usd)), -1)
        kpi_kart(slayt, kutu, [
            (f"{k[-1].capitalize()} ($/ton)", _tr(usd[-1], 1), KIRMIZI),
            ("Yıl ortalaması ($/ton)", _tr(_ort(usd), 1), GRI1),
            ("Son ay / ortalama", deg, renk),
            (f"{k[-1].capitalize()} ({birim_tuk})", _tr(tuketim[-1], 0), KOYU),
        ])

    maliyet_slayt(s[13], KUTU_2[0], "Presler Toplam Elektrik Dağılımı", e["pres_elk_usd_ton"],
                  e["hat_kwh_ton"], "Elektrik maliyeti ($/ton)", "Hat elektrik tüketimi (kWh/ton)",
                  "kWh/ton", "#,##0")
    maliyet_slayt(s[13], KUTU_2[1], "Presler Toplam Doğalgaz Dağılımı", e["pres_gaz_usd_ton"],
                  e["pres_gaz_ton"], "Doğalgaz maliyeti ($/ton)", "Doğalgaz tüketimi (m³/ton)",
                  "m³/ton", "#,##0")
    _cizgi_slayt(s[17], KUTU_1[0], "Boyahane Tüketim Miktarı (M3/Ton)", k, "Doğalgaz (m³/ton)",
                 e["boya_gaz_ton"], "#,##0", 0, "m³/ton", -1)
    _cizgi_slayt(s[18], KUTU_1[0], "Boyahane Elektrik Tüketim (Kw/Ton)", k, "Elektrik (kWh/ton)",
                 e["boya_kwh_ton"], "#,##0", 0, "kWh/ton", -1)
    # 20: elektrik + doğalgaz maliyeti yığılmış ($/ton)
    ch = sutun(s[19], KUTU_1[0], "Boyahane Toplam Enerji Maliyeti ($/Ton)", k,
               [("Elektrik maliyeti ($/ton)", list(e["boya_elk_usd_ton"])),
                ("Doğalgaz maliyeti ($/ton)", list(e["boya_gaz_usd_ton"]))],
               [KOYU, KIRMIZI], "#,##0.0", eksen_bicim="#,##0", yigin=True)
    elk = [_sayi(v) for v in e["boya_elk_usd_ton"]]
    gaz = [_sayi(v) for v in e["boya_gaz_usd_ton"]]
    topl = [(a or 0) + (b or 0) for a, b in zip(elk, gaz)]
    deg, renk = _degisim(_yuzde(topl[-1], _ort(topl)), -1) if topl else ("–", GRI1)
    kpi_kart(s[19], KUTU_1[0], [
        (f"{k[-1].capitalize()} toplam ($/ton)", _tr(topl[-1], 1) if topl else "–", KIRMIZI),
        ("Yıl ortalaması ($/ton)", _tr(_ort(topl), 1), GRI1),
        ("Son ay / ortalama", deg, renk),
        (f"{k[-1].capitalize()} doğalgaz ($/ton)", _tr(gaz[-1], 1) if gaz else "–", KOYU),
        (f"{k[-1].capitalize()} elektrik ($/ton)", _tr(elk[-1], 1) if elk else "–", KOYU),
    ])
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
    for no, olcu, baslik in [(15, "kg/ay", "Yıllara Göre Boyahane Üretim Grafiği (Kg/Ay)"),
                             (16, "kg/gün", "Yıllara Göre Boyahane Üretim Grafiği (Kg/Gün)"),
                             (17, "kg/saat", "Yıllara Göre Boyahane Üretim Grafiği (Kg/Saat)")]:
        tablo_tb = {("TB", olcu): {a: v for (ol, a), v in tb.items() if ol == olcu}}
        _yillik_slayt(s[no - 1], KUTU_1[0], baslik, tablo_tb, "TB", olcu, [Y - 1, Y], ay,
                      olcu == "kg/ay")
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
