# Getting started

## Download

There are three ways to get MiningCat:

- **The app**, recommended for most people: MiningCat opens in its own window.
- **The portable version**, if you want something lighter: a folder you can put anywhere, and MiningCat opens in
  your browser.
- **From source**, to work on the code for instance: see [Installation from source](#installation-from-source).

With the portable version or from source, MiningCat runs in your browser. Use a Chromium browser (Chrome, Edge, Brave...):
problems that only happen in other browsers, like Safari or Firefox, aren't fixed first.

### The app

Download the file for your system from the [latest release](https://github.com/linlin56/mining-cat/releases/latest)
and install it:

- **Windows**: the file ending in `setup.exe`. Double-click it.
- **macOS** (Apple Silicon): the `.dmg` file. Open it and drag MiningCat into Applications.
- **Linux**: the `.AppImage` file. Make it executable, then open it.

MiningCat opens in its own window. The first time, it takes about a minute to get ready, and offers to bring your data
over if you used the portable version. You can also do it later from the File menu.

!!! note "The first time you open it"
    MiningCat isn't signed by Apple or Microsoft. On macOS, open System Settings, then Privacy & Security, and click
    **Open Anyway**. On Windows, if a warning shows up, click **More info** then **Run anyway**.

### Portable version

Take the **portable version** of your system from the same release. Unpack it where you want to keep MiningCat (not in a folder synced to the cloud), then:

| System | Archive | Start |
|---|---|---|
| Windows 10/11 (64 bits) | `MiningCat-X.Y.Z-windows-x64.zip` | double-click `MiningCat.bat` |
| macOS (Apple Silicon) | `MiningCat-X.Y.Z-macos-arm64.tar.gz` | double-click `MiningCat.command` (see below the first time) |
| Linux (64 bits) | `MiningCat-X.Y.Z-linux-x64.tar.gz` | run `./MiningCat.sh` |

It holds its own Python and FFmpeg (on macOS, an FFmpeg you installed already, with Homebrew for instance, is used
instead). Keep the window that opens while you use MiningCat.

!!! note "macOS: the first launch"
    MiningCat isn't signed by Apple: the first time, macOS refuses to open `MiningCat.command`. Open **System
    Settings › Privacy & Security**, click **Open Anyway** next to its name, then double-click it again. (Or, in the
    Terminal, from the MiningCat folder: `xattr -dr com.apple.quarantine .`)

!!! note "Linux: GNU Guix and NixOS"
    The portable version's Python and FFmpeg are built for the usual distributions: they look for their libraries in
    `/lib64` and `/usr/lib`, which Guix and NixOS don't have. On Guix, start it in a container that has this layout,
    from the MiningCat folder:

    ```bash
    guix shell --container --emulate-fhs --network --share=$HOME/.cache \
      bash coreutils gcc-toolchain zlib nss-certs -- bash MiningCat.sh
    ```

    On NixOS, try to enable [nix-ld](https://github.com/nix-community/nix-ld) (`programs.nix-ld.enable = true;`), then run
    `./MiningCat.sh`. To work on the code, see [Installation on GNU Guix](#installation-on-gnu-guix).
    (Note: I haven't personally tried NixOS. Please report if it works or not.)

Your books, dictionaries, words and settings are all in the `my-data/` folder of MiningCat: copy it into the new folder if you move MiningCat (see [Files and folders](files.md)).
The [updates](#updates) never touch it.

### Components

The archive holds MiningCat's base. The large parts are **components**, installed when you need them: MiningCat offers
them (Whisper before aligning an audiobook, for instance), or install them from **Settings › Components**:

- **Transcription & alignment (Whisper)**: aligns a book on its audiobook, transcribes the videos without subtitles;
- **Qwen3-ASR**, **Taigi speech engines**, **OmniVoice**: see [Taigi](taigi.md) and [Requirements](#requirements);
- OCR engines: **RapidOCR**, **meikiocr** (Japanese video games), **EasyOCR**, **Google Cloud Vision**;
- **AirPlay receiver**: an iPhone or iPad mirrored to the [video game source](video-game.md#iphone-or-ipad-airplay).
- **Android mirroring**: an Android phone or tablet mirrored to the [video game source](video-game.md#android-phone-or-tablet).

The components needing [PyTorch](https://pytorch.org/) install it first, once. With an NVIDIA graphics card, MiningCat
asks which build: **CUDA** (fast, about 2 GB) or **CPU** (about 200 MB).

**OCR engine.** By default (*Automatic*), MiningCat uses the best local engine your computer has, as
[owocr](https://github.com/AuroraWright/owocr) recommends: Apple's on macOS (Live Text for vertical text, Vision),
OneOCR (Windows 11's Snipping Tool) and Windows OCR on Windows, Chrome Screen AI (macOS and Windows, downloaded at its
first use, about 130 MB), then RapidOCR (included on Linux) and EasyOCR when installed. Choose another in Settings › Components. The online engines (Google
Lens, Bing, Google Cloud Vision) send the image to a company's servers: they're only used when you choose them. Google
Cloud Vision needs a service account key of your own Google Cloud project (a JSON file), sent from the same page.

## Requirements

To install MiningCat from its source instead (to work on its code, or on a system without a portable version):

- **Python** 3.14 (the version used in CI; tested with 3.14.5)
- **ffmpeg**, used to split, convert and render audio and video
    - macOS: `brew install ffmpeg`
    - Debian/Ubuntu: `sudo apt install ffmpeg`
    - Windows: see [Installation on Windows](#installation-on-windows)
- **A web browser**: the GUI is a local web page (nothing is sent online)
- **make**, to use the shortcuts below (you can also call `python -m miningcat` directly, see [CLI reference](cli.md))

Everything else (Whisper, yt-dlp, edge-tts, OpenCC, [owocr](https://pypi.org/project/owocr/)...) is installed by `make install`:
the base and the Whisper, EasyOCR and AirPlay components. `make install-base` installs the base alone, as the portable version
has it; the components then install from Settings › Components, `make install-speech`, `make install-easyocr`, `make install-airplay`, `make install-android`, or
`python -m miningcat install-component <id>` (`python -m miningcat components` lists them).
The local voice reading the sentences and the books, [OmniVoice](https://github.com/k2-fsa/OmniVoice), is large: install
it from Settings › Voice, or with `make install-omnivoice` (about 4 GB with its model, in its own
environment `.venv-omnivoice`). The first use can be long: the model is put in the cache, and each language's voice is made up once.

![Settings › Voice: the voices, and the one used](../assets/screenshots/settings-voice.png) Settings › Voice lists the voices of the language you study: click **Use** to choose the main one. It also sets OmniVoice's quality. edge-tts is used by default (faster, but online): once OmniVoice is installed,
OmniVoice takes over when Edge fails (a message tells you), and reads everything if you turn off *Use Edge when it's available*.

### ElevenLabs (optional, paid)

[ElevenLabs](https://elevenlabs.io) can read with a voice of your choice (e.g. one with the accent you're learning), using
your own account's credits. In **Settings › Voice › ElevenLabs**:

1. Paste an API key (ElevenLabs › Developers › API keys) with the permissions **Text to Speech**, **Models: read** and
   **User: read** (**Voices: read** as well, to show the voice's name). A free account can't use the voices of the voice
   library through the API: a paid plan is needed for them.
   The key is kept encrypted in the database, with the key file `my-data/user/secret.key`: moving MiningCat to another computer, take it along with `my-data/library/`, or paste the API key again.
2. Pick the model (the list comes from your account). *Latest* (the default) is ElevenLabs' latest model that reads
   the language, the newer one as soon as ElevenLabs releases it.
3. Paste the ID of the voice reading the language you study: find a voice in the
   [voice library](https://elevenlabs.io/app/voice-library), then *Copy voice ID*.

Its voice is then offered in every voice list (the card creator, *CSV to cards*, **Audiobooks**), after
the others: it only reads what you pick it for. Turn on **Use ElevenLabs as the main voice** to have it read every sentence
without audio of the cards you make (and every word without a recording) and be the first voice of **Audiobooks**: each
character read uses credits, and the audio isn't generated once they run out. The text in square brackets (the
readings of `字[zi4]`) is never sent: the recent models would read it as audio tags.

## Installation from source

```bash
git clone https://github.com/linlin56/mining-cat.git
cd mining-cat

# Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

# Install the dependencies
make install
```

!!! tip
    The Makefile automatically uses `.venv/bin/python3` when it exists, so `make` commands work even if you forget to activate the environment.

!!! note "macOS 26.0 to 26.2"
    If you're on macOS 26.0, 26.1 or 26.2 and Python installed with Homebrew doesn't work (`Symbol not found: _XML_SetAllocTrackerActivationThreshold`),
    it's a [Homebrew issue](https://github.com/Homebrew/homebrew-core/issues/277330). Install Python another way, then recreate the environment:

    - the installer from [python.org](https://www.python.org/downloads/macos/), then `rm -rf .venv && python3.14 -m venv .venv`
    - or [uv](https://docs.astral.sh/uv/):

        ```bash
        uv python install 3.14
        rm -rf .venv && uv venv --python 3.14 --seed .venv
        ```

    Then `make install` as usual.

### Installation on Windows

Windows doesn't come with `make`, Python 3.14 or ffmpeg. The simplest way to get them is [Chocolatey](https://chocolatey.org/install), a package manager for Windows.

1. Open **PowerShell as administrator** (right-click on PowerShell › *Run as administrator*), and install Chocolatey by following [its guide](https://chocolatey.org/install#individual).
2. In the same window, install the tools:

    ```powershell
    choco install git make python314 ffmpeg -y
    ```

3. Close PowerShell and open a new one, **not** as administrator this time (the new window sees the newly installed tools). Then:

    ```powershell
    git clone https://github.com/linlin56/mining-cat.git
    cd mining-cat

    make venv       # creates .venv with Python 3.14
    make install    # installs the dependencies in .venv
    make gui
    ```

The Makefile uses `.venv\Scripts\python.exe` when it exists: no need to activate the environment.

!!! tip "Without make"
    Every `make` command is a shortcut for a Python command (see [CLI reference](cli.md)). In PowerShell, from the `mining-cat` folder:

    ```powershell
    py -3.14 -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements/base.txt
    .venv\Scripts\python.exe -m pip install --no-deps "owocr>=1.26.8"

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -m miningcat.interfaces.web --port 5050
    ```

    Don't forget the `owocr` line: it isn't in `requirements/base.txt` (it's installed apart, without its dependencies), and the [video game](video-game.md) OCR needs it. `$env:PYTHONPATH` only lasts as long as the PowerShell window: set it again in a new one.

### Installation on GNU Guix

Installation procedure on GNU Guix (tested on Guix System)

```bash
git clone https://github.com/linlin56/mining-cat.git
cd mining-cat

./guix-dev      # a shell in the container: the first time, it creates .venv with Python 3.14 (uv)
make install    # in the container, as usual
make gui
```

Then open <http://127.0.0.1:5050/> in your browser.  
`exit` leaves the container.  
To run a single command without opening its shell: `./guix-dev make gui`.  

`~/.cache` (the downloads and the models) and `~/.local/share/uv` (the Python of `.venv`) are shared with the container, so they're kept from one session to the next. The container only sees the `mining-cat` folder and these two.

!!! note "Commits"
    `make install` sets up the pre-commit hooks, which run with the Python of `.venv`: it only works in the container. Make your commits in `./guix-dev` (your `~/.gitconfig` is visible there); `git push` works from outside too.

!!! note "Not `make venv`"
    `make venv` looks for `python3.14`, which isn't on Guix: `./guix-dev` creates `.venv` itself.

## Launch the GUI

```bash
make gui
```

MiningCat starts a small local server and opens the GUI in your browser at <http://127.0.0.1:5050/>. Keep the terminal open while you use it, and press `Ctrl+C` there to stop it. Use `make gui PORT=8080` if the port is already taken.

### Updates

**Portable version.** MiningCat looks for a newer release on GitHub, and the home page offers it with what's new.
**Update** downloads the code alone (about 1 MB), writes only the files that changed, and installs only the packages
whose requirements changed: your components stay.
A copy of the database is kept first in `my-data/library/backups/` (the last three updates').
If installing the packages fails (offline, for instance), MiningCat tries again at its next launch.

**Installed with git.** When it starts, MiningCat looks on GitHub for a newer version: the newest commit of `main` whose tests passed (a commit whose tests failed, or haven't run yet, waits for the next one). The home page then offers it, with what's new: **Update** brings the code up to date and installs the packages that changed (pip's output shows in the terminal, which can take a few minutes), then MiningCat starts again by itself and the page reloads. Wait for the running job to end first: no update runs during one. If installing the new packages fails, MiningCat stops (the new code would miss them): run `make install`, then `make gui`.

In **Settings › Preferences › Updates**, choose **Update at launch** to update without being asked: `make gui` then updates MiningCat before opening it. You can also update from the terminal with `make update`.

Your books, videos, dictionaries, words and settings (`my-data/`) are never touched by an update. Updates are off (`make update` tells why) when MiningCat can't update on its own:

- it wasn't installed with `git clone` (downloaded as a ZIP), or `git` isn't in the PATH;
- the clone is on another branch than `main`, or its `origin` isn't MiningCat's GitHub repository (a fork);
- you changed files of the code (`git status`): update with git yourself.

### Choose the language you study

The home page first asks which language you study. Every screen then only shows what belongs to it: the books of the reader, the videos of the player, your words and your cards, and in the settings the dictionaries and Anki decks of that language. Change it at any time: click the language at the top of the side menu.

![The home page asks which language you study](../assets/screenshots/home-language-picker.png)

The side menu opens every screen, and each screen does one thing:

| Screen | What it does |
| ------ | ------------ |
| **My words** | Your words and their status, and the next words to learn |
| **Cards** | The cards you made, to send to Anki or to export |
| [**Achievements**](#achievements) | What you unlocked, once you turn them on |
| [**Reader**](reader.md) | Read books and comics |
| [**Player**](player.md) | Watch videos with their subtitles |
| [**Games**](video-game.md) | Read the text of a game while you play |
| [**Clipboard**](clipboard.md) | Read any text you paste |
| [**E-reader**](ereader.md) | The words sent from your e-reader |
| [**Subtitles**](video.md) | Make the subtitles of a video |
| [**Audiobooks**](audiobook-ebook.md) | Match a book with its audio, or have it read aloud |
| [**Word lists**](frequency-lists.md) | List the words of a book or a video |
| **CSV to cards** | Make a card for each row of a file |

The home page shows the books, comics and videos you opened last.
When Anki is open (with AnkiConnect), it also shows where your reviews stand today
(not started, cards left, or done), your streak of days in a row with reviews, and a heatmap of your reviews in the
current year (its buttons go to the years before, when they have reviews). Only the decks linked to the language you study count (with their subdecks): the deck its cards go
to and the decks synced with its words, in **Settings › Anki**. Your other decks (maths...) don't.

![The home page, once the language is chosen: today's Anki reviews, the streak, what to continue and the heatmap](../assets/screenshots/home-hub.png)

### Vocabulary goals

Set a goal in **Settings › Goals**: "I want to know 5000 words by June 1st". Until you
do, the home page invites you to. Then it shows at the top, for the goal with the nearest date (set several for
milestones along the way), the words you know, the day you'll get there and the words known each of the last 7 days.

Each of these days is a jelly, whose face compares its new words with your usual day (the median of your last 30 days
with new words): asleep without any, unimpressed under half of it, smiling, or laughing from one and a half times.

**Show details** unfolds the rest (your browser remembers it):

- the **forecast**: the day you'll get there if you see your decks' limit of new cards a day, from the words you have
  in learning and the new cards to come. Its details: the forecast of your other goals, the words that became known
  a day over the last 30 days, and the words to know a day the goal takes.
  Without Anki, the date at your current pace;
- the **new cards a day** to see in Anki from tomorrow on, next to your decks' limit (raise it in Anki when it's
  lower) and the new cards you actually saw a day over the last 30 days. Its details: the count of each goal, and the
  words in learning that should be known by the goal's date, and later;
- the **cards to mine a day**, once the new cards already waiting in Anki (and the cards made in MiningCat but not sent
  yet) are counted, and how many days they last at your decks' limit. Its details: the count of each goal;
- a chart of your known words over time, with the forecast (dashed) and the line your goals take (to the nearest goal,
  then from one goal to the next), and a chart of the words known each week.

![The vocabulary goal on the home page, its details unfolded: the forecast, the new cards and the cards to mine a day, the chart of known words and of the words known each week](../assets/screenshots/home-goal.png)

With several goals to come, the new cards and the cards to mine a day are the ones that reach them all: those of the
most demanding goal, named under the count. Enough cards for the nearest goal don't make them 0 while the next goals
need more. A goal counts **known words**, not cards: a word is known once its card's interval reaches the known
interval of **Settings › Anki** (21 days by default), so the new cards and the cards still in learning of your decks
aren't known words yet.

A new card isn't always known weeks after you first see it: a word you already knew, answered Easy, is known at once;
most take weeks, some never get there. MiningCat measures it on your Anki cards of the last year: the share of new
cards known within each number of days (a card not known yet only tells that it takes it longer than its age, so the
recent cards don't skew it), told under the charts. The forecast and the counts use it for the new cards to come, and
for each word in learning, from how long ago you first saw it: one seen long ago and still not known is a hard one,
with less of a chance. Until you've reviewed enough cards (or without Anki), they count with usual values: a delay
before a card is known, and the share of cards that get there; the shaded days before the goal's date in the chart are
then too late for new cards. The history of your known words comes from your Anki reviews (the day a card reached the
known interval), from the words you marked known yourself, and from the number of known words MiningCat records each
day it syncs with Anki or shows the goal. Marking known the words you already know counts them at once.

A goal is **reached** on the first day you know enough words, before its date: it gets a filled point on the chart, on
that day, and the home page congratulates you for two weeks. A goal whose date passes first is **missed**: it gets a
hollow point on its date, above the number of words you knew that day, and the home page tells you when you'll get
there at your current pace. Either way, the goal stays in the list of **Settings › Goals**, as the history
of your goals (delete it there), and the nearest goal still to come takes over.

### Achievements

Achievements are off until you turn them on: the home page offers them, and **Settings › Preferences ›
Achievements** turns them on or off. They reward what you do in MiningCat: cards made, words known, books, comics and
videos finished, Anki reviews, game lines captured, conversions, your setup... Most have up to five tiers, from Bronze
to Diamond; a few are secret until you unlock them.

When you unlock one, a popup tells you, in a corner of any page. Several pile up: the one in front closes after a few
seconds, or with its cross, then the next comes forward. Each tier gives points, and your points make your rank, from
**Curious cat** to **Legend**. Their page, **Achievements** in the side menu, shows your rank, every
achievement with its count and the goal of its next tier, and filters them (all, unlocked, to do).

![Achievements: the rank, and the achievements by category](../assets/screenshots/achievements.png)

When you turn them on, your cards, words, books and reviews so far count at once. What only the achievements keep
(words looked up, conversions, game lines...) counts from then on. A tier once unlocked stays, even if you delete
the cards or books that unlocked it.

The **Settings** have a tab per topic: **Dictionaries** (dictionaries and frequency lists), **Characters** (for the Chinese languages: the characters you learn and how they are read), **Anki**, **E-reader**, **Translation**, **Voice**, **Components** (what MiningCat installs when you need it), **Goals** and **Preferences**: the theme (light, dark, or your system's), the highlight colours (with palettes for colour blindness), the colour of the heatmap of reviews (orange, green, blue, purple, pink, or a rainbow along the year), the achievements, the Discord status and the updates. The moon button of the side menu also switches between light and dark.

![Settings › Preferences: theme, highlight colours and Discord status](../assets/screenshots/settings-preferences.png)

While MiningCat runs, your Discord profile shows what you do in it ("Reading a book", "Watching a video", "Playing" and the [source name](video-game.md) of a game...) and the language you study, with your Anki streak once the home page got it ("Japanese · 🔥 12-day streak"), if the Discord app is open on the same computer. Turn it off in **Settings › Preferences › Discord**.

You can drop your files on the audio, book, video and CSV fields. The files you pick are copied into the project's `my-data/sources/.staging/` folder until the next start.

**Subtitles**, **Audiobooks** and **Games** share two options:

| Option | What it does |
| ------ | ------------ |
| **Language** | Only when the language studied has several variants (Mandarin: Taiwan or China, English: US or UK). It drives transcription, punctuation fixes, voices and subtitle metadata. MiningCat remembers your choice. |
| **Convert the text to** | Only for Chinese: converts the text between simplified and traditional characters (e.g. read a book from China in traditional). |

A job goes on when you leave its screen. One runs at a time: the other screens say what is running.

When you're done, the videos are in `my-data/output/final/`. Open them in MiningCat's [video player](player.md), or in any player you like, and start mining!

## Accepted inputs

| Input      | Formats                                                      |
| ---------- | ------------------------------------------------------------ |
| Ebook      | `.epub` (recommended), `.txt` (one or several files)         |
| Audiobook  | `.m4b` (split with its chapter markers), `.mp3`, `.m4a`, `.aac`, `.ogg`, `.wav`, `.flac`, `.opus` (one file per chapter) |
| Video      | A URL from a [supported platform](video.md#from-a-link), or any local video file ffmpeg can read |
| Video game | Any window on screen ([Linux and macOS](video-game.md#supported-systems)) |

See [Files and folders](files.md) for where everything ends up.
