"""Sanal ofis: bölüm agentları.

Her agent kendi raporunun son kaydını (gün ya da ay) önceki dönemle kıyaslar
ve sapmaları sayısal bulgu olarak döner. Kurallar deterministiktir: eşikler
aşağıdaki ESIK tablosunda, kıyas dönemi günlük raporlarda önceki 30 gün,
aylık raporlarda önceki 3 ay ortalamasıdır (oranlar dönem toplamından).

Bu modül Streamlit'e bağlı değildir; tablolar dışarıdan verilir. Böylece
ileride aynı agentlar zamanlanmış bir görevden de çalıştırılabilir
(ör. günlük özetin mesaj olarak gönderilmesi: `gunluk_ozet`).
"""
from dataclasses import dataclass, field

import pandas as pd

import raporlar

DURUMLAR = ["normal", "dikkat", "alarm"]          # kötüleşme sırası
VERI_YOK = "veri yok"

# Eşikler: (dikkat, alarm). "puan" = yüzde puan farkı, "%" = göreli değişim.
# Yön: kötüleşme yönü (+1: artış kötü, -1: düşüş kötü).
ESIK = {
    "pres_fire":     {"dikkat": 2.0, "alarm": 4.0, "tur": "puan", "yon": +1},
    "pres_kg_saat":  {"dikkat": 10, "alarm": 20, "tur": "%", "yon": -1},
    "pres_durus":    {"dikkat": 10.0, "alarm": 25.0, "tur": "puan", "yon": +1},
    "toplam_fire":   {"dikkat": 3.0, "alarm": 6.0, "tur": "puan", "yon": +1},
    "fire_7gun":     {"dikkat": 2.0, "alarm": 4.0, "tur": "puan", "yon": +1},
    "aylik_kg":      {"dikkat": 10, "alarm": 25, "tur": "%", "yon": -1},
    "aylik_kg_saat": {"dikkat": 10, "alarm": 20, "tur": "%", "yon": -1},
    "enerji_ton":    {"dikkat": 10, "alarm": 25, "tur": "%", "yon": +1},
    "boya_kg":       {"dikkat": 10, "alarm": 25, "tur": "%", "yon": -1},
    "boya_kg_saat":  {"dikkat": 10, "alarm": 20, "tur": "%", "yon": -1},
}
# Fiziksel olarak inanılmaz değerler: veri girişi hatası şüphesi
SUPHELI = {"hat_kwh_ton": 650, "kg_saat_kat": 2.5}
# Günlük raporda bu kadar günden eski son kayıt "dikkat" (Pazar + bayram payı)
BAYAT_GUN = 3

AY = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
      "Eylül", "Ekim", "Kasım", "Aralık"]


@dataclass
class Bulgu:
    durum: str
    metin: str


@dataclass
class AjanRaporu:
    kod: str
    ad: str            # agent adı (masadaki isim)
    oda: str           # bölüm / oda etiketi
    ikon: str
    sayfa: str         # ayrıntı sayfasının dosyası
    kpi_ad: str = ""
    kpi_deger: str = "–"
    kpi_not: str = ""
    veri_tarihi: str = ""
    bulgular: list = field(default_factory=list)

    @property
    def durum(self):
        if not self.bulgular:
            return VERI_YOK
        return max((b.durum for b in self.bulgular if b.durum in DURUMLAR),
                   key=DURUMLAR.index, default="normal")

    def ekle(self, durum, metin):
        self.bulgular.append(Bulgu(durum, metin))


# --------------------------------------------------------------------- yardımcılar
def _s(v, ondalik=0):
    if v is None or pd.isna(v):
        return "–"
    return f"{v:,.{ondalik}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _yuzde(v, ondalik=1):
    return "–" if v is None or pd.isna(v) else "%" + _s(v * 100, ondalik)


def _gun(t):
    return pd.Timestamp(t).strftime("%d.%m.%Y")


def _ay(t):
    t = pd.Timestamp(t)
    return f"{AY[t.month - 1]} {t.year}"


def degerlendir(kural, deger, kiyas):
    """(durum, sapma metni). Oranlar 0-1 arası verilir; 'puan' farkı yüzde puan."""
    e = ESIK[kural]
    if deger is None or kiyas is None or pd.isna(deger) or pd.isna(kiyas):
        return "normal", "kıyas yok"
    if e["tur"] == "puan":
        fark = (deger - kiyas) * 100
        metin = f"{'+' if fark >= 0 else '−'}{_s(abs(fark), 1)} puan"
    else:
        if not kiyas:
            return "normal", "kıyas yok"
        fark = (deger / kiyas - 1) * 100
        metin = f"{'+' if fark >= 0 else '−'}%{_s(abs(fark), 0)}"
    kotu = fark * e["yon"]
    durum = "alarm" if kotu >= e["alarm"] else "dikkat" if kotu >= e["dikkat"] else "normal"
    return durum, metin


