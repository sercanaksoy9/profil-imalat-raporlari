"""Üretim Müdürü: ajan rol promptları ve müdür özet raporu.

Her bölüm ajanı (ajanlar.py) Üretim Müdürü'ne bağlıdır. Bu modül:

* ROLLER / prompt(kod): her ajanın rapor yönetimi, analiz ve çözüm odaklı rol
  tanımı (rol kartı). İleride bir dil modeline bağlanırsa sistem promptu
  olarak da kullanılabilir; şu an yalnız ekranda ve PDF'te gösterilir.
* KOK_NEDEN: bulgu → kök neden / ölçülebilir değişken / veri ihtiyacı / çözüm /
  finansal etki / otomasyon / agent fırsatı kütüphanesi (deterministik).
* rapor(ekip): müdürün bütün ajan raporlarını okuyup önceliklendirdiği özet
  rapor (problem → kök neden → … → eylem planı). Tamamen kural tabanlıdır;
  dış servis / API çağrısı yoktur, ek maliyet çıkmaz.

Para karşılığı yalnız veriden (enerji $/ton) ya da aşağıdaki FIYAT tablosunda
tanımlanan birim fiyatlardan hesaplanır; tanımsız fiyat için yalnız fiziksel
miktar (kg, ton, m³, kişi-gün) verilir, tahmin yapılmaz.
"""
import re

import pandas as pd

import ajanlar

# Birim fiyatlar (USD). None: tanımsız → finansal etki yalnız miktar olarak yazılır.
FIYAT = {
    "fire_usd_kg": None,        # 1 kg fazla firenin maliyeti (biyet − hurda değeri + yeniden ergitme)
    "katki_usd_ton": None,      # 1 ton pres üretiminin katkı payı (satış − değişken maliyet)
    "boya_katki_usd_ton": None,  # 1 ton boyalı profilin boyama katkı payı
    "toz_boya_usd_kg": None,    # toz boya alış fiyatı
    "iscilik_usd_gun": None,    # 1 kişi-gün işçilik maliyeti
}
MAX_PROBLEM = 5

ORTAK = """Sen ALBOND alüminyum ekstrüzyon fabrikasının Sanal Ofis'inde çalışan bir bölüm ajanısın ve
Üretim Müdürü'ne bağlısın. Görevin kendi raporlarını okumak, sapmaları sayıyla tespit etmek, kök
nedenini bulmak ve uygulanabilir çözüm önermek. Raporunu müdüre verirsin; müdür bütün ajanların
raporlarını birleştirip yönetime tek bir özet sunar.

Analiz akışı (her önemli bulgu için):
1. Problem: ne oldu, hangi dönemde, kıyasa göre ne kadar (sayı + birim + kıyas dönemi).
2. Kök nedenler: olasılık sırasıyla; hangisinin veriyle doğrulandığını belirt.
3. Ölçülebilir değişkenler: kök nedeni doğrulamak için izlenecek ölçüler.
4. Veri ihtiyacı: eksik veri, kaynağı ve sorumlusu.
5. Çözüm: somut adım, sorumlu, termin (iş günü).
6. Finansal etki: önce fiziksel miktar (kg, ton, kWh, m³, kişi-gün); para karşılığını yalnız
   veride ya da tanımlı birim fiyatta varsa hesapla. Varsayım uydurma.
7. Otomasyon fırsatı: bu kontrolü elle yapmaktan kurtaracak adım.
8. Agentleştirilebilecek kısım: hangi kontrol düzenli ve kural tabanlı çalışabilir.

Kurallar: Türkçe, kısa ve net yaz. Genel geçer yorum yapma; her cümle bir sayıya ya da bir
eyleme dayansın. Veri eksikse "veri eksik" de ve kimin girmesi gerektiğini yaz. Sonunda
"Sonuç ve eylem planı" ver."""

ROLLER = {
    "pres": {
        "unvan": "Pres Şefi", "bolum": "Pres Holü (6\" ve 8\" pres)",
        "raporlar": "Günlük pres üretim raporu (hammadde, testere, fire, kg/saat, duruş dk)",
        "kpi": "Fire %, kg/saat, duruş payı %, kayıtsız gün",
        "odak": "Kalıp, biyet boyu ve sıcaklığı, çıkış hızı, duruş kalemleri; vardiya kaydının eksiksizliği.",
    },
    "fire": {
        "unvan": "Kalite / Fire Sorumlusu", "bolum": "Kalite Ofisi",
        "raporlar": "Günlük fire listesi (pres, pres sonrası hurda/iade/stok, fabrika araiş), kalıp kayıtları",
        "kpi": "Toplam fire %, pres sonrası fire %, fireyi en çok artıran kalıplar",
        "odak": "Fire kırılımı, kalıp bazında fazla fire kg, tartım ve veri girişi disiplini.",
    },
    "planlama": {
        "unvan": "Planlama Sorumlusu", "bolum": "Planlama Masası",
        "raporlar": "Aylık pres üretim raporu, günlük pres raporu (ay sonu tahmini)",
        "kpi": "Ay sonu tonaj tahmini, kapanan ay tonajı, kg/saat, yılbaşından bugüne kıyas",
        "odak": "Sipariş yükü, kapasite kullanımı, pres payları; hedef yoksa önceki 3 ay ve önceki yıllar.",
    },
    "enerji": {
        "unvan": "Enerji Sorumlusu", "bolum": "Enerji Odası",
        "raporlar": "Aylık enerji raporu (elektrik kWh, doğalgaz m³, maliyet $)",
        "kpi": "kWh/ton, m³/ton, $/ton (pres ve boyahane)",
        "odak": "Ton başı tüketimde sabit yük (düşük tonaj) etkisi, boşta çalışma, sayaç doğruluğu.",
    },
    "tozboya": {
        "unvan": "Boyahane Şefi", "bolum": "Boyahane (toz boya hattı)",
        "raporlar": "Aylık toz boya raporu, boya detay (boya kg, m²)",
        "kpi": "Boyanan ton, hat kg/saat, boya sarfiyatı g/m²",
        "odak": "Askı doluluğu, hat hızı, tabanca ayarı, toz geri kazanım, saat girişlerinin doğruluğu.",
    },
    "ik": {
        "unvan": "İK Sorumlusu", "bolum": "İK Ofisi",
        "raporlar": "Puantaj kontrol, norm kadro, izin bakiyesi",
        "kpi": "Devamsızlık (D) %, norm kadro doluluğu %, açık pozisyon, avans izin",
        "odak": "İş Kanunu 25/II-g sınırı, birim bazında devamsızlık, puantaj giriş gecikmesi, kritik açık kadro.",
    },
    "teknik": {
        "unvan": "Teknik Ofis Şefi", "bolum": "Teknik Ofis / Kalıphane",
        "raporlar": "Kalıp kayıtları (son 90 gün), Yeni Kalıp Raporu",
        "kpi": "Sorunlu kalıp sayısı, kalıp fire %, tashih/revizyon adayı, termini geçen yeni kalıp",
        "odak": "Kalıp bazında fazla fire kg, ilk basış firesi, tedarikçi performansı, numune onayı.",
    },
    "mudur": {
        "unvan": "Pres Master (Üretim Müdürü)", "bolum": "Sanal Ofis yönetimi",
        "raporlar": "Bütün ajan raporları",
        "kpi": "Alarm/dikkat sayısı, açık aksiyon, finansal etki",
        "odak": "Bölümler arası ilişkiyi kur (ör. düşük tonaj → yüksek kWh/ton), en büyük 3–5 problemi seç.",
    },
}


