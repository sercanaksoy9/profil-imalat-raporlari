"""Pres dışındaki raporlar: aylık üretim, fire, enerji, kalıp ve bakım.

Her rapor, veri klasöründeki adı belli kelimeleri içeren en yeni Excel
dosyasından okunur ('Eski' klasörleri atlanır). Bulutta Excel yoktur;
senkron.py'nin yazdığı veri/<anahtar>.parquet okunur.
"""
import re
import unicodedata
from pathlib import Path

import pandas as pd

import veri

AYLAR = ["OCAK", "ŞUBAT", "MART", "NİSAN", "MAYIS", "HAZİRAN", "TEMMUZ",
         "AĞUSTOS", "EYLÜL", "EKİM", "KASIM", "ARALIK"]


def _sade(metin):
    """Karşılaştırma için: Türkçe karakterler sadeleşir, küçük harf, NFC."""
    metin = unicodedata.normalize("NFKD", str(metin))
    metin = "".join(c for c in metin if not unicodedata.combining(c))
    return (metin.replace("ı", "i").replace("İ", "I").replace("ş", "s").replace("Ş", "S")
            .replace("ğ", "g").replace("Ğ", "G").lower().strip())


def _ay_no(metin):
    s = _sade(metin)
    for i, ay in enumerate(AYLAR, 1):
        if s.startswith(_sade(ay)[:3]) and (s == _sade(ay) or len(s) <= len(_sade(ay)) + 1):
            return i
    return None


# anahtar: (dosya adında olması gereken kelimeler, olmaması gerekenler, okuyucu)
RAPORLAR = {}
# Ekranda olan ve buluta gönderilen raporlar (yeni başlık eklenince buraya)
AKTIF_RAPORLAR = ["pres_rapor_ozet", "pres_rapor_gunluk", "fire", "uretim_aylik", "enerji", "tozboya_aylik",
                  "tozboya_detay", "tozboya_hurda_boya", "tozboya_kimyasal",
                  "kalip_kayitlari", "ik_norm", "ik_kadro", "ik_izin", "ik_yoklama", "ik_puantaj", "yeni_kalip",
                  "billet"]


def rapor(anahtar, kelimeler, haric=()):
    def kaydet(fonk):
        RAPORLAR[anahtar] = (kelimeler, haric, fonk)
        return fonk
    return kaydet


def excel_dosyalari(kok=None):
    """Klasördeki Excel dosyaları ('Eski' klasörleri ve ~$ kilit dosyaları hariç).
    OneDrive'da tarama pahalı: pano bunu bir kez yapıp bütün raporlara dağıtır."""
    kok = Path(kok or veri.veri_klasoru())
    if not kok.exists():
        return []
    return [y for y in kok.rglob("*.xls*")
            if not y.name.startswith("~$") and not veri._eski_mi(y, kok)]


def kaynak_dosyasi(anahtar, kok=None, dosyalar=None):
    """Bu bilgisayarda raporun en yeni Excel dosyası (yoksa None).
    dosyalar: önceden taranmış excel_dosyalari() listesi (verilmezse taranır)."""
    if dosyalar is None:
        dosyalar = excel_dosyalari(kok)
    kelimeler, haric, _ = RAPORLAR[anahtar]
    adaylar = [y for y in dosyalar
               if all(k in _sade(y.name) for k in kelimeler)
               and not any(h in _sade(y.name) for h in haric)]
    return max(adaylar, key=lambda y: y.stat().st_mtime) if adaylar else None


def bulut_dosyasi(anahtar):
    return veri.UYGULAMA_KLASORU / "veri" / f"{anahtar}.parquet"


def oku(anahtar, yol):
    """Excel'den raporu okur (okuyucu fonksiyonla)."""
    return RAPORLAR[anahtar][2](yol)


# ---------------------------------------------------------------------
# 2026 Pres Üretim Raporu: ay sayfalarında 6" ve 8" pres blokları,
# blokta günlük satırlar (TOPLAM satırına kadar)
# ---------------------------------------------------------------------
PRES_RAPOR_SUTUN = ["tarih", "hammadde", "testere", "setup", "biyet_boyu",
                    "biyet_adet", "hiz", "calismayan_kalip", "deneme", "ariza",
                    "isletme", "elektrik", "diger", "planli", "calisma_dk",
                    "vardiya"]
DURUS_SUTUN = ["ariza", "isletme", "elektrik", "diger", "planli"]


OZET_SUTUN = {1: "hammadde", 2: "testere", 3: "brut_dk", 4: "net_dk", 5: "ariza",
              6: "isletme", 7: "elektrik", 8: "planli", 9: "diger", 10: "iftar",
              12: "setup", 13: "deneme", 14: "calismayan_kalip", 15: "durus_dk",
              16: "biyet_adet", 17: "hiz", 18: "kg_saat", 19: "biyet_boyu"}


@rapor("pres_rapor_ozet", ("pres uretim raporu",))
def pres_rapor_ozet_oku(yol):
    """ÖZET 6" ve ÖZET 8" sayfaları: her pres için ay ay toplamlar."""
    parcalar = []
    for sayfa in pd.ExcelFile(yol).sheet_names:
        s = _sade(sayfa)
        if not s.startswith("ozet"):
            continue
        pres = '8"' if "8" in s else '6"'
        d = pd.read_excel(yol, sheet_name=sayfa, header=None)
        yil = 2026
        tarihli = pd.to_numeric(re.findall(r"20\d\d", Path(yol).name)[:1] or [yil])[0]
        for i in range(len(d)):
            ay = _ay_no(d.iat[i, 0]) if isinstance(d.iat[i, 0], str) else None
            if not ay:
                continue
            satir = {"pres": pres, "ay": pd.Timestamp(int(tarihli), ay, 1)}
            for j, ad in OZET_SUTUN.items():
                satir[ad] = pd.to_numeric(d.iat[i, j], errors="coerce") if j < d.shape[1] else None
            parcalar.append(satir)
            if ay == 12:
                break  # alttaki duruş oranı tablosu da aylarla başlıyor
    o = pd.DataFrame(parcalar)
    if o.empty:
        return o
    o = o[o["hammadde"].fillna(0) > 0].reset_index(drop=True)
    o["fire"] = (o["hammadde"] - o["testere"]) / o["hammadde"]
    o["brut_saat"] = o["brut_dk"] / 60
    o["net_saat"] = o["net_dk"] / 60
    return o


@rapor("pres_rapor_gunluk", ("pres uretim raporu",))
def pres_uretim_raporu(yol):
    parcalar = []
    for sayfa in pd.ExcelFile(yol).sheet_names:
        if not _ay_no(sayfa) or _sade(sayfa).startswith("ozet"):
            continue
        d = pd.read_excel(yol, sheet_name=sayfa, header=None)
        basliklar = [i for i, v in d[0].items()
                     if isinstance(v, str) and _sade(v).startswith("uretim")]
        for b in basliklar:
            ad = _sade(d.iat[b, 0])
            pres = '8"' if "8" in ad else '6"'
            satirlar = []
            for k in range(b + 2, len(d)):
                ilk = d.iat[k, 0]
                if isinstance(ilk, str) and "toplam" in _sade(ilk):
                    break
                satirlar.append(d.iloc[k, :16].tolist())
            blok = pd.DataFrame(satirlar, columns=PRES_RAPOR_SUTUN)
            blok["tarih"] = pd.to_datetime(blok["tarih"], errors="coerce")
            for c in PRES_RAPOR_SUTUN[1:]:
                blok[c] = pd.to_numeric(blok[c], errors="coerce")
            blok = blok[blok["tarih"].notna() & (blok["hammadde"].fillna(0) > 0)]
            blok["pres"] = pres
            parcalar.append(blok)
    if not parcalar:
        return pd.DataFrame(columns=PRES_RAPOR_SUTUN + ["pres"])
    d = pd.concat(parcalar, ignore_index=True)
    sayi_sutun = [c for c in PRES_RAPOR_SUTUN if c not in ("tarih", "biyet_boyu", "hiz")]
    d[sayi_sutun] = d[sayi_sutun].fillna(0)
    d["durus_dk"] = d[DURUS_SUTUN].sum(axis=1)
    d["ay"] = d["tarih"].dt.to_period("M").dt.to_timestamp()
    return (d.drop_duplicates(["tarih", "pres"], keep="last")
            .sort_values(["tarih", "pres"]).reset_index(drop=True))


