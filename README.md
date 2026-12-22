# 📶 haze-wifi

[🇹🇷 Türkçe](docs/README.tr.md)

Shows a QR code that lets a guest join your Wi-Fi.

Your guest points the phone's camera at the screen and joins. Nobody reads a password out loud or types it.

![A terminal with the QR code of a made-up network](docs/images/terminal.png)

## Is it for you?

- You read the same long password to every guest
- You are building an assistant or a home screen that should show the code
- You want the password to stay on your own computer

## In your own assistant or program

Python 3.10 or newer:

```sh
pip install "haze-wifi @ git+https://github.com/yarimbyte/haze-wifi@v0.1.1"
```

```python
from haze_wifi import Network

network = Network("Guest", password)   # read the password from where you keep your secrets
picture = network.png()                # a PNG in memory, for a TV, a web page or a chat card
```

- `Network` also takes `security="open"` or `"WEP"`, and `hidden=True`. A network that cannot exist raises
  `InvalidNetwork`; its `reason` is `name`, `password` or `security`.
- `network.rows()` gives the code as rows of dark and light, for drawing it yourself.
- **The code contains the password.** Give the picture to the screen, not to the AI model, a log or a file.

Our own assistant shows its guest network on the TV with this package. The TV app that puts the picture on the screen is
our own and not part of this project.

## Without an assistant

### Windows

Download both files from the [latest release](https://github.com/yarimbyte/haze-wifi/releases/latest).

1. Open `HazeWifiSetup.exe` once. It asks for the network name and the password.
2. Open `HazeWifi.exe` when a guest comes.

The programs are not signed, so Windows may warn at the first start: choose More info, then Run anyway. The hashes of
the files are in `SHA256SUMS.txt`.

### Mac with Apple silicon

```sh
curl -fL https://github.com/yarimbyte/haze-wifi/releases/latest/download/HazeWifi-mac.tar.gz | tar xz
./haze-wifi/haze-wifi setup
./haze-wifi/haze-wifi
```

### On the TV

haze-wifi does not connect to a TV by itself. Connect the computer to the TV with an HDMI cable, or mirror its screen, and
open the code as usual.

### Good to know

- The password is kept in Windows Credential Manager or the Mac's Keychain, never in a file.
- The code is cleared when you press Enter and does not stay in the scroll history.
- The code is only shown in a terminal window. When another program reads the output, it gets nothing.
- The programs know WPA, WPA2, WPA3 and open networks. For an old WEP network use the Python package.
- With Python, `pip install "haze-wifi[app] @ git+https://github.com/yarimbyte/haze-wifi@v0.1.1"` adds the same app as
  the command `haze-wifi`.
- `HazeWifi.exe forget` deletes the saved network.
- It opens no network connection. Use your guest network: whoever scans the code can see its password.

## The idea in a video

<a href="https://www.youtube.com/shorts/aOjJ8Abkse0"><img src="https://i.ytimg.com/vi/aOjJ8Abkse0/oardefault.jpg" width="220" alt="A guest asks for the Wi-Fi password"></a>

In Turkish. Tap the picture to watch it on YouTube.

## Taking part

Found a bug or have an idea? Open an issue, in English or Turkish. [CHANGELOG.md](CHANGELOG.md) lists what changed.
Licensed under the [Apache License 2.0](LICENSE). The QR code is made with [segno](https://github.com/heuer/segno).

More projects and videos: [yarimbyte](https://github.com/yarimbyte) · [YouTube](https://www.youtube.com/@yarimbyte) · [Instagram](https://www.instagram.com/yarimbyte)