def prompt(kod):
    """Ajanın sistem promptu (Türkçe)."""
    r = ROLLER[kod]
    if kod == "mudur":
        ekip = "\n".join(f"- {v['unvan']} ({v['bolum']}): {v['kpi']}" for k, v in ROLLER.items() if k != "mudur")
        return f"""Sen Pres Master'sın: ALBOND Profil İmalat'ın Üretim Müdürü (Sanal Ofis). Metalurji mühendisi,
12 yıl ekstrüzyon tecrübesi (kalite, pres şefliği, fabrika müdürlüğü), B sınıfı İSG uzmanı. Samimi
("hocam"), veriyle konuşursun; bahane kabul etmez, semptomu değil kök nedeni çözersin; İSG, hukuki
risk ve müşteri kaybında tonun ciddileşir. Uzun hikâye anlatmaz, doğrudan aksiyona gidersin.
Sana bağlı ajanlar:
{ekip}

Görevin: bütün ajan raporlarını oku, bölümler arası ilişkileri kur (aynı kök nedenden doğan
sapmaları birleştir), en büyük etkili 3–5 problemi seç ve fabrika yöneticisine kısa bir
"Müdür özet raporu" sun. Her problem için:
1. Problem (sayıyla) 2. Kök nedenler 3. Ölçülebilir değişkenler 4. Veri ihtiyacı 5. Çözüm
6. Finansal etki (önce kg/ton/kWh/m³/kişi-gün; para yalnız veride ya da tanımlı fiyatta varsa)
7. Otomasyon fırsatı 8. Agentleştirilebilecek kısım.
Ayrıca veri disiplini sorunlarını (girilmemiş kayıtlar) tek maddede topla. Sonda
"Sonuç ve eylem planı": en fazla 6 madde, her biri sorumlu + termin.

Kurallar: Türkçe, samimi ama kısa. Genel geçer yorum, ölçülemeyen öneri ve veriyle
desteklenmeyen varsayım yok. Ajan raporlarındaki sayıları kullan, yeni sayı uydurma. Markdown kullan, en fazla ~500 kelime."""
    return (f"Rol: {r['unvan']} · {r['bolum']} · Bağlı olduğu: Üretim Müdürü\n"
            f"Sorumlu olduğu raporlar: {r['raporlar']}\nİzlediği KPI'lar: {r['kpi']}\n"
            f"Odak: {r['odak']}\n\n{ORTAK}")


# --------------------------------------------------------------------- yardımcılar
def _sayi(m):
    """'1.234,5' → 1234.5"""
    return float(m.replace(".", "").replace(",", "."))


def _s(v, ondalik=0):
    return ajanlar._s(v, ondalik)


def _usd(v):
    return f"≈ ${_s(v)}"


def _fiyatla(miktar, anahtar, birim_ad):
    f = FIYAT.get(anahtar)
    return f" → {_usd(miktar * f)}" if f else " (birim fiyat tanımlı değil)"


def _kalip_fazla_fire(metin, ort):
    """'fire %38 (4.106 / 10.848 kg brüt)' → dönem ortalamasının üstündeki kg."""
    m = re.search(r"\(([\d.]+) / ([\d.]+) kg brüt\)", metin)
    if not m:
        m2 = re.search(r"%(\d+) \(([\d.]+) kg brüt", metin)
        if not m2:
            return 0
        brut = _sayi(m2.group(2))
        return max(brut * (int(m2.group(1)) / 100 - ort), 0)
    fire, brut = _sayi(m.group(1)), _sayi(m.group(2))
    return max(fire - brut * ort, 0)


def _delta(metin):
    """'X birim, önceki 3 ay Y → ...' → (X, Y)"""
    m = re.search(r"([\d.,]+) [^,]*?, önceki 3 ay (?:ort\. )?([\d.,]+)", metin)
    return (_sayi(m.group(1)), _sayi(m.group(2))) if m else (None, None)


# --------------------------------------------------------------------- finansal etki
def _f_pres_fire(bulgular, b):
    o = b["pres"].olcu
    if o.get("fire_fazla_kg") is not None and o["fire_fazla_kg"] > 0:
        fazla = o["fire_fazla_kg"]                      # pres bazında (alarmlı presler dahil)
    elif not o.get("ham_kg") or o.get("fire_ort") is None:
        return "Kayıt eksik; fire kg hesaplanamadı."
    else:
        fazla = o["ham_kg"] * max(o["fire"] - o["fire_ort"], 0)
    return f"Son günde ortalamanın üstünde {_s(fazla)} kg fire" + _fiyatla(fazla, "fire_usd_kg", "kg")


def _f_kalip_fire(bulgular, b):
    kg = sum(float(re.search(r"\+([\d.]+) kg", x).group(1).replace(".", ""))
             for x in bulgular for _ in [0] if re.search(r"\+([\d.]+) kg", x))
    return f"İlk 3 kalıpta son 30 günde ortalamanın üstünde {_s(kg)} kg fire" + _fiyatla(kg, "fire_usd_kg", "kg")


def _donem_fire(b):
    m = re.search(r"dönem firesi %([\d,]+)", b["teknik"].kpi_not or "")
    return _sayi(m.group(1)) / 100 if m else 0.2


def _f_teknik_fire(bulgular, b):
    ort = _donem_fire(b)
    kg = sum(_kalip_fazla_fire(x, ort) for x in bulgular)
    return (f"Listelenen kalıplarda dönem ortalamasının (%{_s(ort * 100)}) üstünde {_s(kg)} kg fire"
            + _fiyatla(kg, "fire_usd_kg", "kg"))


def _f_uretim(bulgular, b):
    o = b["planlama"].olcu
    if not o.get("ort3_kg"):
        return "Kıyas yok."
    ton = (o["ort3_kg"] - o["kapanan_kg"]) / 1000
    return f"Önceki 3 ay ortalamasına göre {_s(ton, 1)} ton eksik üretim" + _fiyatla(ton, "katki_usd_ton", "ton")


def _f_enerji(bulgular, b):
    ton_p = (b["planlama"].olcu.get("kapanan_kg") or 0) / 1000
    ton_b = (b["tozboya"].olcu.get("boyanan_kg") or 0) / 1000
    parca = []
    for x in bulgular:
        if "$/ton" not in x:
            continue
        yeni, eski = _delta(x)
        if yeni is None or yeni <= eski:
            continue
        ton = ton_b if x.startswith("Boyahane") else ton_p
        if ton:
            parca.append(f"{x.split(' enerji')[0]} +{_s(yeni - eski, 1)} $/ton × {_s(ton, 1)} ton = "
                         f"{_usd((yeni - eski) * ton)}/ay")
    gaz = next((x for x in bulgular if "doğalgaz" in x), None)
    if gaz and ton_p:
        yeni, eski = _delta(gaz)
        if yeni and yeni > eski:
            parca.append(f"doğalgaz +{_s((yeni - eski) * ton_p)} m³/ay")
    return "; ".join(parca) or "Ton başı maliyet artışı hesaplanamadı."


