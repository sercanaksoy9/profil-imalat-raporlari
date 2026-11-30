"""Profil İmalat Üretim Raporları (ALBOND).

Veri klasörüne (ALBOND RAPORLAR) giren rapor dosyalarını okur ve pano olarak
gösterir. Her rapor üstteki menüde bir başlıktır. Klasördeki dosyalar
değişince pano kendini yeniler (1 dakikada bir bakar).
"""
import streamlit as st

import ortak
import parola
import veri

st.set_page_config(page_title="ALBOND · Profil İmalat Raporları",
                   page_icon="gorsel/simge.svg", layout="wide")
# Kurumsal site başlığı: sol üstte logo, sayfalar üst menüde
st.logo("gorsel/logo.svg", size="large")


@st.fragment(run_every="60s")
def klasor_izle():
    """Veri klasörü değişince sayfayı yeniden çalıştırır."""
    imza = veri.klasor_imzasi()
    onceki = st.session_state.get("klasor_imzasi")
    st.session_state["klasor_imzasi"] = imza
    if onceki is not None and imza != onceki:
        st.rerun(scope="app")


ortak.tema_uygula()
parola.parola_kontrol("Profil İmalat Üretim Raporları")
klasor_izle()

# Raporlar (başlıklar): yenisi eklendikçe bu listeye bir satır gelir
SAYFALAR = [
    st.Page("sayfa_ofis.py", title="Sanal Ofis", icon=":material/apartment:",
            url_path="sanal-ofis", default=True),
    st.Page("sayfa_pres_uretim.py", title="Pres Üretim", icon=":material/precision_manufacturing:",
            url_path="pres-uretim-2026"),
    st.Page("sayfa_fire.py", title="Fire", icon=":material/recycling:", url_path="toplam-fire-2026"),
    st.Page("sayfa_pres_aylik.py", title="Aylık Üretim", icon=":material/calendar_month:",
            url_path="pres-uretimler-aylik"),
    st.Page("sayfa_enerji.py", title="Enerji", icon=":material/bolt:",
            url_path="enerji-sarfiyatlar-2026"),
    st.Page("sayfa_tozboya.py", title="Toz Boya", icon=":material/format_paint:",
            url_path="toz-boya-aylik"),
    st.Page("sayfa_ik.py", title="İK", icon=":material/groups:", url_path="ik"),
    st.Page("sayfa_kalip.py", title="Kalıp Arama", icon=":material/search:", url_path="kalip-arama"),
]
secili = st.navigation(SAYFALAR, position="top")

# Telefonda üst menü hamburger'e saklanıyor; onun yerine kaydırılabilir kısa menü
KISA_AD = ["Ofis", "Pres", "Fire", "Aylık", "Enerji", "Toz Boya", "İK", "Kalıp"]
with st.container(key="mobil_menu", horizontal=True):
    for s, ad in zip(SAYFALAR, KISA_AD):
        st.page_link(s, label=ad, icon=s.icon)
secili.run()
ortak.alt_bilgi()
