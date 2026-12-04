"""Ana Sayfa: KPI kutucukları (kurumsal giriş ekranı).

Üstte dört ana gösterge (pres firesi, testere tonajı, kg/saat, enerji $/ton),
altta her bölümün kutucuğu (Sanal Ofis agentlarının sonucu). Her kutucuk
tıklanınca ilgili rapor sayfasına gider. Durum renkleri ajanlar.ESIK eşikleriyle
aynıdır; renk yalnız durum için kullanılır.
"""
import html
from pathlib import Path

import pandas as pd
import streamlit as st

import ajanlar
import raporlar
from ortak import DURUM_RENK, VURGU, rapor_verisi, sayi

DURUM_ADI = {"normal": "Normal", "dikkat": "Dikkat", "alarm": "Alarm", "veri yok": "Veri yok"}
AY = ajanlar.AY


@st.cache_data(show_spinner=False, max_entries=4)
def _ekip(imza, gun, ajan_surumu, _tablolar):
    """Agent değerlendirmesi; rapor, gün ya da ajanlar.py değişince yenilenir."""
    return ajanlar.ofis(_tablolar, bugun=gun)


@st.cache_data(show_spinner=False, max_entries=4)
def _ana_kpi(imza, _gunluk, _enerji, _aylik):
    """Dört ana gösterge: (başlık, alt başlık, değer, birim, fark metni, iyi mi, durum, dip, sayfa)."""
    kartlar = []
    if _gunluk is not None and not _gunluk.empty:
        d = _gunluk[_gunluk["hammadde"].fillna(0) > 0]
        son = d["tarih"].max()
        ay_bas = son.replace(day=1)
        gecen_bas = ay_bas - pd.DateOffset(months=1)
        bu = ajanlar._pres_toplam(d[d["tarih"] >= ay_bas])
        gecen = ajanlar._pres_toplam(d[(d["tarih"] >= gecen_bas) & (d["tarih"] < ay_bas)])
        donem = f"{ay_bas.day}–{son.day} {AY[son.month - 1]} {son.year}"
        gecen_ad = AY[gecen_bas.month - 1]

        durum, sapma = ajanlar.degerlendir("pres_fire", bu["fire"], gecen["fire"])
        fark = (bu["fire"] - gecen["fire"]) if bu["fire"] is not None and gecen["fire"] is not None else None
        kartlar.append(("Pres firesi", donem, sayi(bu["fire"] * 100, 1) if bu["fire"] is not None else "–",
                        "%", sapma, fark is not None and fark <= 0, durum,
                        f"{gecen_ad}: %{sayi(gecen['fire'] * 100, 1) if gecen['fire'] else '–'}",
                        "sayfa_pres_uretim.py"))

        t = ajanlar.ay_sonu_tahmini(_gunluk)
        tahmin = t["tahmin"] if t else None
        ort3 = None
        # Kıyas Planlama ile aynı kaynaktan: aylık pres üretimi (Toplam kg/ay)
        aylik = (ajanlar._aylik_seri(_aylik, "Toplam", "kg/ay") if _aylik is not None and not _aylik.empty
                 else d.groupby("ay")["testere"].sum())
        kapali = aylik[aylik.index < ay_bas].tail(3)
        if len(kapali):
            ort3 = kapali.mean()
        durum, sapma = ajanlar.degerlendir("ay_tahmini", tahmin, ort3)
        kartlar.append(("Testere üretimi", donem, sayi(bu["test"] / 1000, 1), "ton",
                        f"tahmin {sapma}", tahmin is not None and ort3 is not None and tahmin >= ort3, durum,
                        f"Ay sonu {sayi(tahmin / 1000, 1) if tahmin else '–'} · "
                        f"3 ay ort. {sayi(ort3 / 1000, 1) if ort3 else '–'} ton", "sayfa_pres_aylik.py"))

        durum, sapma = ajanlar.degerlendir("pres_kg_saat", bu["kg_saat"], gecen["kg_saat"])
        kartlar.append(("Saatlik üretim", donem, sayi(bu["kg_saat"]), "kg/saat", sapma,
                        bool(bu["kg_saat"] and gecen["kg_saat"] and bu["kg_saat"] >= gecen["kg_saat"]),
                        durum, f"{gecen_ad}: {sayi(gecen['kg_saat'])} kg/saat", "sayfa_pres_uretim.py"))

    if _enerji is not None and not _enerji.empty:
        e = _enerji.sort_values("tarih")
        son = e["tarih"].max()
        s = raporlar.enerji_ozet(e[e["tarih"] == son])
        o = raporlar.enerji_ozet(e[e["tarih"] < son].tail(3))
        deger, kiyas = s.get("pres_enerji_usd_ton"), o.get("pres_enerji_usd_ton")
        durum, sapma = ajanlar.degerlendir("enerji_ton", deger, kiyas)
        kartlar.append(("Pres enerji maliyeti", f"{AY[son.month - 1]} {son.year}", sayi(deger, 1), "$/ton",
                        sapma, bool(deger and kiyas and deger <= kiyas), durum,
                        f"Önceki 3 ay: {sayi(kiyas, 1)} $/ton", "sayfa_enerji.py"))
    return kartlar


