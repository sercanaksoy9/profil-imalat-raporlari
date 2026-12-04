"""Sayfaların ortak yardımcıları: biçimlendirme, renkler, veri yükleme."""
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import raporlar
import veri

AY_ADI = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki",
          "Kas", "Ara"]
# Doğrulanmış kategorik paletin açık zemin tonları, sabit sıra
# (renk varlığı izler, sırayı değil)
PALET = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17",
         "#6a4ce2", "#ec4647"]
PRES_RENK = alt.Scale(domain=['6"', '8"'], range=PALET[:2])
TEK_RENK = PALET[0]
ZEMIN = "#ffffff"      # grafik zemini = kart rengi (çubuklar arası boşluk rengi)
SAYFA = "#f5f6f7"      # sayfa zemini (açık gri, kartlar bunun üstünde beyaz)
OFIS_ZEMIN = "#f4f5f2" # Sanal Ofis zemini (sahne görünümü değişmesin)
SONUK = "#a3abb8"      # "geri kalanı" gibi ikincil kalemler
YAZI = "#3d4654"       # grafik üstü değer etiketleri
VURGU = "#1b4f8a"      # tek vurgu rengi (lacivert): seçili menü, bağlantı, şerit
KABUK = "#1f3a5f"      # tam genişlik kimlik şeridi ve Giriş düğmesi (lacivert)
# Sanal ofis agent durumları (paletten)
DURUM_RENK = {"normal": PALET[5], "dikkat": PALET[3], "alarm": PALET[7], "veri yok": SONUK}

# Grafiklerin zemini kart rengi (Streamlit temasında grafik zemini sayfa grisi olurdu)
@alt.theme.register("albond", enable=True)
def _altair_tema():
    return alt.theme.ThemeConfig({"config": {"background": ZEMIN}})