def pres_rapor_ozet(d, anahtar):
    """Gruplara göre toplamlar ve oranlar (ÖZET sayfasındaki gibi)."""
    g = d.groupby(anahtar).agg(
        hammadde=("hammadde", "sum"), testere=("testere", "sum"),
        setup=("setup", "sum"), biyet_adet=("biyet_adet", "sum"),
        calismayan_kalip=("calismayan_kalip", "sum"), deneme=("deneme", "sum"),
        calisma_dk=("calisma_dk", "sum"), durus_dk=("durus_dk", "sum"),
        **{c: (c, "sum") for c in DURUS_SUTUN}).reset_index()
    # Biyet boyu ve hız: biyet adediyle ağırlıklı ortalama
    agirlik = d.assign(_b=d["biyet_boyu"] * d["biyet_adet"], _h=d["hiz"] * d["biyet_adet"],
                       _a=d["biyet_adet"].where(d["biyet_boyu"].notna() & d["hiz"].notna(), 0))
    ort = agirlik.groupby(anahtar)[["_b", "_h", "_a"]].sum().reset_index()
    g = g.merge(ort, on=anahtar)
    g["biyet_boyu"] = (g["_b"] / g["_a"]).where(g["_a"] > 0)
    g["hiz"] = (g["_h"] / g["_a"]).where(g["_a"] > 0)
    g = g.drop(columns=["_b", "_h", "_a"])
    g["fire"] = ((g["hammadde"] - g["testere"]) / g["hammadde"]).where(g["hammadde"] > 0)
    g["brut_saat"] = g["calisma_dk"] / 60
    g["net_saat"] = (g["calisma_dk"] - g["durus_dk"]) / 60
    g["kg_saat"] = (g["testere"] / g["net_saat"]).where(g["net_saat"] > 0)
    g["durus_oran"] = (g["durus_dk"] / g["calisma_dk"]).where(g["calisma_dk"] > 0)
    return g


# ---------------------------------------------------------------------
# Aylık üretim (pres ve toz boya): bloklar 'kg/ay', 'kg/gün', 'kg/saat';
# başlığın altındaki satırda yıllar, sonraki satırlarda aylar
# ---------------------------------------------------------------------
def _yil_ay_bloklari(yol, kaynak_adi):
    satirlar = []
    for sayfa in pd.ExcelFile(yol).sheet_names:
        d = pd.read_excel(yol, sheet_name=sayfa, header=None)
        for i in range(len(d) - 2):
            baslik = next((v for v in d.iloc[i, :3] if isinstance(v, str) and "/" in v), None)
            if not baslik:
                continue
            olcu = re.search(r"\((kg\s*/\s*\w+)", baslik, re.I)
            olcu = olcu.group(1).lower().replace(" ", "") if olcu else baslik
            olcu = {"kg/ay": "kg/ay", "kg/gün": "kg/gün", "kg/saat": "kg/saat"}.get(olcu, olcu)
            yil_satiri = d.iloc[i + 1]
            yillar = {j: int(v) for j, v in yil_satiri.items()
                      if isinstance(v, (int, float)) and 2000 < v < 2100}
            for k in range(i + 2, min(i + 16, len(d))):
                etiket = next((v for v in d.iloc[k, :3] if isinstance(v, str)), None)
                ay = _ay_no(etiket) if etiket else None
                if not ay:
                    continue
                for j, yil in yillar.items():
                    deger = pd.to_numeric(d.iat[k, j], errors="coerce")
                    if pd.notna(deger) and deger != 0:
                        satirlar.append({"kaynak": kaynak_adi(sayfa), "olcu": olcu,
                                         "tarih": pd.Timestamp(yil, ay, 1), "deger": float(deger)})
    return pd.DataFrame(satirlar)


def _pres_sayfa_adi(sayfa):
    s = _sade(sayfa)
    return '6"' if s.startswith("6") else '8"' if s.startswith("8") else "Toplam"


@rapor("uretim_aylik", ("pres", "aylik"))
def pres_aylik(yol):
    return _yil_ay_bloklari(yol, _pres_sayfa_adi)


@rapor("tozboya_aylik", ("toz boya", "aylik"))
def tozboya_aylik(yol):
    return _yil_ay_bloklari(yol, lambda s: "Toz Boya Toplam" if "toplam" in _sade(s) else "Toz Boya")


# ---------------------------------------------------------------------
# Toz Boya Yıllık Üretim Raporu (2026 TOZ BOYA YILLIK ÜRETİM RAPORU.xlsx)
#  'Yıllık Rapor'      : sipariş satırları (m², net kg, hurda, harcanan boya,
#                        boya kodu/firması, çalışma saati). Boya, rengin ilk
#                        satırına girilir; sonraki satırlar aynı boya partisidir.
#  'Üretim Hesaplama'  : 'Hurda Boya Kg' (aylık, elle girilen)
#  'Kimyasal Takip'    : ön işlem banyolarına kurulum ve takviye (kg), durulama,
#                        'Öngörülen(Gr/m2)' hedef aralıkları
# ---------------------------------------------------------------------
def _baslik_satiri(d, *kelimeler):
    """Tüm kelimeleri içeren ilk satırın no'su ve {sade başlık: sütun}."""
    for i in range(min(len(d), 40)):
        hucre = {_sade(v): j for j, v in d.iloc[i].items() if isinstance(v, str)}
        if all(any(k in h for h in hucre) for k in kelimeler):
            return i, hucre
    return None, {}


def _sutun(hucre, *kelimeler):
    """Kelimelerin hepsini içeren sütun; ilk kelimeyle BAŞLAYAN başlık önceliklidir
    ('net uretim' → 'Pres Net Üretim (Kg)' değil 'Net Üretim (Kg)')."""
    uyan = [(h, j) for h, j in hucre.items() if all(k in h for k in kelimeler)]
    bas = [j for h, j in uyan if h.startswith(kelimeler[0])]
    return bas[0] if bas else (uyan[0][1] if uyan else None)


TB_SUTUN = {"tarih": ("tarih",), "musteri": ("musteri",), "profil": ("profil no",),
            "net_kg": ("net uretim",), "hurda_kg": ("hurda miktari",),
            "m2": ("toplam m",), "boya_kodu": ("boya kodu",), "boya_kg": ("harcanan boya",),
            "firma": ("boya firmasi",), "saat": ("calisma suresi",),
            "konveyor_saat": ("konveyor",)}


def _birlesik_araliklar(yol, sayfa):
    """Sayfadaki birleştirilmiş hücre aralıkları [(ilk_satır, son_satır, ilk_sütun, son_sütun)]
    (1'den başlar). Tüm çalışma kitabını openpyxl ile açmak yerine yalnız sayfanın
    XML'indeki <mergeCell> etiketleri okunur (~1,5 sn yerine ~0,02 sn)."""
    import posixpath
    import zipfile
    from xml.etree import ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
    with zipfile.ZipFile(yol) as z:
        kitap = ET.fromstring(z.read("xl/workbook.xml"))
        rid = next((s.get(f"{{{ns['r']}}}id") for s in kitap.iterfind("m:sheets/m:sheet", ns)
                    if s.get("name") == sayfa), None)
        bag = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        hedef = next((b.get("Target") for b in bag if b.get("Id") == rid), None)
        if hedef is None:
            return []
        hedef = hedef.lstrip("/") if hedef.startswith("/") else posixpath.normpath("xl/" + hedef)
        xml = z.read(hedef).decode("utf-8", "ignore")

    def hucre(ref):
        m = re.match(r"([A-Z]+)(\d+)", ref)
        sutun = 0
        for c in m.group(1):
            sutun = sutun * 26 + ord(c) - 64
        return int(m.group(2)), sutun
    araliklar = []
    for ref in re.findall(r'<mergeCell [^>]*ref="([A-Z]+\d+:[A-Z]+\d+)"', xml):
        (r1, c1), (r2, c2) = (hucre(x) for x in ref.split(":"))
        araliklar.append((r1, r2, c1, c2))
    return araliklar


def _birlesik_doldur(yol, sayfa, d, sutunlar):
    """Birleştirilmiş hücrelerin değerini kapsadığı tüm satırlara yazar (yalnız .xlsx)."""
    if not str(yol).lower().endswith((".xlsx", ".xlsm")):
        return
    for r1, r2, c1, c2 in _birlesik_araliklar(yol, sayfa):
        for j in sutunlar:
            if j is not None and c1 <= j + 1 <= c2 and r1 <= len(d):
                d.iloc[r1 - 1:r2, j] = d.iat[r1 - 1, j]


