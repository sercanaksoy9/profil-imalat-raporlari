# Panoyu kendi domaininde yayınlama (rapor.<firma>.com.tr)

## 1. Domain (kullanıcı)
- `.com.tr` ise: nic.tr kuralları, şirket evrakı ile alınır (isimtescil, natro vb.). `.com` da olur.
- Şirketin zaten bir domaini varsa yeni domain gerekmez, alt alan adı (`rapor.`) yeter.

## 2. Render'da servis (bir kez, ~10 dk)
1. render.com → GitHub ile giriş → **New → Blueprint** → `profil-imalat-raporlari` reposu.
2. `render.yaml` okunur; **PAROLA** değerini girin → **Apply**.
3. Kurulum bitince `https://albond-rapor.onrender.com` açılır; şifreyle test edin.

## 3. Domain bağlama (~15 dk + DNS yayılımı)
1. Render → servis → **Settings → Custom Domains → Add** → `rapor.<firma>.com.tr`.
2. Domain panelinde (DNS) kayıt ekleyin:
   | Tür | Ad | Değer |
   |---|---|---|
   | CNAME | rapor | albond-rapor.onrender.com |
3. Render'da **Verify**. SSL (https kilidi) kendiliğinden gelir.

## 4. Sonra
- Plan **free** (ücretsiz): 15 dk kimse açmazsa uyur, ilk açılış ~1 dk sürer. Uyumasın istenirse render.yaml'da `plan: starter` (7 $/ay).
- Senkron günde 2 kez (12:00, 18:00) repoya gönderir → Render otomatik yeniden kurar (~2 dk).
- Streamlit Cloud'daki eski adres kapatılabilir (iki yerde şifre tutmamak için).
