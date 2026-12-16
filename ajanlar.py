"""Sanal ofis: bölüm agentları.

Her agent kendi raporunun son kaydını (gün ya da ay) önceki dönemle kıyaslar
ve sapmaları sayısal bulgu olarak döner. Kurallar deterministiktir: eşikler
aşağıdaki ESIK tablosunda, kıyas dönemi günlük raporlarda önceki 30 gün,
aylık raporlarda önceki 3 ay ortalamasıdır (oranlar dönem toplamından).

Bu modül Streamlit'e bağlı değildir; tablolar dışarıdan verilir. Böylece
ileride aynı agentlar zamanlanmış bir görevden de çalıştırılabilir
(ör. günlük özetin mesaj olarak gönderilmesi: `gunluk_ozet`).
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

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
    "boya_g_m2":     {"dikkat": 10, "alarm": 25, "tur": "%", "yon": +1},
    "ay_tahmini":    {"dikkat": 5, "alarm": 15, "tur": "%", "yon": -1},
    "yillik_kg":     {"dikkat": 5, "alarm": 15, "tur": "%", "yon": -1},   # yılbaşından bugüne, geçen yıl aynı dönem
    "devamsizlik":   {"dikkat": 2.0, "alarm": 4.0, "tur": "puan", "yon": +1},
}
KADRO_DOLULUK = {"dikkat": 0.90, "alarm": 0.80}
# Puantaj (Aralık 2026+): ay içi D (devamsızlık) oranı = D kişi-gün ÷ girilmiş kişi-gün
PUANTAJ_D_ORAN = {"dikkat": 0.02, "alarm": 0.04}
PUANTAJ_EKSIK_GUN = 2         # birimin girişi bu kadar iş günü geride kalırsa "dikkat"   # norm kadro doluluğu bunun altına inerse
# Mutlak sınırlar
PRES_FIRE_UST = 0.22          # günlük pres firesi bunu geçerse alarm
PRES_BAYAT_GUN = 2            # pres bu kadar gün kayıtsızsa uyarı
KALIP_MIN_KG = 500            # kalıp sıralamasında en az brüt kg (son 30 gün)
# Planlama: aylık pres üretim hedefi (ton, testere). None: hedef yok,
# tahmin önceki 3 ayın ortalamasıyla kıyaslanır.
PLAN_HEDEF_TON = None
# Fiziksel olarak inanılmaz değerler: veri girişi hatası şüphesi
SUPHELI = {"hat_kwh_ton": 650, "kg_saat_kat": 2.5, "enerji_kat": 1.8}
# Günlük raporda bu kadar günden eski son kayıt "dikkat" (Pazar + bayram payı)
BAYAT_GUN = 3
# Teknik Ofis (kalıphane değerlendirmesi): kalıp kayıtları, son TEKNIK_GUN gün
TEKNIK_GUN = 90
KALIP_FIRE = {"dikkat": 0.35, "alarm": 0.50}       # kalıp fire oranı (brüt ≥ KALIP_MIN_KG)
KALIP_HIZ_DUSUS = 0.25        # kalıbın kg/saat'i önceki 12 ayın kendi değerinden bu kadar düşükse
KALIP_TASHIH_KAYIT = 3        # dönemde bu kadar kusur notu (açıklama) → tashih adayı
YENI_KALIP_GECIKME_ALARM = 3  # termini bu kadar gün geçen bitmemiş kalıp alarm
YENI_KALIP_MIN_KG = 200       # ilk basış firesi için en az brüt kg
YENI_KALIP_COK_TEST = 3       # bu kadar ve üstü test: zor devreye giren kalıp
KALIP_KUSUR = re.compile(r"BOZUK|BOZUL|ÇİZGİ|ÇIZGI|GÖNYE|ÖLÇÜ|BOMBE|DAMAR|DALGA|ÇATLAK|YIRTIL|FİGÜR|ÇEKME|KULAK|"
                         r"BASIYOR|KAMBUR|EĞRİ", re.I)

# Billet stoğu (BİLLET TABLOSU, sabah sayımı)
BILLET_MIN_TON = 15           # toplam stok bunun altına inerse alarm (~3 günlük)
BILLET_MIN_GUN = 3            # pres başına stok gün karşılığı bunun altındaysa alarm
BILLET_BAYAT_GUN = 3          # son sayım bu kadar günden eskiyse dikkat
ILK_OK_DIKKAT = 0.70          # tedarikçi ilk seferde OK oranı bunun altındaysa (≥3 kalıp) dikkat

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
    gorev: str = ""           # agent'ın düzenli görevi
    gorev_sonuc: str = ""     # görevin kısa sonucu (ofiste konuşma balonu)
    bulgular: list = field(default_factory=list)
    ek: list = field(default_factory=list)      # ek KPI satırları: {"ad", "deger", "not"}
    yillik: list = field(default_factory=list)  # masadaki yıllık grafik: {"yil", "ton", "bu"}
    olcu: dict = field(default_factory=dict)    # müdür raporu için ham ölçüler (kg, m², ton)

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
    """Görev: her gün 18:45 senkronundan sonra son günün özeti. Fire %22'yi
    geçerse alarm, bir pres 2 gün kayıtsız kalırsa uyarı."""
    r = AjanRaporu("pres", "Pres Şefi", "Pres Holü", "👷", "sayfa_pres_uretim.py",
                   kpi_ad="Son gün fire", gorev="Günlük pres özeti (18:45)")
    if gunluk is None or gunluk.empty:
        return r
    d = gunluk[gunluk["hammadde"].fillna(0) > 0]
    son = d["tarih"].max()
    r.veri_tarihi = _gun(son)
    gun = _pres_toplam(d[d["tarih"] == son])
    onceki = _pres_toplam(d[(d["tarih"] < son) & (d["tarih"] >= son - pd.Timedelta(days=30))])
    r.kpi_deger = _yuzde(gun["fire"])
    r.kpi_not = f"30 gün ort. {_yuzde(onceki['fire'])} · {_s(gun['test'])} kg testere"
    r.olcu.update(ham_kg=gun["ham"], fire=gun["fire"], fire_ort=onceki["fire"])
    gs = d[d["tarih"] == son]
    durus = gs["durus_dk"].sum()
    r.ekle("normal", f"{_gun(son)} özeti: hammadde {_s(gun['ham'])} kg, testere {_s(gun['test'])} kg, "
                     f"fire {_yuzde(gun['fire'])}, {_s(gun['kg_saat'])} kg/saat, duruş {_s(durus)} dk "
                     f"({', '.join(sorted(gs['pres'].astype(str)))}).")
    r.gorev_sonuc = (f"{_gun(son)[:5]}: {_s(gun['test'] / 1000, 1)} ton testere, fire {_yuzde(gun['fire'])}, "
                     f"{_s(gun['kg_saat'])} kg/saat")

    r.olcu["fire_fazla_kg"] = 0.0
    for pres, p in d.groupby("pres"):
        p_son = p["tarih"].max()
        g = _pres_toplam(p[p["tarih"] == p_son])
        o = _pres_toplam(p[(p["tarih"] < p_son) & (p["tarih"] >= p_son - pd.Timedelta(days=30))])
        # Kayıtsız iş günü: son kayıttan sonra bugüne kadar (bugün hariç, Pazar hariç)
        yas = _is_gunu(p_son + pd.Timedelta(days=1), bugun - pd.Timedelta(days=1)) if bugun > p_son else 0
        if yas >= PRES_BAYAT_GUN:
            r.ekle("dikkat", f'{pres} pres {yas} iş günüdür kayıtsız (son kayıt {_gun(p_son)}).')
            continue
        if g["fire"] is not None and o["fire"] is not None and g["ham"]:
            r.olcu["fire_fazla_kg"] += g["ham"] * max(g["fire"] - o["fire"], 0)   # pres bazında ortalama üstü fire
        if g["fire"] is not None and g["fire"] > PRES_FIRE_UST:
            r.ekle("alarm", f'{pres} fire {_yuzde(g["fire"])} ({_gun(p_son)}): %{_s(PRES_FIRE_UST * 100)} '
                            f'sınırının üstünde, 30 gün ort. {_yuzde(o["fire"])}.')
        else:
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


def kalip_fire_ilk3(baskilar, gun=30):
    """Son `gun` günde fireyi en çok artıran kalıplar: kalıbın fire kg'ı ile
    dönem ortalama oranında olması gereken fire arasındaki fark (kg)."""
    if baskilar is None or baskilar.empty:
        return None, []
    b = baskilar[baskilar["kalip"].notna() & (baskilar["brut_kg"] > 0)]
    if b.empty:
        return None, []
    son = b["tarih"].max()
    b = b[b["tarih"] > son - pd.Timedelta(days=gun)]
    oran = b["fire_kg"].sum() / b["brut_kg"].sum()
    k = b.groupby("kalip").agg(brut=("brut_kg", "sum"), fire=("fire_kg", "sum")).reset_index()
    k = k[k["brut"] >= KALIP_MIN_KG]
    k["oran"] = k["fire"] / k["brut"]
    k["fazla"] = k["fire"] - k["brut"] * oran
    return (son, oran), k[k["fazla"] > 0].nlargest(3, "fazla").to_dict("records")


def kalip_degerlendirme(baskilar, gun=TEKNIK_GUN):
    """Kalıp bazında son `gun` gün: brüt, fire oranı, kg/saat (net/süre), kullanım
    günü, son kullanım, kusur notları; önceki 12 ayın kg/saat'i ve önceki dönemin
    fire oranı (kronik fire → revizyon adayı)."""
    if baskilar is None or baskilar.empty:
        return None
    b = baskilar[baskilar["kalip"].notna() & (baskilar["brut_kg"] > 0)].copy()
    if b.empty:
        return None
    son = b["tarih"].max()
    bas = son - pd.Timedelta(days=gun)
    b["kusur"] = b["aciklama"].astype("string").str.upper().str.contains(KALIP_KUSUR, na=False)

    def ozet(d):
        k = d.groupby("kalip").agg(brut=("brut_kg", "sum"), fire=("fire_kg", "sum"), net=("net_kg", "sum"),
                                   dk=("sure_dk", "sum"), gun=("gun", "nunique"), son=("tarih", "max"),
                                   kusur=("kusur", "sum"))
        k["oran"] = k["fire"] / k["brut"]
        k["kg_saat"] = (k["net"] / (k["dk"] / 60)).where(k["dk"] > 0)
        return k
    simdi = ozet(b[b["tarih"] > bas])
    once = ozet(b[(b["tarih"] <= bas) & (b["tarih"] > bas - pd.Timedelta(days=365))])
    onceki_donem = ozet(b[(b["tarih"] <= bas) & (b["tarih"] > bas - pd.Timedelta(days=gun))])
    simdi["kg_saat_once"] = once["kg_saat"].where(once["brut"] >= KALIP_MIN_KG).reindex(simdi.index)
    simdi["oran_once"] = onceki_donem["oran"].where(onceki_donem["brut"] >= KALIP_MIN_KG).reindex(simdi.index)
    tum_son = b.groupby("kalip")["tarih"].max()
    return {"son": son, "gun": gun, "kalip": simdi, "genel_oran": simdi["fire"].sum() / simdi["brut"].sum(),
            "atil": int((tum_son < son - pd.Timedelta(days=180)).sum()), "toplam_kalip": len(tum_son)}


TESTLER = ["test1", "test2", "test3", "test4", "test5", "test6"]


def yeni_kalip_analizi(yk, baskilar, bugun):
    """YENİ KALIP RAPORU: durum, gecikme, test sayısı, işlem → ilk test süresi ve
    kalıp kayıtlarından ilk basış (ilk testten bugüne) fire ve kg/saat."""
    if yk is None or yk.empty:
        return None
    d = yk.copy()
    d["ilk_test"] = d[TESTLER].min(axis=1)
    d["test_sayisi"] = d[TESTLER].notna().sum(axis=1)
    d["sure_gun"] = (d["ilk_test"] - d["islem_tarihi"]).dt.days
    d["gecikme"] = (bugun - d["termin"]).dt.days.where((d["durum"] != "HAZIR") & d["termin"].notna())
    d["fire_oran"] = d["kg_saat"] = d["brut"] = float("nan")
    if baskilar is not None and not baskilar.empty:
        b = baskilar[baskilar["kalip"].notna() & (baskilar["brut_kg"] > 0)]
        for i, s in d[d["ilk_test"].notna() & d["kalip"].notna()].iterrows():
            k = b[(b["kalip"] == s["kalip"]) & (b["tarih"] >= s["ilk_test"])]
            if k.empty:
                continue
            d.at[i, "brut"] = k["brut_kg"].sum()
            d.at[i, "fire_oran"] = k["fire_kg"].sum() / k["brut_kg"].sum()
            dk = k["sure_dk"].sum()
            d.at[i, "kg_saat"] = k["net_kg"].sum() / (dk / 60) if dk > 0 else float("nan")
    return d


def _yeni_kalip_bulgulari(r, d, bugun):
    say = d["durum"].value_counts()
    gec = d[d["gecikme"] > 0].sort_values("gecikme", ascending=False)
    testte = d[d["durum"] == "TEST"]
    nok = d[d["numune"] == "NOK"]
    ilk = d[(d["brut"] >= YENI_KALIP_MIN_KG) & (d["fire_oran"] >= KALIP_FIRE["dikkat"])].sort_values(
        "fire_oran", ascending=False)
    r.ek.append({"ad": "Yeni kalıplar (Yeni Kalıp Raporu)",
                 "deger": f"{int(say.get('HAZIR', 0))} hazır · {int(say.get('TEST', 0))} test · "
                          f"{int(say.get('BİTMEDİ', 0))} bitmedi",
                 "not": f"{len(gec)} termini geçen, {len(nok)} NOK numune, toplam {len(d)} kalıp"})
    if len(gec):
        r.ekle("alarm" if gec["gecikme"].max() >= YENI_KALIP_GECIKME_ALARM else "dikkat",
               f"Termini geçen yeni kalıp ({len(gec)}): " + ", ".join(
                   f"{s['kalip_kodu']} ({s['firma']}, termin {s['termin']:%d.%m}, {int(s['gecikme'])} gün)"
                   for _, s in gec.iterrows()) + ".")
    if len(nok):
        r.ekle("dikkat", "Numune NOK: " + ", ".join(
            f"{s['kalip_kodu']} ({s['firma']}, {s['musteri']}, {int(s['test_sayisi'])} test)"
            for _, s in nok.iterrows()) + ".")
    bekleyen = testte[testte["numune"] != "NOK"]
    if len(bekleyen):
        r.ekle("dikkat", f"Test aşamasında, numune onayı bekleyen ({len(bekleyen)}): " + ", ".join(
            f"{s['kalip_kodu']} ({s['firma']}, ilk test {s['ilk_test']:%d.%m})" if pd.notna(s["ilk_test"])
            else f"{s['kalip_kodu']} ({s['firma']}, test yok)" for _, s in bekleyen.iterrows()) + ".")
    for _, s in ilk.head(4).iterrows():
        neden = str(s["neden"]).replace("İ", "i").replace("I", "ı").lower()
        not_ = "" if s["neden"] == "YENİ KALIP" else "; kayıtlarda asıl kalıpla aynı numara"
        r.ekle("alarm" if s["fire_oran"] >= KALIP_FIRE["alarm"] else "dikkat",
               f"{s['kalip_kodu']} ({neden}, {s['firma']}{not_}) ilk basışta yüksek fire: "
               f"%{_s(s['fire_oran'] * 100)} ({_s(s['brut'])} kg brüt, {_s(s['kg_saat'])} kg/saat), "
               f"{int(s['test_sayisi'])} test, ilk test {s['ilk_test']:%d.%m.%Y}.")
    tt = d[d["test_sayisi"] > 0]
    if len(tt):
        ok = (tt["test_sayisi"] == 1) & (tt["numune"] == "OK")
        firma = {ad: (int(ok[g.index].sum()), len(g)) for ad, g in tt.dropna(subset=["firma"]).groupby("firma")}
        r.olcu["ilk_ok"] = {"toplam": (int(ok.sum()), len(tt)), "firma": firma,
                            "ort_test": tt["test_sayisi"].mean()}
        oran = lambda a, n: f"{a}/{n} = %{_s(a / n * 100)}"
        r.ekle("normal", f"İlk seferde OK {oran(int(ok.sum()), len(tt))}, ort. {_s(tt['test_sayisi'].mean(), 2)} "
                         "test/kalıp. Tedarikçi: " + "; ".join(
                             f"{ad} {oran(a, n)}" for ad, (a, n) in sorted(firma.items(), key=lambda x: -x[1][1])) + ".")
        zayif = [f"{ad} {oran(a, n)}" for ad, (a, n) in firma.items() if n >= 3 and a / n < ILK_OK_DIKKAT]
        if zayif:
            r.ekle("dikkat", "İlk seferde OK oranı düşük tedarikçi: " + ", ".join(zayif) + ".")
    zor = d[d["test_sayisi"] >= YENI_KALIP_COK_TEST].sort_values("test_sayisi", ascending=False)
    if len(zor):
        r.ekle("normal", f"Zor devreye giren (≥{YENI_KALIP_COK_TEST} test): " + ", ".join(
            f"{s['kalip_kodu']} ({int(s['test_sayisi'])} test, {s['firma']})" for _, s in zor.iterrows()) + ".")
    sure = d["sure_gun"].dropna()
    if len(sure):
        f = d.dropna(subset=["firma"]).groupby("firma")
        firma = []
        for ad, g in sorted(f, key=lambda x: -len(x[1])):
            bb = g["brut"].where(g["brut"] >= YENI_KALIP_MIN_KG)
            fire = (g["fire_oran"] * bb).sum() / bb.sum() if bb.sum() > 0 else None
            sg = g["sure_gun"].dropna()
            firma.append(f"{ad} {len(g)} kalıp, {_s(sg.median()) if len(sg) else '–'} gün, "
                         f"ort. {_s(g.loc[g['test_sayisi'] > 0, 'test_sayisi'].mean(), 1)} test"
                         + (f", ilk basış fire %{_s(fire * 100)}" if fire is not None else ""))
        r.ekle("normal", f"Devreye girme (teknik ofis işlemi → ilk test) medyan {_s(sure.median())} gün. "
                         "Tedarikçi: " + "; ".join(firma) + ".")
    return f"yeni kalıp: {len(gec)} gecikmiş, {len(testte)} testte"


def teknik_ajani(baskilar, yeni_kalip=None, bugun=None):
    """Görev: kalıphane değerlendirmesi. Yüksek fireli ve hızı düşen kalıpları sıralar,
    tashih (kusur notu tekrarı) ve revizyon (iki dönemdir yüksek fire) adaylarını çıkarır."""
    r = AjanRaporu("teknik", "Teknik Ofis / Kalıphane Şefi", "Teknik Ofis / Kalıphane", "📐", "sayfa_kalip.py",
                   kpi_ad=f"Sorunlu kalıp (son {TEKNIK_GUN} gün)",
                   gorev="Kalıphane + yeni kalıp değerlendirmesi")
    bugun = pd.Timestamp(bugun or pd.Timestamp.now(tz="Europe/Istanbul").date()).normalize()
    yk = yeni_kalip_analizi(yeni_kalip, baskilar, bugun)
    yk_sonuc = _yeni_kalip_bulgulari(r, yk, bugun) if yk is not None else ""
    d = kalip_degerlendirme(baskilar)
    if not d:
        r.gorev_sonuc = yk_sonuc
        return r
    k, oran = d["kalip"], d["genel_oran"]
    r.veri_tarihi = _gun(d["son"])
    yeterli = k["brut"] >= KALIP_MIN_KG
    yuksek = yeterli & (k["oran"] >= KALIP_FIRE["dikkat"])
    hiz = yeterli & k["kg_saat_once"].notna() & (k["kg_saat"] < k["kg_saat_once"] * (1 - KALIP_HIZ_DUSUS))
    tashih = k["kusur"] >= KALIP_TASHIH_KAYIT
    revizyon = yuksek & (k["oran_once"] >= KALIP_FIRE["dikkat"])
    sorunlu = k[yuksek | hiz | tashih].copy()
    sorunlu["fazla"] = sorunlu["fire"] - sorunlu["brut"] * oran
    sorunlu = sorunlu.sort_values("fazla", ascending=False)
    r.kpi_deger = f"{len(sorunlu)} kalıp"
    r.kpi_not = f"{len(k)} aktif kalıp · dönem firesi %{_s(oran * 100, 1)}"
    r.ek.append({"ad": "Tashih / revizyon adayı", "deger": f"{int(tashih.sum())} / {int(revizyon.sum())}",
                 "not": f"{d['atil']} kalıp 6 aydır basılmadı (toplam {d['toplam_kalip']})"})
    for kod, s in sorunlu.head(6).iterrows():
        neden = []
        if revizyon.get(kod):
            neden.append(f"revizyon adayı (önceki {TEKNIK_GUN} gün de %{_s(s['oran_once'] * 100)})")
        elif tashih.get(kod):
            neden.append(f"tashih adayı ({int(s['kusur'])} kusur notu)")
        if hiz.get(kod):
            neden.append(f"hız düşüşü ({_s(s['kg_saat_once'])} → {_s(s['kg_saat'])} kg/saat)")
        durum = ("alarm" if revizyon.get(kod) or (s["oran"] >= KALIP_FIRE["alarm"] and s["brut"] >= 2 * KALIP_MIN_KG)
                 else "dikkat")
        r.ekle(durum, f"Kalıp {kod}: fire %{_s(s['oran'] * 100)} ({_s(s['fire'])} / {_s(s['brut'])} kg brüt), "
                      f"{_s(s['kg_saat'])} kg/saat, {int(s['gun'])} gün basıldı, son {_gun(s['son'])}"
                      + (" → " + "; ".join(neden) if neden else "") + ".")
    if len(sorunlu) > 6:
        r.ekle("dikkat", f"{len(sorunlu) - 6} sorunlu kalıp daha: "
                         + ", ".join(str(x) for x in sorunlu.index[6:16]) + ".")
    if tashih.any():
        r.ekle("dikkat", "Tashih adayları (kusur notu tekrarı): " + ", ".join(
            f"{x} ({int(k.at[x, 'kusur'])})" for x in k[tashih].sort_values("kusur", ascending=False).index[:8]) + ".")
    en_cok = k.sort_values("brut", ascending=False).head(3)
    r.ekle("normal", "En çok basılan kalıplar: " + ", ".join(
        f"{x} ({_s(v['brut'] / 1000, 1)} ton, {int(v['gun'])} gün, fire %{_s(v['oran'] * 100)})"
        for x, v in en_cok.iterrows()) + ".")
    if not len(sorunlu):
        r.ekle("normal", f"Son {TEKNIK_GUN} günde sorunlu kalıp yok.")
    r.gorev_sonuc = (f"{len(sorunlu)} sorunlu kalıp, {int(revizyon.sum())} revizyon / {int(tashih.sum())} tashih adayı"
                     + (f"; ilk: {', '.join(str(x) for x in sorunlu.index[:3])}" if len(sorunlu) else "")
                     + (f"; {yk_sonuc}" if yk_sonuc else ""))
    r.ek.sort(key=lambda e: e["ad"].startswith("Yeni"))
    return r


def fire_ajani(fire, bugun, baskilar=None):
    """Görev: hurda/iade girilmemişse "veri eksik" der; fireyi en çok artıran
    ilk 3 kalıbı listeler."""
    r = AjanRaporu("fire", "Kalite Sorumlusu", "Kalite", "🔍", "sayfa_fire.py",
                   kpi_ad="Son gün toplam fire", gorev="Veri kontrolü + kalıp fire sıralaması")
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
    eksik = [ad for ad, k in (("hurda", "ps_tartim"), ("iade", "iade"), ("stok", "stok")) if not gun[k]]
    if eksik:
        r.ekle("dikkat", f"Veri eksik: {_gun(son)} için pres sonrası {', '.join(eksik)} girilmemiş; "
                         "toplam fire yalnız pres firesini gösteriyor.")
    durum, sapma = degerlendir("toplam_fire", gun["toplam_fire"], onceki["toplam_fire"])
    r.ekle(durum, f"Toplam fire {_yuzde(gun['toplam_fire'])} ({_gun(son)}), 30 gün ort. "
                  f"{_yuzde(onceki['toplam_fire'])} → {sapma}.")
    durum, sapma = degerlendir("fire_7gun", hafta["toplam_fire"], onceki["toplam_fire"])
    r.ekle(durum, f"Son 7 gün {_yuzde(hafta['toplam_fire'])} ({int(hafta['gun'])} gün) → {sapma}.")
    r.ekle("normal", f"Kırılım: pres {_yuzde(gun['pres_fire'])}, pres sonrası "
                     f"{_yuzde(gun['ps_fire'])}, fabrika (araiş) {_yuzde(gun['fabrika_fire'])}.")
    if onceki["ps_hurda"] == 0 and onceki["gun"] > 5:
        r.ekle("dikkat", f"Son 30 günün {int(onceki['gun'])} kayıtlı gününde pres sonrası hurda/iade/stok "
                         "hiç girilmemiş.")
    donem, ilk3 = kalip_fire_ilk3(baskilar)
    if ilk3:
        liste = "; ".join(f"{int(k['kalip'])}: {_yuzde(k['oran'])} (+{_s(k['fazla'])} kg)" for k in ilk3)
        r.ekle("dikkat" if ilk3[0]["oran"] > PRES_FIRE_UST else "normal",
               f"Fireyi en çok artıran kalıplar (son 30 gün, ort. {_yuzde(donem[1])}, "
               f"veri {_gun(donem[0])}): {liste}.")
        r.gorev_sonuc = "İlk 3 kalıp: " + ", ".join(f"{int(k['kalip'])} {_yuzde(k['oran'], 0)}" for k in ilk3)
    if eksik:
        r.gorev_sonuc = f"Veri eksik: {', '.join(eksik)} girilmemiş! " + r.gorev_sonuc
    r.gorev_sonuc = r.gorev_sonuc or f"Toplam fire {_yuzde(gun['toplam_fire'])}"
    return r


def _aylik_seri(tablo, kaynak, olcu):
    s = tablo[(tablo["kaynak"] == kaynak) & (tablo["olcu"] == olcu)]
    return s.groupby("tarih")["deger"].sum().sort_index()


def _is_gunu(bas, bit):
    """Pazar hariç iş günü sayısı (bas..bit dahil)."""
    gunler = pd.date_range(bas, bit, freq="D")
    return int((gunler.dayofweek != 6).sum())


def ay_sonu_tahmini(gunluk):
    """Pres günlük raporundan içinde bulunulan ayın testere tonajı tahmini:
    ay başından son kayda kadar iş günü (Pazar hariç) başına ortalama × aydaki iş günü."""
    if gunluk is None or gunluk.empty:
        return None
    d = gunluk[gunluk["hammadde"].fillna(0) > 0]
    son = d["tarih"].max()
    ay_bas = son.replace(day=1)
    ay_son = ay_bas + pd.offsets.MonthEnd(0)
    simdiye = d.loc[d["tarih"] >= ay_bas, "testere"].sum()
    gecen, toplam = _is_gunu(ay_bas, son), _is_gunu(ay_bas, ay_son)
    return {"ay": ay_bas, "son": son, "simdiye": simdiye, "gecen": gecen, "toplam": toplam,
            "tahmin": simdiye / gecen * toplam if gecen else None}


def yillik_kiyas(kg):
    """Yılbaşından bugüne (kapanan aylar) her yılın aynı dönem toplamı ve yıl toplamı.
    kg: aylık toplam pres üretimi (index ayın ilk günü)."""
    if kg.empty:
        return None
    son = kg.index.max()
    satir = []
    for y in sorted(set(kg.index.year)):
        s = kg[kg.index.year == y]
        donem = s[s.index.month <= son.month]
        satir.append({"yil": y, "donem": donem.sum(), "donem_ay": len(donem),
                      "toplam": s.sum(), "ay_sayisi": len(s)})
    return {"yil": son.year, "ay": son.month, "satir": satir}


def _donem_adi(ay):
    return AY[0][:3] + "–" + AY[ay - 1][:3] if ay > 1 else AY[0]


def billet_durumu(billet, gunluk):
    """Son sayım: toplam / pres bazında kg, alaşım-sınıf kırılımı ve gün karşılığı
    (stok ÷ son 5 üretim gününün ort. biyet tüketimi, pres bazında)."""
    if billet is None or billet.empty:
        return None
    son = billet["tarih"].max()
    b = billet[billet["tarih"] == son]
    cap = b.groupby("cap")["kg"].sum()
    kirilim = (b.groupby(["cap", "alasim", "sinif"])["kg"].sum().reset_index()
               .sort_values(["cap", "kg"], ascending=[True, False]))
    gun = {}
    if gunluk is not None and not gunluk.empty:
        for pres in ('6"', '8"'):
            g = gunluk[(gunluk["pres"] == pres) & (gunluk["hammadde"].fillna(0) > 0)].sort_values("tarih").tail(5)
            if len(g) and cap.get(pres, 0) > 0:
                gun[pres] = cap[pres] / g["hammadde"].mean()
    ilk_k = b[b["alasim"].str.contains("6063") & b["sinif"].str.contains(r"^1(?!.*F25)", regex=True)].groupby("cap")["kg"].sum()
    return {"tarih": son, "toplam": cap.sum(), "cap": cap.to_dict(), "kirilim": kirilim, "gun": gun,
            "ilk_k_6063": ilk_k.to_dict()}


def _billet_bulgulari(r, bd, bugun):
    alti, sekiz = bd["cap"].get('6"', 0), bd["cap"].get('8"', 0)
    yas = (bugun - bd["tarih"]).days
    r.olcu["billet"] = bd
    r.ek.append({"ad": "Billet stoğu (sabah sayımı)", "deger": f"{_s(bd['toplam'] / 1000, 1)} ton",
                 "not": f'6" {_s(alti / 1000, 1)} t · 8" {_s(sekiz / 1000, 1)} t · {_gun(bd["tarih"])}'})
    if yas > BILLET_BAYAT_GUN:
        r.ekle("dikkat", f"Billet sayımı {yas} gündür girilmemiş (son {_gun(bd['tarih'])}).")
    kir = "; ".join(f"{x.alasim} {x.sinif} ({x.cap}) {_s(x.kg)} kg" for x in bd["kirilim"].itertuples() if x.kg > 0)
    gun = ", ".join(f"{p} ≈ {_s(g, 1)} gün" for p, g in bd["gun"].items())
    kritik = bd["toplam"] < BILLET_MIN_TON * 1000 or any(g < BILLET_MIN_GUN for g in bd["gun"].values())
    r.ekle("alarm" if kritik else "normal",
           f"Billet stoğu {_s(bd['toplam'] / 1000, 1)} ton ({_gun(bd['tarih'])})"
           + (f", yeter: {gun}" if gun else "") + f". Kırılım: {kir or '–'}.")
    if bd["ilk_k_6063"].get('6"', 0) <= 0:
        r.ekle("dikkat", '1. kalite 6063 billet 6" için stokta yok: 1.K isteyen siparişler basılamaz.')


def planlama_ajani(aylik, gunluk=None, billet=None, bugun=None):
    """Planlama + billet stoğu (Planlama / Satınalma masası)."""
    r = _planlama(aylik, gunluk)
    bd = billet_durumu(billet, gunluk)
    if bd:
        _billet_bulgulari(r, bd, pd.Timestamp(bugun or pd.Timestamp.now().normalize()).normalize())
    return r


def _planlama(aylik, gunluk=None):
    """Görev: ay içi gidişattan ay sonu tonaj tahmini, hedefle (yoksa önceki
    3 ay ortalamasıyla) farkı."""
    r = AjanRaporu("planlama", "Planlama", "Planlama Masası", "📅", "sayfa_pres_aylik.py",
                   kpi_ad="Ay sonu tahmini", gorev="Ay sonu tonaj tahmini")
    kg = _aylik_seri(aylik, "Toplam", "kg/ay") if aylik is not None and not aylik.empty else pd.Series(dtype=float)
    hiz = _aylik_seri(aylik, "Toplam", "kg/saat") if not kg.empty else pd.Series(dtype=float)
    t = ay_sonu_tahmini(gunluk)
    if t and t["tahmin"] is not None:
        r.veri_tarihi = _gun(t["son"])
        kapali = kg[kg.index < t["ay"]]
        ort3 = kapali.tail(3).mean() if len(kapali) else None
        hedef = PLAN_HEDEF_TON * 1000 if PLAN_HEDEF_TON else None
        kiyas, kiyas_ad = (hedef, "hedef") if hedef else (ort3, "önceki 3 ay ort.")
        r.kpi_deger = f"{_s(t['tahmin'] / 1000, 1)} ton"
        r.kpi_not = f"{_ay(t['ay'])} · {kiyas_ad} {_s(kiyas / 1000 if kiyas else None, 1)} ton"
        durum, sapma = degerlendir("ay_tahmini", t["tahmin"], kiyas)
        r.ekle(durum, f"{_ay(t['ay'])} ay sonu tahmini {_s(t['tahmin'] / 1000, 1)} ton: şu ana kadar "
                      f"{_s(t['simdiye'] / 1000, 1)} ton, {t['gecen']}/{t['toplam']} iş günü. "
                      f"{kiyas_ad.capitalize()} {_s(kiyas / 1000 if kiyas else None, 1)} ton → {sapma}.")
        if hedef:
            kalan_gun = t["toplam"] - t["gecen"]
            gerek = (hedef - t["simdiye"]) / kalan_gun if kalan_gun > 0 else None
            hiz_simdi = t["simdiye"] / t["gecen"]
            r.ekle("normal" if gerek is None or gerek <= hiz_simdi else "dikkat",
                   f"Hedefe kalan {_s(max(hedef - t['simdiye'], 0) / 1000, 1)} ton; kalan {kalan_gun} iş gününde "
                   f"günde {_s(gerek)} kg gerekiyor (şu anki tempo {_s(hiz_simdi)} kg/gün).")
        else:
            r.ekle("normal", "Aylık hedef tanımlı değil (ajanlar.PLAN_HEDEF_TON); tahmin önceki 3 ayla kıyaslandı.")
        r.gorev_sonuc = f"{_ay(t['ay'])} tahmini {_s(t['tahmin'] / 1000, 1)} ton ({kiyas_ad} {sapma})"
    if kg.empty:
        return r
    son = kg.index.max()
    r.veri_tarihi = r.veri_tarihi or _ay(son)
    onceki = kg[kg.index < son].tail(3)
    if not r.bulgular:
        r.kpi_ad, r.kpi_deger = "Son ay pres üretimi", f"{_s(kg[son] / 1000, 1)} ton"
        r.kpi_not = f"{_ay(son)} · önceki 3 ay ort. {_s(onceki.mean() / 1000, 1)} ton"
    durum, sapma = degerlendir("aylik_kg", kg[son], onceki.mean() if len(onceki) else None)
    r.olcu.update(kapanan_kg=kg[son], ort3_kg=onceki.mean() if len(onceki) else None)
    r.ekle(durum, f"Kapanan ay {_ay(son)}: {_s(kg[son])} kg, önceki 3 ay ort. "
                  f"{_s(onceki.mean())} kg → {sapma}.")
    gecen_yil = son - pd.DateOffset(years=1)
    if gecen_yil in kg.index:
        durum, sapma = degerlendir("aylik_kg", kg[son], kg[gecen_yil])
        r.ekle(durum, f"Geçen yılın aynı ayı {_s(kg[gecen_yil])} kg → {sapma}.")
    if son in hiz.index:
        h_onceki = hiz[hiz.index < son].tail(3)
        durum, sapma = degerlendir("aylik_kg_saat", hiz[son], h_onceki.mean() if len(h_onceki) else None)
        r.ekle(durum, f"Verim {_s(hiz[son])} kg/saat, önceki 3 ay ort. {_s(h_onceki.mean())} → {sapma}.")
    _yillik(r, kg, t)
    for pres in ('6"', '8"'):
        p = _aylik_seri(aylik, pres, "kg/ay")
        if son in p.index and kg[son]:
            r.ekle("normal", f"{pres} payı %{_s(p[son] / kg[son] * 100)} ({_s(p[son])} kg).")
    r.gorev_sonuc = r.gorev_sonuc or f"{_ay(son)}: {_s(kg[son] / 1000, 1)} ton"
    return r


def _yillik(r, kg, t=None):
    """Planlama: bu yılın yılbaşından bugüne üretimi, önceki yılların aynı dönemi ve yıl toplamları."""
    y = yillik_kiyas(kg)
    if not y:
        return
    satir = {s["yil"]: s for s in y["satir"]}
    bu = satir[y["yil"]]
    donem = f"{_donem_adi(y['ay'])} {y['yil']}"
    tam = [s for s in y["satir"] if s["yil"] < y["yil"] and s["donem_ay"] == y["ay"]]   # aynı dönemi eksiksiz olanlar
    r.yillik = [{"yil": s["yil"], "ton": round(float(s["donem"]) / 1000, 1), "bu": s["yil"] == y["yil"]}
                for s in tam + [bu]]
    gecen = satir.get(y["yil"] - 1)
    gecen = gecen if gecen in tam else None
    sapma = None
    if gecen:
        durum, sapma = degerlendir("yillik_kg", bu["donem"], gecen["donem"])
        kiyaslar = "; ".join(f"{s['yil']} aynı dönem {_s(s['donem'] / 1000, 1)} ton → "
                             f"{degerlendir('yillik_kg', bu['donem'], s['donem'])[1]}" for s in reversed(tam))
        r.ekle(durum, f"Yılbaşından bugüne ({donem}) {_s(bu['donem'] / 1000, 1)} ton; {kiyaslar}.")
    r.ek.append({"ad": f"Yılbaşından bugüne ({donem})", "deger": f"{_s(bu['donem'] / 1000, 1)} ton",
                 "not": (f"{gecen['yil']} aynı dönem {_s(gecen['donem'] / 1000, 1)} ton → {sapma}"
                         if gecen else "önceki yıl kıyası yok")})
    toplamlar = ", ".join(f"{s['yil']} {_s(s['toplam'] / 1000, 1)} ton"
                          + (f" ({s['ay_sayisi']} ay)" if s["ay_sayisi"] < 12 else "")
                          for s in y["satir"] if s["yil"] < y["yil"])
    metin = f"Yıl toplamları: {toplamlar}."
    if gecen and satir[gecen["yil"]]["ay_sayisi"] == 12:
        simdi = bu["donem"] + (t["simdiye"] if t and t.get("ay") is not None
                               and pd.Timestamp(t["ay"]).year == y["yil"] else 0)
        kalan = satir[gecen["yil"]]["toplam"] - simdi
        kalan_ay = 12 - y["ay"]
        if kalan <= 0:
            metin += f" {y['yil']} şimdiden {gecen['yil']} toplamını {_s(-kalan / 1000, 1)} ton geçti."
        elif kalan_ay:
            metin += (f" {gecen['yil']} toplamını geçmek için {_s(kalan / 1000, 1)} ton kaldı "
                      f"(kalan {kalan_ay} ayda aylık {_s(kalan / 1000 / kalan_ay, 1)} ton).")
    r.ekle("normal", metin)


def enerji_ajani(enerji):
    """Görev: ay kapanınca kWh/ton ve $/ton; şüpheli değerleri işaretler
    (sabit sınır ya da önceki ayların medyanının 1,8 katı)."""
    r = AjanRaporu("enerji", "Enerji Sorumlusu", "Enerji Odası", "⚡", "sayfa_enerji.py",
                   kpi_ad="Son ay pres enerjisi", gorev="Ay kapanışı: kWh/ton, $/ton")
    if enerji is None or enerji.empty:
        return r
    e = enerji.sort_values("tarih")
    son = e["tarih"].max()
    r.veri_tarihi = _ay(son)
    s = raporlar.enerji_ozet(e[e["tarih"] == son])
    o = raporlar.enerji_ozet(e[e["tarih"] < son].tail(3))
    aylik = [raporlar.enerji_ozet(e[e["tarih"] == t]) for t in e.loc[e["tarih"] < son, "tarih"]]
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
    supheliler = []
    for anahtar, ad, birim, ondalik in kalemler:
        if s.get(anahtar) is None:
            continue
        gecmis = pd.Series([a.get(anahtar) for a in aylik], dtype=float).dropna()
        medyan = gecmis.median() if len(gecmis) else None
        sinir = SUPHELI["hat_kwh_ton"] if anahtar == "hat_kwh_ton" else None
        if (sinir and s[anahtar] > sinir) or (medyan and s[anahtar] > medyan * SUPHELI["enerji_kat"]):
            supheliler.append(f"{ad} {_s(s[anahtar], ondalik)} {birim} (geçmiş medyan {_s(medyan, ondalik)})")
            continue
        durum, sapma = degerlendir("enerji_ton", s[anahtar], o.get(anahtar))
        r.ekle(durum, f"{ad} {_s(s[anahtar], ondalik)} {birim}, önceki 3 ay "
                      f"{_s(o.get(anahtar), ondalik)} → {sapma}.")
    if supheliler:
        r.bulgular.insert(0, Bulgu("alarm", "Şüpheli değer: " + "; ".join(supheliler) +
                                   ". Sayaç okumasını (ana pano / kompresör) ya da üretim tonajını kontrol edin."))
    r.gorev_sonuc = (f"{_ay(son)}: pres {_s(s.get('pres_kwh_ton'))} kWh/ton, "
                     f"{_s(s.get('pres_enerji_usd_ton'), 1)} $/ton"
                     + (f" · {len(supheliler)} şüpheli değer!" if supheliler else ""))
    return r


def boya_sarfiyati(detay):
    """Aylık toz boya sarfiyatı: harcanan boya (kg) / boyanan m² → g/m²."""
    if detay is None or detay.empty:
        return pd.Series(dtype=float)
    d = detay[detay["m2"].fillna(0) > 0].assign(ay=lambda x: x["tarih"].dt.to_period("M").dt.to_timestamp())
    g = d.groupby("ay").agg(boya=("boya_kg", "sum"), m2=("m2", "sum"))
    return (g["boya"] / g["m2"] * 1000).where(g["m2"] > 0).dropna()


def tozboya_ajani(tozboya, detay=None):
    """Görev: hat kg/saat sapması ve boya sarfiyatı (g/m²)."""
    r = AjanRaporu("tozboya", "Boyahane Şefi", "Boyahane", "🎨", "sayfa_tozboya.py",
                   kpi_ad="Son ay boyanan", gorev="kg/saat + boya sarfiyatı takibi")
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
    r.olcu.update(boyanan_kg=kg[son], boyanan_ort_kg=onceki.mean() if len(onceki) else None)
    durum, sapma = degerlendir("boya_kg", kg[son], onceki.mean() if len(onceki) else None)
    r.ekle(durum, f"{_ay(son)} boyanan {_s(kg[son])} kg, önceki 3 ay ort. {_s(onceki.mean())} kg → {sapma}.")
    sonuc = []
    if son in hiz.index:
        h_onceki = hiz[hiz.index < son].tail(3)
        ort = h_onceki.mean() if len(h_onceki) else None
        durum, sapma = degerlendir("boya_kg_saat", hiz[son], ort)
        r.ekle(durum, f"Hat verimi {_s(hiz[son])} kg/saat, önceki 3 ay ort. {_s(ort)} → {sapma}.")
        sonuc.append(f"{_s(hiz[son])} kg/saat ({sapma})")
    gm2 = boya_sarfiyati(detay)
    if len(gm2):
        a = gm2.index.max()
        g_onceki = gm2[gm2.index < a].tail(3)
        ort = g_onceki.mean() if len(g_onceki) else None
        durum, sapma = degerlendir("boya_g_m2", gm2[a], ort)
        m2 = detay.loc[detay["tarih"].dt.to_period("M").dt.to_timestamp() == a, "m2"].fillna(0).sum()
        r.olcu.update(boya_m2=m2, g_m2=gm2[a], g_m2_ort=ort)
        r.ekle(durum, f"Boya sarfiyatı {_ay(a)} {_s(gm2[a])} g/m², önceki 3 ay ort. {_s(ort)} g/m² → {sapma}.")
        sonuc.append(f"boya {_s(gm2[a])} g/m² ({sapma})")
    # Bilinen veri sorunu: bazı aylarda kg/saat ~3 kat yüksek girilmiş
    ort_hiz = hiz.median()
    supheli = hiz[hiz > ort_hiz * SUPHELI["kg_saat_kat"]]
    if len(supheli):
        aylar = ", ".join(_ay(t) for t in supheli.index)
        r.ekle("dikkat", f"kg/saat şüpheli yüksek ({aylar}; medyan {_s(ort_hiz)}): Excel'de saat "
                         "girişini kontrol edin.")
    r.gorev_sonuc = " · ".join(sonuc) or f"{_ay(son)}: {_s(kg[son] / 1000, 1)} ton"
    return r


def _ik_puantaj(r, puantaj, bugun, sonuc):
    """Aralık 2026'dan itibaren devamsızlık kaynağı: PUANTAJ KONTROL."""
    gun = puantaj[(puantaj["tip"] == "gun") & (puantaj["gun"] <= bugun)]
    son = gun["gun"].max()
    ay = son.replace(day=1)
    oz = raporlar.puantaj_birim_ozeti(puantaj, ay, bugun)
    top = oz[oz["birim"] == "Toplam"].iloc[0]
    r.veri_tarihi = _gun(son)
    r.kpi_ad = "Bu ay devamsızlık (D)"
    r.kpi_deger = _yuzde(top["d_oran"])
    r.kpi_not = (f"{_ay(ay)} puantaj · {int(top['D'])} kişi-gün D / {int(top['kayit_gun'])} · "
                 f"{int(top['kisi'])} kişi")
    d = top["d_oran"]
    durum = ("alarm" if d >= PUANTAJ_D_ORAN["alarm"] else "dikkat" if d >= PUANTAJ_D_ORAN["dikkat"]
             else "normal") if pd.notna(d) else "normal"
    br = oz[(oz["birim"] != "Toplam") & (oz["D"] > 0)].sort_values("d_oran", ascending=False)
    r.ekle(durum, f"{_ay(ay)} D oranı {_yuzde(d)} ({int(top['D'])} kişi-gün); işe gelmeme "
                  f"(D+R+izin) {_yuzde(top['gelmeme_oran'])}"
                  + (": " + ", ".join(f"{x.birim} {_yuzde(x.d_oran)}" for x in br.itertuples()) if len(br) else "")
                  + ".")
    sonuc.append(f"D {_yuzde(d)}")
    ard = raporlar.puantaj_ardisik_d(puantaj, ay)
    kritik = ard[(ard["ardisik"] >= 2) | (ard["d_gun"] >= 3)]
    if len(kritik):
        r.ekle("alarm", "İş Kanunu 25/II-g sınırı (ardışık 2 / ayda 3 gün D): "
                        + ", ".join(f"{x.ad} ({x.birim}) {int(x.d_gun)} gün"
                                    + (f", {int(x.ardisik)} gün üst üste" if x.ardisik >= 2 else "")
                                    + (", hâlâ D" if x.devam_ediyor else "")
                                    for x in kritik.itertuples()) + " → tutanak kontrolü.")
        sonuc.append(f"{len(kritik)} kişi D takibinde")
    eksik = oz[(oz["birim"] != "Toplam") & (oz["eksik_gun"] >= PUANTAJ_EKSIK_GUN)]
    if len(eksik):
        r.ekle("dikkat", "Puantaj girişi geride: " + ", ".join(
            f"{x.birim} (son {x.son_giris:%d.%m}, {int(x.eksik_gun)} iş günü)" for x in eksik.itertuples()) + ".")
        sonuc.append(f"{len(eksik)} birim giriş bekliyor")
    if top["mesai"] > 0:
        r.ekle("normal", f"{_ay(ay)} fazla mesai {_s(top['mesai'], 1)} saat (günlük 8 saat üstü).")