@rapor("tozboya_detay", ("toz boya", "yillik"))
def tozboya_detay(yol):
    sayfa = _sayfa(yol, "yillik rapor")
    if sayfa is None:
        return pd.DataFrame()
    d = pd.read_excel(yol, sheet_name=sayfa, header=None)
    i, hucre = _baslik_satiri(d, "harcanan boya", "toplam m")
    if i is None:
        return pd.DataFrame()
    # Renk ve firma hücreleri birden çok satırı kapsayan birleştirilmiş hücreler;
    # pandas değeri yalnız ilk satıra koyar, kapsanan satırlara da yayılır.
    _birlesik_doldur(yol, sayfa, d, [_sutun(hucre, *TB_SUTUN[a]) for a in ("boya_kodu", "firma", "musteri")])
    t = pd.DataFrame({ad: d.iloc[i + 1:, _sutun(hucre, *k)] if _sutun(hucre, *k) is not None
                      else None for ad, k in TB_SUTUN.items()})
    t["tarih"] = pd.to_datetime(t["tarih"], errors="coerce")
    t = t[t["tarih"].notna()].copy()
    for c in ("net_kg", "hurda_kg", "m2", "boya_kg", "saat", "konveyor_saat"):
        t[c] = pd.to_numeric(t[c], errors="coerce").astype(float)
    # Boya partisi: harcanan boya (birleştirilmiş) hücresinin kapsadığı satırlar.
    # Firma/renk partinin boya girilen satırından alınır (boyanın sahibi odur).
    t["parti"] = t["boya_kg"].fillna(0).gt(0).cumsum()
    for c in ("firma", "boya_kodu"):
        t[c] = t[c].map(lambda v: (_metin(v) or "").upper() or None)
        t[c] = t.groupby("parti")[c].transform("first")
    t["firma"] = t["firma"].fillna("FİRMA GİRİLMEMİŞ")
    t["boya_kodu"] = t["boya_kodu"].fillna("–")
    t["musteri"] = t["musteri"].map(_metin)
    t["profil"] = t["profil"].map(_metin)
    return t.reset_index(drop=True)


@rapor("tozboya_hurda_boya", ("toz boya", "yillik"))
def tozboya_hurda_boya(yol):
    sayfa = _sayfa(yol, "uretim hesaplama")
    if sayfa is None:
        return pd.DataFrame(columns=["ay", "hurda_boya_kg"])
    d = pd.read_excel(yol, sheet_name=sayfa, header=None)
    i, hucre = _baslik_satiri(d, "hurda boya kg")
    if i is None:
        return pd.DataFrame(columns=["ay", "hurda_boya_kg"])
    j_ay, j_kg = _sutun(hucre, "tarih"), _sutun(hucre, "hurda boya kg")
    yil = int((re.findall(r"20\d\d", Path(yol).name) or [2026])[0])
    satir = []
    for k in range(i + 1, min(i + 14, len(d))):
        ay = _ay_no(d.iat[k, j_ay]) if isinstance(d.iat[k, j_ay], str) else None
        kg = pd.to_numeric(d.iat[k, j_kg], errors="coerce")
        if ay and pd.notna(kg):
            satir.append({"ay": pd.Timestamp(yil, ay, 1), "hurda_boya_kg": float(kg)})
    return pd.DataFrame(satir, columns=["ay", "hurda_boya_kg"])


def _kg(d, i, j):
    v = pd.to_numeric(d.iat[i, j], errors="coerce") if j is not None else None
    return 0.0 if v is None or pd.isna(v) else float(v)


KIMYASAL_BANYO = {"asindirma": "Aşındırma", "yag alma": "Yağ Alma",
                  "notralizasyon": "Nötralizasyon", "kromfree": "Kromfree"}


@rapor("tozboya_kimyasal", ("toz boya", "yillik"))
def tozboya_kimyasal(yol):
    """Satır başına: ay, kimyasal (banyo), ürün, kurulum kg, takviye kg,
    durulama kg; hedef_alt/hedef_ust (g/m², 'Öngörülen' tablosundan)."""
    sayfa = _sayfa(yol, "kimyasal")
    if sayfa is None:
        return pd.DataFrame()
    d = pd.read_excel(yol, sheet_name=sayfa, header=None)
    i, hucre = _baslik_satiri(d, "kimyasal", "kurulum")
    if i is None:
        return pd.DataFrame()
    j_ay, j_ad, j_kur = _sutun(hucre, "tarih"), _sutun(hucre, "kimyasal"), _sutun(hucre, "kurulum")
    j_dur = _sutun(hucre, "durulama")
    j_banyo = {ad: _sutun(hucre, k) for k, ad in KIMYASAL_BANYO.items() if _sutun(hucre, k) is not None}
    yil = int((re.findall(r"20\d\d", Path(yol).name) or [2026])[0])
    ay, satir = None, []
    for k in range(i + 1, len(d)):
        etiket = d.iat[k, j_ay]
        if isinstance(etiket, str):
            if "toplam" in _sade(etiket):
                break
            ay = _ay_no(etiket) or ay
        ad = _metin(d.iat[k, j_ad])
        if not ay or not ad:
            continue
        banyo = next((b for s, b in KIMYASAL_BANYO.items() if s in _sade(ad)), ad)
        takviye = sum(_kg(d, k, j) for j in j_banyo.values())
        kurulum, durulama = _kg(d, k, j_kur), _kg(d, k, j_dur)
        satir.append({"ay": pd.Timestamp(yil, ay, 1), "kimyasal": banyo,
                      "urun": ad.split("/", 1)[-1].strip(), "kurulum_kg": kurulum,
                      "takviye_kg": takviye, "durulama_kg": durulama})
    t = pd.DataFrame(satir)
    if t.empty:
        return t
    # Hedef aralıklar: 'Öngörülen(Gr/m2)' sütunu, solunda kimyasal adı
    t["hedef_alt"] = t["hedef_ust"] = float("nan")
    for r in range(len(d)):
        for c in range(d.shape[1]):
            if isinstance(d.iat[r, c], str) and "ongorulen" in _sade(d.iat[r, c]):
                j_k = next((cc for cc in range(c) if isinstance(d.iat[r, cc], str)
                            and _sade(d.iat[r, cc]) == "kimyasal"), None)
                for rr in range(r + 1, min(r + 8, len(d))):
                    aralik = re.findall(r"\d+(?:[.,]\d+)?", str(d.iat[rr, c]))
                    if j_k is None or len(aralik) != 2:
                        continue
                    banyo = next((b for s, b in KIMYASAL_BANYO.items()
                                  if s in _sade(d.iat[rr, j_k])), None)
                    alt_, ust = (float(a.replace(",", ".")) for a in aralik)
                    t.loc[t["kimyasal"] == banyo, ["hedef_alt", "hedef_ust"]] = alt_, ust
    return t


# ---------------------------------------------------------------------
# Toplam Fire Listesi 2026: ay sayfalarında günlük satırlar. Sayfada bir
# sonraki ayın ilk günü de olabildiği için (DASBORD'daki SUMIFS gibi) her
# sayfadan yalnız kendi ayının günleri alınır.
# ---------------------------------------------------------------------
FIRE_SUTUN = {
    "disari giden arais": "arais", "teorik kullanilan hammadde": "teorik",
    "net kullanilan hammadde": "net", "sepete giren (testere)": "sepete",
    "pres sonrasi atilan hurda (teorik)": "ps_teorik",
    "pres sonrasi atilan hurda (tartim)": "ps_tartim",
    "iade hurda kg (tartim)": "iade", "stok hurda kg (tartim)": "stok",
    "numune hurda kg (tartim)": "numune", "talas kg (tartim)": "talas",
    "hassas kesim": "hassas", "hammadde sayim": "sayim", "gelen hammadde": "gelen",
    "boyahane/eloksal kantar fisi": "boya_kantar", "sevkiyat kantar fisi": "sevk_kantar",
    "hammadde tartim kantar (kg)": "ham_kantar", "rampa (kg)": "rampa",
    "net kullanilan hammadde (kantara gore)": "net_kantar",
    "arais tartim (kantara gore)": "arais_kantar",
}
FIRE_DEGER = [c for c in FIRE_SUTUN.values() if c != "sayim"]
# Fire listesi bu tarihten itibaren bizim; önceki ay sayfaları (Ocak–Mayıs
# 2026, Excel'de gizli) eski rapora ait, rapora alınmaz.
FIRE_BASLANGIC = pd.Timestamp(2026, 6, 1)