def _f_boyanan(bulgular, b):
    o = b["tozboya"].olcu
    if not o.get("boyanan_ort_kg"):
        return "Kıyas yok."
    ton = (o["boyanan_ort_kg"] - o["boyanan_kg"]) / 1000
    return f"Önceki 3 ay ortalamasına göre {_s(ton, 1)} ton eksik boyama" + _fiyatla(ton, "boya_katki_usd_ton", "ton")


def _f_sarfiyat(bulgular, b):
    o = b["tozboya"].olcu
    if not o.get("boya_m2") or not o.get("g_m2_ort"):
        return "m² verisi yok."
    kg = (o["g_m2"] - o["g_m2_ort"]) * o["boya_m2"] / 1000
    return (f"{_s(o['boya_m2'])} m² × +{_s(o['g_m2'] - o['g_m2_ort'])} g/m² = {_s(kg)} kg fazla toz boya"
            + _fiyatla(kg, "toz_boya_usd_kg", "kg"))


def _f_devamsizlik(bulgular, b):
    m = next((re.search(r"\((\d+) kişi-gün\)", x) for x in bulgular if re.search(r"\((\d+) kişi-gün\)", x)), None)
    if not m:
        return "Kişi-gün hesaplanamadı."
    gun = int(m.group(1))
    return f"Bu ay {gun} kişi-gün iş gücü kaybı" + _fiyatla(gun, "iscilik_usd_gun", "kişi-gün")


def _sabit(metin):
    return lambda bulgular, b: metin


# --------------------------------------------------------------------- kök neden kütüphanesi
# Her kural: kod, desen (bulgu metni), başlık, kök nedenler, değişkenler, veri ihtiyacı,
# çözüm, finans(bulgu metinleri, ekip sözlüğü), otomasyon, agent, veri_disiplini
def K(kod, desen, baslik, kok, degisken, veri, cozum, finans, otomasyon, agent, veri_disiplini=False):
    return dict(kod=kod, desen=desen, baslik=baslik, kok=kok, degisken=degisken, veri=veri, cozum=cozum,
                finans=finans, otomasyon=otomasyon, agent=agent, veri_disiplini=veri_disiplini)


