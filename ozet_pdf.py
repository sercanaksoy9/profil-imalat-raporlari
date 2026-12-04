"""Yönetim özeti PDF'i (Ana Sayfa'daki "PDF özet indir" düğmesi).

Tek A4 sayfa (bulgu çoksa ikinci sayfaya taşar): ALBOND logosu, veri tarihi,
dört ana gösterge ve önceki dönemle kıyas oku, iki küçük grafik (aylık pres
üretimi, günlük pres firesi), bölüm durumları ve dikkat gerektirenler.
Görünüm Ana Sayfa temasıyla aynıdır: lacivert vurgu, renk yalnız durum için.

Streamlit'e bağlı değildir: tablolar ve agent sonuçları dışarıdan verilir,
böylece zamanlanmış bir görevden de (ör. aylık yönetim e-postası) çağrılabilir.
`ana_kpi` Ana Sayfa'nın KPI kutucukları da bu modülden gelir (tek hesap).
"""
import io
from pathlib import Path

import pandas as pd

import ajanlar
import raporlar
from tutanak import _fontlar

AY = ajanlar.AY
AY_KISA = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
LOGO = Path(__file__).with_name("gorsel") / "albond_logo_yatay.png"
DURUM_ADI = {"normal": "Normal", "dikkat": "Dikkat", "alarm": "Alarm", "veri yok": "Veri yok"}

# Tema (ortak.py ile aynı değerler; ortak.py Streamlit'e bağlı olduğu için burada tekrar)
VURGU, KABUK, SAYFA, CIZGI = "#1b4f8a", "#1d2d3e", "#f5f6f7", "#e5e7ea"
YAZI, SOLUK, SONUK = "#32363a", "#6a6d70", "#a3abb8"
VURGU_ACIK = "#c9d7e8"


def _s(v, ondalik=0):
    return ajanlar._s(v, ondalik)


# --------------------------------------------------------------------- hesap
def ana_kpi(gunluk, enerji, aylik):
    """Dört ana gösterge: (başlık, alt başlık, değer, birim, fark metni, iyi mi, durum, dip, sayfa)."""
    kartlar = []
    if gunluk is not None and not gunluk.empty:
        d = gunluk[gunluk["hammadde"].fillna(0) > 0]
        son = d["tarih"].max()
        ay_bas = son.replace(day=1)
        gecen_bas = ay_bas - pd.DateOffset(months=1)
        bu = ajanlar._pres_toplam(d[d["tarih"] >= ay_bas])
        gecen = ajanlar._pres_toplam(d[(d["tarih"] >= gecen_bas) & (d["tarih"] < ay_bas)])
        donem = f"{ay_bas.day}–{son.day} {AY[son.month - 1]} {son.year}"
        gecen_ad = AY[gecen_bas.month - 1]

        durum, sapma = ajanlar.degerlendir("pres_fire", bu["fire"], gecen["fire"])
        fark = (bu["fire"] - gecen["fire"]) if bu["fire"] is not None and gecen["fire"] is not None else None
        kartlar.append(("Pres firesi", donem, _s(bu["fire"] * 100, 1) if bu["fire"] is not None else "–",
                        "%", sapma, fark is not None and fark <= 0, durum,
                        f"{gecen_ad}: %{_s(gecen['fire'] * 100, 1) if gecen['fire'] else '–'}",
                        "sayfa_pres_uretim.py"))

        t = ajanlar.ay_sonu_tahmini(gunluk)
        tahmin = t["tahmin"] if t else None
        ort3 = None
        # Kıyas Planlama ile aynı kaynaktan: aylık pres üretimi (Toplam kg/ay)
        seri = aylik_uretim(aylik, gunluk)
        kapali = seri[seri.index < ay_bas].tail(3)
        if len(kapali):
            ort3 = kapali.mean()
        durum, sapma = ajanlar.degerlendir("ay_tahmini", tahmin, ort3)
        kartlar.append(("Testere üretimi", donem, _s(bu["test"] / 1000, 1), "ton",
                        f"tahmin {sapma}", tahmin is not None and ort3 is not None and tahmin >= ort3, durum,
                        f"Ay sonu {_s(tahmin / 1000, 1) if tahmin else '–'} · "
                        f"3 ay ort. {_s(ort3 / 1000, 1) if ort3 else '–'} ton", "sayfa_pres_aylik.py"))

        durum, sapma = ajanlar.degerlendir("pres_kg_saat", bu["kg_saat"], gecen["kg_saat"])
        kartlar.append(("Saatlik üretim", donem, _s(bu["kg_saat"]), "kg/saat", sapma,
                        bool(bu["kg_saat"] and gecen["kg_saat"] and bu["kg_saat"] >= gecen["kg_saat"]),
                        durum, f"{gecen_ad}: {_s(gecen['kg_saat'])} kg/saat", "sayfa_pres_uretim.py"))

    if enerji is not None and not enerji.empty:
        e = enerji.sort_values("tarih")
        son = e["tarih"].max()
        s = raporlar.enerji_ozet(e[e["tarih"] == son])
        o = raporlar.enerji_ozet(e[e["tarih"] < son].tail(3))
        deger, kiyas = s.get("pres_enerji_usd_ton"), o.get("pres_enerji_usd_ton")
        durum, sapma = ajanlar.degerlendir("enerji_ton", deger, kiyas)
        kartlar.append(("Pres enerji maliyeti", f"{AY[son.month - 1]} {son.year}", _s(deger, 1), "$/ton",
                        sapma, bool(deger and kiyas and deger <= kiyas), durum,
                        f"Önceki 3 ay: {_s(kiyas, 1)} $/ton", "sayfa_enerji.py"))
    return kartlar