TEMA_CSS = f"""
<style>
/* ===== Kurumsal tema: gri zemin, beyaz kartlar, tek lacivert vurgu ===== */
/* Streamlit üst çubuğu şeridin altına iner (menü aç/kapa düğmesi görünür kalır) */
[data-testid="stHeader"] {{ background: transparent; height: 2.4rem; top: 3.25rem; }}
[data-testid="stAppDeployButton"] {{ display: none; }}
.block-container {{ padding-top: 3.9rem; max-width: 1500px; }}
[data-testid="stSidebar"] {{ top: 3.25rem; height: calc(100vh - 3.25rem) !important; }}
[data-testid="stSidebarHeader"] {{ height: 2.6rem; padding-top: .6rem; }}

/* Sol menü: beyaz panel, bölüm başlıkları, seçili satırda lacivert çizgi */
[data-testid="stSidebar"] {{ background: #ffffff; border-right: 1px solid #e5e7ea; }}
[data-testid="stNavSectionHeader"] {{ font-size: .68rem !important; font-weight: 700 !important;
  letter-spacing: .1em; text-transform: uppercase; color: #8590a0 !important; margin-top: .7rem; }}
[data-testid="stSidebarNav"] a {{ border-radius: 6px; padding: 5px 10px; margin: 1px 0;
  border-left: 3px solid transparent; }}
[data-testid="stSidebarNav"] a span {{ color: #32363a; font-weight: 500;
  white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }}
[data-testid="stSidebarNav"] a:hover {{ background: #f2f4f7; }}
[data-testid="stSidebarNav"] a[aria-current="page"] {{ background: #eaf1fa; border-left-color: {VURGU}; }}
[data-testid="stSidebarNav"] a[aria-current="page"] span {{ color: {VURGU}; font-weight: 700; }}

/* Kimlik şeridi: tam genişlik, sabit; logo · başlık · alt başlık | tarih · rozet · avatar
   (navigasyon değil; menü solda) */
.albond-serit {{ position: fixed; top: 0; left: 0; right: 0; height: 3.25rem; z-index: 999991;
  background: {KABUK}; color: #fff; display: flex; align-items: center; gap: 14px;
  padding: 0 18px; box-shadow: 0 1px 4px rgba(15,30,50,.35); border-top: 3px solid #16263d; }}
.albond-serit .logo {{ background: #fff; border-radius: 6px; height: 2.2rem; padding: 2px 10px;
  display: flex; align-items: center; }}
.albond-serit .logo img {{ height: 1.9rem; width: auto; display: block; }}
.albond-serit .logo img.simge {{ display: none; }}
.albond-serit .baslik {{ font-weight: 800; font-size: 1.02rem; letter-spacing: -.01em; white-space: nowrap; }}
.albond-serit .ayrac {{ width: 1px; height: 1.3rem; background: rgba(255,255,255,.28); }}
.albond-serit .alt {{ font-size: .8rem; color: #c9d4e2; white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis; }}
.albond-serit .bosluk {{ flex: 1; }}
.albond-serit .tarih {{ font-size: .8rem; color: #dbe3ee; white-space: nowrap; font-variant-numeric: tabular-nums; }}
.albond-serit .rozet {{ border: 1.5px solid rgba(255,255,255,.85); border-radius: 999px; padding: 2px 11px;
  font-size: .68rem; font-weight: 800; letter-spacing: .06em; white-space: nowrap; }}
.albond-serit .rozet i {{ display: inline-block; width: 7px; height: 7px; border-radius: 50%;
  background: #36b37e; margin-right: 6px; vertical-align: 1px; }}
.albond-serit .avatar {{ width: 2rem; height: 2rem; border-radius: 50%; background: #fff; color: {KABUK};
  display: grid; place-items: center; font-weight: 800; font-size: .72rem; letter-spacing: .02em; flex: 0 0 2rem; }}
.albond-iz {{ font-size: .8rem; color: #6a6d70; margin: .55rem 0 .1rem 2px; }}
.albond-iz span {{ color: #8a8f96; margin: 0 6px; }}
.albond-iz b {{ color: #32363a; font-weight: 600; }}

/* Alt bilgi */
.albond-alt {{ margin-top: 3rem; padding: 18px 4px 6px 4px; border-top: 1px solid #e5e7ea;
  display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  color: #6a6d70; font-size: .78rem; }}
.albond-alt b {{ color: #32363a; letter-spacing: .08em; }}

/* Başlıklar: sade, sıkı */
h1 {{ font-size: 1.55rem !important; font-weight: 700 !important; letter-spacing: -.01em;
  color: #1d2d3e !important; padding: .35rem 0 .3rem 0 !important; }}
h3 {{ font-size: 1.02rem !important; font-weight: 700 !important; color: #1d2d3e !important; }}
h4 {{ color: #1d2d3e !important; font-weight: 700 !important; font-size: 1rem !important; }}

/* KPI kartları: beyaz, ince gölge, renk yok (renk yalnız durum oklarında) */
[data-testid="stMetric"] {{ background: #ffffff; border: 1px solid #e5e7ea; border-radius: 12px;
  padding: 14px 16px 12px 16px; box-shadow: 0 1px 2px rgba(29,45,62,.06); height: 100%; }}
[data-testid="stMetricLabel"] p {{ font-size: .78rem !important; font-weight: 600;
  color: #556b82 !important; letter-spacing: .01em; }}
[data-testid="stMetricValue"] {{ color: #1d2d3e; font-size: 1.85rem !important; line-height: 1.15;
  font-variant-numeric: tabular-nums; }}
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * {{
  white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }}
@media (max-width: 1150px) {{
  [data-testid="stMetric"] {{ padding: 10px 10px 8px 12px; }}
  [data-testid="stMetricValue"] {{ font-size: 1.4rem !important; }}
  [data-testid="stMetricLabel"] p {{ font-size: .66rem !important; }}
}}

/* Grafik ve tablo kartları: beyaz */
[data-testid="stVegaLiteChart"] {{ background: #ffffff; border: 1px solid #e5e7ea;
  border-radius: 12px; padding: 12px 10px 6px 10px; box-shadow: 0 1px 2px rgba(29,45,62,.06);
  overflow: hidden; }}
[data-testid="stDataFrame"] {{ border-radius: 8px; background: #ffffff; }}
[data-testid="stExpander"] details {{ background: #ffffff; border-color: #e5e7ea; border-radius: 10px; }}

/* Filtre çubuğu: sayfanın üstündeki seçim satırları beyaz şerit içinde */
/* (seçici tek satırda: satır başındaki ">" markdown alıntısı sanılıyor) */
.block-container > [data-testid="stVerticalBlock"] > [data-testid="stLayoutWrapper"] > [data-testid="stHorizontalBlock"]:has([data-testid="stSelectbox"], [data-testid="stMultiSelect"], [data-testid="stDateInput"]):not(:has([data-testid="stMetric"], [data-testid="stVegaLiteChart"], [data-testid="stDataFrame"], [data-testid="stButton"])) {{ background: #ffffff; border: 1px solid #e5e7ea; border-radius: 12px;
  padding: 10px 14px 12px 14px; box-shadow: 0 1px 2px rgba(29,45,62,.06); }}
[data-testid="stWidgetLabel"] p {{ font-size: .78rem !important; color: #556b82 !important; font-weight: 600; }}
[data-baseweb="tag"] {{ background: {VURGU} !important; }}

/* Sekmeler: alt çizgili, lacivert */
[data-baseweb="tab-list"] {{ gap: 2px; border-bottom: 1px solid #e5e7ea; }}
[data-baseweb="tab"] {{ font-weight: 600; padding: 8px 14px !important; }}
[data-baseweb="tab"][aria-selected="true"] p {{ color: {VURGU}; }}
[data-baseweb="tab-highlight"] {{ background: {VURGU} !important; height: 3px !important; }}

/* Bilgi kutuları: beyaz, solda durum çizgisi */
[data-testid="stAlert"] > div {{ background: #ffffff !important; border: 1px solid #e5e7ea;
  border-left: 4px solid {VURGU}; border-radius: 8px; }}
[data-testid="stAlert"] p {{ color: #32363a !important; }}

[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{ color: #6a6d70 !important; }}
.st-key-mobil_menu {{ display: none !important; }}

/* ===== TELEFON (≤ 640 px): sade, tek sütun, büyük KPI ===== */
@media (max-width: 640px) {{
  .block-container {{ padding: 5.2rem .7rem 2.5rem .7rem !important; }}
  .albond-serit {{ gap: 9px; padding: 0 10px; }}
  .albond-serit .alt, .albond-serit .ayrac, .albond-serit .rozet {{ display: none; }}
  .albond-serit .baslik {{ font-size: .88rem; }}
  .albond-serit .logo {{ height: 1.9rem; padding: 2px 6px; }}
  .albond-serit .logo img.genis {{ display: none; }}
  .albond-serit .logo img.simge {{ display: block; height: 1.6rem; }}
  .albond-serit .tarih {{ font-size: .68rem; }}
  .albond-serit .avatar {{ width: 1.7rem; height: 1.7rem; flex-basis: 1.7rem; font-size: .62rem; }}
  .albond-iz {{ font-size: .72rem; margin-top: .35rem; }}
  h1 {{ font-size: 1.25rem !important; padding: .2rem 0 !important; }}
  h3 {{ font-size: .95rem !important; }}
  h4 {{ font-size: .95rem !important; padding: .3rem 0 !important; }}

  .st-key-mobil_menu {{ display: flex !important; flex-wrap: nowrap !important;
    overflow-x: auto; gap: 6px !important; padding-bottom: 4px; scrollbar-width: none; }}
  .st-key-mobil_menu::-webkit-scrollbar {{ display: none; }}
  .st-key-mobil_menu > div {{ flex: 0 0 auto !important; width: auto !important; min-width: 0 !important; }}
  .st-key-mobil_menu a {{ background: #ffffff; border: 1px solid #d9dde3; border-radius: 999px;
    padding: 6px 13px !important; min-height: 38px; white-space: nowrap; }}
  .st-key-mobil_menu a[aria-current="page"], .st-key-mobil_menu a:has(span[data-testid="stPageLink-active"]) {{
    background: #eaf1fa; border-color: {VURGU}; }}

  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] > [data-testid="stVerticalBlock"]
    > [data-testid="stElementContainer"] > [data-testid="stMetric"]) {{ gap: .5rem !important; }}
  [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has(> [data-testid="stVerticalBlock"]
    > [data-testid="stElementContainer"] > [data-testid="stMetric"]) {{
    min-width: calc(50% - .25rem) !important; flex: 1 1 calc(50% - .25rem) !important; }}
  [data-testid="stMetric"] {{ padding: 9px 10px 8px 11px; }}
  [data-testid="stMetricValue"] {{ font-size: 1.45rem !important; }}
  [data-testid="stMetricLabel"] p {{ font-size: .64rem !important; }}
  [data-testid="stMetricDelta"] {{ font-size: .75rem; }}

  [data-testid="stColumn"]:has(input[type="text"]:disabled):not(:has([data-testid="stSelectbox"])) {{
    display: none; }}
  [data-baseweb="tab"] {{ padding: 10px 12px !important; min-height: 44px; }}
  [data-testid="stAlert"] p, [data-testid="stAlert"] div {{ font-size: .8rem !important; }}
  [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{ font-size: .72rem !important; }}
  [data-testid="stVegaLiteChart"] {{ padding: 6px 2px 2px 2px; }}

  [class*="st-key-masaustu_"] > * {{ display: none !important; }}
  [class*="st-key-masaustu_"]::before {{ display: block; padding: 10px 12px; color: #6a6d70;
    font-size: .8rem; border: 1px dashed #cfd4db; border-radius: 10px; background: #fff;
    content: "📋 Ayrıntılı tablo telefonda gizli. Masaüstünde açın ya da CSV indirin."; }}
}}
</style>
"""