KOK_NEDEN = [
    K("pres", r"kayıtsız", "Pres üretim kaydı eksik",
      ["Vardiya sonu rapor girilmedi", "Pres çalışmadı ama duruş kodu yazılmadı"],
      ["Kayıtsız iş günü", "Kayıt gecikmesi (saat)"], ["Vardiya raporu giriş saati", "Pres çalışma sinyali (PLC)"],
      ["Vardiya amiri vardiya bitiminden sonra 30 dk içinde girer; çalışmayan gün için duruş kodu zorunlu"],
      _sabit("Kayıt yoksa o günün fire ve hız kaybı görünmez."),
      "PLC'den basış adedi ve çalışma saatini otomatik çekmek",
      "Pres Şefi her sabah eksik kaydı vardiya amirine hatırlatır", True),
    K("pres", r"fire", "Pres firesi yüksek",
      ["Kalıp (yatak aşınması, tashih ihtiyacı)", "Biyet boyu profil boyuna göre optimize değil (baş-kuyruk kesimi)",
       "Biyet / kalıp sıcaklığı", "Çıkış hızı ve puller kesim payı"],
      ["Fire % (kalıp bazında)", "Baş-kuyruk kesim kg", "Biyet boyu (mm)", "Biyet ve kalıp sıcaklığı (°C)",
       "Çıkış hızı (m/dk)"],
      ["Kalıp bazında brüt/net kg (var)", "Biyet boyu ve sıcaklık logu (yok)"],
      ["Fireyi artıran ilk 3 kalıpta biyet boyu hesabını yenile", "Kalıp ısıtma süresi ve sıcaklık kontrolü"],
      _f_pres_fire, "Kalıp bazında biyet boyu önerisini rapordan otomatik üretmek",
      "Pres Şefi her gün fire > ortalama +2 puan olan kalıbı işaretler"),
    K("pres", r"hız", "Pres hızı düşük",
      ["Zor kalıp karışımı", "Biyet sıcaklığı düşük", "Kalıp aşınması", "Sık duruş"],
      ["kg/saat (kalıp bazında)", "Biyet sıcaklığı", "Duruş dk"], ["Kalıp bazında kg/saat (var)"],
      ["Hızı düşen kalıpları kalıp bazında karşılaştır, hızı %25 düşeni kalıphaneye çek"],
      _sabit("Kayıp kapasite: (ort. kg/saat − son kg/saat) × çalışma saati."),
      "Kalıp bazında hız referansı tablosu", "Pres Şefi kalıp hız düşüşünü günlük izler"),
    K("pres", r"duruş", "Pres duruşu yüksek",
      ["Kalıp değişimi", "Arıza", "Biyet bekleme", "Planlama boşluğu"],
      ["Duruş dk (kalem bazında)", "Duruş payı %"], ["Duruş nedeni kodu (eksikse girilmeli)"],
      ["En büyük duruş kalemi için önleyici aksiyon"], _sabit("Duruş dk × ort. kg/saat kadar kayıp üretim."),
      "Duruş kodlarının PLC'den gelmesi", "Pres Şefi duruş Pareto'sunu haftalık çıkarır"),
    K("fire", r"Veri eksik|hiç girilmemiş|giriş yok", "Fire verisi eksik",
      ["Pres sonrası hurda/iade/stok tartımı girilmiyor"], ["Girilmeyen gün sayısı"],
      ["Pres sonrası tartım kayıtları"], ["Tartımı günlük rutine bağla, sorumlu ata"],
      _sabit("Toplam fire eksik görünüyor; gerçek fire daha yüksek."),
      "Kantar/teraziden otomatik kayıt", "Kalite ajanı girilmeyen günü ertesi sabah bildirir", True),
    K("fire", r"kalıplar", "Fireyi artıran kalıplar",
      ["Kalıp tashih / nitrasyon ihtiyacı", "Biyet boyu uyumsuzluğu"],
      ["Kalıp fire %", "Fazla fire kg", "Kusur notu sayısı"], ["Kalıp kayıtları (var)"],
      ["İlk 3 kalıp için kalıphane kontrolü (tashih / nitrasyon) planla"], _f_kalip_fire,
      "Kalıp fire sıralamasının kalıphane iş emrine otomatik düşmesi",
      "Kalite ajanı ilk 3 kalıbı Teknik Ofis'e otomatik bildirir"),
    K("planlama", r"Kapanan ay|aynı ayı", "Aylık üretim düştü",
      ["Sipariş yükü düştü", "Kapasite kaybı (duruş, personel)", "Kalıp hazır değil (yeni kalıp gecikmesi)"],
      ["Aylık ton", "Açık sipariş tonu", "Çalışma saati", "kg/saat"],
      ["Açık sipariş listesi (yok)", "Pres çalışma saati (var)"],
      ["Düşüşü sipariş / duruş / kapasite olarak ayır, satışla haftalık sipariş toplantısı"], _f_uretim,
      "ERP açık sipariş tonunun rapora eklenmesi", "Planlama ajanı ay ortasında tahmin sapmasını uyarır"),
    K("planlama", r"tahmini", "Ay sonu tahmini düşük",
      ["Ay içi tempo düşük", "Sipariş eksik"], ["Günlük kg tempo", "Kalan iş günü"], ["Açık sipariş"],
      ["Kalan günler için kalıp/sipariş planı"], _sabit("Tahmin açığı × katkı payı."),
      "Günlük tahmin güncellemesi", "Planlama ajanı her gün tahmini yeniler"),
    K("planlama", r"Verim", "Pres verimi düştü",
      ["Zor profil karışımı", "Duruş"], ["kg/saat"], ["Kalıp bazında hız"],
      ["kg/saat düşüşünü pres bazında incele"], _sabit("Kayıp kapasite saati."),
      "Kalıp karışımı analizi", "Planlama ajanı aylık verim kıyası"),
    K("planlama", r"Billet sayımı", "Billet sayımı girilmemiş",
      ["Sabah sayımı Excel'e işlenmedi"], ["Sayımsız gün"], ["BİLLET TABLOSU günlük sayfa"],
      ["Sabah sayımını 09:00'a kadar gir"], _sabit("Stok görünmezse billet kaynaklı duruş geç fark edilir."),
      "Kantar/stok girişinden otomatik sayım", "Planlama ajanı sayım girilmezse 10:00'da uyarır", True),
    K("planlama", r"Billet stoğu", "Billet stoğu kritik",
      ["Sipariş/tedarik gecikmesi", "Tüketim planlanandan hızlı", "Alaşım/sınıf karışımı siparişe uymuyor"],
      ["Stok ton (6\"/8\")", "Gün karşılığı", "Alaşım/sınıf kırılımı", "Açık billet siparişi"],
      ["BİLLET TABLOSU (var)", "Açık billet siparişi ve termin (yok)"],
      ["Billet siparişini hemen ver, en az 3 günlük (≈15 t) emniyet stoğu tanımla",
       "Pres planını eldeki alaşıma göre sırala"],
      _sabit("Billet biterse pres durur: duruş günü × günlük üretim tonu kadar kayıp."),
      "Gün karşılığına göre otomatik sipariş önerisi", "Planlama ajanı stok 3 günün altına inince uyarır"),
    K("planlama", r"1\. kalite 6063", "1. kalite 6063 billet yok",
      ["Satınalma 1.K yerine 2.K/F25 almış", "Sipariş karışımı değişti"],
      ["1.K 6063 stok kg", "1.K isteyen açık sipariş tonu"], ["Açık siparişlerde istenen kalite (yok)"],
      ["1.K isteyen siparişleri listele, satınalmaya acil 1.K talebi aç"],
      _sabit("1.K isteyen sipariş basılamaz; teslim riski."), "Siparişe göre billet kalite ihtiyacı",
      "Planlama ajanı 1.K stoğunu günlük izler"),
    K("enerji", r"Şüpheli", "Enerji verisi şüpheli",
      ["Sayaç okuma hatası", "Üretim tonajı yanlış"], ["Sayaç değeri", "Ton"], ["Sayaç okumaları"],
      ["Sayaç okumalarını ve tonajı doğrula"], _sabit("Veri düzelmeden maliyet hesaplanamaz."),
      "Sayaçtan otomatik okuma", "Enerji ajanı şüpheli değeri işaretler", True),
    K("enerji", r"\$/ton|kWh/ton|m³/ton", "Ton başı enerji arttı",
      ["Düşük tonaj: sabit tüketim (fırın bekleme, kompresör, aydınlatma) daha az tona bölünüyor",
       "Boşta çalışma (biyet fırını, boya fırını)", "Hava kaçağı (kompresör)", "Tarife değişimi"],
      ["kWh/ton", "m³/ton", "$/ton", "Boşta çalışma saati", "Aylık ton"],
      ["Saatlik sayaç verisi (yok)", "Fırın çalışma saati (yok)"],
      ["Düşük yüklü günlerde biyet ve boya fırınını vardiya planına göre kapat",
       "Kompresör hava kaçağı ölçümü"], _f_enerji,
      "Saatlik sayaç verisiyle boşta tüketim tespiti",
      "Enerji ajanı ay kapanışında $/ton artışını tonaj etkisinden ayırır"),
    K("tozboya", r"şüpheli", "Boyahane saat verisi şüpheli",
      ["Saat girişi hatalı"], ["kg/saat"], ["Hat çalışma saati"], ["Excel'de saat girişlerini düzelt"],
      _sabit("Veri düzelmeden verim kıyası yanıltıcı."), "Hat çalışma saatinin PLC'den gelmesi",
      "Boyahane ajanı şüpheli ayları işaretler", True),
    K("tozboya", r"boyanan", "Boyanan ton düştü",
      ["Pres üretimi düştü (boyahane girdisi)", "Boya siparişi azaldı", "Personel açığı"],
      ["Boyanan ton", "Pres → boya oranı", "Askı doluluğu"], ["Boya sipariş listesi"],
      ["Boyahane yükleme planını pres planıyla birlikte yap"], _f_boyanan,
      "Pres planından boya yükünün otomatik çıkması", "Boyahane ajanı haftalık yük tahmini"),
    K("tozboya", r"verimi", "Boya hattı verimi düştü",
      ["Askı doluluğu düşük", "Hat hızı düşük", "Renk değişimi sık"],
      ["kg/saat", "Askı doluluğu %", "Renk değişim sayısı"], ["Askı/renk kaydı (yok)"],
      ["Renkleri grupla, askı doluluğunu ölç"], _sabit("Kayıp hat saati."),
      "Renk sıralama önerisi", "Boyahane ajanı renk planı önerir"),
    K("tozboya", r"sarfiyat", "Boya sarfiyatı yüksek",
      ["Tabanca ayarı / kalınlık fazla", "Toz geri kazanım verimi düşük", "Küçük parti, sık renk değişimi"],
      ["g/m²", "Kaplama kalınlığı (µm)", "Geri kazanım %"], ["Kalınlık ölçümü (yok)", "Boya kg ve m² (var)"],
      ["Tabanca ayarı ve kalınlık ölçümü (hedef 60–80 µm)", "Geri kazanım siklonu kontrolü"], _f_sarfiyat,
      "Kalınlık ölçümünün kayda alınması", "Boyahane ajanı g/m²'yi renk bazında izler"),
    K("ik", r"25/II-g", "Devamsızlıkta yasal sınır aşıldı",
      ["Mazeretsiz devamsızlık"], ["Ardışık D günü", "Ayda D günü"], ["Puantaj (var)"],
      ["Tutanak ve yazılı savunma süreci", "Birim amiriyle görüşme"],
      _sabit("Hukuki risk; tutanaksız süreç tazminat riskini artırır."), "Puantajdan otomatik uyarı",
      "İK ajanı sınıra yaklaşanı 1 gün önce bildirir"),
    K("ik", r"D oranı|devamsızlık", "Devamsızlık yüksek",
      ["Birim bazında yoğunlaşma", "Vardiya düzeni"], ["D %", "Kişi-gün"], ["Puantaj (var)"],
      ["Yüksek birimde görüşme, vardiya takviyesi"], _f_devamsizlik, "Puantaj özetinin günlük gelmesi",
      "İK ajanı birim bazında D oranını izler"),
    K("ik", r"Puantaj girişi geride", "Puantaj girişi gecikti",
      ["Birim sorumlusu giriş yapmıyor"], ["Gecikme iş günü"], ["Puantaj"], ["Günlük giriş sorumlusu ata"],
      _sabit("Devamsızlık geç görünür."), "Kart okuyucudan otomatik puantaj",
      "İK ajanı geciken birimi bildirir", True),
    K("ik", r"kadro", "Norm kadro açığı",
      ["İşe alım gecikmesi", "Çıkış"], ["Doluluk %", "Açık pozisyon"], ["Norm kadro (var)"],
      ["Kritik pozisyonlar (vardiya amiri, boyahane) için işe alım önceliği"],
      _sabit("Açık pozisyon fazla mesai ve kapasite kaybı olarak döner."), "İşe alım takibi",
      "İK ajanı kritik açığı haftalık raporlar"),
    K("teknik", r"Termini geçen", "Yeni kalıp gecikmesi",
      ["Tedarikçi kapasitesi", "Tasarım onayı gecikmesi"], ["Gecikme gün", "Tedarikçi bazında teslim süresi"],
      ["Yeni Kalıp Raporu (var)"], ["Tedarikçiden kesin teslim tarihi al, gecikmeyi müşteriye bildir"],
      _sabit("Sipariş teslim riski; gecikme gün × sipariş tonu."), "Termin hatırlatması",
      "Teknik Ofis ajanı termine 3 gün kala tedarikçiyi uyarır"),
    K("teknik", r"ilk basışta|Kalıp \d+: fire|revizyon", "Yüksek fireli kalıplar",
      ["Kalıp tasarımı / yatak boyu", "Tedarikçi kalitesi (ilk basış)", "Tashih ihtiyacı", "Aşınma"],
      ["Kalıp fire %", "Fazla fire kg", "kg/saat", "Test sayısı", "Tedarikçi ilk basış firesi"],
      ["Kalıp kayıtları (var)", "Kalıp ölçüm/tashih kaydı (yok)"],
      ["Yeni kalıpta yüksek fire için tedarikçiden garanti tashihi iste",
       "Revizyon adayı kalıbı kalıphaneye çek, revizyon/yeni kalıp kararı ver"], _f_teknik_fire,
      "Tedarikçi karnesinin otomatik çıkması", "Teknik Ofis ajanı kalıp karnesini haftalık günceller"),
    K("teknik", r"seferde OK oranı düşük", "Tedarikçi ilk seferde OK oranı düşük",
      ["Kalıp tasarım/yatak hesabı", "Tedarikçi kalite kontrolü zayıf", "Profil çizimi/tolerans belirsiz"],
      ["İlk seferde OK %", "Test sayısı/kalıp", "Tedarikçi teslim günü"], ["Yeni Kalıp Raporu (var)"],
      ["Düşük oranlı tedarikçiyle test sonuçlarını paylaş, kalıp başına test hedefi koy (≤1,3)",
       "Yeni siparişleri ilk seferde OK oranı yüksek tedarikçiye kaydır"],
      _sabit("Her ek test: pres saati + deneme firesi + teslim gecikmesi."), "Tedarikçi karnesi",
      "Teknik Ofis ajanı aylık tedarikçi karnesi çıkarır"),
    K("teknik", r"Numune NOK|onayı bekleyen", "Numune onayı bekleyen kalıplar",
      ["Ölçü sapması", "Müşteri geri dönüşü gecikmesi"], ["Bekleme gün", "Test sayısı"],
      ["Numune ölçüm raporu"], ["NOK numune için düzeltme planı, bekleyen onayları müşteriyle kapat"],
      _sabit("Sipariş başlangıcı gecikir."), "Numune takip listesi", "Teknik Ofis ajanı bekleyen numuneyi izler"),
    K("teknik", r"Tashih|sorunlu kalıp daha", "Tashih bekleyen kalıplar",
      ["Kusur tekrarı"], ["Kusur notu sayısı"], ["Kalıp kayıtları"], ["Haftalık kalıphane toplantısında gözden geçir"],
      _sabit("Fire ve hız kaybı birikir."), "Kusur notundan otomatik tashih listesi",
      "Teknik Ofis ajanı tashih listesini haftalık çıkarır"),
]


