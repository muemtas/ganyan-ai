# 🍏 Windows Bilgisayardan Apple App Store'a Yükleme Rehberi (Mac Olmadan)

Bu proje, Windows bilgisayarınızdan **hiçbir Mac bilgisayara ihtiyaç duymadan** bulut tabanlı macOS derleyicileri (**Codemagic** ve **GitHub Actions**) ile `.ipa` paketi üretip doğrudan **App Store Connect (TestFlight / App Store)** üzerine gönderecek şekilde yapılandırılmıştır.

---

## 1. Apple App Store İnceleme (Review) İçin Hazırlanan Zorunlu Özellikler
Apple'ın uygulamayı reddetmemesi için gerekli tüm teknik ve yasal şartlar uygulamaya eklenmiştir:
1. **Hesap Silme (Apple Guideline 5.1.1v):** Kullanıcı kaydı olan her uygulamada zorunludur. `Profilim → Profil & Şifre Ayarları → Hesabımı Kalıcı Olarak Sil` bölümüne eklendi.
2. **Bahis Değil, İstatistik/Simülasyon Uyarısı (Apple Guideline 5.3):** Uygulamanın gerçek parayla bahis oynatmadığı, yalnızca halka açık TJK istatistiklerini analiz eden bir karar destek aracı olduğu giriş ekranına ve gizlilik politikasına eklendi.
3. **Gizlilik Politikası URL'si:** App Store Connect formunda sorulacak olan **Privacy Policy URL** alanına doğrudan şu canlı adresinizi yazabilirsiniz:
   `https://tjk-tahmin-production.up.railway.app/privacy.html`
4. **Capacitor Native Bağlantısı:** Uygulama iOS paketi (`capacitor://`) içinde çalışırken tüm API isteklerini otomatik olarak `https://tjk-tahmin-production.up.railway.app` sunucunuza yönlendirir.

---

## 2. Adım Adım App Store Yayınlama Süreci

### Adım 1: Apple Developer Hesabı Açın
1. [developer.apple.com](https://developer.apple.com) adresinden yıllık **99 USD** olan Apple Developer Program üyeliğinizi başlatın.
2. Onaylandıktan sonra [App Store Connect](https://appstoreconnect.apple.com) → **Apps → + (New App)** menüsünden yeni uygulama oluşturun:
   - **Platform:** iOS
   - **Name:** GanyanAI
   - **Primary Language:** Turkish
   - **Bundle ID:** `com.ganyanai.tjk` *(Developer Portal'da bu Bundle ID'yi kaydedin)*
   - **SKU:** `ganyanai-ios-001`

### Adım 2: Projeyi GitHub'a Yükleyin
`C:\Users\MET\.gemini\antigravity\scratch\tjk-tahmin` klasörünü kendi GitHub hesabınızda özel (Private) bir repoya gönderin:
```powershell
cd C:\Users\MET\.gemini\antigravity\scratch\tjk-tahmin
git init
git add .
git commit -m "GanyanAI iOS App Store Ready"
git branch -M main
git remote add origin https://github.com/KULLANICI_ADINIZ/ganyan-ai.git
git push -u origin main
```

### Adım 3: Codemagic ile Bulutta Mac Üzerinde Derleyin ve App Store'a Gönderin
Mac bilgisayarınız olmadığı için iOS sertifikalarını (`.p12` ve Provisioning Profile) **Codemagic** otomatik oluşturur:
1. [codemagic.io](https://codemagic.io) adresine GitHub hesabınızla ücretsiz giriş yapın (aylık 500 dakika ücretsiz macOS M2 derleme hakkı verir).
2. `ganyan-ai` reponuzu seçin (`codemagic.yaml` dosyasını otomatik tanır).
3. App Store Connect'te **Users and Access → Integrations → App Store Connect API** sekmesinden bir API Key (`.p8` dosyası, `Issuer ID`, `Key ID`) oluşturun.
4. Codemagic'te **Teams → Integrations → Developer Portal (`Codemagic_App_Store_Connect`)** kısmına bu anahtarı girin.
5. **Start new build** butonuna basın!
   - Codemagic bulutta bir Mac Mini M2 açar, `codemagic.yaml` içindeki komutlarla iOS projesini oluşturur, Apple sertifikasıyla imzalar ve `.ipa` dosyasını doğrudan **App Store Connect → TestFlight**'a yükler.

### Adım 4: App Store Connect Bilgilerini Doldurup Onaya Gönderin
1. **App Privacy** kısmında yalnızca `Contact Info (Email)` ve `User ID` toplandığını (App Functionality / Hesap yönetimi için) işaretleyin.
2. **App Review Information** kısmında Apple test ekibi için örnek bir kullanıcı adı ve şifre (uygulamada açtığınız bir test hesabı) yazın.
3. **Category:** `Sports` (Spor) veya `Reference` seçin *(Gambling/Bahis seçmeyin)*.
4. **Submit for Review** butonuna basarak incelemeye gönderin!