def ik_ajani(norm, izin, yoklama, bugun, puantaj=None):
    """Görev: devamsızlık (Kasım 2026'ya kadar yoklama, Aralık 2026'dan itibaren
    puantaj), norm kadro doluluğu ve açık pozisyonlar, yıllık izin bakiyesi."""
    r = AjanRaporu("ik", "İK Sorumlusu", "İK Ofisi", "👥", "sayfa_ik.py",
                   kpi_ad="Bu ay devamsızlık", gorev="Devamsızlık + kadro takibi")
    sonuc = []
    puantaj_var = (puantaj is not None and not puantaj.empty
                   and ((puantaj["tip"] == "gun") & (puantaj["gun"] <= bugun)).any())
    if puantaj_var:
        _ik_puantaj(r, puantaj, bugun, sonuc)
    elif yoklama is not None and not yoklama.empty:
        yoklama = yoklama[yoklama["ay"] < raporlar.PUANTAJ_BASLANGIC]   # eski özet Aralık taşıyabilir
        kisi = yoklama[yoklama["tip"] == "kisi"].groupby("ay").size()
        gun = yoklama[(yoklama["tip"] == "gun") & yoklama["gun"].notna() & (yoklama["gun"] <= bugun)]
        if not gun.empty:
            son = gun["gun"].max()
            ay = son.replace(day=1)
            oran = {}
            for a in kisi.index[kisi.index <= ay]:
                bit = min(a + pd.offsets.MonthEnd(0), son)
                kapasite = kisi[a] * _is_gunu(a, bit) * 8
                saat = gun.loc[gun["ay"] == a, "saat"].sum()
                if kapasite and saat:
                    oran[a] = saat / kapasite
            oran = pd.Series(oran).sort_index()
            r.veri_tarihi = _gun(son)
            if ay in oran.index:
                o3 = oran[oran.index < ay].tail(3)
                ort = o3.mean() if len(o3) else None
                r.kpi_deger = _yuzde(oran[ay])
                r.kpi_not = f"{_ay(ay)} · önceki 3 ay ort. {_yuzde(ort)} · kadro {kisi[ay]} kişi"
                durum, sapma = degerlendir("devamsizlik", oran[ay], ort)
                r.ekle(durum, f"{_ay(ay)} devamsızlık oranı {_yuzde(oran[ay])} "
                              f"({_s(gun.loc[gun['ay'] == ay, 'saat'].sum() / 8, 1)} adam-gün), önceki 3 ay ort. "
                              f"{_yuzde(ort)} → {sapma}.")
                sonuc.append(f"devamsızlık {_yuzde(oran[ay])} ({sapma})")
            g = gun[gun["gun"] == son]
            r.ekle("normal", f"{_gun(son)}: {g['ad'].nunique()} kişi devamsız/eksik saat "
                             f"({_s(g['saat'].sum())} saat).")
            sonuc.insert(0, f"{_gun(son)[:5]} {g['ad'].nunique()} kişi devamsız")
    if norm is not None and not norm.empty:
        n, m = norm["norm"].sum(), norm["mevcut"].sum()
        dol = m / n if n else None
        durum = ("alarm" if dol < KADRO_DOLULUK["alarm"] else "dikkat" if dol < KADRO_DOLULUK["dikkat"]
                 else "normal") if dol else "normal"
        acik = norm[norm["ihtiyac"] > 0].sort_values("ihtiyac", ascending=False)
        liste = ", ".join(f"{str(x.gorev).split(' (')[0]} ({x.bolum}) {x.ihtiyac}"
                          for x in acik.head(4).itertuples())
        r.ekle(durum, f"Norm kadro doluluğu {_yuzde(dol)} ({m}/{n}); {int(acik['ihtiyac'].sum())} açık pozisyon"
                      + (f": {liste}." if liste else "."))
        sonuc.append(f"kadro {_yuzde(dol, 0)}, {int(acik['ihtiyac'].sum())} açık")
    if izin is not None and not izin.empty:
        avans = izin[izin["kalan"] < 0]
        if len(avans):
            r.ekle("dikkat", f"{len(avans)} kişi avans izinde (kalan < 0): "
                             + ", ".join(f"{a.ad} {a.kalan}" for a in avans.itertuples()) + " gün.")
        r.ekle("normal", f"Yıllık izin bakiyesi {_s(izin['kalan'].clip(lower=0).sum())} gün "
                         f"({len(izin)} kişi); planlı izin tarihleri kaynakta yok.")
    r.gorev_sonuc = ", ".join(sonuc)
    return r