def _karo(anahtar, sayfa, icerik):
    """Tıklanabilir kutucuk: içerik HTML'i + kutucuğun tamamını kaplayan sayfa bağlantısı."""
    with st.container(key=anahtar):
        st.markdown(icerik, unsafe_allow_html=True)
        st.page_link(sayfa, label="Ayrıntı")


st.markdown(f"""
<style>
[class*="st-key-kpi_"], [class*="st-key-bolum_"] {{ position: relative; background: #ffffff;
  border: 1px solid #e5e7ea; border-radius: 14px; padding: 14px 16px 10px 16px;
  box-shadow: 0 1px 2px rgba(29,45,62,.06); transition: box-shadow .15s, border-color .15s; gap: 0; }}
/* Kutucuk içi: dip satırı hep altta, aynı sıradaki kutucuklar eşit boyda */
.k-kutu {{ display: flex; flex-direction: column; min-height: 152px; padding-bottom: 16px; }}
.k-kutu.k-bolum {{ min-height: 188px; }}
[class*="st-key-kpi_"]:hover, [class*="st-key-bolum_"]:hover {{ border-color: {VURGU};
  box-shadow: 0 4px 14px rgba(29,45,62,.12); }}
/* Bağlantı kutucuğun tamamını kaplar; yazısı görünmez */
[class*="st-key-kpi_"] [data-testid="stPageLink"], [class*="st-key-bolum_"] [data-testid="stPageLink"] {{
  position: absolute; inset: 0; z-index: 2; }}
[class*="st-key-kpi_"] [data-testid="stPageLink"] *, [class*="st-key-bolum_"] [data-testid="stPageLink"] * {{
  position: static; }}
[class*="st-key-kpi_"] [data-testid="stPageLink"] a, [class*="st-key-bolum_"] [data-testid="stPageLink"] a {{
  position: absolute; inset: 0; opacity: 0; }}
[class*="st-key-kpi_"] [data-testid="stElementContainer"]:has([data-testid="stPageLink"]),
[class*="st-key-bolum_"] [data-testid="stElementContainer"]:has([data-testid="stPageLink"]) {{
  position: static; height: 0; margin: 0; }}
.k-bas {{ font-size: .95rem; font-weight: 700; color: #1d2d3e; line-height: 1.25; }}
.k-alt {{ font-size: .78rem; color: #6a6d70; margin-top: 1px; }}
.k-deger {{ display: flex; align-items: baseline; gap: 6px; margin: 14px 0 12px 0; flex-wrap: wrap; }}
.k-deger .sayi {{ font-size: 2.35rem; font-weight: 300; color: #1d2d3e; line-height: 1;
  font-variant-numeric: tabular-nums; letter-spacing: -.02em; }}
.k-deger .birim {{ font-size: .95rem; color: #6a6d70; font-weight: 600; }}
.k-ok {{ font-size: .8rem; font-weight: 700; margin-left: auto; white-space: nowrap; }}
.k-dip span:first-child {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.k-dip {{ margin-top: auto; display: flex; justify-content: space-between; align-items: center; gap: 8px;
  border-top: 1px solid #eef0f2; padding-top: 8px; font-size: .75rem; color: #6a6d70; }}
.k-cip {{ display: inline-flex; align-items: center; gap: 5px; font-weight: 700; font-size: .72rem;
  white-space: nowrap; }}
.k-cip i {{ width: 8px; height: 8px; border-radius: 50%; display: inline-block; }}
.k-bolum-ust {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }}
.k-ikon {{ font-size: 1.25rem; line-height: 1; opacity: .9; }}
.k-bolum .sayi {{ font-size: 1.7rem; font-weight: 400; }}
.k-bolum .k-deger {{ margin-top: 10px; }}
.k-not {{ font-size: .75rem; color: #6a6d70; line-height: 1.35; margin-bottom: 10px; }}
.k-liste {{ background: #fff; border: 1px solid #e5e7ea; border-radius: 12px; overflow: hidden;
  box-shadow: 0 1px 2px rgba(29,45,62,.06); }}
.k-liste .satir {{ display: grid; grid-template-columns: 10px 150px 1fr; gap: 12px; align-items: start;
  padding: 9px 14px; border-top: 1px solid #eef0f2; font-size: .84rem; color: #32363a; }}
.k-liste .satir:first-child {{ border-top: 0; }}
.k-liste .satir i {{ width: 10px; height: 10px; border-radius: 50%; margin-top: 4px; }}
.k-liste .satir b {{ color: #1d2d3e; font-weight: 600; }}
@media (max-width: 640px) {{
  .k-deger .sayi {{ font-size: 1.8rem; }}
  .k-bolum .sayi {{ font-size: 1.4rem; }}
  [class*="st-key-kpi_"], [class*="st-key-bolum_"] {{ padding: 11px 12px 8px 12px; }}
  .k-kutu, .k-kutu.k-bolum {{ min-height: 0; }}
  .k-liste .satir {{ grid-template-columns: 10px 1fr; }}
  .k-liste .satir .oda {{ display: none; }}
}}
</style>""", unsafe_allow_html=True)