@rapor("fire", ("fire listesi",))
def fire_gunluk(yol):
    parcalar = []
    for sayfa in pd.ExcelFile(yol).sheet_names:
        s = re.sub(r"\s+", " ", _sade(sayfa))
        m = re.fullmatch(r"([a-z]+) (20\d\d)", s)
        if not m or not _ay_no(m.group(1)):
            continue
        d = pd.read_excel(yol, sheet_name=sayfa)
        d.columns = [re.sub(r"\s+", " ", _sade(c)) for c in d.columns]
        d = d.rename(columns={"tarih": "tarih", **FIRE_SUTUN})
        d = d[["tarih"] + [c for c in FIRE_SUTUN.values() if c in d.columns]].copy()
        d["tarih"] = pd.to_datetime(d["tarih"], errors="coerce")
        ay, yil = _ay_no(m.group(1)), int(m.group(2))
        d = d[(d["tarih"].dt.month == ay) & (d["tarih"].dt.year == yil)]
        for c in d.columns[1:]:
            d[c] = pd.to_numeric(d[c], errors="coerce")
        parcalar.append(d)
    if not parcalar:
        return pd.DataFrame(columns=["tarih"] + list(FIRE_SUTUN.values()))
    d = pd.concat(parcalar, ignore_index=True)
    d = d[d["tarih"] >= FIRE_BASLANGIC]
    for c in FIRE_SUTUN.values():
        if c not in d.columns:
            d[c] = float("nan")
    # Kayıt girilmiş günler: hammadde ya da testere değeri olanlar
    d["kayitli"] = d[["teorik", "net", "sepete"]].notna().any(axis=1)
    d[FIRE_DEGER] = d[FIRE_DEGER].fillna(0)
    return (d.drop_duplicates("tarih", keep="last").sort_values("tarih")
            .reset_index(drop=True))


def fire_ozet(t):
    """Bir dönemin toplamları ve Excel'deki fire oranları (net kullanılan
    hammaddeye göre). Toplam kantar hurdasında Excel'deki 'LK/IM' sütun
    hatası düzeltilmiş olarak talaş da sayılır."""
    s = t[FIRE_DEGER].sum()
    net = s["net"] if s["net"] else None
    s["pres_hurda"] = s["net"] - s["sepete"]
    s["ps_hurda"] = s["ps_tartim"] + s["iade"] + s["stok"]
    s["toplam_hurda"] = (s["pres_hurda"] + s["ps_tartim"] + s["iade"] + s["stok"]
                         + s["numune"] + s["talas"] + s["hassas"])
    oran = lambda v: v / net if net else None
    s["pres_fire"] = oran(s["pres_hurda"])
    s["ps_fire"] = oran(s["ps_hurda"])
    s["toplam_fire"] = (s["pres_fire"] + s["ps_fire"]) if net else None
    s["fabrika_fire"] = oran(s["arais"])
    s["teorik_fire"] = (s["teorik"] - s["sepete"]) / s["teorik"] if s["teorik"] else None
    s["fark"] = s["toplam_hurda"] - s["arais"]
    s["gun"] = int(t.loc[t["kayitli"], "tarih"].nunique()) if "kayitli" in t else 0
    return s


# ---------------------------------------------------------------------
# Enerji Sarfiyatlar 2026: sayfalarda '2026 | OCAK ... ARALIK' başlıklı
# bloklar (bazı sayfalarda iki blok yan yana). Her kalem blok başlığı ve
# satır etiketiyle bulunur; türetilen göstergeler enerji_ozet'te Excel'deki
# formüllerle hesaplanır.
# ---------------------------------------------------------------------
def _ay_bloklari(d):
    """(blok başlığı, etiket, {ay: değer}) listesi."""
    cikti = []
    for i in range(len(d)):
        aylar = {j: _ay_no(v) for j, v in d.iloc[i].items() if isinstance(v, str) and _ay_no(v)}
        if len(aylar) < 6:
            continue
        sutunlar = sorted(aylar)
        parcalar, parca = [], [sutunlar[0]]
        for j in sutunlar[1:]:
            if j == parca[-1] + 1:
                parca.append(j)
            else:
                parcalar.append(parca)
                parca = [j]
        parcalar.append(parca)
        for parca in parcalar:
            etiket_sut = parca[0] - 1
            if etiket_sut < 0:
                continue
            baslik = ""
            for geri in (1, 2):
                if i - geri >= 0 and isinstance(d.iat[i - geri, etiket_sut], str):
                    baslik = d.iat[i - geri, etiket_sut]
                    break
            for k in range(i + 1, min(i + 25, len(d))):
                etiket = d.iat[k, etiket_sut]
                if not isinstance(etiket, str):
                    break
                degerler = {aylar[j]: pd.to_numeric(d.iat[k, j], errors="coerce") for j in parca}
                cikti.append((baslik, etiket, degerler))
    return cikti


# (sayfa başı, blok başlığında geçen, etikette geçen, sütun adı): ilk eşleşen alınır
ENERJI_KALEM = [
    ('6" pres', "elektrik tuketimi kompresor", "tuketim miktari", "p6_komp_kwh"),
    ('6" pres', "elektrik tuketimi kompresor", "calisma saati", "p6_komp_saat"),
    ('6" pres', "elektrik tuketimi", "tuketim miktari", "p6_kwh"),
    ('6" pres', "elektrik tuketimi", "kullanilan hammadde", "p6_hammadde"),
    ('6" pres', "dogalgaz", "tuketim miktari", "p6_gaz"),
    ('8" pres', "elektrik tuketimi kompresor", "tuketim miktari", "p8_komp_kwh"),
    ('8" pres', "elektrik tuketimi kompresor", "calisma saati", "p8_komp_saat"),
    ('8" pres', "elektrik tuketimi", "tuketim miktari", "p8_kwh"),
    ('8" pres', "elektrik tuketimi", "kullanilan hammadde", "p8_hammadde"),
    ('8" pres', "dogalgaz", "tuketim miktari", "p8_gaz"),
    ("termikler", "termik", "dogalgaz tuketimi m3", "termik_gaz"),
    ("termikler", "termik", "uretim kg", "termik_uretim"),
    ("boyahane", "dogalgaz", "dogalgaz tuketimi m3", "boya_gaz"),
    ("boyahane", "dogalgaz", "boyahane uretim", "boya_uretim"),
    ("boyahane", "elektrik", "tuketim miktari", "boya_kwh"),
    ("toplam", "profil imalat elektrik", "fabrika tuketim miktari", "fab_kwh"),
    ("toplam", "profil imalat elektrik", "ana pano", "ana_pano_kwh"),
    ("toplam", "profil imalat elektrik", "kompresor ana hat", "komp_ana_hat_kwh"),
    ("toplam", "profil imalat elektrik", "kompresor tuketim", "komp_kwh"),
    ("toplam", "profil imalat elektrik", "fatura bedeli", "fab_elk_tl"),
    ("toplam", "profil imalat elektrik", "presler aylik uretim", "pres_uretim"),
    ("toplam", "boyahane dogalgaz", "fabrika tuketim miktari", "fab_gaz_m3"),
    ("toplam", "boyahane dogalgaz", "odenen dogalgaz", "fab_gaz_tl"),
    ("toplam", "profil+termik", "dolar kuru", "dolar"),
]


@rapor("enerji", ("sarfiyat",))
def enerji(yol):
    """Aylık enerji tablosu: her satır bir ay, sütunlar ENERJI_KALEM adları."""
    yil = int((re.findall(r"20\d\d", Path(yol).name) or [2026])[0])
    veri_ = {}
    for sayfa in pd.ExcelFile(yol).sheet_names:
        s = _sade(sayfa)
        if any(k in s for k in ("dashboard", "veriler", "kcal", "eloksal")):
            continue
        bloklar = _ay_bloklari(pd.read_excel(yol, sheet_name=sayfa, header=None))
        for sayfa_k, blok_k, etiket_k, ad in ENERJI_KALEM:
            if ad in veri_ or not s.startswith(sayfa_k):
                continue
            for baslik, etiket, degerler in bloklar:
                if blok_k in _sade(baslik) and etiket_k in _sade(etiket):
                    veri_[ad] = degerler
                    break
    if not veri_:
        return pd.DataFrame()
    d = pd.DataFrame(veri_).sort_index()
    d.index.name = "ay_no"
    d = d.reset_index()
    d.insert(0, "tarih", [pd.Timestamp(yil, int(a), 1) for a in d["ay_no"]])
    for _, _, _, ad in ENERJI_KALEM:
        if ad not in d:
            d[ad] = float("nan")
    # Girilmiş aylar: fabrika ya da pres elektrik tüketimi olanlar
    d = d[d[["fab_kwh", "p6_kwh", "p8_kwh"]].fillna(0).sum(axis=1) > 0]
    return d.drop(columns="ay_no").reset_index(drop=True)