# Ofisin ihtiyaç duyduğu raporlar (sayfa ve zamanlanmış özet bunları yükler)
RAPORLAR = ["pres_rapor_gunluk", "fire", "kalip_kayitlari", "uretim_aylik", "enerji",
            "tozboya_aylik", "tozboya_detay", "ik_norm", "ik_izin", "ik_yoklama", "ik_puantaj", "yeni_kalip",
            "billet"]


def ofis(tablolar, bugun=None):
    """Bütün agentları çalıştırır. tablolar: {rapor anahtarı: DataFrame ya da None}."""
    bugun = pd.Timestamp(bugun or pd.Timestamp.now(tz="Europe/Istanbul").date()).normalize()
    return [
        pres_ajani(tablolar.get("pres_rapor_gunluk"), bugun),
        fire_ajani(tablolar.get("fire"), bugun, tablolar.get("kalip_kayitlari")),
        planlama_ajani(tablolar.get("uretim_aylik"), tablolar.get("pres_rapor_gunluk"),
                       tablolar.get("billet"), bugun),
        enerji_ajani(tablolar.get("enerji")),
        tozboya_ajani(tablolar.get("tozboya_aylik"), tablolar.get("tozboya_detay")),
        ik_ajani(tablolar.get("ik_norm"), tablolar.get("ik_izin"), tablolar.get("ik_yoklama"), bugun,
                 tablolar.get("ik_puantaj")),
        teknik_ajani(tablolar.get("kalip_kayitlari"), tablolar.get("yeni_kalip"), bugun),
    ]


