# NBA Takip — Ücretsiz GitHub Kurulum Rehberi

Kurulumu bir kez yaptıktan sonra **hiçbir yere tıklaman gerekmez**: her sabah TSİ 09.20–09.35 civarı GitHub otomatik çalışıp `nba-data.json` dosyasını günceller. Uygulamayı açtığın an o günün skorları, kutu istatistikleri, Türkiye saatiyle maç saatleri ve Türkçe haber özetleri hazır gelir.

## Adım 1: GitHub'da Yeni Repo Aç
1. [github.com](https://github.com) hesabına giriş yapıp **New repository** de.
2. Repo adı olarak örneğin `nba-takip` yaz.
3. Ücretsiz GitHub Pages için görünürlüğü **Public** seç ve **Create repository** butonuna bas.

## Adım 2: Dosyaları Yükle
Zip'i bir klasöre çıkar.
1. Repoda **uploading an existing file** linkine tıkla.
2. `index.html`, `nba-data.json`, `update_nba.py`, `requirements.txt`, `manifest.json` ve `icon.svg` dosyalarını sürükleyip bırak, en alttan **Commit changes** de.
3. **Önemli (gizli `.github` klasörü için):** Windows/Mac dosya gezgini `.github` klasörünü gizleyebildiği için onu elle eklemek en garantisidir:
   - Repoda **Add file → Create new file** seç.
   - Dosya adı kutusuna tam olarak şunu yaz:
     `.github/workflows/update.yml`
   - Zip içindeki `update.yml` dosyasının içeriğini yapıştırıp **Commit changes** de.

## Adım 3: GitHub Pages'i Aç (Yayın Linki)
1. Repoda **Settings → Pages** menüsüne gir.
2. **Build and deployment → Source** kısmını **Deploy from a branch** yap.
3. **Branch** olarak `main` ve `/ (root)` seçip **Save** de.
4. 1-2 dakika içinde `https://KULLANICI_ADIN.github.io/nba-takip/` adresin açılır.

## Adım 4: Otomasyonu İlk Kez Test Et
1. Repoda **Actions** sekmesine gir (gerekirse workflow'ları etkinleştir butonuna bas).
2. Soldan **Gunluk NBA Guncelleme** seç, sağdaki **Run workflow → Run workflow** butonuna bas.
3. Yeşil tik çıkınca her sabah otomatik çalışacak şekilde hazırsın. (Bu test sadece kurulum sırasında bir kez yapılır; sonrasında hiçbir yere tıklamana gerek yok.)

## Adım 5: Uygulama Gibi Kur
* **Telefon (Android / Chrome):** Verdiği linki aç → sağ üst üç nokta → **Ana ekrana ekle**.
* **Masaüstü (Brave / Chrome):** Linki aç → adres çubuğundaki yükleme (💻) simgesi veya menü → **Yayınla, kaydet ve paylaş → Sayfayı uygulama olarak yükle**.

## İsteğe Bağlı: Daha Doğal Türkçe Haber Özetleri
Varsayılan olarak haberler hiçbir anahtar gerekmeden ücretsiz Google Translate (`deep-translator`) ile Türkçeye çevrilir. İleride özetlerin Claude'un yazdığı gibi daha kısa ve doğal olmasını istersen:
1. Google AI Studio'dan ücretsiz bir **Gemini API key** al.
2. Repoda **Settings → Secrets and variables → Actions → New repository secret** de.
3. İsim olarak `GEMINI_API_KEY`, değer olarak anahtarını girip kaydet. Script bir sonraki sabah otomatik olarak Gemini'yi kullanır.