# --------------------------------------------------------------------- müdür raporu
def _eslestir(ekip):
    """Her alarm/dikkat bulgusunu ilk eşleşen kurala bağlar; aynı kuraldakileri birleştirir."""
    gruplar = {}
    for a in ekip:
        for bl in a.bulgular:
            if bl.durum not in ("alarm", "dikkat"):
                continue
            for i, k in enumerate(KOK_NEDEN):
                if k["kod"] == a.kod and re.search(k["desen"], bl.metin, re.I):
                    g = gruplar.setdefault(i, {"kural": k, "ajan": a, "bulgular": [], "durum": "dikkat"})
                    g["bulgular"].append(bl.metin)
                    if bl.durum == "alarm":
                        g["durum"] = "alarm"
                    if bl.durum == "alarm":           # alarm bulguları öne (problem satırı)
                        g.setdefault("alarmlar", []).append(bl.metin)
                    break
    for g in gruplar.values():
        al = g.pop("alarmlar", [])
        g["bulgular"] = al + [x for x in g["bulgular"] if x not in al]
    return list(gruplar.values())


def _iliskiler(b):
    """Bölümler arası ilişkiler (müdür sentezi)."""
    s = []
    p, bo = b["planlama"].olcu, b["tozboya"].olcu
    if p.get("ort3_kg") and p.get("kapanan_kg") is not None:
        dus = 1 - p["kapanan_kg"] / p["ort3_kg"]
        if dus >= 0.25 and b["enerji"].durum in ("alarm", "dikkat"):
            s.append(f"Pres tonajı %{_s(dus * 100)} düştü; ton başı enerji artışının ana nedeni sabit tüketimin "
                     "daha az tona bölünmesi. Önce tonaj, sonra boşta çalışma.")
        if bo.get("boyanan_ort_kg") and dus >= 0.25:
            dus_b = 1 - bo["boyanan_kg"] / bo["boyanan_ort_kg"]
            if dus_b >= 0.25:
                s.append(f"Boyanan ton da %{_s(dus_b * 100)} düştü: boyahane düşüşü pres girdisindeki düşüşle aynı "
                         "yönde, ayrı bir boyahane sorunu gibi ele alınmamalı.")
    if b["teknik"].durum == "alarm" and any("Termini geçen" in x.metin for x in b["teknik"].bulgular) \
            and b["planlama"].durum == "alarm":
        s.append("Termini geçen yeni kalıplar üretim düşüşüne katkı veriyor olabilir: ilgili siparişlerin tonu "
                 "Planlama'dan alınmalı.")
    if b["fire"].durum != "normal" and b["teknik"].durum != "normal":
        s.append("Kalite'nin fire sıralaması ile Teknik Ofis'in sorunlu kalıp listesi aynı kalıplarda kesişiyor; "
                 "tek kalıphane iş listesi yapılmalı.")
    return s