# Çaycı: görev ekibi motive etmek. Olumlu gelişmeleri bulgulardan seçer (kural tabanlı).
AZ_IYI = re.compile(r"fire|devamsız|kWh|\$/ton|g/m²|duruş|sarfiyat", re.I)   # bunlarda düşüş iyidir
SAPMA_DESEN = re.compile(r"→\s*([+−-])%?([\d.,]+)\s*(puan)?")
CAYCI_GENEL = ["Çaylar taze demlendi, kolay gelsin! ☕", "Bir çay molası iyi gelir, sonra devam! 🫖",
               "Emeğinize sağlık, çayınız benden! ☕"]


def cayci_sozleri(raporlar_):
    """Çaycının masalarda söyleyeceği motive edici sözler: önceki dönemden iyi giden
    göstergeler, yıllık gidişat ve genel sözler."""
    soz = []
    for r in raporlar_:
        for b in r.bulgular:
            if b.durum != "normal":
                continue
            m = SAPMA_DESEN.search(b.metin)
            if not m or m.group(2).strip(".,") in ("0", "0,0") or b.metin.startswith("Yılbaşından"):
                continue
            azaldi = m.group(1) in "−-"
            if azaldi != bool(AZ_IYI.search(b.metin)):
                continue                       # iyileşme değil
            bas = re.split(r", |; | \(", b.metin)[0].strip().rstrip(":")
            sayi = m.group(2).rstrip(".,")
            fark = f"{sayi} puan" if m.group(3) else f"%{sayi}"
            soz.append(f"Bravo {r.ad}! {bas}, ortalamadan {fark} daha iyi. ☕")
    for r in raporlar_:
        for e in r.ek:
            m = SAPMA_DESEN.search(e["not"])
            if m and m.group(1) == "+":
                soz.append(f"Yılbaşından beri geçen yılı %{m.group(2).rstrip('.,')} geçtik, ekibin eline sağlık! 🫖")
    if any(r.durum == "alarm" for r in raporlar_):
        soz.append("Alarmlar var ama bu ekip halleder, çaylar benden! ☕")
    return soz + CAYCI_GENEL