def _pres_toplam(d):
    ham, test = d["hammadde"].sum(), d["testere"].sum()
    calisma, durus = d["calisma_dk"].sum(), d["durus_dk"].sum()
    net_saat = (calisma - durus) / 60
    return {
        "ham": ham, "test": test,
        "fire": (ham - test) / ham if ham else None,
        "kg_saat": test / net_saat if net_saat > 0 else None,
        "durus": durus / calisma if calisma else None,
        "gun": d["tarih"].nunique(),
    }


# --------------------------------------------------------------------- agentlar
def pres_ajani(gunluk, bugun):
    r = AjanRaporu("pres", "Pres Şefi", "Pres Holü", "👷", "sayfa_pres_uretim.py",
                   kpi_ad="Son gün fire")
    if gunluk is None or gunluk.empty:
        return r
    d = gunluk[gunluk["hammadde"].fillna(0) > 0]
    son = d["tarih"].max()
    r.veri_tarihi = _gun(son)
    gun = _pres_toplam(d[d["tarih"] == son])
    onceki = _pres_toplam(d[(d["tarih"] < son) & (d["tarih"] >= son - pd.Timedelta(days=30))])
    r.kpi_deger = _yuzde(gun["fire"])
    r.kpi_not = f"30 gün ort. {_yuzde(onceki['fire'])} · {_s(gun['test'])} kg testere"

    for pres, p in d.groupby("pres"):
        p_son = p["tarih"].max()
        g = _pres_toplam(p[p["tarih"] == p_son])
        o = _pres_toplam(p[(p["tarih"] < p_son) & (p["tarih"] >= p_son - pd.Timedelta(days=30))])
        yas = (bugun - p_son).days
        if yas > BAYAT_GUN:
            r.ekle("dikkat", f'{pres} pres: son kayıt {_gun(p_son)}, {yas} gündür veri yok.')
            continue
        durum, sapma = degerlendir("pres_fire", g["fire"], o["fire"])
        r.ekle(durum, f'{pres} fire {_yuzde(g["fire"])} ({_gun(p_son)}), 30 gün ort. '
                      f'{_yuzde(o["fire"])} → {sapma}.')
        durum, sapma = degerlendir("pres_kg_saat", g["kg_saat"], o["kg_saat"])
        r.ekle(durum, f'{pres} hız {_s(g["kg_saat"])} kg/saat, 30 gün ort. '
                      f'{_s(o["kg_saat"])} → {sapma}.')
        durum, sapma = degerlendir("pres_durus", g["durus"], o["durus"])
        if durum != "normal":
            gunluk_son = p[p["tarih"] == p_son]
            sebep = {k: gunluk_son[k].sum() for k in raporlar.DURUS_SUTUN if k in gunluk_son}
            en = max(sebep, key=sebep.get) if sebep else None
            ek = f" En büyük kalem: {en} {_s(sebep[en])} dk." if en and sebep[en] else ""
            r.ekle(durum, f'{pres} duruş payı {_yuzde(g["durus"])}, 30 gün ort. '
                          f'{_yuzde(o["durus"])} → {sapma}.{ek}')
    return r


def fire_ajani(fire, bugun):
    r = AjanRaporu("fire", "Kalite / Fire", "Kalite Ofisi", "🔍", "sayfa_fire.py",
                   kpi_ad="Son gün toplam fire")
    if fire is None or fire.empty:
        return r
    t = fire[fire["kayitli"] & (fire["net"] > 0)] if "kayitli" in fire else fire[fire["net"] > 0]
    if t.empty:
        return r
    son = t["tarih"].max()
    r.veri_tarihi = _gun(son)
    gun = raporlar.fire_ozet(t[t["tarih"] == son])
    onceki = raporlar.fire_ozet(t[(t["tarih"] < son) & (t["tarih"] >= son - pd.Timedelta(days=30))])
    hafta = raporlar.fire_ozet(t[t["tarih"] > son - pd.Timedelta(days=7)])
    r.kpi_deger = _yuzde(gun["toplam_fire"])
    r.kpi_not = f"30 gün ort. {_yuzde(onceki['toplam_fire'])} · net {_s(gun['net'])} kg"

    yas = (bugun - son).days
    if yas > BAYAT_GUN:
        r.ekle("dikkat", f"Son fire kaydı {_gun(son)}, {yas} gündür giriş yok.")
    durum, sapma = degerlendir("toplam_fire", gun["toplam_fire"], onceki["toplam_fire"])
    r.ekle(durum, f"Toplam fire {_yuzde(gun['toplam_fire'])} ({_gun(son)}), 30 gün ort. "
                  f"{_yuzde(onceki['toplam_fire'])} → {sapma}.")
    durum, sapma = degerlendir("fire_7gun", hafta["toplam_fire"], onceki["toplam_fire"])
    r.ekle(durum, f"Son 7 gün {_yuzde(hafta['toplam_fire'])} ({int(hafta['gun'])} gün) → {sapma}.")
    r.ekle("normal", f"Kırılım: pres {_yuzde(gun['pres_fire'])}, pres sonrası "
                     f"{_yuzde(gun['ps_fire'])}, fabrika (araiş) {_yuzde(gun['fabrika_fire'])}.")
    if onceki["ps_hurda"] == 0 and onceki["gun"] > 5:
        r.ekle("dikkat", "Son 30 günde pres sonrası hurda (hurda+iade+stok) hiç girilmemiş; "
                         "toplam fire yalnız pres firesini gösteriyor.")
    return r