def ok_bilgisi(sapma, iyi, durum, renk):
    """KPI kıyas oku: (ok, metin, renk) ya da kıyas yoksa None. Ana Sayfa ile aynı kural."""
    if "kıyas yok" in sapma:
        return None
    r = renk["normal"] if iyi else renk["alarm"] if durum == "alarm" else renk["dikkat"]
    return ("▲" if "+" in sapma else "▼"), sapma.replace("+", "").replace("−", ""), r


def aylik_uretim(aylik, gunluk=None):
    """Aylık pres üretimi (kg, index ayın ilk günü). Aylık Excel yoksa günlük rapordan."""
    if aylik is not None and not aylik.empty:
        return ajanlar._aylik_seri(aylik, "Toplam", "kg/ay")
    if gunluk is not None and not gunluk.empty:
        return gunluk.groupby("ay")["testere"].sum().sort_index()
    return pd.Series(dtype=float)


def grafik_verisi(gunluk, aylik):
    """İki grafiğin verisi: son 12 ay üretimi (+ içinde bulunulan ayın tahmini) ve son 30 günün firesi."""
    out = {"aylar": [], "gunler": []}
    t = ajanlar.ay_sonu_tahmini(gunluk) if gunluk is not None and not gunluk.empty else None
    seri = aylik_uretim(aylik, gunluk)
    if t:
        seri = seri[seri.index < t["ay"]]
    for ay, kg in seri.tail(12 if not t else 11).items():
        out["aylar"].append({"ay": pd.Timestamp(ay), "ton": kg / 1000, "tahmin": None})
    if t:
        out["aylar"].append({"ay": t["ay"], "ton": t["simdiye"] / 1000,
                             "tahmin": t["tahmin"] / 1000 if t["tahmin"] else None})
    if gunluk is not None and not gunluk.empty:
        d = gunluk[gunluk["hammadde"].fillna(0) > 0]
        g = d.groupby("tarih")[["hammadde", "testere"]].sum()
        g = g[g.index > g.index.max() - pd.Timedelta(days=30)]
        for tarih, r in g.iterrows():
            out["gunler"].append({"tarih": tarih, "fire": (r["hammadde"] - r["testere"]) / r["hammadde"]})
        out["fire_ort"] = ajanlar._pres_toplam(d[d["tarih"].isin(g.index)])["fire"]
    return out