@st.cache_data(show_spinner=False)
def _logo_veri(ad="albond_logo_yatay.png"):
    import base64
    yol = Path(__file__).parent / "gorsel" / ad
    return "data:image/png;base64," + base64.b64encode(yol.read_bytes()).decode()


def tema_uygula():
    """Tema stilleri + tam genişlik kimlik şeridi (app.py her çalışmada, şifre
    ekranından önce çağırır: şifre ekranında da şerit görünür)."""
    st.markdown(TEMA_CSS, unsafe_allow_html=True)
    zaman = veri_tarihi()
    tarih = f"Veri {tarih_saat(zaman)}" if zaman else "Veri yok"
    rozet = "CANLI · EXCEL" if veri.excel_klasoru_var_mi() else "BULUT ÖZETİ"
    st.markdown(
        f'<div class="albond-serit"><div class="logo"><img class="genis" src="{_logo_veri()}" alt="ALBOND">'
        f'<img class="simge" src="{_logo_veri("albond_simge.png")}" alt="ALBOND"></div>'
        '<div class="baslik">Profil İmalat Raporları</div><div class="ayrac"></div>'
        '<div class="alt">Pres, fire, enerji, toz boya ve İK üretim panosu</div>'
        f'<div class="bosluk"></div><div class="tarih">{tarih}</div>'
        f'<div class="rozet"><i></i>{rozet}</div><div class="avatar">AL</div></div>',
        unsafe_allow_html=True)


