"""Aylık 'Pres Üretim Raporları' sunumu: ay seçilir, şablondaki sunum o ayın
verisiyle doldurulup PowerPoint olarak indirilir (sunum_uret.py)."""
import datetime as dt

import pandas as pd
import streamlit as st

from ortak import rapor_verisi
from sunum_html import dosya_adi as html_adi, sunum_html
from sunum_uret import AY_ADI, GEREKEN, dosya_adi, sunum_uret

st.title("📊 Aylık Sunum")
st.caption("Üst yönetime giden 'Pres Üretim Raporları' sunumu. Şablonun tasarımı ve slayt "
           "sırası aynı kalır; grafikler seçilen aya kadar olan verilerle doldurulur.")

veriler, eksik = {}, []
for ad in GEREKEN:
    v = rapor_verisi(ad)
    if v is None or v[0].empty:
        eksik.append(ad)
    else:
        veriler[ad] = v[0]
if eksik:
    st.error("Şu raporların verisi bulunamadı: " + ", ".join(eksik))
    st.stop()

aylar = sorted({pd.Timestamp(a).date().replace(day=1) for a in veriler["pres_rapor_ozet"]["ay"]}
               | {pd.Timestamp(a).date().replace(day=1) for a in veriler["uretim_aylik"]["tarih"]},
               reverse=True)
ay = st.selectbox("Rapor ayı", aylar, format_func=lambda a: f"{AY_ADI[a.month - 1]} {a.year}")

if st.button("Sunumu hazırla", type="primary"):
    with st.spinner("Sunum hazırlanıyor..."):
        icerik, notlar = sunum_uret(veriler, ay)
        sayfa, _ = sunum_html(veriler, ay)
    st.session_state["sunum"] = (ay, icerik, notlar, sayfa)

hazir = st.session_state.get("sunum")
if hazir and hazir[0] == ay:
    _, icerik, notlar, sayfa = hazir
    for n in notlar:
        st.warning(n)
    s1, s2 = st.columns(2)
    s1.download_button("⬇️ PowerPoint'i indir", icerik, file_name=dosya_adi(ay),
                       mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                       use_container_width=True)
    s2.download_button("🌐 HTML'i indir (tarayıcıda açılır)", sayfa.encode("utf-8"), file_name=html_adi(ay),
                       mime="text/html", use_container_width=True)
    st.caption("HTML dosyası tek parça: e-postayla gönderilebilir, internet olmadan da açılır "
               "(grafik kütüphanesi dosyanın içinde).")
