# Video games & screen share

Open **Games** in the side menu to mine sentences from anything displayed in a window: a video game, a visual novel, a video call, a website... or from a **webcam / capture card**: a console or another computer plugged into an HDMI capture box, from an **iPhone or iPad** mirroring its screen to MiningCat with AirPlay, or from an **Android phone or tablet**, through USB or the Wi-Fi.

MiningCat watches a window (or a camera, or a phone), reads its text with OCR, and pushes the **screenshot + text** to a web page. Open that page next to your game, click a word to look it up in your [dictionaries](mining.md), and make an Anki card: the screenshot goes on the card, and the **voice of the line** too (see [The line's audio](#the-lines-audio)). Yomitan or any other browser extension works on the page too.

Nothing is recorded in `my-data/output/`: everything lives in the page, while the capture runs.

## Supported systems

Window capture works very differently from one OS to another, so MiningCat picks the right implementation for yours automatically: it's the **Window** choice of **Where the game runs**. The other choices, **Webcam / capture card**, **iPhone / iPad (AirPlay)** and **Android (via USB or Wi-Fi)**, work the same on every OS (see [Webcam or capture card](#webcam-or-capture-card), [iPhone or iPad](#iphone-or-ipad-airplay) and [Android phone or tablet](#android-phone-or-tablet)).

| System | Capture | Status |
| ------ | ------- | ------ |
| **Linux** | Desktop portal (ScreenCast) + PipeWire | Tested on Ubuntu, GNOME, Wayland |
| **macOS** | ScreenCaptureKit (macOS 14 or later) | Tested on macOS 15 |
| **Windows** | `PrintWindow` (GDI) | Tested on Windows 11 |
| **Webcam / capture card** (any OS) | OpenCV, and FFmpeg for the sound | Tested on macOS 15 with a MiraBox capture card |
| **iPhone / iPad (AirPlay)** (any OS) | MiningCat's AirPlay receiver (a component) | New |
| **Android (via USB or Wi-Fi)** (any OS) | adb and scrcpy's server (a component) | New: tested with a Pixel 6a and a Xiaomi Pad 7 Pro (Android 16) |

### Linux setup

The capture goes through GNOME's screen sharing portal, which needs a few system packages:

```bash
sudo apt install python3-gi gir1.2-gst-plugins-base-1.0 gstreamer1.0-pipewire
```

These are system Python packages: your virtual environment must be able to see them. Create it with `--system-site-packages`:

```bash
python3 -m venv --system-site-packages .venv
make install
```

!!! info "Why the portal?"
    On GNOME/Wayland, classic screenshot tools (`grim`, X11 capture through Xwayland...) either don't work or return black images. The ScreenCast portal is the only reliable way, and it can remember your choice: GNOME asks you which window to share **once**, then MiningCat reopens it without any popup.

### macOS setup

The app you launch MiningCat from (Terminal, iTerm2, VS Code...) needs the **Screen Recording** permission:

1. The first time you click **Choose window…**, macOS asks for the permission.
2. Open **System Settings > Privacy & Security > Screen & System Audio Recording** and enable that app.
3. Quit and reopen that app (the permission only applies after a restart), then launch MiningCat again.

The [capture key](#capture-key-or-continuous-capture) also needs the **Input Monitoring** permission for the same app (**System Settings > Privacy & Security > Input Monitoring**). macOS asks for it the first time you click **Start**.

### Windows setup

Nothing to install: capture uses the Windows API directly (`PrintWindow`), with no extra package or permission.

A handful of games using exclusive fullscreen DirectX, or protected by an anti-cheat, may capture as a black image: switch them to **windowed** or **borderless fullscreen** mode.

## Webcam or capture card

Pick **Webcam / capture card** in **Where the game runs** to read a webcam, or a **capture card** (an HDMI capture box such as Elgato, MiraBox...): the way to mine a Switch, a PlayStation, or a game running on another computer.

- **macOS**: the app you launch MiningCat from (Terminal, iTerm2, VS Code...) needs the **Camera** permission. macOS asks for it the first time you click **Choose camera…**; otherwise enable it in **System Settings > Privacy & Security > Camera**, then restart that app.
- **Linux**: nothing to install. Capture cards show up like webcams (`/dev/video*`).
- **Windows**: nothing to install. Cameras are listed by name when ffmpeg is installed, as "Camera 1", "Camera 2"... otherwise.

### The capture card's sound

A capture card is two devices for your computer: a camera, and an audio input that brings the console's sound. When you pick the camera in **Choose camera…**, MiningCat picks its audio input in the **Sound** list below it: on Linux the one of the same USB device, elsewhere the one named like the camera (Elgato's *Game Capture HD60 S+* and *Game Capture HD60 S+ Audio*, for instance). When it can't tell (a webcam, or a card named *USB Video* whose sound is *Digital Audio Interface*), it picks **No sound**: choose the input yourself. Any audio input works, a microphone too.

The sound is recorded with FFmpeg (included in the downloaded MiningCat):

- **macOS**: the app you launch MiningCat from needs the **Microphone** permission, asked for the first time you click **Start**; otherwise enable it in **System Settings > Privacy & Security > Microphone**, then restart that app.
- **Linux**: the input is read with ALSA (`plughw:CARD=...`). If it's busy, another app is recording it.
- **Windows**: nothing to set up.

The camera is remembered by its name, so it's found again even if you plug other devices in. A camera can only be used by one app at a time: close OBS, or the capture card's own app, before starting the capture. MiningCat asks for full HD on Linux and Windows (drivers often default to a small size, too small for in-game text), and keeps the camera's own format on macOS.

!!! tip "Capture key"
    The capture key is listened to on the computer running MiningCat, not on the console: press it on that computer's keyboard, use the page's **Capture** button (from a phone or tablet too), or turn on **Capture when the text changes**.

## iPhone or iPad (AirPlay)

Pick **iPhone / iPad (AirPlay)** in **Where the game runs** to mine a game or an app on your phone or tablet: it mirrors its screen and sound to MiningCat, the way it would to an Apple TV.

1. Install the **AirPlay receiver**: MiningCat offers it the first time you click **Choose device…** (about 45 MB), or install it from **Settings › Components** (`make install-airplay` from the sources).
2. Click **Choose device…**: MiningCat appears on your network as an AirPlay receiver named **MiningCat**.
3. On the phone or tablet, on the **same Wi-Fi** as the computer: **Control Center › Screen Mirroring › MiningCat**.
4. In the dialog, **Refresh**, and pick the device. Then select the areas as for a window, and **Start**.

While it mirrors, the phone sends its sound to MiningCat instead of playing it: MiningCat plays it on the computer, with the phone's volume. On Linux, that needs PortAudio (`sudo apt install libportaudio2`) or `ffplay`; without them, the sound is still recorded for the cards, but you won't hear it.

The receiver keeps running while MiningCat does, so that the phone stays connected while you select the areas, and start or stop the capture. Its log is in `my-data/output/airplay.log`.

!!! info "One device at a time"
    While a phone or tablet mirrors, another device on the Wi-Fi can't take over: it gets an error. It can once the first one stopped mirroring, or has been silent for 10 seconds (out of the Wi-Fi, for instance). The same device can always reconnect.

!!! warning "Firewall"
    Phones find MiningCat with Bonjour (UDP port 5353), then connect to it on **TCP port 7100**, and send the screen and sound on ports **7101 to 7104** (TCP and UDP). Windows and macOS ask once whether to let Python receive connections: allow it on private networks. A firewall that filters by port (`ufw` on Linux) needs them open:

    ```bash
    sudo ufw allow 5353/udp && sudo ufw allow 7100:7104/tcp && sudo ufw allow 7100:7104/udp
    ```

    On a Mac, the system's own **AirPlay Receiver** (System Settings › General › AirDrop & Handoff) uses port 7000, not MiningCat's: both can stay on.

## Android phone or tablet

Pick **Android (via USB or Wi-Fi)** in **Where the game runs** to mine a game or an app on an Android phone or tablet.
MiningCat shows its screen and records its sound, through the USB cable or the Wi-Fi.

!!! info "Why the Developer options?"
    Android has no open equivalent of AirPlay: its own **Cast** button only sends the screen to devices certified by Google.
    So MiningCat goes through **adb**, Android's debugging tool, and runs [scrcpy](https://github.com/Genymobile/scrcpy)'s server on the device while it captures.
    This needs the **Developer options**, turned on once.
    Nothing is installed on the device: the server is sent again each time, and removed afterwards.

### Setting up the device, once

1. Turn on the **Developer options**: **Settings › About phone** (or tablet), and tap **Build number** 7 times.
   On Xiaomi (HyperOS), it's **OS version**.
2. Install **Android mirroring**: MiningCat offers it the first time you click **Choose device…** (about 60 MB: Google's adb and scrcpy's server), or install it from **Settings › Components** (`make install-android` from the sources).
3. Then connect the device in one of these two ways:
    - **USB**: in **Settings › Additional settings › Developer options** (the place varies by brand), turn on **USB debugging**, and plug the device in.
      Answer **Allow** to “Allow USB debugging?” on the device, with **Always allow from this computer** checked.
    - **Wi-Fi** (Android 11 or later): in the Developer options, turn on **Wireless debugging**, then tap **Pair device with pairing code**.
      In MiningCat, click **Choose device…**, open **Pair a phone or tablet over the Wi-Fi…**, and enter the IP address and port and the 6-digit code the device shows.
      The device and the computer must be on the same Wi-Fi.

Once paired, the device is found again whenever **Wireless debugging** is on: there's nothing more to do.
Android turns Wireless debugging off when the device leaves the Wi-Fi, or restarts: turn it on again then.

### Playing

Click **Choose device…**, **Refresh** if the device isn't listed, pick it, and choose where its sound plays while it's mirrored:

- **On the phone or tablet** (the default): you hear the game as usual, and MiningCat records the sound for the cards.
- **On this computer**: the device is silent, and its sound plays on the computer.

Then select the areas as for a window, and **Start**.
MiningCat connects to the device again by itself if the connection is lost (Wi-Fi, device locked...).
The device stays mirrored between captures, until you select another source or close MiningCat: its screen and sound are then its own again.

The screen comes in full HD at the game's own frame rate (up to 60 images per second), over USB or the Wi-Fi.
On the Wi-Fi, a 5 GHz network gives a steadier image than 2.4 GHz, especially while the device downloads something.

### Limits

- **The sound** needs Android 11 or later.
  Android 11 and 12 can only play it on the computer while it's mirrored.
  An app can refuse to let its sound be recorded: most games allow it, a few don't.
- **Apps that protect their screen** (banking apps, some video apps) show black.
- A few apps refuse to run while the Developer options are on.
- With USB on Windows, some brands need their own USB driver: the Wi-Fi doesn't.
- The service's log is in `my-data/output/android.log`.

## Folder of screenshots

Pick **Folder of screenshots** in **Where the game runs** to mine from screenshots instead of a live image: those of a console without a capture card, for example.
It suits games whose text waits for you, like visual novels: take a screenshot of each line you want to mine, put them in a folder of the computer, and mine them all at once.

**Choose folder…** opens your system's folder picker: pick the folder of your screenshots.
Pick a folder that holds only them: each image in it is read.

When you click **Start**, every screenshot of the folder is read, in the order they were taken, and the page shows them all, each with its text, ready to be mined.
The screenshots put in the folder while the capture runs are read too, as they arrive.
Each **Start** reads the whole folder again: move the screenshots you're done with elsewhere, or delete them.

The areas are selected on the newest screenshots of the folder: browse them with the arrows, to find one with a line of dialogue.
There's no capture key and no continuous capture to choose, and no Live view: the screenshots are all in the page already.
There's no sound to record: add the line's audio in the card creator, from a file, if you want one.

MiningCat reads JPEG, PNG, WebP and BMP images.
The page keeps the last 200 captures.
On Linux, the folder picker is zenity's (GNOME) or kdialog's (KDE).

## In the GUI

![The Games screen](../assets/screenshots/games.png)

1. The game is in the language you study: pick its **Language** variant if there are several (and **Convert the text to**, for Chinese).
2. Pick what to capture in **Where the game runs**: the game's **Window**, a **Webcam / capture card**, an **iPhone / iPad (AirPlay)**, an **Android (via USB or Wi-Fi)** device, or a **Folder of screenshots**.
3. Click **Choose window…** and pick the game window:
    - **Linux**: GNOME's sharing dialog opens, pick the window there.
    - **macOS** and **Windows**: MiningCat lists the open windows in a dialog (**Refresh** if the game isn't there yet). The game must be open and not minimized.
    - **Webcam / capture card**: the button is **Choose camera…**, and lists the cameras plugged in, with the [sound](#the-capture-cards-sound) to record.
    - **iPhone / iPad (AirPlay)**: the button is **Choose device…**, and lists the device mirroring to MiningCat (see [iPhone or iPad](#iphone-or-ipad-airplay)).
    - **Android (via USB or Wi-Fi)**: the button is **Choose device…**, and lists the devices plugged in or paired, with where their sound plays (see [Android phone or tablet](#android-phone-or-tablet)).
    - **Folder of screenshots**: the button is **Choose folder…**, and opens your system's folder picker (see [Folder of screenshots](#folder-of-screenshots)).
4. In **Screenshot area**, click **Choose area…** and draw a box around the part of the window you want to see in the page. It's pre-selected on the whole capture.
    - On **Linux**, the portal captures a screen-sized image with the window pasted on a black background: draw the box around the window's edges.
    - On **macOS** and **Windows**, the capture already is the window: keep it as is, or leave out the title bar or black borders.
    - With a **capture card**, the capture is the console's whole screen: keep it as is.
    - With an **iPhone or iPad**, or an **Android** device, the capture is the device's screen: leave out black borders, if any.
5. In **Text area, read by OCR**, click **Choose area…** and draw a box around the game's dialog box, where the text appears. It's pre-selected on the whole screenshot area, and **Reset to bottom third** is a good start for most games. Only this part is read by OCR, which makes it faster and avoids reading menus or the HUD.
6. Pick the **Capture key** (`F9` by default), or turn on **Capture when the text changes** (see [below](#capture-key-or-continuous-capture)).
    - **Record the sound** (on by default) gives the cards the [line's audio](#the-lines-audio): the window's on macOS, the capture card's, or the phone's.
    - Optionally, fill in **Source name** (e.g. the game and its console): the card creator's **Source** field starts with it, instead of `Video game`. It can be changed while capturing.
7. Click **Start**. The page opens in a new tab of your browser (or click **Open the live page**).
8. Play, and press the capture key on each line you want to mine! Click **Stop** when you're done.

While the capture runs, the selection is locked and its log shows under **Details**, in **Progress**. Stopping MiningCat (`Ctrl+C` in its terminal) also stops the capture.

The window (or camera), the areas, the capture mode and the source name are remembered for next time, in `my-data/sources/game_ocr.json`. Selecting a new window resets the areas, and selecting a new screenshot area resets the text area (it's relative to the screenshot area).

### Profiles

**New profile…** keeps what's selected under the name of the game: the window (or camera, phone), the areas, continuous capture, the sound, the source name, and the language variant and conversion of its last capture. Pick it in **Game** to play the game again. The profile in use follows the changes you make; the keys are the same in every game. The Live view's Chinese characters are each profile's too. With an iPhone or iPad, which stops mirroring when MiningCat closes, MiningCat asks to connect it again when you pick the profile or click **Start**. Profiles are kept in `my-data/sources/game_profiles.json`.

### Names replaced in the lines

**Names replaced in the lines** replaces the names of the game's characters in its lines, before they reach the page: by a pronoun, so that your cards teach the language rather than the names.
Click **Add a name**, write the name as the game writes it, and pick what replaces it: a pronoun of the language you study (I, you, he, she, and it for a thing, in the languages that have it), or **Custom…** to write your own text.

Names are replaced in the captures and in the Live view.
A name in Chinese characters or kana is replaced wherever it is; a name in letters only as a whole word (`Ann` isn't replaced in `Anna`).
A pronoun replacing a name at the start of a sentence gets a capital letter.
With **Convert the text to**, write the names in the game's characters or in the converted ones: both are replaced.
The names belong to the profile in use, so each game has its own, and they stay on your computer, in `my-data/` with your other settings.
They can't be changed while capturing: **Stop**, change them, then **Start** again.

!!! tip "Moving or resizing the window"
    Areas are stored as fractions of the window, so moving the window is fine, and resizing it keeps working as long as the game layout scales with it.

## Capture key or continuous capture

By default, MiningCat captures when you press the **capture key** (`F9`, or any key from `F1` to `F12`), even while the game is focused. The key still reaches the game.

- **macOS**: MiningCat listens to the key itself. It needs the Input Monitoring permission (see [macOS setup](#macos-setup)). On a Mac keyboard, `F1`-`F12` usually control the brightness, the volume... : press **fn** with the key, or enable **System Settings > Keyboard > Keyboard Shortcuts > Function Keys > Use F1, F2, etc. keys as standard function keys**.
- **Linux (GNOME)**: on Wayland, apps can't listen to the keyboard globally. While the capture runs, MiningCat registers a GNOME custom shortcut (named "MiningCat capture", visible in Settings > Keyboard) that sends the capture request, and removes it when you click **Stop**. Pick a key that isn't already used by another shortcut.
- **Windows**: MiningCat listens to the key itself, with a low-level keyboard hook (no extra permission needed).

Turn on **Capture when the text changes** to capture without pressing anything (the capture key is then greyed out): MiningCat looks at the text area twice per second, and runs OCR when it changed. Games often draw text letter by letter, so it waits until the text area stops changing before reading it, to avoid half sentences. It works best when nothing moves behind the text.

A capture is only pushed to the page when its text contains characters of the selected language (e.g. at least a Chinese character for Mandarin), and differs from the previous capture:

- with the **capture key**, it must not be exactly the same text (two real lines can differ by a single character);
- in **continuous capture**, it must not be the same line read again either, with the same rules as for [burned-in subtitles](video.md#burned-in-subtitles-ocr): a few characters misread (in proportion to the line length), a line of the dialog box missing, or lines read run together or in another order.

You can also capture at any time with the **camera button** at the top of the page, or with an HTTP request (e.g. from your own shortcut tool, or on a desktop where the capture key isn't supported):

```bash
curl -X POST http://127.0.0.1:6677/capture
```

## The page

Each capture shows the time, the time it took, the screenshot (dimmed until you hover it) and the text in a large font, ready to be mined.

With **Start** in the GUI, the page is MiningCat's own (<http://127.0.0.1:5050/game/>):

- the words are [coloured by status](mining.md#word-colours), and a click on a word opens the dictionary popup;
- **+ Card** opens the card creator with the capture's screenshot as the card's image;
- **▶** next to the capture's time plays its line again, when its sound is recorded (see [The line's audio](#the-lines-audio));
- **Capture**: capture now. **Clear**: clear the history, in every open tab.

From the terminal (`game serve`), the capture has its own simpler page at <http://127.0.0.1:6677/>, without the dictionary: mine it with a browser extension, or with **copy image** (copies the screenshot to the clipboard, to paste it in your flashcard). **Play** plays the line again.

Both pages keep the history while the capture runs: reloading, or opening another tab, replays the last 20 captures.

## The Live view

**Live** shows the game in the page as you play. The text of the text area can be clicked as it is: the image stays while the popup or the card creator is open, and goes on the card. A click anywhere else reads the whole image, for menus, items... Keyboard and mouse don't reach the game from the page: play with a controller, on the console or on the phone.

The lines go in the history, shown under the game with the **History** button, with their screenshot and their voice (continuous capture fills it instead when it's on), and those with a single new word (i+1) are outlined. **Full screen** (or **F**) shows only the game: move the mouse to the top for the buttons, press **Esc** to leave.

The figures at the top are the images shown per second and their delay since MiningCat received them. With an iPhone or iPad, a still screen sends no images; a message tells when the phone stops sending its screen.

In Mandarin and Cantonese, the text can be shown in traditional or simplified characters over the game's own.

The **freeze key** (`F8`, chosen next to the capture key) is for a game on the same computer: pressed in the game, it freezes the image, makes all its text clickable, and brings the page to the front; pressed again, it goes back to the game. The page must have had the focus once, with **Live** on. It needs the same permission as the capture key (see below). On Linux, it freezes the image but can't switch windows. **Space** or **Freeze** does the same in the page, without switching. The game itself isn't paused.

## The line's audio

MiningCat also records the sound of what it captures: **+ Card** then gives the card the voice of the line, like in the [video player](player.md#watching-and-mining), and **▶** plays it again in the page.

- **A window, on macOS**: only the game's sound is recorded, not your music, a video call or MiningCat itself. It uses the same **Screen & System Audio Recording** permission as the capture, so there's nothing more to allow.
- **A capture card**: its audio input, chosen with the camera (see [The capture card's sound](#the-capture-cards-sound)).
- **An iPhone or iPad**: the sound it mirrors.
- **An Android device**: its sound, on Android 11 or later.

The sound is kept in memory only, for the lines of the last 20 captures: nothing is written to disk until you make a card.

**▶** plays the line as the card would have it. In the card creator, **Sentence audio** shows the waveform of the line, with some seconds around it. MiningCat finds the voice from the loudness:

- with **continuous capture**, the line starts when its text appears: the voice starting then is picked, until the next line;
- with the **capture key**, you press it during the line or after it: the voice going on, or the last one before the key, is picked.

With loud music behind the voice, or no voice at all, it picks the 4 seconds after the text appeared (or before the key was pressed). Adjust the span on the waveform anyway: drag its edges, **More context** for more around it.

Uncheck **Record the sound** (or use `--no-audio` in the terminal) if you don't want it. A window's sound isn't recorded on Windows and Linux yet.

## OCR

OCR is the same as for [burned-in subtitles](video.md#burned-in-subtitles-ocr): Apple Vision on macOS, EasyOCR elsewhere, in the selected language.

The lines of the dialog box are joined back together, since games wrap long sentences: without spaces for Chinese, Japanese and Cantonese, with spaces for other languages. **Convert the text to** converts Chinese characters, like for subtitles.

## From the terminal

```bash
python -m miningcat game setup                       # pick the window, then draw both areas in the browser
python -m miningcat game setup --webcam              # pick a webcam / capture card instead
python -m miningcat game setup --android             # pick an Android phone or tablet instead
python -m miningcat game serve --language japanese   # start capturing (F9), Ctrl+C to stop
python -m miningcat game serve --hotkey F2           # another capture key
python -m miningcat game serve --continuous          # continuous capture instead of the key
```

Or with make: `make game-setup`, then `make game LANGUAGE=japanese HOTKEY=F9`.

On macOS and Windows, `game setup` lists the windows and asks for a number, or use `--window` to pick the first window whose app name or title contains some text:

```bash
python -m miningcat game setup --window Ryujinx
python -m miningcat game setup --webcam --window MiraBox
```

See the [CLI reference](cli.md#game) for all options.

## Troubleshooting

- **"MiningCat needs the Screen Recording permission"** (macOS): see [macOS setup](#macos-setup). If you already enabled it, make sure you restarted the app you launch MiningCat from, and that it's the right one (e.g. VS Code, if you run `make gui` from its terminal).
- **"Window not found"** (macOS, Windows): the game was closed or minimized. Open it again: MiningCat finds it back by its app name and title. If its title changed, click **Choose window…** again.
- **A captured frame is black** (Windows): some games using exclusive fullscreen DirectX, or protected by an anti-cheat, can't be captured this way. Switch them to windowed or borderless fullscreen mode.
- **"The permission may have been revoked"** (Linux): GNOME forgot the window you shared (e.g. after restarting the game). Click **Choose window…** again.
- **Nothing shows up in the page**: check the log in the GUI. "no text detected" usually means the text area is wrong (select it again, a bit larger), or the selected **Language** doesn't match the game.
- **The capture key does nothing**: check the log. On macOS, grant the Input Monitoring permission and restart the app you launch MiningCat from, and press **fn** with the key. On GNOME, make sure no other shortcut uses the same key. The page's camera button always works.
- **"MiningCat needs the Camera permission"** (macOS, webcam / capture card): see [Webcam or capture card](#webcam-or-capture-card).
- **"Camera not found"**, **"Could not open"**, **"didn't send any image in time"** (webcam / capture card): check that it's plugged in and that no other app (OBS, the capture card's app, a video call...) is using it. If you renamed or replaced the device, click **Choose camera…** again.
- **The capture card image is black or "no signal"**: check that the console is on and the HDMI cable connected. Some consoles (PlayStation) turn on HDCP, which capture cards can't record: turn it off in the console's settings.
- **No audio on the cards**, no **▶**: check that **Record the sound** is checked, and look at the log: `Sound: not recorded (…)` says why. With a capture card, check its input in **Choose camera…** › **Sound**, and that no other app (OBS...) records it. The sound of a capture is kept until 20 newer captures: an older capture's card gets no audio.
- **"No sound: the line's recording is silent"**: the sound is recorded, but nothing comes in. Usually the input is muted in the system's sound settings (a microphone muted from GNOME's top bar, for instance): unmute it, then stop and start the capture.
- **MiningCat isn't in the phone's Screen Mirroring list** (AirPlay): the phone and the computer must be on the same Wi-Fi (not a guest network, which keeps devices apart), and the receiver must run: click **Choose device…**. Check the [firewall](#iphone-or-ipad-airplay) and `my-data/output/airplay.log`.
- **The phone says it can't connect** (AirPlay): another device is mirroring to MiningCat. Stop it there, or wait 10 seconds after it left the Wi-Fi.
- **"Nothing is mirrored to MiningCat"** (AirPlay): the phone stopped mirroring. Mirror it again from its Control Center.
- **No sound on the computer while the phone mirrors** (Linux): install PortAudio (`sudo apt install libportaudio2`). The cards still get the sound.
- **The Android device isn't listed**: check that it's plugged in with **USB debugging** on, or that **Wireless debugging** is on and the device is on the same Wi-Fi as the computer, then **Refresh**.
  A device paired before is found again on its own; if it isn't, pair it again.
- **"The device hasn't allowed this computer yet"** (Android): unlock it, and answer **Allow** to “Allow USB debugging?”.
- **No sound from the Android device**: it needs Android 11 or later, and the app must allow its sound to be recorded (see `my-data/output/android.log`).
- **"Address already in use"**: another capture is already running (maybe from a terminal). Stop it first. From the terminal, you can also use another port with `--port`.