def enerji_ozet(t):
    """Bir dönemin toplamları ve türetilmiş göstergeler. Oranlar dönem
    toplamlarından hesaplanır (aylık oranların ortalaması değil); TL→$
    çevrimi her ayın kendi kuruyla yapılır. Bölüm faturası = bölüm tüketimi ×
    fabrika ortalama birim fiyatı (Excel'deki dağılım oranı yöntemiyle aynı)."""
    t = t.copy()
    sifir = lambda c: t[c].fillna(0)
    t["pres_kwh"] = sifir("p6_kwh") + sifir("p8_kwh")
    t["prese_ait_kwh"] = sifir("ana_pano_kwh") - sifir("komp_ana_hat_kwh") + sifir("komp_kwh")
    t["elk_birim_ay"] = (t["fab_elk_tl"] / t["fab_kwh"]).where(t["fab_kwh"] > 0)
    t["gaz_birim_ay"] = (t["fab_gaz_tl"] / t["fab_gaz_m3"]).where(t["fab_gaz_m3"] > 0)
    t["pres_elk_tl"] = t["prese_ait_kwh"] * t["elk_birim_ay"]
    t["boya_elk_tl"] = sifir("boya_kwh") * t["elk_birim_ay"]
    t["pres_gaz"] = sifir("p6_gaz") + sifir("p8_gaz") + sifir("termik_gaz")
    t["pres_gaz_tl"] = t["pres_gaz"] * t["gaz_birim_ay"]
    t["boya_gaz_tl"] = sifir("boya_gaz") * t["gaz_birim_ay"]
    for c in ("pres_elk_tl", "boya_elk_tl", "pres_gaz_tl", "boya_gaz_tl", "fab_elk_tl", "fab_gaz_tl"):
        t[c.replace("_tl", "_usd")] = t[c] / t["dolar"]
    toplam = t.drop(columns=["elk_birim_ay", "gaz_birim_ay"]).sum(numeric_only=True, min_count=1)
    s = {k: (None if pd.isna(v) else float(v)) for k, v in toplam.items()}

    def oran(a, b, k=1000.0):
        return s[a] / s[b] * k if s.get(a) is not None and s.get(b) else None

    s.update({
        "ay": int(len(t)),
        "p6_kwh_ton": oran("p6_kwh", "p6_hammadde"), "p8_kwh_ton": oran("p8_kwh", "p8_hammadde"),
        "p6_gaz_ton": oran("p6_gaz", "p6_hammadde"), "p8_gaz_ton": oran("p8_gaz", "p8_hammadde"),
        "termik_gaz_ton": oran("termik_gaz", "termik_uretim"),
        "pres_kwh_ton": oran("pres_kwh", "pres_uretim"),
        "hat_kwh_ton": oran("prese_ait_kwh", "pres_uretim"),
        "pres_gaz_ton": oran("pres_gaz", "pres_uretim"),
        "boya_kwh_ton": oran("boya_kwh", "boya_uretim"), "boya_gaz_ton": oran("boya_gaz", "boya_uretim"),
        "pres_elk_usd_ton": oran("pres_elk_usd", "pres_uretim"),
        "pres_gaz_usd_ton": oran("pres_gaz_usd", "pres_uretim"),
        "boya_elk_usd_ton": oran("boya_elk_usd", "boya_uretim"),
        "boya_gaz_usd_ton": oran("boya_gaz_usd", "boya_uretim"),
        "elk_birim": oran("fab_elk_tl", "fab_kwh", 1), "gaz_birim": oran("fab_gaz_tl", "fab_gaz_m3", 1),
        "pres_elk_pay": oran("prese_ait_kwh", "fab_kwh", 1),
        "boya_elk_pay": oran("boya_kwh", "fab_kwh", 1),
        "pres_gaz_pay": oran("pres_gaz", "fab_gaz_m3", 1),
        "boya_gaz_pay": oran("boya_gaz", "fab_gaz_m3", 1),
    })
    for bolum in ("pres", "boya"):
        e, g = s[f"{bolum}_elk_usd_ton"], s[f"{bolum}_gaz_usd_ton"]
        s[f"{bolum}_enerji_usd_ton"] = None if e is None and g is None else (e or 0) + (g or 0)
    return s


# ---------------------------------------------------------------------
# Kalıp bazlı baskı kayıtları: pres DASHBOARD dosyasının 'Temiz veri'
# sayfası (her satır bir baskı: kalıp no, piston hızı, brüt/net kg, süre)
# ---------------------------------------------------------------------
@rapor("kalip_kayitlari", ("dashboard",), haric=("enerji", "sarfiyat"))
def kalip_kayitlari(yol):
    return veri.pres_kayitlari(yol).drop(columns=["hafta"], errors="ignore")


# ---------------------------------------------------------------------
# Kalıp raporu ve bakım talepleri: düz tablolar
# ---------------------------------------------------------------------
@rapor("kaliplar", ("kalip rapor",), haric=("ozet", "ydf"))
def kaliplar(yol):
    d = pd.read_excel(yol, sheet_name=0, header=0)
    d.columns = [re.sub(r"\s+", " ", str(c)).strip() for c in d.columns]
    d = d[pd.to_numeric(d.iloc[:, 0], errors="coerce").notna()].copy()
    d = d.loc[:, ~d.columns.str.startswith("Unnamed")]
    kod = next((c for c in d.columns if "KOD" in c.upper()), None)
    if kod:  # numarası verilmiş ama boş satırlar
        d = d[d[kod].notna() & (d[kod].astype(str).str.strip() != "")]
    for c in d.columns:
        if "TARİH" in c.upper() or "TARIH" in _sade(c).upper():
            d[c] = pd.to_datetime(d[c], errors="coerce")
        elif d[c].dtype == object:
            d[c] = d[c].astype("string").str.strip()
    return d.reset_index(drop=True)


# ---------------------------------------------------------------------
# YENİ KALIP RAPORU: teknik ofisin yeni / yedek / revize kalıp takibi
# ('Tüm Kalıplar' sayfası: iki satırlık başlık, TEST 1-6 tarihleri)
# ---------------------------------------------------------------------
YENI_KALIP_SUTUN = ["no", "onay_tarihi", "islem_tarihi", "musteri", "kalip_kodu", "firma", "neden", "ebat",
                    "bolster", "durum", "termin", "gelis", "numune_termin",
                    "test1", "test2", "test3", "test4", "test5", "test6", "numune"]


def _tarih_duzelt(v):
    """Excel tarihi ya da '01.10.206' gibi elle yazılmış (yılı eksik haneli) metin."""
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return pd.NaT
    if not isinstance(v, str):
        return pd.to_datetime(v, errors="coerce")
    m = re.match(r"\s*(\d{1,2})[./](\d{1,2})[./](\d{2,4})", v)
    if not m:
        return pd.NaT
    g, a, y = m.groups()
    if len(y) == 3 and y.startswith("20"):      # 206 → 2026
        y = y[:2] + "2" + y[2:]
    elif len(y) == 2:
        y = "20" + y
    return pd.to_datetime(f"{y}-{a}-{g}", errors="coerce")


