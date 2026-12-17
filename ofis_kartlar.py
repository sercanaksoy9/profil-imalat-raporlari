"""Sanal Ofis: ajan kart görünümü (kişi kartı + durum rozeti + 2 KPI + eylem; sağda durum halkası).

Veri ajanlar.ofis() çıktısı ve tutanak.aksiyonlar() eylemleridir; renkler ortak.py'den.
"""
import html

import streamlit as st

import ajanlar
from ortak import DURUM_RENK as R, SONUK, YAZI

ADI = {"normal": "Normal", "dikkat": "Dikkat", "alarm": "Alarm", "veri yok": "Veri yok"}
SIRA = ("alarm", "dikkat", "normal", "veri yok")
e = html.escape

CSS = f"""
<style>
.kt-ust {{ display:grid; grid-template-columns: 1fr 260px; gap:16px; align-items:start; }}
.kt-izgara {{ display:grid; grid-template-columns: repeat(auto-fill,minmax(260px,1fr)); gap:14px; }}
.kt {{ background:#fff; border:1px solid #dde1e6; border-radius:16px; padding:14px 16px;
  box-shadow:0 1px 3px rgba(31,58,95,.06); }}
.kt-baslik {{ display:flex; justify-content:space-between; align-items:flex-start; gap:8px; }}
.kt-av {{ position:relative; width:46px; height:46px; border-radius:50%; background:#eef1f5;
  display:grid; place-items:center; font-size:1.4rem; border:2px solid var(--r); }}
.kt-ad {{ font-weight:700; color:#232b37; line-height:1.2; margin-top:8px; }}
.kt-oda {{ color:#6b7585; font-size:.8rem; }}
.kt-rozet {{ display:inline-flex; align-items:center; gap:5px; padding:2px 10px; border-radius:999px;
  font-size:.72rem; font-weight:700; background:#fff; border:1px solid #dde1e6; color:{YAZI}; }}
.kt-rozet i {{ width:7px; height:7px; border-radius:50%; background:var(--r); display:inline-block; }}
.kt-kpi {{ display:grid; grid-template-columns:1fr 1fr; gap:8px; margin:12px 0 10px 0; }}
.kt-kpi div {{ background:#f4f5f2; border-radius:10px; padding:7px 10px; min-width:0; }}
.kt-kpi small {{ display:block; font-size:.62rem; text-transform:uppercase; letter-spacing:.06em;
  color:#6b7585; font-weight:600; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.kt-kpi b {{ font-size:1.1rem; color:#232b37; }}
.kt-bar {{ height:6px; border-radius:6px; background:#e6e8e3; overflow:hidden; }}
.kt-bar span {{ display:block; height:100%; background:var(--r); }}
.kt-eylem {{ font-size:.78rem; color:{YAZI}; margin-top:6px; line-height:1.35; }}
.kt-eylem b {{ color:#232b37; }}
.kt-yan {{ background:#fff; border:1px solid #dde1e6; border-radius:16px; padding:14px 16px;
  box-shadow:0 1px 3px rgba(31,58,95,.06); }}
.kt-halka {{ position:relative; width:170px; height:170px; border-radius:50%; margin:10px auto 14px auto;
  background:conic-gradient(var(--g)); }}
.kt-halka::after {{ content:""; position:absolute; inset:24px; background:#fff; border-radius:50%; }}
.kt-halka div {{ position:absolute; inset:0; display:grid; place-content:center; text-align:center; z-index:1; }}
.kt-halka b {{ font-size:2rem; color:#232b37; line-height:1; }}
.kt-halka small {{ color:#6b7585; font-size:.7rem; }}
.kt-say {{ display:flex; justify-content:space-between; font-size:.82rem; color:{YAZI}; padding:3px 0; }}
.kt-say i {{ width:8px; height:8px; border-radius:50%; background:var(--r); display:inline-block; margin-right:6px; }}
@media (max-width:760px) {{ .kt-ust {{ grid-template-columns:1fr; }} }}
</style>
"""


def _kart(a, eylem):
    d = a.durum
    kpi2 = a.ek[0] if a.ek else {"ad": "Bulgu", "deger": str(len(a.bulgular))}
    n = len(a.bulgular)
    saglam = sum(b.durum == "normal" for b in a.bulgular)
    pay = round(100 * saglam / n) if n else 0
    if eylem:
        alt = (f'<b>Eylem:</b> {e(eylem["aksiyon"])} · <b>{eylem["termin"]:%d.%m}</b>')
    else:
        alt = "Açık eylem yok"
    return (f'<div class="kt" style="--r:{R[d]}"><div class="kt-baslik">'
            f'<div class="kt-av">{a.ikon}</div>'
            f'<span class="kt-rozet"><i></i>{ADI[d]}</span></div>'
            f'<div class="kt-ad">{e(a.ad)}</div><div class="kt-oda">{e(a.oda)} · veri {e(a.veri_tarihi or "–")}</div>'
            f'<div class="kt-kpi"><div><small>{e(a.kpi_ad)}</small><b>{e(a.kpi_deger)}</b></div>'
            f'<div><small>{e(kpi2["ad"])}</small><b>{e(kpi2["deger"])}</b></div></div>'
            f'<div class="kt-bar"><span style="width:{pay}%"></span></div>'
            f'<div class="kt-oda" style="margin-top:3px">{saglam}/{n} bulgu normal</div>'
            f'<div class="kt-eylem">{alt}</div></div>')


def ciz(ekip, aksiyonlar):
    st.markdown(CSS, unsafe_allow_html=True)
    sayim = {d: sum(a.durum == d for a in ekip) for d in SIRA}
    secim = st.radio("Filtre", ["Tümü"] + [ADI[d] for d in SIRA[:3]], horizontal=True,
                     label_visibility="collapsed", key="kart_filtre")
    ters = {v: k for k, v in ADI.items()}
    gorunen = [a for a in ekip if secim == "Tümü" or a.durum == ters[secim]]
    gorunen.sort(key=lambda a: SIRA.index(a.durum))
    ilk = {}
    for x in aksiyonlar:                      # tutanak sırası: Yüksek önce
        ilk.setdefault(x["sorumlu"], x)
    kartlar = "".join(_kart(a, ilk.get(a.ad)) for a in gorunen) or "<p>Bu durumda ajan yok.</p>"
    toplam = len(ekip) or 1
    kes, g = 0, []
    for d in SIRA[:3]:
        bas = kes
        kes += 100 * sayim[d] / toplam
        g.append(f"{R[d]} {bas:.1f}% {kes:.1f}%")
    if kes < 99.9:
        g.append(f"{SONUK} {kes:.1f}% 100%")
    satir = "".join(f'<div class="kt-say" style="--r:{R[d]}"><span><i></i>{ADI[d]}</span><b>{sayim[d]}</b></div>'
                    for d in SIRA[:3])
    st.markdown(
        f'<div class="kt-ust"><div class="kt-izgara">{kartlar}</div>'
        f'<div class="kt-yan"><b>Durum dağılımı</b>'
        f'<div class="kt-halka" style="--g:{", ".join(g)}"><div><b>{len(ekip)}</b><small>ajan</small></div></div>'
        f'{satir}</div></div>', unsafe_allow_html=True)