# --------------------------------------------------------------------- grafikler
def _cubuk_grafik(veri, gen, yuk):
    """Aylık pres üretimi (ton): kapanan aylar açık lacivert, bu ay koyu + tahmin çerçevesi."""
    from reportlab.graphics.shapes import Drawing, Line, Rect, String
    from reportlab.lib import colors
    d = Drawing(gen, yuk)
    aylar = veri["aylar"]
    if not aylar:
        d.add(String(gen / 2, yuk / 2, "Veri yok", fontName="TN", fontSize=8, fillColor=colors.HexColor(SOLUK),
                     textAnchor="middle"))
        return d
    sol, alt, ust = 4, 20, 10
    tepe = max(max(a["ton"], a["tahmin"] or 0) for a in aylar) * 1.08 or 1
    alan = gen - sol * 2
    adim = alan / len(aylar)
    gen_c = adim * 0.62
    olcek = (yuk - alt - ust) / tepe
    kapali = [a["ton"] for a in aylar if a["tahmin"] is None]
    ort3 = sum(kapali[-3:]) / len(kapali[-3:]) if kapali else None
    d.add(Line(sol, alt, gen - sol, alt, strokeColor=colors.HexColor(CIZGI), strokeWidth=0.6))
    for i, a in enumerate(aylar):
        x = sol + i * adim + (adim - gen_c) / 2
        bu_ay = a["tahmin"] is not None
        if bu_ay and a["tahmin"]:
            d.add(Rect(x, alt, gen_c, a["tahmin"] * olcek, fillColor=colors.white,
                       strokeColor=colors.HexColor(VURGU), strokeWidth=0.7, strokeDashArray=[2, 1.5]))
        d.add(Rect(x, alt, gen_c, a["ton"] * olcek, strokeColor=None,
                   fillColor=colors.HexColor(VURGU if bu_ay else VURGU_ACIK)))
        deger = a["tahmin"] if bu_ay and a["tahmin"] else a["ton"]
        d.add(String(x + gen_c / 2, alt + deger * olcek + 2.5, _s(deger, 0), fontName="TNB" if bu_ay else "TN",
                     fontSize=6.2, fillColor=colors.HexColor(KABUK if bu_ay else SOLUK), textAnchor="middle"))
        d.add(String(x + gen_c / 2, alt - 8, AY_KISA[a["ay"].month - 1], fontName="TNB" if bu_ay else "TN",
                     fontSize=6.2, fillColor=colors.HexColor(KABUK if bu_ay else SOLUK), textAnchor="middle"))
        if a["ay"].month == 1 or i == 0:          # yıl, ayın altında
            d.add(String(x + gen_c / 2, alt - 15, str(a["ay"].year), fontName="TN", fontSize=5.4,
                         fillColor=colors.HexColor(SONUK), textAnchor="middle"))
    if ort3:
        y = alt + ort3 * olcek
        n = len(kapali)
        x1 = sol + max(n - 3, 0) * adim
        d.add(Line(x1, y, gen - sol, y, strokeColor=colors.HexColor(YAZI), strokeWidth=0.6,
                   strokeDashArray=[1.5, 1.5]))
        d.add(String(gen - sol, y + 2.5, f"3 ay ort. {_s(ort3, 0)}", fontName="TN", fontSize=5.8,
                     fillColor=colors.HexColor(YAZI), textAnchor="end"))
    return d


