"""Sanal Ofis: her bölümün agent'ı bir odada oturur.

Agentlar (ajanlar.py) kendi raporlarının son kaydını önceki dönemle kıyaslar;
burada her biri bir oda kartı olarak çizilir: durum lambası (normal / dikkat /
alarm), ana KPI ve bulgular. Toplantı odası günün gündemini toplar.
"""
import html
from pathlib import Path

import pandas as pd
import streamlit as st

import ajanlar
import ofis_kartlar
import ofis_sahne
import mudur
import tutanak
from ortak import DURUM_RENK, SONUK, YAZI, OFIS_ZEMIN as ZEMIN, rapor_verisi, tarih_saat

RAPORLAR = ajanlar.RAPORLAR
DURUM_ADI = {"normal": "Normal", "dikkat": "Dikkat", "alarm": "Alarm", "veri yok": "Veri yok"}
GOSTER = 4          # kartta en fazla bu kadar bulgu, kalanı açılır listede
# Agentlara verilen tek seferlik görevlerin raporları (belgeler/ klasöründe):
# agent kodu -> [(düğme etiketi, dosya adı)]
GOREV_RAPORLARI = {
    "pres": [("📄 LME 2027 raporu", "LME_2027_Pazar_Raporu.pdf")],
}
BELGELER = Path(__file__).parent / "belgeler"

st.title("🏢 Sanal Ofis")
st.caption("Her bölümün sanal sorumlusu kendi raporunun son kaydını önceki dönemle kıyaslar: "
           "günlük raporlarda önceki 30 gün, aylık raporlarda önceki 3 ay. Eşikler ajanlar.py'de.")

@st.cache_data(show_spinner=False, max_entries=4)
def _ekip(imza, gun, ajan_surumu, _tablolar):
    """Agent değerlendirmesi (~0,6 sn) her tıklamada değil; bir rapor değişince,
    gün dönünce ya da ajanlar.py güncellenince yeniden yapılır."""
    return ajanlar.ofis(_tablolar, bugun=gun)


tablolar, imza, son_degisme = {}, [], 0
for anahtar in RAPORLAR:
    v = rapor_verisi(anahtar)
    tablolar[anahtar] = v[0] if v else None
    imza.append((anahtar, v[1], v[2], v[3]) if v else (anahtar,))
    son_degisme = max(son_degisme, v[2] if v else 0)
ekip = _ekip(tuple(imza), pd.Timestamp.now(tz="Europe/Istanbul").date(),
             Path(ajanlar.__file__).stat().st_mtime, tablolar)