st.title("Genel Bakış")

tablolar, imza = {}, []
for anahtar in ajanlar.RAPORLAR:
    v = rapor_verisi(anahtar)
    tablolar[anahtar] = v[0] if v else None
    imza.append((anahtar, v[1], v[2], v[3]) if v else (anahtar,))
imza = tuple(imza)
bugun = pd.Timestamp.now(tz="Europe/Istanbul").date()
ekip = _ekip(imza, bugun, Path(ajanlar.__file__).stat().st_mtime, tablolar)
kpi = _ana_kpi(imza, tablolar.get("pres_rapor_gunluk"), tablolar.get("enerji"),
               tablolar.get("uretim_aylik"))


def _cip(durum):
    renk = DURUM_RENK.get(durum, DURUM_RENK["veri yok"])
    return f'<span class="k-cip" style="color:{renk}"><i style="background:{renk}"></i>{DURUM_ADI[durum]}</span>'


# ---------------------------------------------------------------- ana göstergeler
st.markdown("### Ana göstergeler")
kolonlar = st.columns(4)
for i, (bas, alt, deger, birim, sapma, iyi, durum, dip, sayfa) in enumerate(kpi):
    ok_renk = DURUM_RENK["normal"] if iyi else DURUM_RENK["alarm"] if durum == "alarm" else DURUM_RENK["dikkat"]
    ok = "" if "kıyas yok" in sapma else (
        f'<span class="k-ok" style="color:{ok_renk}">{"▲" if "+" in sapma else "▼"} '
        f'{html.escape(sapma.replace("+", "").replace("−", ""))}</span>')
    with kolonlar[i % 4]:
        _karo(f"kpi_{i}", sayfa,
              f'<div class="k-kutu"><div class="k-bas">{bas}</div><div class="k-alt">{alt}</div>'
              f'<div class="k-deger"><span class="sayi">{deger}</span><span class="birim">{birim}</span>{ok}</div>'
              f'<div class="k-dip"><span>{html.escape(dip)}</span>{_cip(durum)}</div></div>')

# ---------------------------------------------------------------- bölüm kutucukları
st.markdown("### Bölümler")
for i in range(0, len(ekip), 4):
    for kolon, a in zip(st.columns(4), ekip[i:i + 4]):
        with kolon:
            _karo(f"bolum_{a.kod}", a.sayfa,
                  f'<div class="k-kutu k-bolum"><div class="k-bolum-ust"><div><div class="k-bas">{html.escape(a.oda)}</div>'
                  f'<div class="k-alt">{html.escape(a.kpi_ad)}</div></div><span class="k-ikon">{a.ikon}</span></div>'
                  f'<div class="k-deger"><span class="sayi">{html.escape(a.kpi_deger)}</span></div>'
                  f'<div class="k-not">{html.escape(a.kpi_not)}</div>'
                  f'<div class="k-dip"><span>Veri: {html.escape(a.veri_tarihi or "–")}</span>{_cip(a.durum)}</div></div>')

# ---------------------------------------------------------------- dikkat gerektirenler
sira = {"alarm": 0, "dikkat": 1}
bulgular = sorted(((sira[b.durum], a, b) for a in ekip for b in a.bulgular if b.durum in sira),
                  key=lambda x: x[0])
st.markdown(f"### Dikkat gerektirenler · {sum(x[0] == 0 for x in bulgular)} alarm, "
            f"{sum(x[0] == 1 for x in bulgular)} dikkat")
if bulgular:
    GOSTER = 8
    satirlar = "".join(
        f'<div class="satir"><i style="background:{DURUM_RENK[b.durum]}"></i>'
        f'<span class="oda"><b>{html.escape(a.oda)}</b></span><span>{html.escape(b.metin)}</span></div>'
        for _, a, b in bulgular[:GOSTER])
    st.markdown(f'<div class="k-liste">{satirlar}</div>', unsafe_allow_html=True)
    if len(bulgular) > GOSTER:
        st.caption(f"Kalan {len(bulgular) - GOSTER} bulgu Sanal Ofis'te, bölüm kartlarında.")
else:
    st.caption("Bütün bölümler normal.")
