"""Profil İmalat Üretim Raporları (ALBOND).

Veri klasörüne (ALBOND RAPORLAR) giren rapor dosyalarını okur ve pano olarak
gösterir. Her rapor sol menüde bir başlıktır. Klasördeki dosyalar
değişince pano kendini yeniler (1 dakikada bir bakar).
"""
import importlib
import os
import sys
from pathlib import Path

import streamlit as st

import ortak
import parola
import veri

# Bulutta git pull sonrası Streamlit sayfa dosyalarını yeniden okur ama daha önce
# import edilmiş yardımcı modülleri (raporlar, ajanlar ...) eski haliyle bellekte
# tutabiliyor: yeni sayfa eski modülden olmayan bir adı isteyince ImportError.
# Dosyası yüklendiğinden sonra değişen yerel modül, bağımlılık sırasıyla tazelenir.
YEREL_MODULLER = ("veri", "raporlar", "ortak", "parola", "musteriler", "ajanlar", "tutanak", "mudur",
                  "ofis_sahne", "ozet_pdf", "sunum_html", "sunum_uret")


def _surec_baslangici():
    """Sunucu sürecinin başlama zamanı (Linux /proc; başka sistemde None)."""
    try:
        return os.stat(f"/proc/{os.getpid()}").st_ctime
    except OSError:
        return None


@st.cache_resource
def _yukleme_zamanlari():
    return {}


def moduller_tazele():
    bilinen, bas = _yukleme_zamanlari(), _surec_baslangici()
    kok = Path(__file__).resolve().parent
    for ad in YEREL_MODULLER:
        m = sys.modules.get(ad)
        yol = Path(getattr(m, "__file__", "") or "")
        if m is None or yol.resolve().parent != kok or not yol.exists():
            continue
        degisme = yol.stat().st_mtime
        onceki = bilinen.get(ad, bas)
        if onceki is not None and degisme > onceki:
            importlib.reload(m)
        bilinen[ad] = degisme if onceki is None else max(degisme, onceki)


moduller_tazele()

st.set_page_config(page_title="ALBOND · Profil İmalat Raporları",
                   page_icon="gorsel/albond_simge.png", layout="wide")
# ALBOND logosu üstteki kimlik şeridinde (ortak.tema_uygula)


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

# Raporlar (başlıklar): yenisi eklendikçe ilgili bölüme bir satır gelir.
# Sol menü bölüm başlıklarıyla gruplanır; kırıntı yolu da bu bölüm adlarını kullanır.
BOLUMLER = {
    "Genel": [
        st.Page("sayfa_ana.py", title="Ana Sayfa", icon=":material/home:", url_path="ana-sayfa",
                default=True),
        st.Page("sayfa_ofis.py", title="Sanal Ofis", icon=":material/apartment:",
                url_path="sanal-ofis"),
    ],
    "Üretim": [
        st.Page("sayfa_pres_uretim.py", title="Pres Üretim Raporu",
                icon=":material/precision_manufacturing:", url_path="pres-uretim-2026"),
        st.Page("sayfa_pres_aylik.py", title="Pres Üretimler Aylık 2023-2026",
                icon=":material/calendar_month:", url_path="pres-uretimler-aylik"),
        st.Page("sayfa_kalip.py", title="Kalıp Bazlı Arama", icon=":material/build:",
                url_path="kalip-arama"),
    ],
    "Kalite": [
        st.Page("sayfa_fire.py", title="Toplam Fire 2026", icon=":material/recycling:",
                url_path="toplam-fire-2026"),
    ],
    "Enerji ve Boyahane": [
        st.Page("sayfa_enerji.py", title="Enerji Sarfiyatlar 2026", icon=":material/bolt:",
                url_path="enerji-sarfiyatlar-2026"),
        st.Page("sayfa_tozboya.py", title="Toz Boya Aylık 2025-2026", icon=":material/format_paint:",
                url_path="toz-boya-aylik"),
    ],
    "İnsan Kaynakları": [
        st.Page("sayfa_ik.py", title="İK", icon=":material/groups:", url_path="ik"),
    ],
    "Raporlama": [
        st.Page("sayfa_sunum.py", title="Aylık Sunum", icon=":material/slideshow:",
                url_path="aylik-sunum"),
    ],
}
SAYFALAR = [s for liste in BOLUMLER.values() for s in liste]
secili = st.navigation(BOLUMLER, position="sidebar")
bolum = next(b for b, liste in BOLUMLER.items() if any(s.title == secili.title for s in liste))
ortak.kabuk_cubugu(bolum, secili.title)

# Telefonda sol menü saklanıyor; onun yerine kaydırılabilir kısa menü
KISA_AD = ["Ana", "Ofis", "Pres", "Aylık", "Kalıp", "Fire", "Enerji", "Toz Boya", "İK", "Sunum"]
with st.container(key="mobil_menu", horizontal=True):
    for s, ad in zip(SAYFALAR, KISA_AD):
        st.page_link(s, label=ad, icon=s.icon)
secili.run()
ortak.alt_bilgi()