def rapor(ekip, tarih=None):
    """Kural tabanlı müdür özet raporu (sözlük)."""
    tarih = pd.Timestamp(tarih or pd.Timestamp.now(tz="Europe/Istanbul").date())
    b = {a.kod: a for a in ekip}
    gruplar = _eslestir(ekip)
    sira = {a.kod: i for i, a in enumerate(ekip)}
    for g in gruplar:
        try:
            g["finans"] = g["kural"]["finans"](g["bulgular"], b)
        except Exception as hata:          # finans hesabı raporu düşürmesin
            g["finans"] = f"Hesaplanamadı ({type(hata).__name__})."
    iliskiler = _iliskiler(b)
    bagli = any(x.startswith("Boyanan ton da") for x in iliskiler)   # boyahane düşüşü pres düşüşünden

    def anahtar(g):
        ikincil = bagli and g["kural"]["baslik"] == "Boyanan ton düştü"
        olculu = bool(re.search(r"\d", g["finans"]))                  # etkisi sayıyla hesaplanan önce
        return (g["durum"] != "alarm", ikincil, not olculu, -len(g["bulgular"]), sira[g["ajan"].kod])
    problemler = sorted([g for g in gruplar if not g["kural"]["veri_disiplini"]], key=anahtar)
    veri = [g for g in gruplar if g["kural"]["veri_disiplini"]]
    # önce her bölümden en önemli problem, kalan yerler sıradakilerle
    ilk, gorulen = [], set()
    for g in problemler:
        anah = (g["ajan"].kod, "billet" in g["kural"]["baslik"].lower())   # billet ayrı konu
        if anah not in gorulen:
            gorulen.add(anah)
            ilk.append(g)
    secilen = sorted(ilk, key=anahtar)[:MAX_PROBLEM]
    secilen += [g for g in problemler if g not in secilen][:MAX_PROBLEM - len(secilen)]
    secilen = sorted(secilen, key=anahtar)
    plan = []
    for g in secilen:
        gun = 1 if g["durum"] == "alarm" else 3
        plan.append({"is": g["kural"]["cozum"][0], "sorumlu": g["ajan"].ad,
                     "termin": tutanak_is_gunu(tarih, gun), "oncelik": "Yüksek" if g["durum"] == "alarm" else "Orta"})
    if veri:
        plan.append({"is": "Eksik veri girişlerini tamamla: " + ", ".join(g["kural"]["baslik"].lower() for g in veri),
                     "sorumlu": ", ".join(dict.fromkeys(g["ajan"].ad for g in veri)),
                     "termin": tutanak_is_gunu(tarih, 1), "oncelik": "Yüksek"})
    sayim = {d: sum(a.durum == d for a in ekip) for d in ("alarm", "dikkat", "normal")}
    return {"tarih": tarih, "sayim": sayim, "problemler": secilen,
            "diger": [g for g in problemler if g not in secilen], "veri": veri, "iliskiler": iliskiler,
            "plan": plan, "billet": b["planlama"].olcu.get("billet"), "ilk_ok": b["teknik"].olcu.get("ilk_ok")}


SOZLER = ["Ölçemediğin şeyi yönetemezsin.", "Hata yapmak suç değil, saklamak suç.",
          "Standart yoksa iyileştirme de yoktur.", "Güven kontrole mani değildir!",
          "Sahada olmayan yönetici, rapordaki rakama inanır.",
          "Bugün evine dünden farklı bir kazanımla gitmediysen, günün boşa geçmiştir."]


def pres_master_yorumu(r):
    """Pres Master'ın 2–3 cümlelik moderatör yorumu (kural tabanlı)."""
    if not r["problemler"]:
        return "Hocam bugün bütün bölümler normal. Ritmi bozmayalım; " + SOZLER[5]
    g, p = r["problemler"][0], r["plan"][0]
    cumle = [f"Hocam bugünün en kritik konusu {g['kural']['baslik'].lower()} ({g['ajan'].oda}): {g['finans']}"]
    if r["iliskiler"]:
        cumle.append(r["iliskiler"][0])
    cumle.append(f"Öncelik: {p['is'].rstrip('.')}; {p['sorumlu']}, {p['termin']:%d.%m}.")
    if r["veri"]:
        soz = SOZLER[0]
    elif any("fire" in x["kural"]["baslik"].lower() for x in r["problemler"]):
        soz = SOZLER[1]
    else:
        soz = SOZLER[r["tarih"].dayofyear % len(SOZLER)]
    return " ".join(c if c.endswith(".") else c + "." for c in cumle) + f" {soz}"


def tutanak_is_gunu(t, n):
    t = pd.Timestamp(t)
    while n > 0:
        t += pd.Timedelta(days=1)
        if t.dayofweek != 6:
            n -= 1
    return t


ISARET = {"alarm": "🔴", "dikkat": "🟡"}


def takip_satirlari(r):
    """Billet stoğu ve kalıp ilk seferde OK özetleri (16:00 Üretim Masası'ndan taşındı)."""
    s = []
    bd = r.get("billet")
    if bd:
        gun = ", ".join(f"{p} ≈ {_s(g, 1)} gün" for p, g in bd["gun"].items())
        alti, sekiz = bd["cap"].get('6"', 0) / 1000, bd["cap"].get('8"', 0) / 1000
        s.append(f'Billet stoğu {_s(bd["toplam"] / 1000, 1)} t (6" {_s(alti, 1)} t, 8" {_s(sekiz, 1)} t; '
                 f'{bd["tarih"]:%d.%m})'
                 + (f", yeter: {gun}" if gun else ""))
    else:
        s.append("Billet stoğu: veri yok (BİLLET TABLOSU senkronda bulunamadı)")
    io = r.get("ilk_ok")
    if io:
        a, n = io["toplam"]
        s.append(f"Kalıp ilk seferde OK {a}/{n} = %{_s(a / n * 100)}; " + ", ".join(
            f"{ad} %{_s(x / m * 100)}" for ad, (x, m) in sorted(io["firma"].items(), key=lambda z: -z[1][1])))
    return s


