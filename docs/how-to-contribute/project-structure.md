# Project structure

MiningCat is one Python package, `miningcat`, in `src/`. It follows a layered ("clean") architecture: the code is
split by what it depends on, and each layer only uses the layers below it.

```mermaid
flowchart TB
    I["interfaces<br/>CLI, web GUI, video game page"] --> A["application<br/>use cases"]
    I --> F["infrastructure<br/>SQLite, ffmpeg, Whisper, yt-dlp, AnkiConnect, OCR..."]
    A --> F
    A --> D["domain<br/>languages, text, subtitles, dictionaries, OCR clean-up"]
    F --> D
    I --> D
```

| Layer            | What it holds                                                                                              | May import                          |
| ---------------- | ---------------------------------------------------------------------------------------------------------- | ----------------------------------- |
| `domain`         | Language data and pure algorithms. No file, network or database access.                                    | nothing of the package              |
| `infrastructure` | Adapters to the outside world: the database, ffmpeg, Whisper, OmniVoice, edge-tts, yt-dlp, AnkiConnect, OCR engines... | `domain`, `config`                  |
| `application`    | The use cases: converter steps and jobs, dictionary lookups, cards, libraries, the video game capture.     | `domain`, `infrastructure`, `config` |
| `interfaces`     | What the user runs: the CLI, the web GUI, the page of `game serve`.                                         | everything                          |
| `config`         | Where files live (`paths`) and how the app runs its own processes.                                         | nothing of the package              |

`src/tests/architecture.test.py` checks these rules: a pull request that breaks them fails.

## Running it

- `python -m miningcat <command>`: the CLI (`interfaces/cli/`). Each subcommand is a `Command` object.
- `python -m miningcat.interfaces.web`: the web GUI, a Flask server on `127.0.0.1` that opens the browser. The
  server runs in a child process (`interfaces/web/serve.py`): the first one updates MiningCat (at launch, or between
  two servers after an update from the home page), loading no package that pip may have to replace.
- The `Makefile` runs both from the project root (`make gui`, `make epub`...), with `PYTHONPATH=src`.
- `desktop/`: the app, a window around the web GUI (Electron, outside the package).
- `koreader/miningcat.koplugin/`: the KOReader plugin (Lua), outside the package. It sends the words looked up on an
  e-reader to `POST /api/inbox`, through the door `interfaces/web/lan.py` opens on the local network.

The web GUI runs each converter step in its own process (`python -m miningcat audio`, `epub`, `align`...), so that
the heavy libraries (Whisper, OCR) stay out of the server and the step's output becomes the job's log.

## Where things are

```text
src/miningcat/
├── config/
│   ├── paths.py              # ProjectPaths: every folder (sources/, output/, library/, user/), all under my-data/
│   └── runtime.py            # the Python interpreter, and `python -m` command lines of the package
├── domain/
│   ├── languages/            # Language (the converter's variants, built with LanguageProfileBuilder), study languages
│   ├── text/                 # writing systems, kana, readings, Chinese scripts (ChineseScripts), Hangul,
│   │                         #   taigi/ (Hanji, Tâi-lô, Pe̍h-ōe-jī and the conversions between them)
│   ├── subtitles/            # Segment, SRT, punctuation fixes, finding a sentence in subtitles
│   ├── dictionary/           # deinflection (+ Yomitan's transforms/), glossaries, definition merging, frequency ranks
│   ├── segmentation/         # splitting a text into dictionary words (lexicon, splitter)
│   ├── sentence_readings/    # Mandarin readings chosen from the context, for cards
│   ├── words/ cards/         # word statuses and forms, card fields
│   ├── ocr/                  # regions, frame and text similarity, segments from OCR readings, comic page layout
│   ├── audio/                # where the voice is in a recording (a game's line, for its card)
│   ├── audiobook/ ebook/ frequency_lists/ library/
├── infrastructure/
│   ├── persistence/          # Database, SettingsStore, repositories (words, cards, dictionaries), DictionaryQueries
│   ├── media/                # ffmpeg: FfmpegCommand builder, m4b chapters, video files, browser copies, title cards...
│   ├── speech/               # Whisper, OmniVoice (own environment and process), edge-tts, ElevenLabs; Taigi's Qwen3-ASR, MMS
│   ├── downloads/            # one VideoHandler per platform (yt-dlp), and their registry
│   ├── capture/ hotkeys/     # window capture and the global capture key, one module per OS (+ webcams, AirPlay and Android, any OS)
│   ├── ocr/                  # OcrEngine (owocr), and the OCR worker process of comics
│   ├── anki/                 # AnkiConnect client, .apkg writer
│   ├── word_audio/           # one AudioSource per website (JapanesePod101, Wiktionary, Lingua Libre)
│   ├── translation/          # NLLB-200, Qwen3 (with context), their models and install
│   ├── dictionaries/ ebooks/ files/ system/ http.py
├── application/
│   ├── converter/            # steps/ (audio, ebook, subtitles, tts, export), speech engines, video pipeline, jobs...
│   ├── mining/               # lookup, segmentation, words, preferences, dictionaries, comprehension, translation...
│   ├── anki/                 # Anki setup, card queue, AnkiSync, .apkg export
│   ├── library/              # books/, comics/, videos/ of the reader and the player, the audio of converted books
│   ├── game_ocr/             # the saved window and areas, the capture session, the `game serve` process
│   └── study_language.py     # the language the user studies
└── interfaces/
    ├── cli/                  # main.py, one Command per subcommand, `game setup` and its area picker (in the browser)
    ├── web/                  # app.py (factory), blueprints/ (one per screen or API), templates/, static/
    └── game_page/            # the page of `game serve` (aiohttp + websocket)
```