@rapor("yeni_kalip", ("yeni kalip rapor",), haric=("ozet",))
def yeni_kalip(yol):
    d = pd.read_excel(yol, sheet_name=_sayfa(yol, "kalip") or 0, header=None)
    d = d.iloc[2:, :len(YENI_KALIP_SUTUN)].copy()
    d.columns = YENI_KALIP_SUTUN[:d.shape[1]]
    d = d[d["kalip_kodu"].notna() & (d["kalip_kodu"].astype(str).str.strip() != "")]
    for c in ("onay_tarihi", "islem_tarihi", "termin", "gelis", "numune_termin",
              "test1", "test2", "test3", "test4", "test5", "test6"):
        d[c] = d[c].map(_tarih_duzelt).astype("datetime64[ns]")
    for c in ("musteri", "kalip_kodu", "firma", "neden", "ebat", "bolster", "durum", "numune"):
        d[c] = d[c].astype("string").str.strip().str.upper()
    kod = d["kalip_kodu"].str.extract(r"^[A-Z]*0*(\d+)(?:-(\d+))?")
    d["kalip"] = pd.to_numeric(kod[0], errors="coerce").astype("Int64")     # kalıp kayıtlarındaki numara
    d["no"] = pd.to_numeric(d["no"], errors="coerce").astype("Int64")
    return d.reset_index(drop=True)


# ---------------------------------------------------------------------
# BİLLET TABLOSU: her gün bir sayfa (sayfa adı = sabah sayım tarihi);
# 152 MM (6") ve 203 MM (8") grupları; ADET, ALAŞIM, SINIF, TOPLAM KG.
# TOPLAM KG bazı hücrelerde gram girilmiş (10.321.562 = 10.321 kg): adet
# başına 2 tondan ağırsa 1000'e bölünür (6 m billet: 152 mm ≈ 295 kg, 203 mm ≈ 526 kg).
# ---------------------------------------------------------------------
BILLET_SON_SAYFA = 60          # yalnız son 60 günlük sayfa okunur (hız)


def _sayfa_tarihi(ad, yil):
    m = re.search(r"(\d{1,2})[./-](\d{1,2})(?:[./-](\d{2,4}))?", str(ad))
    if not m:
        return None
    g, a, y = m.groups()
    y = int(y) + (2000 if y and len(y) == 2 else 0) if y else yil
    try:
        return pd.Timestamp(int(y), int(a), int(g))
    except ValueError:
        return None


@rapor("billet", ("billet",), haric=("ozet",))
def billet(yol):
    xl = pd.ExcelFile(yol)
    yil = pd.Timestamp(Path(yol).stat().st_mtime, unit="s").year
    sayfalar = [(ad, _sayfa_tarihi(ad, yil)) for ad in xl.sheet_names]
    sayfalar = [(ad, t) for ad, t in sayfalar if t is not None][-BILLET_SON_SAYFA:]
    satirlar = []
    for ad, tarih in sayfalar:
        d = pd.read_excel(xl, sheet_name=ad, header=None)
        kol, cap = None, None
        for _, s in d.iterrows():
            hucre = [_sade(v) if pd.notna(v) else "" for v in s.tolist()]
            if kol is None and any("alasim" in h for h in hucre) and any("toplam" in h for h in hucre):
                kol = {"adet": next((i for i, h in enumerate(hucre) if h.startswith("adet")), None),
                       "alasim": next(i for i, h in enumerate(hucre) if "alasim" in h),
                       "sinif": next((i for i, h in enumerate(hucre) if "sinif" in h), None),
                       "kg": next(i for i, h in enumerate(hucre) if "toplam" in h)}
                continue
            metin = " ".join(hucre)
            if re.search(r"\b152\b", metin):
                cap = '6"'
            elif re.search(r"\b203\b", metin):
                cap = '8"'
            if kol is None or cap is None:
                continue
            alasim = s.iloc[kol["alasim"]]
            kg = pd.to_numeric(s.iloc[kol["kg"]], errors="coerce")
            if pd.isna(alasim) or str(alasim).strip() == "" or pd.isna(kg) or "toplam" in metin:
                continue
            adet = pd.to_numeric(s.iloc[kol["adet"]], errors="coerce") if kol["adet"] is not None else float("nan")
            if (pd.notna(adet) and adet > 0 and kg / adet > 2000) or (pd.isna(adet) and kg > 1e6):
                kg = kg / 1000
            sinif = s.iloc[kol["sinif"]] if kol["sinif"] is not None else None
            satirlar.append({"tarih": tarih, "cap": cap, "alasim": str(alasim).strip().upper(),
                             "sinif": str(sinif).strip().upper() if pd.notna(sinif) else "",
                             "adet": adet, "kg": float(kg)})
    t = pd.DataFrame(satirlar, columns=["tarih", "cap", "alasim", "sinif", "adet", "kg"])
    for c in ("cap", "alasim", "sinif"):
        t[c] = t[c].astype("string")
    return t


@rapor("bakim", ("talep",), haric=())
def bakim(yol):
    d = pd.read_excel(yol, sheet_name=0, header=None)
    satirlar, baslik = [], None
    for _, s in d.iterrows():
        degerler = [v for v in s.tolist()]
        if any(isinstance(v, str) and _sade(v) == "firma" for v in degerler):
            baslik = [re.sub(r"\s+", " ", str(v)).strip() if pd.notna(v) else None for v in degerler]
            continue
        if baslik and pd.notna(s.iloc[baslik.index("Firma")] if "Firma" in baslik else None):
            satirlar.append({b: v for b, v in zip(baslik, degerler) if b})
    t = pd.DataFrame(satirlar)
    if "Tarih" in t:
        t["Tarih"] = pd.to_datetime(t["Tarih"], errors="coerce")
    for c in ("Alac.Tut.", "Euro"):
        if c in t:
            t[c] = pd.to_numeric(t[c], errors="coerce")
    for c in t.columns:
        if t[c].dtype == object:
            t[c] = t[c].astype("string")
    return t


# ---------------------------------------------------------------------
# İK: GÜNCEL NORM KADRO, YILLIK İZİN MEVCUT, PROFİL YOKLAMA, PUANTAJ KONTROL
# (kişisel veri: doğum tarihi alınmaz; bulut panosu şifre arkasında)
# ---------------------------------------------------------------------
# Kasım 2026'ya kadar PROFİL YOKLAMA (devamsızlık saati), Aralık 2026'dan
# itibaren PROFİL İMALAT PUANTAJ KONTROL (fiilî çalışma saati + izin kodları).
# İki kaynak farklı şeyi ölçer: aynı ay iki yerden okunmaz, karıştırılmaz.
PUANTAJ_BASLANGIC = pd.Timestamp(2026, 12, 1)
def _sayfa(yol, *kelimeler, haric=()):
    """Adında kelimelerin hepsi geçen ilk sayfa (yoksa None)."""
    for ad in pd.ExcelFile(yol).sheet_names:
        s = _sade(ad)
        if all(k in s for k in kelimeler) and not any(h in s for h in haric):
            return ad
    return None


def _metin(v):
    return re.sub(r"\s+", " ", str(v)).strip() if pd.notna(v) and str(v).strip() else None


@rapor("ik_norm", ("guncel", "norm kadro"))
def ik_norm(yol):
    """'PROFİL İMALAT NORM KADRO': bölüm / görev bazında norm, mevcut, ihtiyaç."""
    sayfa = _sayfa(yol, "profil imalat norm")
    d = pd.read_excel(yol, sheet_name=sayfa, header=None)
    satirlar, bolum, vardiya = [], None, None
    for i in range(len(d)):
        a, b, norm = (d.iat[i, j] if j < d.shape[1] else None for j in range(3))
        a_s = _sade(a) if isinstance(a, str) else ""
        if a_s.startswith("genel durum"):
            break
        sayisal = isinstance(norm, (int, float)) and not pd.isna(norm)
        if a_s and not sayisal and a_s not in ("vardiyasi", "toplam") and len(a_s) < 30:
            bolum = _metin(a)            # BOYAHANE, PRES, KALIPHANE, PAKETLEME ...
            continue
        if a_s.startswith("toplam") or not sayisal or not isinstance(b, str):
            continue
        if a_s:
            vardiya = _metin(a)
        satirlar.append({"bolum": bolum, "vardiya": vardiya, "gorev": _metin(b),
                         "norm": norm, "mevcut": pd.to_numeric(d.iat[i, 3], errors="coerce"),
                         "ihtiyac": pd.to_numeric(d.iat[i, 4], errors="coerce")})
    t = pd.DataFrame(satirlar)
    if not t.empty:
        t["norm"] = pd.to_numeric(t["norm"], errors="coerce")
    return t


