# 📶 haze-wifi

[🇹🇷 Türkçe](docs/README.tr.md)

Shows a QR code on your computer or TV that lets a guest join your Wi-Fi.

Your guest points the phone's camera at the screen and joins. Nobody reads a password out loud or types it.

![A terminal with the QR code of a made-up network](docs/images/terminal.png)

## Is it for you?

- You read the same long password to every guest
- You are building an assistant or a home screen that should show the code
- You want the password to stay on your own computer

## Use it on your computer

### Windows

Download `HazeWifiSetup.exe` and `HazeWifi.exe` from the [latest release](https://github.com/yarimbyte/haze-wifi/releases/latest).

1. Open `HazeWifiSetup.exe` once. It asks for the network name and the password.
2. Open `HazeWifi.exe` when a guest comes.

The programs are not signed, so Windows may warn at the first start: choose More info, then Run anyway. The hashes of
the files are in `SHA256SUMS.txt`.

### Mac

```sh
curl -fL https://github.com/yarimbyte/haze-wifi/releases/latest/download/HazeWifi-mac.tar.gz | tar xz
./haze-wifi/haze-wifi setup
```

`setup` asks for the network name and the password. You need it only once. After that:

| Command | What it does |
|---|---|
| `./haze-wifi/haze-wifi` | Shows the code in the terminal |
| `./haze-wifi/haze-wifi tv` | Shows the code [on the TV](#on-the-tv) |
| `./haze-wifi/haze-wifi forget` | Deletes the saved network |

### On the TV

For a TV with Google TV, Android TV or Chromecast, on the same network as the computer. Nothing is installed on the TV.

1. Save your network once with `HazeWifiSetup.exe`, or `./haze-wifi/haze-wifi setup` on a Mac.
2. Turn the TV on and open `HazeWifiTV.exe` from the same release, or run `./haze-wifi/haze-wifi tv` on a Mac.

It finds the TV and puts the code on it in a few seconds. Press Enter or close the window to take it down; while the
program is open, it also goes away by itself after 10 minutes. If an app is open on the TV, it asks before closing it.

Another TV, such as Samsung or LG without Chromecast: connect the computer with an HDMI cable or mirror its screen, and
open the code as usual.

### Good to know

- The password is kept in Windows Credential Manager or the Mac's Keychain, never in a file.
- The code is cleared when you press Enter and does not stay in the scroll history.
- On the computer, the code is only shown in a terminal window. When another program reads the output, it gets nothing.
- The programs know WPA, WPA2, WPA3 and open networks. For an old WEP network use the Python package.
- With Python, `pip install "haze-wifi[app] @ git+https://github.com/yarimbyte/haze-wifi@v0.2.2"` adds the same app as
  the command `haze-wifi`.
- `HazeWifi.exe forget` deletes the saved network.
- `HazeWifi.exe` opens no network connection. `HazeWifiTV.exe` only talks to devices on your own network; the TV shows the
  code with Google's picture app, which it may fetch from the internet.
- Use your guest network: whoever scans the code can see its password.

## Add it to your own AI assistant

For assistants you write yourself, in Python 3.10 or newer. You need a place to show a picture: a TV, a tablet, a web
page.

1. Install the package:

   ```sh
   pip install "haze-wifi @ git+https://github.com/yarimbyte/haze-wifi@v0.2.2"
   ```

2. Write one function. `read_password` and `show_picture` are yours: where you keep your secrets, and your screen.

   ```python
   from haze_wifi import Network


   def show_guest_wifi():
       """Shows the guest Wi-Fi code on the screen. Use it when a guest asks for the Wi-Fi."""
       network = Network("Guest", read_password())
       show_picture(network.png())  # a PNG in memory
       return "The code is on the screen."
   ```

3. Give the function to your AI model as a tool, the way your library does it. When someone says "a guest needs the Wi-Fi",
   the model calls it.

**The code contains the password.** The function gives the picture to the screen and only a sentence to the model. Do
not give the picture to the model, a log or a file.

- `Network` also takes `security="open"` or `"WEP"`, and `hidden=True`. A network that cannot exist raises
  `InvalidNetwork`; its `reason` is `name`, `password` or `security`.
- `network.rows()` gives the code as rows of dark and light, for drawing it yourself.

If your screen is a TV with Google TV, Android TV or Chromecast, the package can be your `show_picture` too:

```python
from haze_wifi import tv

for home_tv in tv.find()[:1]:
    with tv.showing(network, home_tv, seconds=120) as shown:
        shown.ended.wait()  # two minutes on the TV, then it is taken down
```

Run it in the background of your assistant, so that the answer does not wait for it, but let it finish: a process that
is killed leaves the code on the TV. `shown.removed` is `True` once the TV has confirmed that the code is gone.
`tv.TVError` says why a code is not on the TV: `unreachable`, `refused` or `busy`, when an app is open there and
`interrupt=True` was not given.

Our own assistant shows its guest network on the TV with this package. The TV app that puts the picture on the screen is
our own and not part of this project.

## The idea in a video

<a href="https://www.youtube.com/shorts/aOjJ8Abkse0"><img src="https://i.ytimg.com/vi/aOjJ8Abkse0/oardefault.jpg" width="220" alt="A guest asks for the Wi-Fi password"></a>

In Turkish. Tap the picture to watch it on YouTube.

## Taking part

Found a bug or have an idea? Open an issue, in English or Turkish. [CHANGELOG.md](CHANGELOG.md) lists what changed.
Licensed under the [Apache License 2.0](LICENSE). The QR code is made with [segno](https://github.com/heuer/segno).

More projects and videos: [yarimbyte](https://github.com/yarimbyte) · [YouTube](https://www.youtube.com/@yarimbyte) · [Instagram](https://www.instagram.com/yarimbyte)