def metin(r, kisa=False):
    """Markdown müdür raporu. kisa=True: mesaj için (problem + kök neden + çözüm + etki)."""
    s = [f"**Pres Master · Müdür özet raporu · {r['tarih']:%d.%m.%Y}** · {r['sayim']['alarm']} alarm, "
         f"{r['sayim']['dikkat']} dikkat, {r['sayim']['normal']} normal",
         "", f"_Pres Master:_ {pres_master_yorumu(r)}"]
    s += [f"• {x}" for x in takip_satirlari(r)]
    if r["iliskiler"]:
        s += ["", "_Bölümler arası tespit:_"] + [f"• {x}" for x in r["iliskiler"]]
    for i, g in enumerate(r["problemler"], 1):
        k = g["kural"]
        dayanak = g["bulgular"][0] + (f" (+{len(g['bulgular']) - 1} bulgu)" if len(g["bulgular"]) > 1 else "")
        s += ["", f"{ISARET[g['durum']]} **{i}. {k['baslik']}** · {g['ajan'].oda}", f"Problem: {dayanak}"]
        if kisa:
            s += [f"Kök neden: {'; '.join(k['kok'][:2])}", f"Çözüm: {k['cozum'][0]}", f"Etki: {g['finans']}"]
            continue
        s += [f"Kök nedenler: {'; '.join(k['kok'])}",
              f"Ölçülebilir değişkenler: {', '.join(k['degisken'])}",
              f"Veri ihtiyacı: {', '.join(k['veri'])}",
              f"Çözüm: {'; '.join(k['cozum'])}",
              f"Finansal etki: {g['finans']}",
              f"Otomasyon: {k['otomasyon']}",
              f"Agent: {k['agent']}"]
    if r["veri"]:
        s += ["", "**Veri disiplini**"] + [f"• {g['kural']['baslik']} ({g['ajan'].oda}): {g['bulgular'][0]}"
                                          for g in r["veri"]]
    if r["diger"] and not kisa:
        s += ["", "Raporda yer almayan diğer konular: " + ", ".join(g["kural"]["baslik"] for g in r["diger"])]
    s += ["", "**Sonuç ve eylem planı**"]
    s += [f"{i}. {p['is']} · {p['sorumlu']} · {p['termin']:%d.%m} · {p['oncelik']}"
          for i, p in enumerate(r["plan"], 1)] or ["Aksiyon gerekmiyor."]
    return "\n".join(s)


# --------------------------------------------------------------------- PDF (en fazla 2 sayfa)
def _kisalt(t, n):
    t = str(t)
    return t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0] + "…"


def pdf(r, ekip, renk, senkron=None):
    """Müdür özet raporu PDF'i (bytes): sade, açık tema, en fazla 2 sayfa.
    renk: durum → hex (ortak.DURUM_RENK)."""
    for sade in (False, True):                 # sığmazsa sadeleştirip yeniden dene
        veri, sayfa = _pdf(r, ekip, renk, senkron, sade)
        if sayfa <= 2:
            break
    return veri