@rapor("ik_kadro", ("guncel", "norm kadro"))
def ik_kadro(yol):
    """'PROFİL İMALAT KADRO': personel listesi (bölüm, pozisyon, işe giriş)."""
    sayfa = _sayfa(yol, "profil imalat kadro", haric=("norm",))
    d = pd.read_excel(yol, sheet_name=sayfa, header=None)
    for i in range(min(len(d), 30)):
        basliklar = {}
        for j, v in d.iloc[i].items():   # aynı ad iki kez varsa ilki (sağdaki özet tablo değil)
            if isinstance(v, str):
                basliklar.setdefault(_sade(v), j)
        ad = next((j for k, j in basliklar.items() if "adi soyadi" in k), None)
        if ad is None:
            continue
        bolum = next((j for k, j in basliklar.items() if k == "bolum"), None)
        poz = next((j for k, j in basliklar.items() if k.startswith("pozisyon")), None)
        giris = next((j for k, j in basliklar.items() if "giris" in k), None)
        satirlar = []
        for k in range(i + 1, len(d)):
            isim = _metin(d.iat[k, ad])
            if not isim:
                continue
            satirlar.append({"bolum": _metin(d.iat[k, bolum]) if bolum is not None else None,
                             "ad": isim,
                             "pozisyon": _metin(d.iat[k, poz]) if poz is not None else None,
                             "giris": pd.to_datetime(d.iat[k, giris], errors="coerce")
                             if giris is not None else pd.NaT})
        return pd.DataFrame(satirlar)
    return pd.DataFrame(columns=["bolum", "ad", "pozisyon", "giris"])


@rapor("ik_izin", ("yillik izin",))
def ik_izin(yol):
    """YILLIK İZİN MEVCUT: kişi başı yıl yıl hak, kullanılan, kalan (gün).
    Kalan = yıl haklarının toplamı − kullanılan (Excel'deki gibi)."""
    d = pd.read_excel(yol, sheet_name=0, header=None)
    bas = next(i for i in range(min(len(d), 10))
               if any(isinstance(v, str) and "adi soyadi" in _sade(v) for v in d.iloc[i]))
    sutun = {}
    for j, v in d.iloc[bas].items():
        if isinstance(v, (int, float)) and not pd.isna(v) and 2000 < v < 2100:
            sutun[j] = f"hak_{int(v)}"
            continue
        s = _sade(v) if isinstance(v, str) else ""
        for anahtar, ad in (("sicil", "sicil"), ("adi soyadi", "ad"), ("bolum", "bolum"),
                            ("giris", "giris"), ("hakedis", "hakedis"),
                            ("kullanilan", "kullanilan"), ("kalan", "kalan")):
            if anahtar in s and ad not in sutun.values():
                sutun[j] = ad
                break
    t = d.iloc[bas + 1:, list(sutun)].rename(columns=sutun)
    t["ad"] = t["ad"].map(_metin)
    t = t[t["ad"].notna()].copy()
    for c in t.columns:
        if c in ("giris", "hakedis"):
            t[c] = pd.to_datetime(t[c], errors="coerce")
        elif c in ("ad", "bolum"):
            t[c] = t[c].map(_metin).astype("string")
        else:
            t[c] = pd.to_numeric(t[c], errors="coerce")
    t["sicil"] = t["sicil"].astype("Int64")
    return t.reset_index(drop=True)


IZIN_TURLERI = {"Yıllık izin": ("yillik", "yilllk"), "Ücretsiz izin": ("ucretsiz", "ucretiz"),
                "Rapor": ("rapor",), "İş kazası": ("is kazasi",), "Doğum günü": ("dogum gunu",),
                "Erken çıkış / geç giriş": ("cikis", "cikti", "giris yapti"),
                "Kart unutma": ("kart",)}


def izin_turleri(aciklama):
    """Açıklama yazısındaki izin türleri (kelime araması)."""
    s = _sade(aciklama or "")
    return [tur for tur, kel in IZIN_TURLERI.items() if any(k in s for k in kel)]


@rapor("ik_yoklama", ("yoklama",))
def ik_yoklama(yol):
    """PROFİL YOKLAMA: ay sayfalarında kişi × gün devamsızlık saati (8 = tam gün).
    Yalnız adında yıl olan sayfalar (Ağustos 2025 ve sonrası) okunur.
    tip='kisi' satırları ayın kadrosunu ve açıklamayı, tip='gun' satırları
    devamsızlık saatlerini taşır."""
    satirlar = []
    for sayfa in pd.ExcelFile(yol).sheet_names:
        yil = re.findall(r"20\d\d", sayfa)
        ay = _ay_no(re.sub(r"20\d\d", "", sayfa))
        if not yil or not ay:
            continue
        donem = pd.Timestamp(int(yil[0]), ay, 1)
        if donem >= PUANTAJ_BASLANGIC:   # bu aydan sonrası Puantaj Kontrol'de
            continue
        d = pd.read_excel(yol, sheet_name=sayfa, header=None)
        bas = next((i for i in range(min(len(d), 10))
                    if any(isinstance(v, str) and "ad soyad" in _sade(v) for v in d.iloc[i])), None)
        if bas is None:
            continue
        b = d.iloc[bas]
        ad_j = next(j for j, v in b.items() if isinstance(v, str) and "ad soyad" in _sade(v))
        sicil_j = next((j for j, v in b.items() if isinstance(v, str) and "sicil" in _sade(v)), None)
        acik_j = next((j for j, v in b.items() if isinstance(v, str) and "aciklama" in _sade(v)), None)
        gunler = {j: int(v) for j, v in b.items()
                  if j > ad_j and isinstance(v, (int, float)) and not pd.isna(v) and 1 <= v <= 31}
        for k in range(bas + 1, len(d)):
            isim = _metin(d.iat[k, ad_j])
            if not isim:
                continue
            sicil = pd.to_numeric(d.iat[k, sicil_j], errors="coerce") if sicil_j is not None else None
            ortak_ = {"ay": donem, "ad": isim, "sicil": sicil}
            satirlar.append({**ortak_, "tip": "kisi", "gun": pd.NaT, "saat": 0.0,
                             "aciklama": _metin(d.iat[k, acik_j]) if acik_j is not None else None})
            for j, g in gunler.items():
                saat = pd.to_numeric(str(d.iat[k, j]).strip().strip("'").replace(",", "."),
                                     errors="coerce")
                if pd.isna(saat) or saat <= 0:
                    continue
                try:
                    tarih = pd.Timestamp(donem.year, donem.month, g)
                except ValueError:       # 31 çeken sütun 30 günlük ayda
                    continue
                satirlar.append({**ortak_, "tip": "gun", "gun": tarih, "saat": float(saat),
                                 "aciklama": None})
    t = pd.DataFrame(satirlar, columns=["ay", "ad", "sicil", "tip", "gun", "saat", "aciklama"])
    t["sicil"] = pd.to_numeric(t["sicil"], errors="coerce").astype("Int64")
    for c in ("ad", "tip", "aciklama"):
        t[c] = t[c].astype("string")
    return t.sort_values(["ay", "tip", "ad"]).reset_index(drop=True)


# Puantaj gün hücresi kodları (Excel'in üstündeki açıklama satırlarından):
# sayı = o gün fiilî çalışma saati; tam gün kodları gün, saatlik izin
# kodları ("ÜZİ 3s", "Üİ 1s") saat olarak sayılır. Boş = giriş yapılmadı.
PUANTAJ_KODLARI = {"yi": "Yİ", "uzi": "ÜZİ", "ui": "Üİ", "g": "G", "r": "R", "d": "D",
                   "ht": "HT", "rt": "RT"}
PUANTAJ_KOD_ADI = {"Yİ": "Yıllık izin", "ÜZİ": "Ücretsiz izin", "Üİ": "Ücretli izin",
                   "G": "Görev", "R": "Raporlu", "D": "Devamsızlık", "HT": "Hafta tatili",
                   "RT": "Resmî tatil"}
_SAATLIK = re.compile(r"^(uzi|ui)\s*(\d+(?:[.,]\d+)?)\s*s(a|aat)?$")