Most packages of `application/` have an `__init__.py` that gathers their public functions (a facade): the web GUI
imports `application.anki` or `application.library.books`, never their inner modules.

## Audiobook pipeline

Each step reads the output of the previous one from `my-data/output/` (see [Files and folders](../how-to-use/files.md)):

```mermaid
flowchart LR
    A[sources/audiobook] -->|audio| B[output/chapters_audio]
    E[sources/ebook] -->|epub| T[output/chapters_text]
    T -->|tts| B
    B -->|align / transcribe| S[output/srt]
    T -->|align| S
    B -->|export| F[output/final]
    S -->|export| F
```

The steps are in `application/converter/steps/`. Their mode (`ConversionMode`: Standard, Generate subtitles,
Generate audio) says which ones run; `AudiobookJob` runs them one by one with `CliCommand`, and reports to a
`ProgressListener` (the web GUI publishes it to the page through Server-Sent Events). Requests are built with
`AudiobookRequestBuilder` and `VideoRequestBuilder`, which check the user's choices as they go.

`Alignment` and `Transcription` share their loop over the chapters (`ChapterSubtitles`, a template method): they only
say what the chapters are, their speech model and how their subtitles are made. `speech_engines.py` picks the model of
the language's profile: Whisper, or the local engines of the languages it doesn't know (Qwen3-ASR transcribes Taigi,
Meta's MMS aligner aligns it).

## Video pipeline

`VideoSubtitles` (`application/converter/video_subtitles.py`):

1. gets the video: `download_video()` picks a handler from `infrastructure/downloads/` based on the URL domain, or uses
   the local file directly;
2. keeps the subtitles the video came with (platform captions, sidecar `.srt`, embedded text tracks);
3. makes its own with a `SubtitleMaker`: `SpeechSubtitles` on the extracted audio, or `OcrSubtitles` for hardsubs;
4. converts the script if asked (Chinese characters, or Taigi's writing systems), then muxes every subtitle track into the final MP4.

## Web GUI

`interfaces/web/app.py` registers the blueprints of `interfaces/web/blueprints/`, the `security.guard()` hook (the
server only answers to `localhost`, and mutating requests need an `X-MiningCat: 1` header, so other websites open in
the browser can't drive it) and the error handlers of `errors.py` (each error of the app becomes a dialog).

- `jobs.py` and `event_bus.py`: the running job (one at a time) and the events the page follows (`/api/events`).
- `uploads.py`: files picked in the browser are uploaded to `my-data/sources/.staging/`, then each conversion gathers its own in `my-data/sources/.staging/job/`.
- `blueprints/pages.py`: the address of each screen. `blueprints/converter*.py`: the tools' options, jobs, files and results; `words.py`, `dictionaries.py`,
  `cards.py`, `sentence_tools.py`: the dictionary popup and the card creator; `books.py`, `book_audio.py`, `comics.py`:
  the reader; `videos.py`: the player; `game.py`: the video game capture.
- `templates/tools/` and `static/tools/`: one template and one script per tool (Games, Subtitles, Audiobooks, Word lists, CSV to cards), in the frame of `layouts/tool.html`.
  They share `shared.js` (options, language, uploads, installs), `job.js` (the progress panel), `book.js` (the book and its chapters) and `region.js` (the area drawn on a picture).
  *CSV to cards* makes its cards with the card creator's own parts (`MiningCatMining.cardParts` of `static/mining.js`).
- `templates/settings/` and `static/settings/`: one template and one script per tab of the settings. A tab is set up and loaded when it is opened. To add one, add a line to `TABS` in `settings.html`.
- `static/components/page.js`: what the scripts of the pages share (the API, elements, errors).

### Pages: Bootstrap

The pages are built with [Bootstrap 5.3](https://getbootstrap.com/docs/5.3/), copied in `static/vendor/` (the app works
offline: no CDN), with the fonts [Fredoka](https://github.com/hafontia/Fredoka-One) and
[Nunito](https://github.com/googlefonts/nunito) (SIL OFL 1.1), and
[Hanzi Writer](https://hanziwriter.org/) (MIT), which draws the stroke orders, loaded by `mining.js` when needed. Write
the markup with Bootstrap's components and utility classes (`card`, `btn`, `form-select`, `modal`, `offcanvas`,
`d-flex gap-2`...) and its icons (`<i class="bi bi-trash"></i>`), in the templates as in the scripts that build HTML.

- `static/icons.css` and `static/icons/`: MiningCat's own icons, one SVG each. An icon takes the colour and the size of
  its text (`<i class="bi bi-trash"></i>`), and the side menu and the settings tabs draw those of `static/icons/candy/`
  in colour. To add one, put its 24 x 24 SVG there and add its line to `icons.css`. The names are Bootstrap Icons' when it
  has the same drawing, and the Android, Apple, Discord and GitHub logos come from it (MIT).
- `static/mascot/`: the renders of the mascot. It shows **at most once on a screen**, only when it has something to say:
  a language to choose, an empty list, Anki closed, a long job, the day's reviews done.
- `templates/base.html`: what every page loads (Bootstrap, the theme, the components' styles, `ui.js`).
- `templates/layouts/app.html`: the frame of the pages, with the side menu. A page extends it and fills its blocks: `heading`, `status`, `tools` (the buttons of the header), `content` and `overlays` (the modals and the reading views).
- `templates/components/sidebar.html`: the side menu. Its entries are the `MENU` list at the top of the file.
- `static/components/`: one file per reusable block. `tokens.css` holds the design values (background, glass, gel, radius, gaps), for the light and dark modes: change the look there, not in the components.
  Then `layout.css`, `sidebar.css`, `panel.css` (`mc-panel`, `mc-inset`, and Bootstrap's cards and modals), `controls.css` (buttons, fields, switches, lines of options, choices, badges), `tool.css` (the frame of the tools), `media.css` (a list of links with gel icons), `type.css` (the two fonts), `achievements.css` with `static/gems/` (a gem per tier), `languages.css` (the tile and the colour of each study language), `mascot.css`, `charts.css` with `charts.js` (ball, jellies, heatmap, legends, tooltips), `library.css` with `library.js` (the covers of the Reader and the Player), `settings.css` and `format.js` (dates and numbers).
- `templates/home/` and `static/home/`: the home page, one template and one script per block (goal, today, week, continue, reviews...). `home.html` puts them in order, `home.js` loads them.
- `static/theme.css`: MiningCat's colours, as Bootstrap variables (the orange primary, light, dark and the reader's
  sepia mode), the highlight colours of the text (`--mc-hl-*`: the default palette and two for colour blindness) and
  the colour of the heatmap of reviews (`--mc-heatmap`).
  Bootstrap is used without Sass: a colour changes here, not in the pages.
- `static/theme.js`: the user's colour preferences (`application/user_preferences.py`, kept in `my-data/user/user-config.json`, `/api/preferences`), written on `<html>` by `base.html` and applied before the page is drawn: the colour mode (`data-bs-theme`: light, dark or the system's; the reader sets its own while a book is read with `MiningCatTheme.set()`) and the highlight palette (`data-mc-highlights`).
  Controls only need an attribute: `data-mc-theme-toggle`, `data-mc-theme-choice`, `data-mc-highlights-choice`.
- `discord_status.py`: the user's Discord status (Rich Presence), from the page last opened, the language studied
  and the Anki streak (`application/anki/reviews.py`, given by the home page's `/api/anki/reviews`);
  `infrastructure/system/discord_presence.py` sends it to the Discord app from a thread. It needs the Application ID
  of a Discord application (`DISCORD_CLIENT_ID`, or the `MININGCAT_DISCORD_CLIENT_ID` environment variable), whose
  name is the one Discord shows and whose Rich Presence art asset `logo` is the image (`docs/assets/logo/miningcat.png`).
- `static/ui.js`: the message dialogs (`MiningCatUI.dialog()`, a Bootstrap modal) and the toasts (`MiningCatUI.toast()`).
- Custom CSS only for what Bootstrap and `static/components/` have no class for, its classes starting with `mc-`: `static/app.css` (shared by
  the pages), and the engines of the screens: `reader.css` (the paginated book), `player.css` (the subtitles over the
  video), `comic.css` (the text over the pages), `mining.css` (the words highlighted in the text, the definitions,
  the waveform).
- The scripts show and hide elements with the `hidden` attribute (`app.css` makes it win over `d-flex` and the like).

## Mining (dictionaries, words, Anki)

- `infrastructure/persistence/`: the SQLite database `my-data/library/miningcat.db` (dictionaries, words, cards, settings,
  the activity and achievements).
  The SQL lives in the repositories and in `DictionaryQueries`, never in the use cases.
- `application/mining/dictionaries/`: imports Yomitan-format dictionaries and frequency lists (a `DictionaryImporter`
  per kind of file), in the background. `recommended.py` installs the open dictionaries and lists listed in
  `domain/dictionary/recommended.py` (their licenses checked by hand): downloaded by `infrastructure/dictionaries/remote.py`,
  and made Yomitan frequency lists by `word_lists.py` when published as spreadsheets, CSV or level lists (Unicode's
  Unihan database a character dictionary, by `unihan.py`, both zipped by `yomitan_zip.py`; stroke orders read by `strokes.py` into the strokes table,
  by `application/mining/dictionaries/stroke_orders.py`; `domain/dictionary/stroke_orders.py` tells which ones draw each language).
- `domain/dictionary/deinflection.py` and `transforms/`: Yomitan's deinflection rules, ported to Python (exported by
  `tools/export_yomitan_transforms.mjs`).
- `application/mining/lookup.py`: `DictionaryLookup` finds the entries for the text at the cursor, longest match
  first.
- `application/mining/segmentation.py`: splits a whole chapter into dictionary words, to colour them by status. The
  headwords of the enabled dictionaries are loaded in memory once per language.
- `application/anki/`: AnkiConnect, the card queue, status sync and `.apkg` export.

`tests/fake_ankiconnect.py` is an in-memory AnkiConnect used by the tests; run it with
`python src/tests/fake_ankiconnect.py` to try MiningCat without Anki.

## Video game / screen share

`python -m miningcat game serve` (run by the web GUI in a subprocess, so that **Stop** can end it):

1. reopens the window saved in `my-data/sources/game_ocr.json` with the capture backend of the current OS (`infrastructure/capture/`);
2. on each press of the capture key (`infrastructure/hotkeys/`), or about twice per second in continuous mode,
   grabs a frame and crops the screenshot area and the text area (`application/game_ocr/session.py`);
3. reads the text area with `OcrEngine` (in continuous mode, only once it changed and settled);
4. pushes the screenshot + text to the page through a websocket (`interfaces/game_page/server.py`).

When the backend can record the sound (`CaptureBackend.audio_recorder()`: a window's on macOS, `macos_audio.py`; a
capture card's audio input with FFmpeg, `webcam_audio.py`; a phone's through the AirPlay or Android service), its recorder keeps
the last two minutes in memory (`infrastructure/capture/audio.py`). Each capture's clip is cut from it once its line
is over, with the line's span found by `domain/audio/voice.py` (`application/game_ocr/capture_audio.py`), and the card
creator gets it through MiningCat's server (`/api/game/audio/...`, `application/game_ocr/line_audio.py`).

The **iPhone / iPad (AirPlay)** source (`infrastructure/capture/airplay/`, the AirPlay component) is a receiver of
AirPlay screen mirroring, as [UxPlay](https://github.com/FDH2/UxPlay) does it: `python -m miningcat airplay`, started by
`backend.py` and running as long as MiningCat does, announces itself with Bonjour (`advertise.py`), answers the phone's
RTSP requests (`receiver.py`: pairing in `pairing.py`, FairPlay in `fairplay/`), decrypts and decodes its screen and
sound with PyAV (`streams.py`), plays the sound, and serves the latest frame and the recorded sound to the capture
process on 127.0.0.1 (`service.py`).

The **Android (via USB or Wi-Fi)** source (`infrastructure/capture/android/`, the Android component) runs [scrcpy](https://github.com/Genymobile/scrcpy)'s server on the device through adb, both downloaded at fixed versions by `tools.py`.
`adb.py` lists the devices (over USB, or over the Wi-Fi once paired with Wireless debugging) and pairs them.
`scrcpy.py` speaks scrcpy's protocol, and decodes the screen (H.264) and sound (Opus) with PyAV.
`python -m miningcat android` (`service.py`, started by `backend.py`) keeps the session with the selected device, and connects to it again when it's lost.

Both services share `infrastructure/capture/mirroring/`: the API they serve to the capture process on 127.0.0.1 (`server.py`: `/status`, `/frame`, `/audio`), starting them and asking them for the screen and sound (`client.py`), and playing the device's sound on the computer (`playback.py`).

See [Add a capture backend](add-capture-backend.md) to support another OS.

## Language-specific code

Everything that depends on the language variant goes through its `LanguageProfile`
(`domain/languages/language.py`): adding a language mostly means adding a member to the `Language` enum. See
[Add a language](add-language.md).