def _cizgi_grafik(veri, gen, yuk, alarm_renk):
    """Günlük pres firesi (%), son 30 gün: lacivert çizgi, dönem ortalaması kesikli, %22 alarm sınırı.
    Ölçek dışı günler (ör. testere girilmemiş, fire %100) üst kenarda üçgenle ve değeriyle gösterilir."""
    from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, PolyLine, String
    from reportlab.lib import colors
    d = Drawing(gen, yuk)
    gunler = veri["gunler"]
    if not gunler:
        d.add(String(gen / 2, yuk / 2, "Veri yok", fontName="TN", fontSize=8, fillColor=colors.HexColor(SOLUK),
                     textAnchor="middle"))
        return d
    sol, sag, alt, ust = 22, 6, 20, 10
    degerler = sorted(g["fire"] * 100 for g in gunler)
    sinir = ajanlar.PRES_FIRE_UST * 100
    normal = degerler[:max(int(len(degerler) * 0.9), 1)]          # ölçek uç değerlere göre değil
    tepe = max(max(normal) * 1.25, sinir * 1.5)
    tepe = min(max(degerler) * 1.05, tepe) if max(degerler) < tepe else tepe
    dip = 0
    bas, bit = gunler[0]["tarih"], gunler[-1]["tarih"]
    gun_say = max((bit - bas).days, 1)
    X = lambda t: sol + (t - bas).days / gun_say * (gen - sol - sag)
    Y = lambda v: alt + (min(v, tepe) - dip) / (tepe - dip) * (yuk - alt - ust)
    adim = 5 if tepe <= 30 else 10
    v = 0
    while v <= tepe:
        d.add(Line(sol, Y(v), gen - sag, Y(v), strokeColor=colors.HexColor("#eef0f2"), strokeWidth=0.5))
        d.add(String(sol - 3, Y(v) - 2, f"%{v}", fontName="TN", fontSize=5.8,
                     fillColor=colors.HexColor(SOLUK), textAnchor="end"))
        v += adim
    d.add(Line(sol, Y(sinir), gen - sag, Y(sinir), strokeColor=colors.HexColor(alarm_renk), strokeWidth=0.6,
               strokeDashArray=[3, 2]))
    ort = veri.get("fire_ort")
    if ort is not None:
        d.add(Line(sol, Y(ort * 100), gen - sag, Y(ort * 100), strokeColor=colors.HexColor(YAZI), strokeWidth=0.6,
                   strokeDashArray=[1.2, 1.5]))
    noktalar = []
    for g in gunler:
        noktalar += [X(g["tarih"]), Y(g["fire"] * 100)]
    d.add(PolyLine(noktalar, strokeColor=colors.HexColor(VURGU), strokeWidth=1.1))
    for g in gunler:
        f = g["fire"] * 100
        x, y = X(g["tarih"]), Y(f)
        if f > tepe:
            d.add(Polygon([x - 2.6, y - 1, x + 2.6, y - 1, x, y + 3], strokeColor=None,
                          fillColor=colors.HexColor(alarm_renk)))
            sagda = x > gen * 0.7
            d.add(String(x - 3.5 if sagda else x + 3.5, y - 2, f"%{_s(f, 0)}",
                         fontName="TN", fontSize=5.6, fillColor=colors.HexColor(alarm_renk),
                         textAnchor="end" if sagda else "start"))
        else:
            d.add(Circle(x, y, 1.9 if f > sinir else 1.3, strokeColor=None,
                         fillColor=colors.HexColor(alarm_renk if f > sinir else VURGU)))
    d.add(Line(sol, alt, gen - sag, alt, strokeColor=colors.HexColor(CIZGI), strokeWidth=0.6))
    for t in (bas, bas + (bit - bas) / 2, bit):
        t = pd.Timestamp(t).normalize()
        d.add(String(X(t), alt - 8, f"{t.day} {AY_KISA[t.month - 1]}", fontName="TN", fontSize=6.2,
                     fillColor=colors.HexColor(SOLUK), textAnchor="middle"))
    # açıklama satırı (çizgilerin üstüne binmesin diye eksenin altında)
    x = sol
    for renk_, kesik, metin in ((VURGU, None, f"son gün %{_s(gunler[-1]['fire'] * 100, 1)}"),
                                (YAZI, [1.2, 1.5], f"30 gün ort. %{_s(ort * 100, 1)}" if ort is not None else ""),
                                (alarm_renk, [3, 2], f"alarm sınırı %{_s(sinir, 0)}")):
        if not metin:
            continue
        d.add(Line(x, 3.2, x + 9, 3.2, strokeColor=colors.HexColor(renk_), strokeWidth=1.1 if not kesik else 0.8,
                   strokeDashArray=kesik))
        d.add(String(x + 12, 1, metin, fontName="TN", fontSize=6, fillColor=colors.HexColor(YAZI)))
        x += 12 + len(metin) * 3.2 + 10
    return d