r = DURUM_RENK
CSS = f"""
<style>
.st-key-ofis_kat {{ background-color: {ZEMIN};
  background-image: linear-gradient(#e6e8e3 1px, transparent 1px),
                    linear-gradient(90deg, #e6e8e3 1px, transparent 1px);
  background-size: 28px 28px; border: 1px solid #dfe2dc; border-radius: 16px;
  padding: 18px 18px 8px 18px; }}
[class*="st-key-oda_"] {{ background: #fdfdfc; border: 1px solid #dde1e6; border-radius: 14px;
  padding: 0 14px 6px 14px; box-shadow: 0 1px 0 #e6e8e3; height: 100%; gap: .3rem; }}
.oda-tabela {{ margin: 0 -14px 10px -14px; padding: 6px 14px; border-radius: 14px 14px 0 0;
  font-size: .68rem; font-weight: 700; letter-spacing: .14em; text-transform: uppercase;
  color: #fff; display: flex; justify-content: space-between; align-items: center; }}
.oda-tabela .tarih {{ font-weight: 500; letter-spacing: .02em; text-transform: none; opacity: .92; }}
.masa {{ display: flex; align-items: center; gap: 12px; }}
.avatar {{ position: relative; width: 54px; height: 54px; flex: 0 0 54px; border-radius: 50%;
  background: #eef1f5; display: grid; place-items: center; font-size: 1.75rem;
  border: 2px solid #dde1e6; }}
.lamba {{ position: absolute; right: -2px; bottom: -2px; width: 16px; height: 16px;
  border-radius: 50%; border: 3px solid #fdfdfc; }}
/* Alarm nabzı: yalnız transform/opacity (ekran kartında çizilir, sayfayı yeniden boyamaz) */
.lamba.alarm::after {{ content: ""; position: absolute; inset: -3px; border-radius: 50%;
  border: 3px solid {r['alarm']}; will-change: transform, opacity;
  animation: nabiz 1.4s ease-out infinite; }}
@keyframes nabiz {{ 0% {{ transform: scale(1); opacity: .6; }}
  100% {{ transform: scale(1.9); opacity: 0; }} }}
.kimlik .ad {{ font-weight: 700; color: #232b37; font-size: 1rem; line-height: 1.2; }}
.cip {{ display: inline-block; margin-top: 3px; padding: 1px 9px; border-radius: 999px;
  font-size: .72rem; font-weight: 700; }}
.kpi {{ margin: 10px 0 2px 0; }}
.kpi .etiket {{ font-size: .68rem; text-transform: uppercase; letter-spacing: .07em;
  color: #6b7585; font-weight: 600; }}
.kpi .deger {{ font-size: 1.9rem; font-weight: 800; color: #232b37; line-height: 1.15; }}
.kpi .not {{ font-size: .78rem; color: #5f6978; }}
.kpi.ek {{ margin-top: 6px; padding-top: 6px; border-top: 1px dashed #e6e8e3; }}
.kpi.ek .deger {{ font-size: 1.25rem; }}
.bulgular {{ list-style: none; padding: 0; margin: 8px 0 12px 0; }}
.bulgular li {{ position: relative; padding: 4px 0 4px 16px; font-size: .84rem; color: {YAZI};
  border-top: 1px dashed #e6e8e3; line-height: 1.35; }}
.bulgular li::before {{ content: ""; position: absolute; left: 0; top: 10px; width: 8px; height: 8px;
  border-radius: 50%; background: var(--r); }}
.mudur {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: stretch; margin-bottom: 14px; }}
.sayac {{ flex: 1 1 120px; background: #fdfdfc; border: 1px solid #dde1e6; border-radius: 12px;
  padding: 10px 14px; border-left: 4px solid var(--r); }}
.sayac .n {{ font-size: 1.7rem; font-weight: 800; color: #232b37; line-height: 1.1; }}
.sayac .e {{ font-size: .72rem; text-transform: uppercase; letter-spacing: .08em; color: #6b7585;
  font-weight: 600; }}
.gundem {{ list-style: none; padding: 0; margin: 4px 0; }}
.gundem li {{ padding: 6px 0; border-top: 1px dashed #e6e8e3; font-size: .84rem; color: {YAZI}; }}
.gundem b {{ color: #232b37; }}
@media (max-width: 640px) {{
  .st-key-ofis_kat {{ padding: 10px 8px 4px 8px; background-size: 22px 22px; }}
  .kpi .deger {{ font-size: 1.5rem; }}
}}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

e = html.escape


def _cip(durum):
    return (f'<span class="cip" style="background:{r[durum]}22;color:{r[durum]};'
            f'border:1px solid {r[durum]}66">{DURUM_ADI[durum]}</span>')


def _bulgu_li(b):
    return f'<li style="--r:{r.get(b.durum, SONUK)}">{e(b.metin)}</li>'


def _sirali(bulgular):
    return sorted(bulgular, key=lambda b: -ajanlar.DURUMLAR.index(b.durum))


def oda_ciz(a):
    with st.container(key=f"oda_{a.kod}"):
        bulgular = _sirali(a.bulgular)
        ust = "".join(_bulgu_li(b) for b in bulgular[:GOSTER])
        st.markdown(
            f'<div class="oda-tabela" style="background:{r[a.durum]}">{e(a.oda)}'
            f'<span class="tarih">veri: {e(a.veri_tarihi or "–")}</span></div>'
            f'<div class="masa"><div class="avatar">{a.ikon}'
            f'<span class="lamba {a.durum}" style="background:{r[a.durum]}"></span></div>'
            f'<div class="kimlik"><div class="ad">{e(a.ad)}</div>{_cip(a.durum)}</div></div>'
            f'<div class="kpi"><div class="etiket">{e(a.kpi_ad)}</div>'
            f'<div class="deger">{e(a.kpi_deger)}</div><div class="not">{e(a.kpi_not)}</div></div>'
            + "".join(f'<div class="kpi ek"><div class="etiket">{e(k["ad"])}</div>'
                      f'<div class="deger">{e(k["deger"])}</div><div class="not">{e(k["not"])}</div></div>'
                      for k in a.ek)
            + (f'<ul class="bulgular">{ust}</ul>' if ust else
               '<p style="color:#6b7585;font-size:.84rem">Rapor bulunamadı.</p>'),
            unsafe_allow_html=True)
        if len(bulgular) > GOSTER:
            with st.expander(f"+{len(bulgular) - GOSTER} bulgu daha"):
                st.markdown('<ul class="bulgular">' + "".join(_bulgu_li(b) for b in bulgular[GOSTER:])
                            + "</ul>", unsafe_allow_html=True)
        st.page_link(a.sayfa, label="Raporu aç", icon="➡️")
        for etiket, ad in GOREV_RAPORLARI.get(a.kod, []):
            yol = BELGELER / ad
            if yol.exists():
                st.download_button(etiket, data=yol.read_bytes(), file_name=ad,
                                   mime="application/pdf", key=f"belge_{a.kod}_{ad}")


def toplanti_odasi(ekip):
    gundem = [(a, b) for a in ekip for b in a.bulgular if b.durum in ("alarm", "dikkat")]
    gundem.sort(key=lambda x: -ajanlar.DURUMLAR.index(x[1].durum))
    durum = "alarm" if any(b.durum == "alarm" for _, b in gundem) else \
        "dikkat" if gundem else "normal"
    with st.container(key="oda_toplanti"):
        satirlar = "".join(
            f'<li><span style="color:{r[b.durum]}">●</span> <b>{e(a.oda)}:</b> {e(b.metin)}</li>'
            for a, b in gundem[:6]) or "<li>Bugün gündemde sapma yok. 👍</li>"
        st.markdown(
            f'<div class="oda-tabela" style="background:{YAZI}">Toplantı odası'
            f'<span class="tarih">{len(gundem)} madde</span></div>'
            f'<div class="masa"><div class="avatar">🧑‍💼<span class="lamba {durum}" '
            f'style="background:{r[durum]}"></span></div><div class="kimlik">'
            f'<div class="ad">Günün gündemi</div>{_cip(durum)}</div></div>'
            f'<ul class="gundem">{satirlar}</ul>', unsafe_allow_html=True)
        if len(gundem) > 6:
            with st.expander(f"+{len(gundem) - 6} madde daha"):
                st.markdown('<ul class="gundem">' + "".join(
                    f'<li><span style="color:{r[b.durum]}">●</span> <b>{e(a.oda)}:</b> {e(b.metin)}</li>'
                    for a, b in gundem[6:]) + "</ul>", unsafe_allow_html=True)
        with st.expander("Özeti metin olarak al"):
            st.code(ajanlar.gunluk_ozet(ekip), language=None)


# Müdür masası: sayaçlar
sayim = pd.Series([a.durum for a in ekip]).value_counts()
st.markdown(
    '<div class="mudur">' + "".join(
        f'<div class="sayac" style="--r:{r[d]}"><div class="n">{int(sayim.get(d, 0))}</div>'
        f'<div class="e">{DURUM_ADI[d]}</div></div>' for d in ("alarm", "dikkat", "normal"))
    + f'<div class="sayac" style="--r:{SONUK}"><div class="n" style="font-size:1rem;padding-top:6px">'
      f'{tarih_saat(son_degisme) if son_degisme else "–"}</div><div class="e">son veri güncellemesi</div></div>'
    + "</div>", unsafe_allow_html=True)

# Canlı ofis: yürüyen agentlar (alarmdaki toplantı odasına gider); karaktere tıklayınca ayrıntı
ofis_sahne.ciz(ekip)


st.markdown("#### Ajan kartları")
ofis_kartlar.ciz(ekip, tutanak.aksiyonlar(ekip, pd.Timestamp.now(tz="Europe/Istanbul").normalize().tz_localize(None)))

st.markdown("#### Odalar")

with st.container(key="ofis_kat"):
    odalar = ekip + [None]          # son hücre: toplantı odası
    for i in range(0, len(odalar), 3):
        for kolon, a in zip(st.columns(3, gap="medium"), odalar[i:i + 3]):
            with kolon:
                if a is not None:
                    oda_ciz(a)
                else:
                    toplanti_odasi(ekip)


# Günlük değerlendirme toplantısı tutanağı (akşam 19:00 özetiyle aynı içerik)
@st.cache_data(show_spinner=False)
def _tutanak_pdf(anahtar, _t):
    return tutanak.pdf(_t, DURUM_RENK)


tt = tutanak.olustur(ekip, senkron=tarih_saat(son_degisme) if son_degisme else None)
tt_metin = tutanak.metin(tt)

@st.cache_data(show_spinner=False)
def _mudur_pdf(anahtar, _r, _ekip):
    return mudur.pdf(_r, _ekip, DURUM_RENK, tarih_saat(son_degisme) if son_degisme else None)


# Müdür özet raporu: bütün ajan raporlarından önceliklendirilmiş problem → kök neden → çözüm
mr = tt["mudur"]
md = lambda t: str(t).replace("$", "\\$")       # Streamlit'te $ LaTeX sayılmasın
with st.container(border=True, key="mudur_raporu"):
    sol, sag = st.columns([3, 1], vertical_alignment="center")
    sol.markdown(f"#### 🧑‍💼 Müdür özet raporu · {mr['tarih']:%d.%m.%Y}")
    sag.download_button("📄 Müdür raporu (PDF, 2 sayfa)", data=_mudur_pdf(tt_metin, mr, ekip),
                        file_name=f"mudur_raporu_{mr['tarih']:%Y%m%d}.pdf", mime="application/pdf",
                        width="stretch")
    st.caption("Bütün ajan raporları okunup en etkili problemler seçildi. Pres Master (Üretim Müdürü) · kural tabanlı, ek maliyet yok.")
    for il in mr["iliskiler"]:
        st.markdown(f'<div style="border-left:4px solid {YAZI};padding:4px 10px;margin:4px 0">{e(il)}</div>',
                    unsafe_allow_html=True)
    for i, g in enumerate(mr["problemler"], 1):
        k = g["kural"]
        with st.expander(f"{'🔴' if g['durum'] == 'alarm' else '🟡'} {i}. {k['baslik']} · {g['ajan'].oda} · "
                         f"{md(g['finans'])}", expanded=i == 1):
            st.markdown(md("  \n".join([
                f"**1. Problem:** {'; '.join(g['bulgular'][:3])}",
                f"**2. Kök nedenler:** {'; '.join(k['kok'])}",
                f"**3. Ölçülebilir değişkenler:** {', '.join(k['degisken'])}",
                f"**4. Veri ihtiyacı:** {', '.join(k['veri'])}",
                f"**5. Çözüm:** {'; '.join(k['cozum'])}",
                f"**6. Finansal etki:** {g['finans']}",
                f"**7. Otomasyon:** {k['otomasyon']}",
                f"**8. Agent:** {k['agent']}"])))
    if mr["veri"]:
        st.markdown("**Veri disiplini:** " + " · ".join(f"{g['kural']['baslik']} ({g['ajan'].oda})" for g in mr["veri"]))
    st.markdown("**Sonuç ve eylem planı**")
    st.dataframe(pd.DataFrame([{"Öncelik": p["oncelik"], "İş": p["is"], "Sorumlu": p["sorumlu"],
                                "Termin": p["termin"].strftime("%d.%m.%Y")} for p in mr["plan"]]),
                 hide_index=True, width="stretch")
    with st.expander("Ajan rol promptları (hepsi Üretim Müdürü'ne bağlı)"):
        secim = st.selectbox("Ajan", list(mudur.ROLLER), format_func=lambda kd: mudur.ROLLER[kd]["unvan"])
        st.code(mudur.prompt(secim), language=None)
with st.container(border=True, key="tutanak"):
    sol, sag = st.columns([3, 1], vertical_alignment="center")
    sol.markdown(f"#### 📝 Günlük değerlendirme toplantısı · {tt['tarih']:%d.%m.%Y} {tt['saat']}")
    sol.caption(f"Katılımcılar: {len(tt['katilimcilar'])} agent + müdür · {tt['sayim']['alarm']} alarm, "
                f"{tt['sayim']['dikkat']} dikkat · {len(tt['aksiyonlar'])} aksiyon")
    sag.download_button("📄 Tutanağı indir (PDF)", data=_tutanak_pdf(tt_metin, tt),
                        file_name=f"toplanti_tutanagi_{tt['tarih']:%Y%m%d}.pdf", mime="application/pdf",
                        width="stretch")
    if tt["aksiyonlar"]:
        st.dataframe(pd.DataFrame([{
            "Öncelik": ("🔴 " if a["oncelik"] == "Yüksek" else "🟡 ") + a["oncelik"],
            "Aksiyon": a["aksiyon"], "Sorumlu": a["sorumlu"], "Termin": a["termin"].strftime("%d.%m.%Y"),
        } for a in tt["aksiyonlar"]]), hide_index=True, width="stretch")
    with st.expander("Tutanağın tamamı"):
        st.markdown(tt_metin.replace("\n", "  \n"))

# Toplantı sonucu: akşam özeti şablonu (zamanlanmış 19:00 görevinin gönderdiği sonuç)
ts = tt["sonuc"]
with st.container(border=True, key="toplanti_sonucu"):
    st.markdown(f"#### ✅ Toplantı sonucu · {tt['tarih']:%d.%m.%Y}")
    st.markdown(
        f'<div style="border-left:5px solid {r[ts["genel"]]};background:{r[ts["genel"]]}14;'
        f'padding:8px 12px;border-radius:8px;margin-bottom:6px">'
        f'<b>Genel değerlendirme: {e(ts["genel_ad"])}</b><br>{e(ts["karar"])}</div>'
        '<ul class="gundem">' + "".join(
            f'<li><span style="color:{r[b["durum"]]}">●</span> <b>{e(b["oda"])}:</b> {e(b["sonuc"])}'
            + (f'<br><span style="color:#6b7585">Sapma: {e(b["sapma"])}</span>' if b["sapma"] else "")
            + "</li>" for b in ts["bolum"]) + "</ul>", unsafe_allow_html=True)
    st.caption(f"Bir sonraki toplantı: {ts['sonraki']} · Son veri güncellemesi: {ts['senkron']} · "
               "Bu sonuç her akşam 19:00'da Pres Master raporuyla birlikte hazırlanır.")
