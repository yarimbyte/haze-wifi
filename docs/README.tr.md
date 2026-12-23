# 📶 haze-wifi

[🇬🇧 English](../README.md)

Misafirin Wi-Fi ağınıza bağlanması için bilgisayarda ya da televizyonda QR kod gösterir.

Misafir telefonun kamerasını ekrana tutar ve bağlanır. Kimse şifre okumaz, kimse şifre yazmaz.

![Uydurma bir ağın QR kodunu gösteren terminal](images/terminal.png)

## Kimin işine yarar?

- Her misafire aynı uzun şifreyi okuyorsanız
- Kodu gösterecek bir asistan ya da ev ekranı yapıyorsanız
- Şifre kendi bilgisayarınızda kalsın istiyorsanız

## Bilgisayarınızda kullanın

### Windows

[Son sürümden](https://github.com/yarimbyte/haze-wifi/releases/latest) `HazeWifiSetup.exe` ve `HazeWifi.exe` dosyalarını indirin.

1. `HazeWifiSetup.exe` dosyasını bir kez açın. Ağ adını ve şifreyi sorar.
2. Misafir gelince `HazeWifi.exe` dosyasını açın.

Programlar imzasız olduğu için Windows ilk açılışta uyarabilir: Ek bilgi, sonra Yine de çalıştır. Dosyaların özetleri
`SHA256SUMS.txt` içinde.

### Mac

```sh
curl -fL https://github.com/yarimbyte/haze-wifi/releases/latest/download/HazeWifi-mac.tar.gz | tar xz
./haze-wifi/haze-wifi setup
```

`setup` ağ adını ve şifreyi sorar. Yalnızca bir kez gerekir. Sonrası:

| Komut | Ne yapar |
|---|---|
| `./haze-wifi/haze-wifi` | Kodu terminalde gösterir |
| `./haze-wifi/haze-wifi tv` | Kodu [televizyonda](#televizyonda) gösterir |
| `./haze-wifi/haze-wifi forget` | Kayıtlı ağı siler |

### Televizyonda

Google TV'li, Android TV'li ya da Chromecast'li, bilgisayarla aynı ağdaki televizyonlar için. Televizyona bir şey
kurulmaz.

1. Ağınızı bir kez `HazeWifiSetup.exe` ile, Mac'te `./haze-wifi/haze-wifi setup` ile kaydedin.
2. Televizyonu açın, sonra aynı sürümdeki `HazeWifiTV.exe` dosyasını açın. Mac'te `./haze-wifi/haze-wifi tv` yazın.

Televizyonu bulur ve kodu birkaç saniyede ekrana getirir. Enter'a basınca ya da pencereyi kapatınca kod kalkar. Program
açık kaldıkça 10 dakika sonra kendiliğinden de kalkar. Televizyonda bir uygulama açıksa kapatmadan önce sorar.

Chromecast'i olmayan Samsung ya da LG gibi bir televizyonda bilgisayarı HDMI kablosuyla bağlayın ya da ekranını
yansıtın, sonra kodu her zamanki gibi açın.

### Bilmekte fayda var

- Şifre Windows Credential Manager'da ya da Mac'in Keychain'inde durur, dosyaya yazılmaz.
- Kod Enter'a basınca silinir, ekran geçmişinde kalmaz.
- Kod bilgisayarda yalnızca terminal penceresinde görünür. Çıktıyı başka bir program okursa kod verilmez.
- Programlar WPA, WPA2, WPA3 ve şifresiz ağları bilir. Eski WEP ağı için Python paketini kullanın.
- Python varsa `pip install "haze-wifi[app] @ git+https://github.com/yarimbyte/haze-wifi@v0.2.2"` aynı uygulamayı
  `haze-wifi` komutu olarak kurar.
- `HazeWifi.exe forget` kayıtlı ağı siler.
- `HazeWifi.exe` ağa bağlanmaz. `HazeWifiTV.exe` yalnızca kendi ağınızdaki cihazlarla konuşur; televizyon kodu Google'ın
  resim uygulamasıyla gösterir ve bu uygulamayı internetten alabilir.
- Misafir ağınızı kullanın: kodu okutan şifreyi de görebilir.

## Kendi yapay zekâ asistanınıza ekleyin

Python 3.10 ya da üstüyle kendi yazdığınız asistanlar için. Resim gösterecek bir yeriniz olmalı: televizyon, tablet, web
sayfası.

1. Paketi kurun:

   ```sh
   pip install "haze-wifi @ git+https://github.com/yarimbyte/haze-wifi@v0.2.2"
   ```

2. Tek bir fonksiyon yazın. `read_password` ve `show_picture` sizin: sırlarınızı tuttuğunuz yer ve ekranınız.

   ```python
   from haze_wifi import Network


   def show_guest_wifi():
       """Misafir Wi-Fi kodunu ekranda gösterir. Misafir Wi-Fi isteyince kullan."""
       network = Network("Misafir", read_password())
       show_picture(network.png())  # bellekte PNG
       return "Kod ekranda."
   ```

3. Fonksiyonu yapay zekâ modelinize araç (tool) olarak verin; nasıl verileceği kullandığınız kütüphanede yazar. Biri
   "misafire Wi-Fi lazım" deyince model bu fonksiyonu çağırır.

**Kodun içinde şifre vardır.** Fonksiyon resmi ekrana, modele ise yalnızca bir cümle verir. Resmi modele, loga ya da
dosyaya vermeyin.

- `Network` ayrıca `security="open"` ya da `"WEP"` ve `hidden=True` alır. Var olamayacak bir ağ `InvalidNetwork` hatası
  verir; `reason` alanı `name`, `password` ya da `security` olur.
- `network.rows()` kodu koyu ve açık satırlar olarak verir, kendiniz çizebilirsiniz.

Ekranınız Google TV'li, Android TV'li ya da Chromecast'li bir televizyonsa `show_picture` işini de paket yapabilir:

```python
from haze_wifi import tv

for home_tv in tv.find()[:1]:
    with tv.showing(network, home_tv, seconds=120) as shown:
        shown.ended.wait()  # iki dakika televizyonda kalır, sonra kalkar
```

Bunu asistanınızın arka planında çalıştırın, cevap beklemesin; ama bitmesine izin verin: zorla kapatılan program kodu
televizyonda bırakır. Televizyon kodun kalktığını doğrulayınca `shown.removed` değeri `True` olur. Kod ekrana gelmezse
nedenini `tv.TVError` söyler: `unreachable`, `refused` ya da `busy` (televizyonda bir uygulama açık ve `interrupt=True`
verilmemiş).

Kendi asistanımız misafir ağını televizyonda bu paketle gösteriyor. Resmi ekrana koyan televizyon uygulaması bize ait,
bu projenin parçası değil.

## Fikrin videosu

<a href="https://www.youtube.com/shorts/aOjJ8Abkse0"><img src="https://i.ytimg.com/vi/aOjJ8Abkse0/oardefault.jpg" width="220" alt="Misafir Wi-Fi şifresini soruyor"></a>

Resme dokununca YouTube'da açılır.

## Katılmak

Hata bulduysanız ya da fikriniz varsa Türkçe ya da İngilizce issue açın. Değişenler [CHANGELOG.md](../CHANGELOG.md)
dosyasında. Lisans [Apache License 2.0](../LICENSE). QR kodu [segno](https://github.com/heuer/segno) üretir.

Diğer projeler ve videolar: [yarimbyte](https://github.com/yarimbyte) · [YouTube](https://www.youtube.com/@yarimbyte) · [Instagram](https://www.instagram.com/yarimbyte)