# --------------------------------------------------------------------- PDF
def pdf(kpi, ekip, gunluk, aylik, renk, veri_zamani=None, olusturma=None):
    """Yönetim özeti A4 PDF (bytes).
    kpi: ana_kpi() çıktısı · ekip: ajanlar.ofis() · renk: durum → hex (ortak.DURUM_RENK)
    veri_zamani / olusturma: metin (İstanbul saati)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (CondPageBreak, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)
    from xml.sax.saxutils import escape as x

    _fontlar()
    H = colors.HexColor
    G = 182 * mm
    ps = lambda ad, **k: ParagraphStyle(ad, **{"fontName": "TN", "fontSize": 8.5, "leading": 11.5,
                                               "textColor": H(YAZI), **k})
    st = {
        "ust": ps("ust", fontSize=7, leading=9, textColor=H(SOLUK)),
        "baslik": ps("baslik", fontName="TNB", fontSize=16, leading=20, textColor=H(KABUK)),
        "sag": ps("sag", fontSize=7.5, leading=10, textColor=H(SOLUK), alignment=2),
        "sagb": ps("sagb", fontName="TNB", fontSize=9, leading=12, textColor=H(KABUK), alignment=2),
        "h": ps("h", fontName="TNB", fontSize=10, leading=13, textColor=H(KABUK)),
        "hk": ps("hk", fontSize=7.5, leading=10, textColor=H(SOLUK), alignment=2),
        "p": ps("p", fontSize=8, leading=10.5),
        "pb": ps("pb", fontName="TNB", fontSize=8, leading=10.5, textColor=H(KABUK)),
        "k": ps("k", fontSize=7, leading=9, textColor=H(SOLUK)),
        "kb": ps("kb", fontName="TNB", fontSize=8.5, leading=11, textColor=H(KABUK)),
        "genel": ps("genel", fontSize=8.5, leading=12, textColor=H(YAZI)),
        "genels": ps("genels", fontSize=8.5, leading=12, textColor=H(YAZI), alignment=2),
    }
    P = lambda m, s="p": Paragraph(m, st[s] if isinstance(s, str) else s)
    E = lambda m: x(str(m))

    def nokta(durum, metin=None, boy=7.5):
        r = renk.get(durum, SONUK)
        m = E(metin if metin is not None else DURUM_ADI.get(durum, durum))
        return f'<font name="TNB" size="{boy}" color="{r}">●</font> <font name="TNB" color="{r}">{m}</font>'

    def bolum_basligi(metin, aciklama=""):
        t = Table([[P(E(metin), "h"), P(E(aciklama), "hk")]], colWidths=[G * 0.5, G * 0.5])
        t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 0.8, H(VURGU)), ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                               ("ALIGN", (1, 0), (1, 0), "RIGHT"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                               ("TOPPADDING", (0, 0), (-1, -1), 0)]))
        t.keepWithNext = True
        return t

    hikaye = []
    # ---- başlık: logo | başlık | veri tarihi
    logo = Image(str(LOGO), width=42 * mm, height=42 * mm * 99 / 419) if LOGO.exists() else P("ALBOND", "baslik")
    sayim = {d: sum(a.durum == d for a in ekip) for d in ("alarm", "dikkat", "normal")}
    bas = Table([[logo,
                  [P("PROFİL İMALAT · ÜRETİM RAPORLARI", "ust"), P("Yönetim Özeti", "baslik")],
                  [P("Veri tarihi", "sag"), P(E(veri_zamani or "–"), "sagb"),
                   P(f"Oluşturma: {E(olusturma or '–')}", "sag")]]],
                colWidths=[50 * mm, 82 * mm, 50 * mm])
    bas.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                             ("LINEBELOW", (0, 0), (-1, 0), 2, H(VURGU))]))
    hikaye += [bas, Spacer(1, 4 * mm)]

    # ---- genel durum şeridi
    genel = "alarm" if sayim["alarm"] else "dikkat" if sayim["dikkat"] else "normal"
    genel_ad = {"alarm": "Müdahale gerekli", "dikkat": "İzlemede", "normal": "Normal seyir"}[genel]
    bulgu_say = {d: sum(b.durum == d for a in ekip for b in a.bulgular) for d in ("alarm", "dikkat")}
    serit = Table([[P(f'<font name="TNB" color="{KABUK}">Genel durum:</font> {nokta(genel, genel_ad)}', "genel"),
                    P(f"{len(ekip)} bölüm · {nokta('alarm', str(sayim['alarm']) + ' alarm')} &nbsp; "
                      f"{nokta('dikkat', str(sayim['dikkat']) + ' dikkat')} &nbsp; "
                      f"{nokta('normal', str(sayim['normal']) + ' normal')}", "genels")]],
                  colWidths=[G * 0.42, G * 0.58])
    serit.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), H(SAYFA)), ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                               ("LINEBEFORE", (0, 0), (0, 0), 3, H(renk.get(genel, SONUK))),
                               ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8)]))
    hikaye += [serit, Spacer(1, 5 * mm)]

    # ---- ana göstergeler: 4 kart
    hikaye.append(bolum_basligi("Ana göstergeler", "Ok: önceki dönemle kıyas · renk: durum"))
    hikaye.append(Spacer(1, 2.5 * mm))
    kartlar, bosluk = [], 3 * mm
    kart_gen = (G - bosluk * 3) / 4
    for bas_, alt_, deger, birim, sapma, iyi, durum, dip, _ in kpi[:4]:
        ok = ok_bilgisi(sapma, iyi, durum, renk)
        ok_m = (f'<font name="TNB" size="8" color="{ok[2]}">{ok[0]} {E(ok[1])}</font>' if ok
                else f'<font size="7" color="{SOLUK}">kıyas yok</font>')
        icerik = [
            [P(E(bas_), "kb")], [P(E(alt_), "k")],
            [P(f'<font name="TN" size="21" color="{KABUK}">{E(deger)}</font>'
               f'<font name="TNB" size="8.5" color="{SOLUK}"> {E(birim)}</font>',
               ps("d", leading=25, spaceBefore=4))],
            [P(ok_m, ps("o", leading=11))],
            [P(f'{E(dip)}', "k")],
            [P(nokta(durum, boy=7), ps("c", fontSize=7, leading=9))],
        ]
        k = Table(icerik, colWidths=[kart_gen - 2])
        k.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                               ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                               ("TOPPADDING", (0, 0), (0, 0), 7), ("BOTTOMPADDING", (0, -1), (0, -1), 7),
                               ("LINEABOVE", (0, 4), (0, 4), 0.5, H("#eef0f2")),
                               ("TOPPADDING", (0, 4), (0, 4), 4)]))
        kartlar.append(k)
    while len(kartlar) < 4:
        kartlar.append("")
    satir = []
    for i, k in enumerate(kartlar):
        satir += [k] + ([""] if i < 3 else [])
    kt = Table([satir], colWidths=[kart_gen, bosluk] * 3 + [kart_gen])
    kart_stil = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                 ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]
    for i, (*_, durum, _d, _s_) in enumerate(kpi[:4]):
        c = i * 2
        kart_stil += [("BOX", (c, 0), (c, 0), 0.6, H(CIZGI)),
                      ("LINEABOVE", (c, 0), (c, 0), 2.2, H(renk.get(durum, SONUK)))]
    kt.setStyle(TableStyle(kart_stil))
    hikaye += [kt, Spacer(1, 6 * mm)]

    # ---- grafikler
    gv = grafik_verisi(gunluk, aylik)
    yarim = (G - 6 * mm) / 2
    g1 = _cubuk_grafik(gv, yarim, 48 * mm)
    g2 = _cizgi_grafik(gv, yarim, 48 * mm, renk.get("alarm", "#bb0000"))
    son_ay = gv["aylar"][-1]["ay"] if gv["aylar"] else None
    g1_alt = (f"Ton (testere) · {AY[son_ay.month - 1]}: koyu = gerçekleşen, kesikli = ay sonu tahmini"
              if son_ay is not None else "")
    gt = Table([[P("Aylık pres üretimi", "h"), "", P("Günlük pres firesi · son 30 gün", "h")],
                [P(E(g1_alt), "k"), "", P("(hammadde − testere) / hammadde", "k")],
                [g1, "", g2]],
               colWidths=[yarim, 6 * mm, yarim])
    gt.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                            ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                            ("LINEBELOW", (0, 0), (0, 0), 0.8, H(VURGU)), ("LINEBELOW", (2, 0), (2, 0), 0.8, H(VURGU)),
                            ("BOTTOMPADDING", (0, 0), (-1, 0), 3), ("TOPPADDING", (0, 1), (-1, 1), 2),
                            ("TOPPADDING", (0, 2), (-1, 2), 4)]))
    hikaye += [gt, Spacer(1, 6 * mm)]

    # ---- bölüm durumları
    sira = {"alarm": 0, "dikkat": 1, "normal": 2, "veri yok": 3}
    bt = [[P("Bölüm", "pb"), P("Gösterge", "pb"), P("Değer", "pb"), P("Kıyas / not", "pb"), P("Veri", "pb"),
           P("Durum", "pb")]]
    for a in ekip:
        bt.append([P(f"{E(a.oda)}", "pb"), P(E(a.kpi_ad)), P(E(a.kpi_deger), "pb"), P(E(a.kpi_not), "k"),
                   P(E(a.veri_tarihi or "–"), "k"), P(nokta(a.durum))])
    tb = Table(bt, colWidths=[30 * mm, 33 * mm, 26 * mm, 55 * mm, 20 * mm, 18 * mm], repeatRows=1)
    tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("LINEBELOW", (0, 0), (-1, -1), 0.4, H("#eef0f2")),
                            ("LINEBELOW", (0, 0), (-1, 0), 0.6, H(CIZGI)),
                            ("BACKGROUND", (0, 0), (-1, 0), H(SAYFA)),
                            ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]))
    hikaye += [KeepTogether([bolum_basligi("Bölüm durumları", "Sanal Ofis bölüm agentlarının son değerlendirmesi"),
                             Spacer(1, 2 * mm), tb]), Spacer(1, 6 * mm)]

    # ---- dikkat gerektirenler
    bulgular = sorted(((sira[b.durum], a, b) for a in ekip for b in a.bulgular if b.durum in ("alarm", "dikkat")),
                      key=lambda z: z[0])
    GOSTER = 10
    dt = []
    for _, a, b in bulgular[:GOSTER]:
        dt.append([P(f'<font name="TNB" size="9" color="{renk[b.durum]}">●</font>', "p"), P(E(a.oda), "pb"),
                   P(E(b.metin))])
    if not dt:
        dt.append([P(nokta("normal", "")), P("–"), P("Bütün bölümler normal, dikkat gerektiren bulgu yok.")])
    td = Table(dt, colWidths=[6 * mm, 30 * mm, G - 36 * mm])
    td.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -2), 0.4, H("#eef0f2")),
                            ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]))
    aciklama = f"{bulgu_say['alarm']} alarm, {bulgu_say['dikkat']} dikkat"
    if len(bulgular) > GOSTER:
        aciklama += f" · ilk {GOSTER} gösteriliyor"
    baslik = bolum_basligi("Dikkat gerektirenler", aciklama)
    baslik.keepWithNext = False          # tablo bölünebilsin; başlık sayfa sonunda yalnız kalmasın
    hikaye += [CondPageBreak(35 * mm), baslik, Spacer(1, 1.5 * mm), td]

    def kenar(c, d):
        c.saveState()
        c.setFillColor(H(KABUK))
        c.rect(0, A4[1] - 4 * mm, A4[0], 4 * mm, stroke=0, fill=1)
        c.setStrokeColor(H(CIZGI))
        c.setLineWidth(0.5)
        c.line(14 * mm, 13.5 * mm, A4[0] - 14 * mm, 13.5 * mm)
        c.setFont("TN", 6.8)
        c.setFillColor(H(SOLUK))
        c.drawString(14 * mm, 9.5 * mm, "ALBOND Profil İmalat · Yönetim Özeti · ALBOND RAPORLAR Excel'lerinden "
                                        "otomatik oluşturuldu. Eşikler: Sanal Ofis bölüm agentları.")
        c.drawRightString(A4[0] - 14 * mm, 9.5 * mm, f"Sayfa {d.page}")
        c.restoreState()

    tampon = io.BytesIO()
    doc = SimpleDocTemplate(tampon, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=11 * mm, bottomMargin=17 * mm,
                            title=f"ALBOND Yönetim Özeti {veri_zamani or ''}".strip(), author="ALBOND Profil İmalat",
                            subject="Üretim yönetim özeti")
    doc.build(hikaye, onFirstPage=kenar, onLaterPages=kenar)
    return tampon.getvalue()


if __name__ == "__main__":
    # Örnek: python ozet_pdf.py [çıktı.pdf] — veri/ klasöründeki senkron özetlerinden
    import sys
    import veri as veri_mod
    tablolar = {}
    for anahtar in ajanlar.RAPORLAR:
        yol = raporlar.bulut_dosyasi(anahtar)
        tablolar[anahtar] = pd.read_parquet(yol) if yol.exists() else None
    bilgi = veri_mod.bulut_bilgisi().get("raporlar", {})
    son = max((v.get("degisme", 0) for v in bilgi.values()), default=None)
    zaman = lambda z: pd.Timestamp(z, unit="s", tz="UTC").tz_convert("Europe/Istanbul").strftime("%d.%m.%Y %H:%M")
    simdi = pd.Timestamp.now(tz="Europe/Istanbul")
    ekip = ajanlar.ofis(tablolar, bugun=simdi.date())
    kpi = ana_kpi(tablolar["pres_rapor_gunluk"], tablolar["enerji"], tablolar["uretim_aylik"])
    renk = {"normal": "#008a17", "dikkat": "#f2a600", "alarm": "#ec4647", "veri yok": SONUK}
    cikti = Path(sys.argv[1] if len(sys.argv) > 1 else "yonetim_ozeti.pdf")
    cikti.write_bytes(pdf(kpi, ekip, tablolar["pres_rapor_gunluk"], tablolar["uretim_aylik"], renk,
                          veri_zamani=zaman(son) if son else None, olusturma=simdi.strftime("%d.%m.%Y %H:%M")))
    print(cikti)