def gunluk_ozet(raporlar_, baslik=None):
    """Müdürün akşam özeti: her agent'ın görev sonucu ve normal dışı bulguları
    (mesaj / e-posta için düz metin)."""
    isaret = {"alarm": "🔴", "dikkat": "🟡", "normal": "🟢", VERI_YOK: "⚪"}
    sayim = {d: sum(r.durum == d for r in raporlar_) for d in ("alarm", "dikkat", "normal")}
    baslik = baslik or (f"Sanal ofis akşam özeti · {pd.Timestamp.now(tz='Europe/Istanbul'):%d.%m.%Y} · "
                        f"{sayim['alarm']} alarm, {sayim['dikkat']} dikkat, {sayim['normal']} normal")
    satir = [baslik]
    for r in raporlar_:
        satir.append(f"\n{isaret[r.durum]} {r.oda} ({r.ad}) · {r.kpi_ad}: {r.kpi_deger} · "
                     f"veri {r.veri_tarihi or '–'}")
        if r.gorev_sonuc:
            satir.append(f"   ▸ {r.gorev}: {r.gorev_sonuc}")
        for b in sorted(r.bulgular, key=lambda b: -DURUMLAR.index(b.durum) if b.durum in DURUMLAR else 0):
            if b.durum != "normal":
                satir.append(f"   {isaret[b.durum]} {b.metin}")
    return "\n".join(satir)


