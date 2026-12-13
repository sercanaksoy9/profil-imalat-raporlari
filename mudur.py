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
        "unvan": "Üretim Müdürü", "bolum": "Sanal Ofis yönetimi",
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
        return f"""Sen ALBOND alüminyum ekstrüzyon fabrikasının Üretim Müdürü'sün (Sanal Ofis). Sana bağlı ajanlar:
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
    return f" → {_usd(miktar * f)}" if f else " (birim fiyat tanımlı değil: mudur.FIYAT)"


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
    if not o.get("ham_kg") or o.get("fire_ort") is None:
        return "Kayıt eksik; fire kg hesaplanamadı."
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
        if g["ajan"].kod not in gorulen:
            gorulen.add(g["ajan"].kod)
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
            "plan": plan}


def tutanak_is_gunu(t, n):
    t = pd.Timestamp(t)
    while n > 0:
        t += pd.Timedelta(days=1)
        if t.dayofweek != 6:
            n -= 1
    return t


ISARET = {"alarm": "🔴", "dikkat": "🟡"}


def metin(r, kisa=False):
    """Markdown müdür raporu. kisa=True: mesaj için (problem + kök neden + çözüm + etki)."""
    s = [f"**Müdür özet raporu · {r['tarih']:%d.%m.%Y}** · {r['sayim']['alarm']} alarm, "
         f"{r['sayim']['dikkat']} dikkat, {r['sayim']['normal']} normal"]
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


if __name__ == "__main__":
    # python mudur.py --promptlar  → bütün ajan promptlarını yazdırır
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for kod in ROLLER:
        print(f"===== {kod} =====\n{prompt(kod)}\n")