def _aylik_seri(tablo, kaynak, olcu):
    s = tablo[(tablo["kaynak"] == kaynak) & (tablo["olcu"] == olcu)]
    return s.groupby("tarih")["deger"].sum().sort_index()


def planlama_ajani(aylik):
    r = AjanRaporu("planlama", "Planlama", "Planlama Masası", "📅", "sayfa_pres_aylik.py",
                   kpi_ad="Son ay pres üretimi")
    if aylik is None or aylik.empty:
        return r
    kg = _aylik_seri(aylik, "Toplam", "kg/ay")
    hiz = _aylik_seri(aylik, "Toplam", "kg/saat")
    if kg.empty:
        return r
    son = kg.index.max()
    r.veri_tarihi = _ay(son)
    onceki = kg[kg.index < son].tail(3)
    r.kpi_deger = f"{_s(kg[son] / 1000, 1)} ton"
    r.kpi_not = f"{_ay(son)} · önceki 3 ay ort. {_s(onceki.mean() / 1000, 1)} ton"
    durum, sapma = degerlendir("aylik_kg", kg[son], onceki.mean() if len(onceki) else None)
    r.ekle(durum, f"{_ay(son)} üretim {_s(kg[son])} kg, önceki 3 ay ort. "
                  f"{_s(onceki.mean())} kg → {sapma}.")
    gecen_yil = son - pd.DateOffset(years=1)
    if gecen_yil in kg.index:
        durum, sapma = degerlendir("aylik_kg", kg[son], kg[gecen_yil])
        r.ekle(durum, f"Geçen yılın aynı ayı {_s(kg[gecen_yil])} kg → {sapma}.")
    if son in hiz.index:
        h_onceki = hiz[hiz.index < son].tail(3)
        durum, sapma = degerlendir("aylik_kg_saat", hiz[son], h_onceki.mean() if len(h_onceki) else None)
        r.ekle(durum, f"Verim {_s(hiz[son])} kg/saat, önceki 3 ay ort. {_s(h_onceki.mean())} → {sapma}.")
    for pres in ('6"', '8"'):
        p = _aylik_seri(aylik, pres, "kg/ay")
        if son in p.index and kg[son]:
            r.ekle("normal", f"{pres} payı %{_s(p[son] / kg[son] * 100)} ({_s(p[son])} kg).")
    return r