def mudur_sonucu(raporlar_):
    """Müdürün ofisteki balonu: kısa gündem."""
    alarm = [r.oda for r in raporlar_ if r.durum == "alarm"]
    dikkat = [r.oda for r in raporlar_ if r.durum == "dikkat"]
    if not alarm and not dikkat:
        return "Akşam özeti: her bölüm normal."
    return ("Akşam özeti: " + (f"alarm {', '.join(alarm)}" if alarm else "") +
            ("; " if alarm and dikkat else "") + (f"dikkat {', '.join(dikkat)}" if dikkat else ""))


if __name__ == "__main__":
    # Zamanlanmış akşam toplantısı: senkron özetlerinden (veri/*.parquet) tutanak
    #   python ajanlar.py [tutanak.pdf]
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    import tutanak
    import veri as _veri
    tablolar = {}
    for anahtar in RAPORLAR:
        yol = raporlar.bulut_dosyasi(anahtar)
        tablolar[anahtar] = pd.read_parquet(yol) if yol.exists() else None
    bilgi = _veri.bulut_bilgisi().get("raporlar", {})
    senkron = None
    if bilgi:
        en_son = max(v.get("degisme", 0) for v in bilgi.values())
        senkron = f"{pd.Timestamp(en_son, unit='s', tz='UTC').tz_convert('Europe/Istanbul'):%d.%m.%Y %H:%M}"
    ekip = ofis(tablolar)
    t = tutanak.olustur(ekip, senkron=senkron)
    # Tek rapor: konsola Pres Master'ın müdür özeti; tutanak PDF'i arşiv için yazılır
    import mudur
    print(mudur.metin(t["mudur"], kisa=True))
    if len(sys.argv) > 1:
        from ortak import DURUM_RENK
        Path(sys.argv[1]).write_bytes(tutanak.pdf(t, DURUM_RENK))
        print(f"\nTutanak PDF (arşiv): {sys.argv[1]}")
        yol = Path(sys.argv[1]).with_name(f"mudur_raporu_{t['tarih']:%Y%m%d}.pdf")
        yol.write_bytes(mudur.pdf(t["mudur"], ekip, DURUM_RENK, senkron))
        print(f"Müdür raporu PDF: {yol}")
    if senkron:
        print(f"Son senkron verisi: {senkron}")
