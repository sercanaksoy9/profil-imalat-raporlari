"""Sanal Ofis'in canlı sahnesi: izometrik ofiste yürüyen agent karakterleri.

Çizim ve hareket tarayıcıda (ofis_sahne.html, canvas + JS) yapılır; Python
yalnız agent raporlarını ve tema renklerini JSON olarak gömer. Alarmdaki
agent toplantı odasına gider, dikkatteki "?" balonuyla dolaşır; karaktere
tıklayınca KPI ve bulguları yan panelde açılır.
"""
import json
from pathlib import Path

import streamlit.components.v1 as components

from ortak import DURUM_RENK, PALET, SONUK, YAZI, ZEMIN

SABLON = Path(__file__).with_name("ofis_sahne.html")
YUKSEKLIK = 600


def veri(ekip):
    return {
        "renk": DURUM_RENK, "palet": PALET, "zemin": ZEMIN, "yazi": YAZI, "sonuk": SONUK,
        "ajanlar": [{
            "kod": a.kod, "ad": a.ad, "oda": a.oda, "ikon": a.ikon, "durum": a.durum,
            "kpi_ad": a.kpi_ad, "kpi_deger": a.kpi_deger, "kpi_not": a.kpi_not,
            "veri_tarihi": a.veri_tarihi,
            "bulgular": [{"durum": b.durum, "metin": b.metin} for b in a.bulgular],
        } for a in ekip],
    }


def ciz(ekip):
    # </script> kaçışı: metinler JSON içinde güvenle gömülür
    gomulu = json.dumps(veri(ekip), ensure_ascii=False).replace("</", "<\\/")
    components.html(SABLON.read_text(encoding="utf-8").replace("__VERI__", gomulu),
                    height=YUKSEKLIK, scrolling=False)