@st.cache_data(ttl=30, show_spinner=False)
def veri_tarihi():
    """En son değişen rapor dosyasının zamanı (bu bilgisayarda Excel'ler, bulutta
    senkron özeti). Klasör listesi _excel_listesi'nden gelir, ayrıca taranmaz."""
    zamanlar = []
    for y in _excel_listesi():
        try:
            zamanlar.append(Path(y).stat().st_mtime)
        except OSError:
            pass
    if not zamanlar:
        zamanlar = [v.get("degisme", 0) for v in veri.bulut_bilgisi().get("raporlar", {}).values()]
    return max(zamanlar, default=None)


def kabuk_cubugu(bolum, sayfa):
    """Kırıntı yolu (Ana Sayfa › bölüm › sayfa); şerit tema_uygula'da."""
    import html
    iz = ["Ana Sayfa"] if sayfa == "Ana Sayfa" else ["Ana Sayfa", bolum, sayfa]
    parca = '<span>›</span>'.join(
        f"<b>{html.escape(x)}</b>" if i == len(iz) - 1 else html.escape(x) for i, x in enumerate(iz))
    st.markdown(f'<div class="albond-iz">{parca}</div>', unsafe_allow_html=True)


def alt_bilgi():
    """Sayfa sonu: site alt bilgisi (app.py her sayfadan sonra çağırır)."""
    import datetime as dt
    st.markdown(
        f'<div class="albond-alt"><div><b>ALBOND</b> · Profil İmalat Üretim Raporları</div>'
        f'<div>Kaynak: ALBOND RAPORLAR · © {dt.date.today().year}</div></div>',
        unsafe_allow_html=True)


def masaustu_tablo(ad):
    """Telefonda gizlenen geniş tablo kabı: `with masaustu_tablo("x"): st.dataframe(...)`"""
    return st.container(key=f"masaustu_{ad}")


def sayi(v, ondalik=0):
    """Türkçe sayı biçimi: 1.234.567,8"""
    if v is None or pd.isna(v):
        return "–"
    metin = f"{v:,.{ondalik}f}"
    return metin.replace(",", "X").replace(".", ",").replace("X", ".")


def ay_etiketi(t):
    t = pd.Timestamp(t)
    return f"{AY_ADI[t.month - 1]} {t.year}"


def tarih_saat(zaman):
    return (pd.Timestamp(zaman, unit="s", tz="UTC").tz_convert("Europe/Istanbul")
            .strftime("%d.%m.%Y %H:%M"))


@st.cache_data(show_spinner="Rapor okunuyor...")
def _excelden(anahtar, yol, degisme):
    return raporlar.oku(anahtar, yol)


@st.cache_data(show_spinner="Rapor okunuyor...")
def _ozetten(yol, degisme):
    return pd.read_parquet(yol)


