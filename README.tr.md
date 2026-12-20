# RGB Sync

**Klavyen ve faren tek bir ışık gibi.** RGB Sync, klavyenin, farenin ve diğer ekipmanlarının RGB
ışıklarını birlikte yöneten küçük bir Windows uygulamasıdır: Windows tema rengini takip eder, ekranını
yansıtır, müziğe göre dans eder ve oyunlarında olanlara tepki verir; bunu yalnızca oyunların resmi
API'leriyle yapar.

[English README](README.md)

![RGB Sync ayar penceresi](docs/screenshots/overview.png)

> Ekran görüntüleri [`docs/screenshots/`](docs/screenshots/) klasöründedir. Yukarıdaki görsel yoksa henüz
> eklenmemiştir.

## Özellikler

- **Tema senkronu**: oyun dışında ışıklar Windows vurgu / pencere rengini canlı takip eder. Duvar kâğıdıyla
  vurgu rengini değiştiren araçlarla çok iyi çalışır.
- **Ekran senkronu**: ekrandaki görüntüden ortam ışığı (yalnızca tam ekranda veya her zaman).
- **Müzik**: bilgisayarda çalan sese göre spektrum ve ritim efektleri (sistem sesi; hiçbir şey kaydedilmez).
- **Oyun entegrasyonları**: League of Legends, Counter-Strike 2, Dota 2, Rocket League, EA SPORTS F1, Forza
  ve daha fazlası. Can, mana, *ekranda gördüğün* bekleme süreleri, skorlar, raunt ve maç olayları tuşlarda.
  Neyi okuduğumuz ve neyi asla yapmadığımız için [Adil oyun](#adil-oyun) bölümüne bak.
- **OLED ekranlar**: 128 x 40 OLED'li SteelSeries klavyelerde saat, çalan şarkı, oyun bilgisi ve kendi
  bekleme yazın.
- **Ses tekerleği köprüsü**: klavyenin ses tekerleği / tuşları seçtiğin çıkış cihazını kontrol eder.
- **Windows görünümü**: koyu / açık mod, saydamlık, vurgu rengi (elle veya duvar kâğıdından), görev
  çubuğunda ve başlık çubuklarında vurgu rengi ve duvar kâğıdı, hepsi ayar penceresinden. Önce orijinal
  ayarların kaydedilir, tek tıkla geri yüklenebilir.
- **Cihaz tanıma**: RGB Sync gerçekten takılı olan klavye ve fareleri tanır ve herkese aynı resmi değil,
  *senin* cihazlarını ve düzenini (tam boy, TKL, %75, %60, fare bölge sayısı) gösterir.
- **İsteğe bağlı: Claude Code durumu**: ayrı *Coucou* uygulamasını kullanıyorsan RGB Sync onun yerel log
  dosyasını okuyup Claude Code'un çalıştığını veya seni beklediğini gösterebilir. Coucou yüklü değilse
  hiçbir şey olmaz.

## Desteklenen cihazlar

RGB Sync cihazlarla üreticinin kendi yazılımı veya OpenRGB üzerinden konuşur, bu yüzden çok sayıda
donanımla çalışır:

| Arka uç | Kapsadığı cihazlar |
| --- | --- |
| [OpenRGB](https://openrgb.org) (SDK sunucusu) | Çoğu markadan yüzlerce klavye, fare, kulaklık, mousepad, RAM, ekran kartı, anakart ve LED şerit |
| SteelSeries GG (GameSense) | SteelSeries klavyeler (tuş başına), fareler, kulaklıklar, OLED ekranlar |
| Razer Chroma SDK | Razer klavye, fare, kulaklık, mousepad (Razer Synapse yüklü olmalı) |
| Logitech G HUB LED SDK | Logitech G klavye, fare, kulaklık |
| Corsair iCUE SDK | Corsair klavye, fare, kulaklık, aksesuarlar |
| SUKI TKL RGB sürücüsü | SUKI TKL RGB klavyeler (USB 320F:5078), dahili |

Markanın arka ucunu **Ayarlar > Cihazlar** bölümünden aç. OpenRGB için OpenRGB'yi SDK sunucusu açık
(port 6742) başlat. Cihazın listede yoksa bir [cihaz isteği](../../issues/new?template=device_request.yml) aç.

## Adil oyun

RGB Sync, sana haksız avantaj **sağlayamayacak** ve hile korumasını **tetikleyemeyecek** şekilde
tasarlandı. Her oyun entegrasyonu yalnızca oyunun veya yayıncısının tam olarak bu tür araçlar için resmi
olarak sunduğu verileri kullanır:

| Oyun | Veri kaynağı |
| --- | --- |
| League of Legends | Riot **Live Client Data API** (`127.0.0.1:2999`) ve League Client API (LCU), salt okunur |
| Counter-Strike 2, Dota 2 | Valve **Game State Integration** (oyun durumunu kendisi RGB Sync'e gönderir) |
| Rocket League | Psyonix **Stats API** (oyunun açtığı yerel soket) |
| EA SPORTS F1, Forza | Oyunların resmi **UDP telemetrisi** ("Data Out") |
| Diğerleri | Resmi telemetri veya oyunun kendi **log / journal dosyaları** |

RGB Sync **asla**:

- oyun belleğini okumaz veya yazmaz, kod enjekte etmez, oyuna kanca atmaz,
- klavye / fare girdisi göndermez, hiçbir şeyi otomatikleştirmez,
- gizli bilgiyi tahmin etmez (örneğin rakip bekleme süreleri veya göremediğin konumlar),
- senin adına oyun sunucularıyla konuşmaz.

Tuşlarında gösterilen her şey, oyunun sana zaten ekranda gösterdiği bilgidir.

## Gizlilik

- Her şey bilgisayarında **yerel** çalışır. **Telemetri yok**, hesap yok, analitik yok.
- Ayar penceresi yalnızca **`127.0.0.1:47820`** adresinde sunulan yerel bir sayfadır (ağından
  erişilemez). Bir şeyi değiştiren istekler özel `X-RGBSync` başlığını ve doğru `Host` değerini taşımak
  zorundadır; böylece ziyaret ettiğin web siteleri ayarlarını değiştiremez.
- Ayarlar `%APPDATA%\RGB Sync\config.json`, log `%APPDATA%\RGB Sync\rgbsync.log` içinde tutulur.
- Windows görünüm değişiklikleri kullanıcıya özeldir (`HKEY_CURRENT_USER`), yönetici izni gerekmez.

## Kurulum

1. [Releases](../../releases) sayfasından `RGB-Sync-Setup-x.y.z.exe` dosyasını indir.
2. Çalıştır. Yalnızca senin kullanıcın için `%LOCALAPPDATA%\Programs\RGB Sync` klasörüne kurulur
   (yönetici izni sorulmaz).
3. İstersen **Windows ile başlat** seçeneğini işaretle: RGB Sync oturum açınca arka planda gizli çalışır.
4. Ayar penceresi için Başlat menüsünden **RGB Sync**'i aç. Çalışırken tekrar açmak yalnızca ayarları
   gösterir.

Ayar penceresi Microsoft Edge'i (Windows 10/11 ile gelir) uygulama modunda kullanır; Edge yoksa varsayılan
tarayıcında açılır. *Ayarlar > Uygulamalar* üzerinden kaldırabilirsin; `%APPDATA%\RGB Sync` içindeki
ayarların silinmez.

> Windows SmartScreen imzasız yeni bir uygulama için uyarabilir. *Ek bilgi > Yine de çalıştır*'a tıkla
> veya kaynaktan kendin derle.

## Kaynaktan derleme

Gerekenler: Windows 10/11, Python 3.10 veya üstü.

```powershell
git clone https://github.com/BishaThemis/rgb-sync.git
cd rgb-sync
python -m pip install -r requirements.txt
python rgbsync\app.py              # çalıştır (durdurmak için Ctrl+C), ayarlar: http://127.0.0.1:47820
python rgbsync\app.py --settings   # çalıştır ve ayar penceresini aç
python rgbsync\app.py --sim        # oyun olmadan her efekti görmek için senaryolu League oturumu
```

Kurulum dosyasını oluşturmak:

```powershell
python -m pip install -r requirements-dev.txt
pyinstaller packaging\rgbsync.spec --noconfirm --distpath dist --workpath build
winget install JRSoftware.InnoSetup      # bir kez
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" packaging\installer.iss
# -> dist\RGB-Sync-Setup-<sürüm>.exe
```

`v2.0.0` gibi bir etiket gönderildiğinde GitHub Actions kurulum dosyasını derler ve bir sürüme ekler
(`.github/workflows/build.yml`).

## Katkıda bulunma

Cihaz arka uçları ve oyun entegrasyonları küçük eklentilerdir. Bkz. [CONTRIBUTING.md](CONTRIBUTING.md)
(İngilizce). Güvenlik sorunları için: [SECURITY.md](SECURITY.md).

## Lisans ve ticari markalar

[MIT](LICENSE). RGB Sync bağımsız bir topluluk projesidir. Riot Games, Valve, Psyonix, Epic Games,
Electronic Arts, Codemasters, Microsoft / Turn 10 / Playground Games, SteelSeries, Razer, Logitech, Corsair,
SUKI, OpenRGB projesi veya Anthropic ile **bağlantılı değildir, onlar tarafından onaylanmamış veya
desteklenmemiştir**. Tüm ürün adları, logolar ve markalar sahiplerine aittir ve yalnızca uyumluluğu
belirtmek için kullanılır. League of Legends, Riot Games, Inc.'in ticari markasıdır.