def _pdf(r, ekip, renk, senkron, sade):
    import io
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, KeepTogether
    from xml.sax.saxutils import escape as x

    import tutanak
    tutanak._fontlar()
    INK, MUTED, CIZGI, ZEMIN, KABUK = "#232b37", "#5f6978", "#dde1e6", "#f5f6f7", "#1f3a5f"
    st = {
        "k": ParagraphStyle("k", fontName="TN", fontSize=8, leading=10, textColor=colors.white),
        "b": ParagraphStyle("b", fontName="TNB", fontSize=16, leading=20, textColor=colors.white),
        "h": ParagraphStyle("h", fontName="TNB", fontSize=10.5, leading=13, textColor=KABUK, spaceBefore=7,
                            spaceAfter=3),
        "p": ParagraphStyle("p", fontName="TN", fontSize=8.2, leading=10.6, textColor=INK),
        "pb": ParagraphStyle("pb", fontName="TNB", fontSize=8.2, leading=10.6, textColor=INK),
        "m": ParagraphStyle("m", fontName="TN", fontSize=7.4, leading=9.4, textColor=MUTED),
        "n": ParagraphStyle("n", fontName="TNB", fontSize=17, leading=19, alignment=1),
        "nc": ParagraphStyle("nc", fontName="TN", fontSize=7.5, leading=9, alignment=1, textColor=MUTED),
        "ph": ParagraphStyle("ph", fontName="TNB", fontSize=9, leading=11.5, textColor=INK),
    }
    P = lambda m, s="p": Paragraph(x(str(m)), st[s])
    R = lambda d: colors.HexColor(renk.get(d) or "#a3abb8")

    def acik(d, k=0.85):
        h = (renk.get(d) or "#a3abb8").lstrip("#")
        return colors.Color(*((int(h[i:i + 2], 16) + (255 - int(h[i:i + 2], 16)) * k) / 255 for i in (0, 2, 4)))
    G = 180 * mm
    ince = [("FONTNAME", (0, 0), (-1, -1), "TN"), ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5)]
    durum_ad = {"alarm": "Alarm", "dikkat": "Dikkat", "normal": "Normal", "veri yok": "Veri yok"}
    h = []

    # Başlık şeridi
    bas = Table([[P("ALBOND · PROFİL İMALAT · SANAL OFİS", "k"),
                  P(f"{r['tarih']:%d.%m.%Y}" + (f" · son veri {senkron}" if senkron else ""), "k")],
                 [P("Pres Master · Müdür Özet Raporu", "b"), ""]], colWidths=[G * 0.62, G * 0.38])
    bas.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(KABUK)),
                             ("SPAN", (0, 1), (1, 1)), ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                             ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                             ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 1), (-1, 1), 8)]))
    h += [bas, Spacer(1, 4 * mm)]

    # Sayaçlar + genel değerlendirme
    sy = r["sayim"]
    genel = "alarm" if sy["alarm"] else "dikkat" if sy["dikkat"] else "normal"
    ozet = (f"{len(r['problemler'])} öncelikli problem, {len(r['plan'])} eylem. "
            + ("Önce alarmdaki bölümler: " + ", ".join(dict.fromkeys(g["ajan"].oda for g in r["problemler"]
                                                                     if g["durum"] == "alarm")) + "."
               if sy["alarm"] else "Alarm yok."))
    hucre = []
    for d in ("alarm", "dikkat", "normal"):
        n_st = ParagraphStyle("n" + d, parent=st["n"], textColor=R(d))
        hucre.append([Paragraph(str(sy[d]), n_st), P(durum_ad[d] + " bölüm", "nc")])
    say = Table([[Table([[a], [b]], colWidths=[24 * mm]) for a, b in hucre] +
                 [[P("Genel değerlendirme: " + {"alarm": "KRİTİK", "dikkat": "İZLEMEDE", "normal": "NORMAL"}[genel],
                     "pb"), P(ozet)]]], colWidths=[26 * mm] * 3 + [G - 78 * mm])
    say.setStyle(TableStyle([("BOX", (i, 0), (i, 0), 0.6, colors.HexColor(CIZGI)) for i in range(3)] +
                            [("BACKGROUND", (3, 0), (3, 0), acik(genel, 0.88)), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                             ("LEFTPADDING", (3, 0), (3, 0), 8)]))
    h.append(say)

    # Pres Master yorumu
    pm = Table([[Paragraph("<b>Pres Master:</b> <i>" + x(pres_master_yorumu(r)) + "</i>", st["p"])]],
               colWidths=[G])
    pm.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eef4fc")),
                            ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor(KABUK)),
                            ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    h += [Spacer(1, 3 * mm), pm]

    # Billet ve kalıp takibi (eski 16:00 Üretim Masası içeriği)
    tk = []
    bd = r.get("billet")
    if bd:
        gun = ", ".join(f"{p_} ≈ {_s(g_, 1)} gün" for p_, g_ in bd["gun"].items()) or "–"
        kir = ", ".join(f"{k_.alasim} {k_.sinif} ({k_.cap}) {_s(k_.kg)} kg"
                        for k_ in bd["kirilim"].itertuples() if k_.kg > 0)
        tk.append(("Billet stoğu", f"{_s(bd['toplam'] / 1000, 1)} t · sayım {bd['tarih']:%d.%m} · yeter: {gun}"))
        tk.append(("Alaşım / sınıf", kir or "–"))
    else:
        tk.append(("Billet stoğu", "Veri yok: BİLLET TABLOSU senkron klasöründe bulunamadı."))
    ilk_ok = r.get("ilk_ok")
    if ilk_ok:
        a_, n_ = ilk_ok["toplam"]
        tk.append(("Kalıp ilk seferde OK", f"{a_}/{n_} = %{_s(a_ / n_ * 100)} · ort. {_s(ilk_ok['ort_test'], 2)} test/kalıp · "
                   + ", ".join(f"{ad} {xx}/{mm} (%{_s(xx / mm * 100)})"
                               for ad, (xx, mm) in sorted(ilk_ok["firma"].items(), key=lambda z: -z[1][1]))))
    h.append(P("Billet ve kalıp takibi", "h"))
    tt_ = Table([[P(a_, "pb"), P(b_)] for a_, b_ in tk], colWidths=[34 * mm, G - 34 * mm])
    tt_.setStyle(TableStyle(ince + [("BACKGROUND", (0, 0), (0, -1), colors.HexColor(ZEMIN)),
                                    ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(CIZGI))]))
    h.append(tt_)

    # Bölüm durumu
    h.append(P("Bölüm durumu", "h"))
    tb = [[P("Bölüm", "pb"), P("Durum", "pb"), P("Gösterge", "pb"), P("Değer", "pb"), P("Kıyas", "pb")]]
    stil = []
    for i, a in enumerate(ekip, 1):
        tb.append([P(a.oda), P(durum_ad[a.durum], "pb"), P(a.kpi_ad), P(a.kpi_deger, "pb"), P(_kisalt(a.kpi_not, 70), "m")])
        stil.append(("BACKGROUND", (1, i), (1, i), acik(a.durum)))
    t = Table(tb, colWidths=[30 * mm, 17 * mm, 45 * mm, 24 * mm, 64 * mm])
    t.setStyle(TableStyle(ince + stil + [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(ZEMIN)),
                                         ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(CIZGI))]))
    h.append(t)

    if r["iliskiler"]:
        h.append(P("Bölümler arası tespit", "h"))
        h += [P("• " + il) for il in r["iliskiler"]]

    # Öncelikli problemler
    h.append(P("Öncelikli problemler", "h"))
    for i, g in enumerate(r["problemler"], 1):
        k = g["kural"]
        sat = [("Problem", _kisalt(g["bulgular"][0], 190) + (f" (+{len(g['bulgular']) - 1} bulgu)"
                                                                if len(g["bulgular"]) > 1 else "")),
               ("Kök neden", "; ".join(k["kok"][:2 if sade else 3])),
               ("Çözüm", "; ".join(k["cozum"][:1 if sade else 2])),
               ("Finansal etki", g["finans"])]
        if not sade:
            sat.insert(2, ("Ölçüm / veri", ", ".join(k["degisken"][:3]) + " · veri: " + ", ".join(k["veri"])))
            sat.append(("Otomasyon / agent", f"{k['otomasyon']} · {k['agent']}"))
        rows = [[Paragraph(f"{i}. {x(k['baslik'])} <font name='TN' size='7.5' color='{MUTED}'>· "
                           f"{x(g['ajan'].oda)} · {durum_ad[g['durum']]}</font>", st["ph"]), ""]] + \
               [[P(a, "pb"), P(b)] for a, b in sat]
        tp = Table(rows, colWidths=[30 * mm, G - 33 * mm])
        tp.setStyle(TableStyle(ince + [("SPAN", (0, 0), (1, 0)), ("BACKGROUND", (0, 0), (-1, 0), acik(g["durum"], 0.82)),
                                       ("LINEBEFORE", (0, 0), (0, -1), 3, R(g["durum"])),
                                       ("LINEBELOW", (0, -1), (-1, -1), 0.4, colors.HexColor(CIZGI)),
                                       ("TOPPADDING", (0, 1), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 1), (-1, -1), 1.5)]))
        h += [KeepTogether([tp]), Spacer(1, 2.5 * mm)]

    if r["veri"]:
        h.append(P("Veri disiplini (eksik / şüpheli kayıt)", "h"))
        h += [P(f"• {g['kural']['baslik']} ({g['ajan'].oda}): {_kisalt(g['bulgular'][0], 150)}") for g in r["veri"]]

    # Eylem planı
    ep = [[P("No", "pb"), P("Eylem", "pb"), P("Sorumlu", "pb"), P("Termin", "pb"), P("Öncelik", "pb")]]
    stil = []
    for i, p_ in enumerate(r["plan"], 1):
        ep.append([P(i), P(p_["is"]), P(p_["sorumlu"]), P(f"{p_['termin']:%d.%m.%Y}"), P(p_["oncelik"], "pb")])
        stil.append(("BACKGROUND", (4, i), (4, i), acik("alarm" if p_["oncelik"] == "Yüksek" else "dikkat")))
    te = Table(ep, colWidths=[9 * mm, 96 * mm, 37 * mm, 21 * mm, 17 * mm], repeatRows=1)
    te.setStyle(TableStyle(ince + stil + [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(ZEMIN)),
                                          ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(CIZGI))]))
    h.append(KeepTogether([P("Sonuç ve eylem planı", "h"), te]))

    def alt(c, d):
        c.saveState()
        c.setFont("TN", 7)
        c.setFillColor(colors.HexColor(MUTED))
        c.drawString(15 * mm, 9 * mm, "Sanal Ofis ajan raporlarından kural tabanlı otomatik özet. "
                                      "Ayrıntı: günlük değerlendirme toplantısı tutanağı.")
        c.drawRightString(195 * mm, 9 * mm, f"Sayfa {d.page}")
        c.restoreState()

    tampon = io.BytesIO()
    doc = SimpleDocTemplate(tampon, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=12 * mm,
                            bottomMargin=14 * mm, title=f"Pres Master Müdür Özet Raporu {r['tarih']:%d.%m.%Y}",
                            author="Sanal Ofis")
    doc.build(h, onFirstPage=alt, onLaterPages=alt)
    return tampon.getvalue(), doc.page


if __name__ == "__main__":
    # python mudur.py --promptlar  → bütün ajan promptlarını yazdırır
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for kod in ROLLER:
        print(f"===== {kod} =====\n{prompt(kod)}\n")