@st.cache_data(ttl=30, show_spinner=False)
def _excel_listesi():
    """Klasör taraması (OneDrive'da ~180 dosya) 30 sn'de bir ve bütün raporlar
    için TEK sefer yapılır (önceden her rapor ayrı tarıyordu: ofiste 11 tarama)."""
    return [str(y) for y in raporlar.excel_dosyalari()]


@st.cache_data(ttl=30, show_spinner=False)
def _kaynak_yolu(anahtar):
    """Raporun Excel'i (30 sn önbellekli). Dosyanın değişme zamanı yine her
    seferinde okunur."""
    yol = raporlar.kaynak_dosyasi(anahtar, dosyalar=[Path(y) for y in _excel_listesi()])
    return str(yol) if yol is not None else None


def rapor_verisi(anahtar):
    """(tablo, kaynak dosya adı, değişme zamanı, mod) ya da veri yoksa None.
    Bu bilgisayarda Excel'den, bulutta senkron özetinden okunur."""
    yol = _kaynak_yolu(anahtar)
    if yol is not None and not Path(yol).exists():   # taşındı/silindi: yeniden tara
        _excel_listesi.clear()
        _kaynak_yolu.clear()
        yol = _kaynak_yolu(anahtar)
    yol = Path(yol) if yol is not None else None
    if yol is not None:
        degisme = yol.stat().st_mtime
        try:
            return _excelden(anahtar, str(yol), degisme), yol.name, degisme, "excel"
        except PermissionError:
            # Excel'de açık olan dosya kilitli olabilir: son senkron özeti kullanılır
            st.caption(f"⚠️ {yol.name} şu an başka bir programda açık; son senkron "
                       "özeti gösteriliyor.")
    bulut = raporlar.bulut_dosyasi(anahtar)
    if bulut.exists():
        bilgi = veri.bulut_bilgisi().get("raporlar", {}).get(anahtar, {})
        degisme = bilgi.get("degisme", bulut.stat().st_mtime)
        return (_ozetten(str(bulut), bulut.stat().st_mtime),
                bilgi.get("kaynak", bulut.name), degisme, "bulut")
    return None


def kaynak_notu(ad, degisme, mod):
    ek = ("klasör 1 dakikada bir kontrol edilir" if mod == "excel"
          else "klasöre giren veri birkaç dakika içinde buraya gelir")
    st.caption(f"📁 Kaynak: **{ad}** · son değişiklik {tarih_saat(degisme)} · {ek}")


def donem_sec(ilk_gun, son_gun, varsayilan="Yılbaşından beri"):
    """Dönem seçimi (hazır dönemler + özel aralık). (başlangıç, bitiş) döner;
    özel aralıkta bitiş seçilmediyse sayfayı durdurur."""
    import datetime as dt
    bugun = son_gun
    ay_basi = bugun.replace(day=1)
    gecen_ay_sonu = ay_basi - dt.timedelta(days=1)
    hazir = {
        "Bu ay": (ay_basi, bugun),
        "Geçen ay": (gecen_ay_sonu.replace(day=1), gecen_ay_sonu),
        "Son 7 gün": (bugun - dt.timedelta(days=6), bugun),
        "Son 30 gün": (bugun - dt.timedelta(days=29), bugun),
        "Son 3 ay": ((pd.Timestamp(bugun) - pd.DateOffset(months=3)).date()
                     + dt.timedelta(days=1), bugun),
        "Yılbaşından beri": (max(ilk_gun, bugun.replace(month=1, day=1)), bugun),
        "Özel aralık": None,
    }
    if ilk_gun < bugun.replace(month=1, day=1):  # birden çok yıllık veri
        hazir = {**dict(list(hazir.items())[:-1]), "Tüm kayıtlar": (ilk_gun, bugun),
                 "Özel aralık": None}
    f2, f3 = st.columns([1.3, 1.7])
    secilen = f2.selectbox("Dönem", list(hazir), index=list(hazir).index(varsayilan))
    if hazir[secilen] is None:
        secim = f3.date_input("Tarih aralığı", value=(ay_basi, bugun), min_value=ilk_gun,
                              max_value=bugun, format="DD.MM.YYYY")
        if not isinstance(secim, (tuple, list)) or len(secim) < 2:
            st.info("Bitiş tarihini de seçin.")
            st.stop()
        return secim[0], secim[1]
    bas, bit = hazir[secilen]
    bas = max(bas, ilk_gun)
    f3.text_input("Tarih aralığı", f"{bas:%d.%m.%Y} – {bit:%d.%m.%Y}", disabled=True)
    return bas, bit