def enerji_ajani(enerji):
    r = AjanRaporu("enerji", "Enerji Sorumlusu", "Enerji Odası", "⚡", "sayfa_enerji.py",
                   kpi_ad="Son ay pres enerjisi")
    if enerji is None or enerji.empty:
        return r
    e = enerji.sort_values("tarih")
    son = e["tarih"].max()
    r.veri_tarihi = _ay(son)
    s = raporlar.enerji_ozet(e[e["tarih"] == son])
    o = raporlar.enerji_ozet(e[e["tarih"] < son].tail(3))
    r.kpi_deger = f"{_s(s['pres_enerji_usd_ton'], 1)} $/ton"
    r.kpi_not = f"{_ay(son)} · önceki 3 ay {_s(o['pres_enerji_usd_ton'], 1)} $/ton"
    kalemler = [
        ("hat_kwh_ton", "Pres hattı elektriği", "kWh/ton", 0),
        ("pres_kwh_ton", "Pres elektriği", "kWh/ton", 0),
        ("pres_gaz_ton", "Pres + termik doğalgaz", "m³/ton", 1),
        ("pres_enerji_usd_ton", "Pres enerji maliyeti", "$/ton", 1),
        ("boya_kwh_ton", "Boyahane elektriği", "kWh/ton", 0),
        ("boya_enerji_usd_ton", "Boyahane enerji maliyeti", "$/ton", 1),
    ]
    supheli = (s.get("hat_kwh_ton") or 0) > SUPHELI["hat_kwh_ton"]
    for anahtar, ad, birim, ondalik in kalemler:
        if s.get(anahtar) is None or (supheli and anahtar == "hat_kwh_ton"):
            continue
        durum, sapma = degerlendir("enerji_ton", s[anahtar], o.get(anahtar))
        r.ekle(durum, f"{ad} {_s(s[anahtar], ondalik)} {birim}, önceki 3 ay "
                      f"{_s(o.get(anahtar), ondalik)} → {sapma}.")
    if supheli:
        r.bulgular.insert(0, Bulgu("alarm", f"Hat elektriği {_s(s['hat_kwh_ton'])} kWh/ton (önceki 3 ay "
                          f"{_s(o.get('hat_kwh_ton'))}): fiziksel olarak yüksek, ana pano / kompresör "
                          "okumasını ya da üretim tonajını kontrol edin."))
    return r


def tozboya_ajani(tozboya):
    r = AjanRaporu("tozboya", "Boyahane Şefi", "Boyahane", "🎨", "sayfa_tozboya.py",
                   kpi_ad="Son ay boyanan")
    if tozboya is None or tozboya.empty:
        return r
    kg = _aylik_seri(tozboya, "Toz Boya Toplam", "kg/ay")
    hiz = _aylik_seri(tozboya, "Toz Boya Toplam", "kg/saat")
    if kg.empty:
        return r
    son = kg.index.max()
    r.veri_tarihi = _ay(son)
    onceki = kg[kg.index < son].tail(3)
    r.kpi_deger = f"{_s(kg[son] / 1000, 1)} ton"
    r.kpi_not = f"{_ay(son)} · önceki 3 ay ort. {_s(onceki.mean() / 1000, 1)} ton"
    durum, sapma = degerlendir("boya_kg", kg[son], onceki.mean() if len(onceki) else None)
    r.ekle(durum, f"{_ay(son)} boyanan {_s(kg[son])} kg, önceki 3 ay ort. {_s(onceki.mean())} kg → {sapma}.")
    if son in hiz.index:
        h_onceki = hiz[hiz.index < son].tail(3)
        ort = h_onceki.mean() if len(h_onceki) else None
        durum, sapma = degerlendir("boya_kg_saat", hiz[son], ort)
        r.ekle(durum, f"Hat verimi {_s(hiz[son])} kg/saat, önceki 3 ay ort. {_s(ort)} → {sapma}.")
    # Bilinen veri sorunu: bazı aylarda kg/saat ~3 kat yüksek girilmiş
    ort_hiz = hiz.median()
    supheli = hiz[hiz > ort_hiz * SUPHELI["kg_saat_kat"]]
    if len(supheli):
        aylar = ", ".join(_ay(t) for t in supheli.index)
        r.ekle("dikkat", f"kg/saat şüpheli yüksek ({aylar}; medyan {_s(ort_hiz)}): Excel'de saat "
                         "girişini kontrol edin.")
    return r


def ofis(tablolar, bugun=None):
    """Bütün agentları çalıştırır. tablolar: {rapor anahtarı: DataFrame ya da None}."""
    bugun = pd.Timestamp(bugun or pd.Timestamp.now(tz="Europe/Istanbul").date()).normalize()
    return [
        pres_ajani(tablolar.get("pres_rapor_gunluk"), bugun),
        fire_ajani(tablolar.get("fire"), bugun),
        planlama_ajani(tablolar.get("uretim_aylik")),
        enerji_ajani(tablolar.get("enerji")),
        tozboya_ajani(tablolar.get("tozboya_aylik")),
    ]


def gunluk_ozet(raporlar_, baslik="Sanal ofis günlük özeti"):
    """Agent raporlarını düz metin özete çevirir (mesaj / e-posta için)."""
    isaret = {"alarm": "🔴", "dikkat": "🟡", "normal": "🟢", VERI_YOK: "⚪"}
    satir = [baslik]
    for r in raporlar_:
        satir.append(f"\n{isaret[r.durum]} {r.oda} ({r.ad}) · {r.kpi_ad}: {r.kpi_deger} · "
                     f"veri {r.veri_tarihi or '–'}")
        for b in r.bulgular:
            if b.durum != "normal":
                satir.append(f"   {isaret[b.durum]} {b.metin}")
    return "\n".join(satir)