def puantaj_hucre(v):
    """(kod, çalışma saati, izin saati). kod: 'Yİ'.. / 'ÜZİ s' / 'Üİ s' / None (sayı)."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, (int, float)):
        return None, float(v), 0.0
    s = _sade(re.sub(r"\s+", " ", str(v)))
    if not s:
        return None
    sayi_ = pd.to_numeric(s.replace(",", "."), errors="coerce")
    if pd.notna(sayi_):
        return None, float(sayi_), 0.0
    m = _SAATLIK.match(s)
    if m:
        return ("ÜZİ s" if m.group(1) == "uzi" else "Üİ s"), 0.0, float(m.group(2).replace(",", "."))
    return PUANTAJ_KODLARI.get(s.replace(" ", ""), str(v).strip()), 0.0, 0.0


@rapor("ik_puantaj", ("puantaj",))
def ik_puantaj(yol):
    """PROFİL İMALAT PUANTAJ KONTROL: ay sayfalarında ("Aralık 2026") kişi × gün.
    tip='kisi': ayın kadrosu, birim, kısmi izinli günlerdeki çalışma (sa), açıklama.
    tip='gun' : girilmiş her hücre; calisma = fiilî saat, kod = izin/durum kodu,
                izin_saat = saatlik izin. Boş hücre satır üretmez."""
    satirlar = []
    for sayfa in pd.ExcelFile(yol).sheet_names:
        yil = re.findall(r"20\d\d", sayfa)
        ay = _ay_no(re.sub(r"20\d\d", "", sayfa).strip())
        if not yil or not ay:
            continue
        donem = pd.Timestamp(int(yil[0]), ay, 1)
        d = pd.read_excel(yol, sheet_name=sayfa, header=None)
        bas = next((i for i in range(min(len(d), 15))   # üstteki açıklama satırları atlanır
                    if any(isinstance(v, str) and _sade(v) in ("ad soyad", "adi soyadi")
                           for v in d.iloc[i])), None)
        if bas is None:
            continue
        b = d.iloc[bas]

        def sutun(*kel):
            return next((j for j, v in b.items() if isinstance(v, str)
                         and all(k in _sade(v) for k in kel)), None)
        ad_j, birim_j, sicil_j = sutun("ad soyad"), sutun("birim"), sutun("sicil")
        kismi_j, acik_j = sutun("kismi"), sutun("aciklama")
        gunler = {}
        for j, v in b.items():
            if j <= ad_j:
                continue
            if isinstance(v, pd.Timestamp):
                gunler[j] = v.day
            elif isinstance(v, (int, float)) and not pd.isna(v) and 1 <= v <= 31:
                gunler[j] = int(v)
            elif isinstance(v, str) and re.match(r"^\s*\d{1,2}\b", v) and "sa" not in _sade(v):
                gunler[j] = int(re.match(r"^\s*(\d{1,2})", v).group(1))
        for k in range(bas + 1, len(d)):
            isim = _metin(d.iat[k, ad_j])
            if not isim or (birim_j is not None and isinstance(d.iat[k, ad_j], (int, float))):
                continue
            if _sade(isim).startswith(("gun giris", "toplam")):
                break
            sicil = pd.to_numeric(d.iat[k, sicil_j], errors="coerce") if sicil_j is not None else None
            ortak_ = {"ay": donem, "ad": isim, "sicil": sicil,
                      "birim": _metin(d.iat[k, birim_j]) if birim_j is not None else None}
            kismi = pd.to_numeric(d.iat[k, kismi_j], errors="coerce") if kismi_j is not None else None
            satirlar.append({**ortak_, "tip": "kisi", "gun": pd.NaT, "kod": None, "deger": None,
                             "calisma": float(kismi) if pd.notna(kismi) else 0.0, "izin_saat": 0.0,
                             "aciklama": _metin(d.iat[k, acik_j]) if acik_j is not None else None})
            for j, g in gunler.items():
                h = puantaj_hucre(d.iat[k, j])
                if h is None:
                    continue
                try:
                    tarih = pd.Timestamp(donem.year, donem.month, g)
                except ValueError:
                    continue
                kod, calisma, izin_s = h
                ham = d.iat[k, j]
                deger = (f"{ham:g}".replace(".", ",") if isinstance(ham, (int, float))
                         else re.sub(r"\s+", " ", str(ham)).strip())
                satirlar.append({**ortak_, "tip": "gun", "gun": tarih, "kod": kod, "deger": deger,
                                 "calisma": calisma, "izin_saat": izin_s, "aciklama": None})
    t = pd.DataFrame(satirlar, columns=["ay", "ad", "sicil", "birim", "tip", "gun", "kod", "deger",
                                        "calisma", "izin_saat", "aciklama"])
    t["sicil"] = pd.to_numeric(t["sicil"], errors="coerce").astype("Int64")
    for c in ("ad", "birim", "tip", "kod", "deger", "aciklama"):
        t[c] = t[c].astype("string")
    return t.sort_values(["ay", "tip", "birim", "ad", "gun"]).reset_index(drop=True)


GELMEME_KODLARI = ("D", "R", "Yİ", "ÜZİ", "Üİ")   # tam gün işe gelinmeyen kodlar
TATIL_KODLARI = ("HT", "RT")


def _is_gunleri(bas, bit):
    """bas..bit arası Pazar hariç günler (bas > bit ise boş)."""
    if pd.isna(bas) or bas > bit:
        return []
    return [g for g in pd.date_range(bas, bit) if g.dayofweek != 6]


def puantaj_birim_ozeti(t, ay, bugun):
    """Puantajın bir ayı için birim bazında özet (son satır 'Toplam').
    kayit_gun: tatil (HT/RT) dışında girilmiş kişi-gün; d_oran = D ÷ kayit_gun;
    gelmeme_oran = (D+R+Yİ+ÜZİ+Üİ) ÷ kayit_gun; mesai = günlük 8 saatin üstü;
    eksik_gun: birimin son girişinden düne kadar girilmemiş iş günü (Pazar hariç)."""
    a = t[t["ay"] == ay]
    kisi, gun = a[a["tip"] == "kisi"], a[a["tip"] == "gun"]
    dun = min(bugun - pd.Timedelta(days=1), ay + pd.offsets.MonthEnd(0))
    satirlar = []
    for birim, k in kisi.groupby("birim", sort=True):
        g = gun[gun["birim"] == birim]
        kod = g["kod"].fillna("")
        son = g["gun"].max() if not g.empty else pd.NaT
        kayit = int((~kod.isin(TATIL_KODLARI)).sum())
        satir = {"birim": birim, "kisi": len(k), "son_giris": son,
                 "eksik_gun": len(_is_gunleri((son if pd.notna(son) else ay - pd.Timedelta(days=1))
                                              + pd.Timedelta(days=1), dun)),
                 "calisma": g["calisma"].sum() + k["calisma"].sum(),
                 "mesai": (g["calisma"] - 8).clip(lower=0).sum(),
                 "kayit_gun": kayit, "izin_saat": g["izin_saat"].sum()}
        for c in GELMEME_KODLARI + ("G",):
            satir[c] = int((kod == c).sum())
        satirlar.append(satir)
    o = pd.DataFrame(satirlar)
    if o.empty:
        return o
    top = o.drop(columns=["birim", "son_giris"]).sum()
    top["eksik_gun"] = o["eksik_gun"].max()
    o = pd.concat([o, pd.DataFrame([{**top, "birim": "Toplam", "son_giris": o["son_giris"].max()}])],
                  ignore_index=True)
    k = o["kayit_gun"].where(o["kayit_gun"] > 0)
    o["d_oran"] = o["D"] / k
    o["gelmeme_oran"] = o[list(GELMEME_KODLARI)].sum(axis=1) / k
    o["kisi_gun_saat"] = o["calisma"] / (o["kayit_gun"] - o[list(GELMEME_KODLARI)].sum(axis=1)).where(
        lambda x: x > 0)
    return o


def puantaj_ardisik_d(t, ay):
    """Kişi bazında devamsızlık (D): toplam gün, en uzun ardışık seri, son D günü.
    Seride tatil (HT/RT) ve girilmemiş günler atlanır."""
    g = t[(t["ay"] == ay) & (t["tip"] == "gun") & ~t["kod"].fillna("").isin(TATIL_KODLARI)]
    satirlar = []
    for (ad, birim), k in g.sort_values("gun").groupby(["ad", "birim"]):
        d = (k["kod"].fillna("") == "D").tolist()
        if not any(d):
            continue
        en, seri = 0, 0
        for x in d:
            seri = seri + 1 if x else 0
            en = max(en, seri)
        satirlar.append({"ad": ad, "birim": birim, "d_gun": sum(d), "ardisik": en,
                         "son_d": k.loc[k["kod"] == "D", "gun"].max(), "devam_ediyor": d[-1]})
    return (pd.DataFrame(satirlar, columns=["ad", "birim", "d_gun", "ardisik", "son_d", "devam_ediyor"])
            .sort_values(["ardisik", "d_gun"], ascending=False).reset_index(drop=True))
