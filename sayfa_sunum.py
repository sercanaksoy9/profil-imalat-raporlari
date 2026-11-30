"""Aylık 'Pres Üretim Raporları' sunumu: ay seçilir, şablondaki sunum o ayın
verisiyle doldurulup PowerPoint olarak indirilir (sunum_uret.py)."""
import datetime as dt

import pandas as pd
import streamlit as st

from ortak import rapor_verisi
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
    st.session_state["sunum"] = (ay, icerik, notlar)

hazir = st.session_state.get("sunum")
if hazir and hazir[0] == ay:
    _, icerik, notlar = hazir
    for n in notlar:
        st.warning(n)
    st.download_button("⬇️ PowerPoint'i indir", icerik, file_name=dosya_adi(ay),
                       mime="application/vnd.openxmlformats-officedocument.presentationml.presentation")
