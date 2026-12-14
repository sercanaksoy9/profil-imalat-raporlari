"""Sanal Ofis'in canlı sahnesi: izometrik ofiste yürüyen agent karakterleri.

Çizim ve hareket tarayıcıda (ofis_sahne.html, canvas + JS) yapılır; Python
yalnız agent raporlarını ve tema renklerini JSON olarak gömer. Alarmdaki
agent toplantı odasına gider, dikkatteki "?" balonuyla dolaşır; karaktere
tıklayınca sayfa Odalar bölümündeki kartına kayar.
"""
import json
from pathlib import Path

import streamlit.components.v1 as components
import streamlit as st

import ajanlar
from ortak import DURUM_RENK, PALET, SONUK, YAZI, OFIS_ZEMIN as ZEMIN

SABLON = Path(__file__).with_name("ofis_sahne.html")
YUKSEKLIK = 730          # sahne en fazla 720 px; tarayıcı iframe'i sahneye göre ayarlar


def veri(ekip):
    return {
        "renk": DURUM_RENK, "palet": PALET, "zemin": ZEMIN, "yazi": YAZI, "sonuk": SONUK,
        "ajanlar": [{
            "kod": a.kod, "ad": a.ad, "oda": a.oda, "ikon": a.ikon, "durum": a.durum,
            "kpi_ad": a.kpi_ad, "kpi_deger": a.kpi_deger, "kpi_not": a.kpi_not,
            "veri_tarihi": a.veri_tarihi, "gorev": a.gorev, "gorev_sonuc": a.gorev_sonuc,
            "bulgular": [{"durum": b.durum, "metin": b.metin} for b in a.bulgular],
            "ek": a.ek, "yillik": a.yillik,
        } for a in ekip],
        "mudur": {"gorev": "Akşam özeti (19:00)", "gorev_sonuc": ajanlar.mudur_sonucu(ekip)},
        "cayci": {"gorev": "Ekibi motive etmek: çay servisi, olumlu gelişmeleri duyurmak",
                  "sozler": ajanlar.cayci_sozleri(ekip)},
    }


def ciz(ekip):
    # </script> kaçışı: metinler JSON içinde güvenle gömülür
    gomulu = json.dumps(veri(ekip), ensure_ascii=False).replace("</", "<\\/")
    html = SABLON.read_text(encoding="utf-8").replace("__VERI__", gomulu)
    if hasattr(st, "iframe"):      # yeni Streamlit: components.html kaldırılıyor
        st.iframe(html, height=YUKSEKLIK)
    else:                          # eski kurulum (fabrika/ev PC'si güncellenmediyse)
        components.html(html, height=YUKSEKLIK, scrolling=False)
