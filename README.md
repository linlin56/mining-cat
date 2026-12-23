# MiningCat 🐱

<img src="docs/assets/logo/miningcat.png" alt="MiningCat logo: an orange cat with a miner's helmet and a pickaxe" width="160">

📖 **Documentation: <https://linlin56.github.io/mining-cat/>**

🎬 **Watch the presentation video (2 min):**

[![Watch the presentation video of MiningCat on YouTube](docs/assets/video/introducing-miningcat.jpg)](https://www.youtube.com/watch?v=vekOqUk3cYM)

MiningCat is a free and open source, all-in-one tool for learning languages through immersion and sentence mining. Read, watch and play in the language you study, look up words in your own dictionaries, and turn the sentences you like into Anki flashcards.

> ℹ️ Support is experimental for some languages. [Issues](https://github.com/linlin56/mining-cat/issues) are very welcome!

## Features

- 📚 **Read** EPUB, TXT, HTML, Markdown, comics and manga (horizontal or vertical text, furigana, saved progress), or paste any text in the Clipboard page.
- 🎬 **Watch** local videos, or YouTube, Instagram (Reels) and Bilibili videos, in a player made for mining.
- 🎮 **Play**: dialog boxes of a game (a window, a capture card, an iPhone or iPad, an Android phone or tablet) are read with OCR and sent, with a screenshot, to a page you can mine from.
- 🔎 **Look up** words with a popup that reads [Yomitan](https://github.com/yomidevs/yomitan)-format dictionaries, with conjugation handling, pitch accent, audio and frequency ranks.
- 📈 **Track** your progress: words coloured by status, comprehension of each text, and the **i+1** sentences worth mining next.
- 🏆 **Unlock achievements** (optional) as you mine, read, watch, play and review, from Bronze to Diamond, and climb from Curious cat to Legend.
- 🃏 **Make cards** (word, reading, definitions, sentence, audio, image, translation) sent to Anki through AnkiConnect, or exported as `.apkg`. Your Anki decks keep your word statuses up to date.
- 🎞️ **Create mineable videos** (`.mp4` + `.srt`) from an audiobook and its ebook, an audiobook alone, an ebook alone (text-to-speech), or a video without subtitles (transcription, or OCR of burned-in subtitles).
- 🈶 **Chinese tools**: simplified ⇄ traditional conversion, zhuyin / pinyin, context-aware readings.
- 🇹🇼 **Taigi tools**: Hanji ⇄ Tâi-lô ⇄ Pe̍h-ōe-jī conversion, and local speech engines for Taigi (`make install-taigi`, which MiningCat also offers when you choose Taigi).

**Languages:** Mandarin (Taiwan, traditional / China, simplified), Cantonese (Hong Kong), Taiwanese Hokkien (Taigi: Hanji, Tâi-lô and Pe̍h-ōe-jī), Japanese, Korean, Vietnamese, Russian, Ukrainian, English (US / UK), French, German, Dutch, Italian, Spanish, Portuguese (Brazil / Portugal), Polish, Czech.

## Under the hood

MiningCat chains several speech and NLP components into one local, multilingual pipeline:

| Task | Components |
| --- | --- |
| Speech recognition | [faster-whisper](https://github.com/SYSTRAN/faster-whisper), with selectable model sizes (tiny to large / turbo); [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) for Taigi, and optionally instead of Whisper for the other languages (`make install-qwen`) |
| Forced alignment of a book's text on its audiobook | [stable-ts](https://github.com/jianfch/stable-ts) (Whisper-based); Meta's MMS aligner on the romanized text for Taigi |
| Speech synthesis | [OmniVoice](https://github.com/k2-fsa/OmniVoice) (local, every language: `make install-omnivoice`); [edge-tts](https://github.com/rany2/edge-tts) by default (online, faster); Meta's [MMS-TTS](https://huggingface.co/facebook/mms-tts-nan) (local) for Taigi |
| OCR (hardsubs, games, manga) | Apple Vision / Live Text on macOS, [EasyOCR](https://github.com/JaidedAI/EasyOCR) and [owocr](https://github.com/AuroraWright/owocr) elsewhere |
| Offline machine translation of sentences and subtitles | Meta's [NLLB-200](https://github.com/facebookresearch/fairseq/tree/nllb) with [CTranslate2](https://github.com/OpenNMT/CTranslate2), or [Qwen3](https://github.com/QwenLM/Qwen3) with the subtitles' context (`make install-translation`) |
| Word segmentation | Longest dictionary match, [jieba](https://github.com/fxsjy/jieba) and [Janome](https://github.com/mocobeta/janome) for frequency lists |
| Morphology | Deconjugation (Japanese, Korean, French, Spanish...), Mandarin readings chosen from the context |
| Learner modelling | Word statuses synced from Anki (card maturity), comprehension rate, i+1 recommendation bounded by a frequency list |
| Chinese script conversion | [OpenCC](https://github.com/BYVoid/OpenCC) |
| pinyin / zhuyin conversion | [zhuyin-converter](https://github.com/linlin56/zhuyin-converter) |
| Taigi writing systems | Hanji readings with [taibun](https://github.com/andreihar/taibun), Tâi-lô ⇄ Pe̍h-ōe-jī syllable by syllable |

It is a Python project with a local web interface, tested on Linux, macOS and Windows, with a test suite and a CI that requires at least 80% coverage.

## Getting started

Download MiningCat for your system (Windows, macOS Apple Silicon, Linux) from the
[latest release](https://github.com/linlin56/mining-cat/releases/latest):

- **The app** is recommended for most people: install it and MiningCat opens in its own window.
- **The portable version** is still available if you want something lighter: unpack it and double-click
  `MiningCat.bat`, `MiningCat.command` or `MiningCat.sh`. MiningCat opens in your browser.
- **From source**, to work on the code for instance: see below.

The app and the portable version include Python and FFmpeg: nothing else to install.
Whisper, the OCR engines and the other large parts install from MiningCat when you need them (Settings › Components),
and the home page offers each new version. See [Getting started](https://linlin56.github.io/mining-cat/how-to-use/).

### From source

To work on the code. **Requirements:** Python 3.14 (tested with 3.14.5), [ffmpeg](https://ffmpeg.org/) (`brew install ffmpeg` / `sudo apt install ffmpeg`), a web browser, and `make`. On Windows, see [Installation on Windows](https://linlin56.github.io/mining-cat/how-to-use/#installation-on-windows).

```bash
git clone https://github.com/linlin56/mining-cat.git
cd mining-cat

python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

make install                   # installs everything else (Whisper, EasyOCR, yt-dlp, OpenCC, owocr...)
                               # (make install-base: the base alone, as the portable version)
make gui                       # opens http://127.0.0.1:5050/ in your browser
```

Use a Chromium browser (Chrome, Edge, Brave...): problems that only happen in other browsers, like Safari or Firefox, aren't fixed first.

Keep the terminal open while you use MiningCat, and press `Ctrl+C` to stop it (`make gui PORT=8080` if the port is taken). The home page asks which language you study, then shows your progress, with a side menu to open every screen.

Then import your dictionaries and connect Anki in *Settings*, add a book or a video, and click a word to start mining. The full guides (audiobooks & ebooks, videos, video games, reader, player, dictionaries & Anki cards, CLI) are in the [documentation](https://linlin56.github.io/mining-cat/how-to-use/).

## Contributing

Bug reports, language proofreading, new languages, new video platforms, capture backends for other systems and doc fixes are all very welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and the [contributor guide](https://linlin56.github.io/mining-cat/how-to-contribute/).

## License

MiningCat is free software, released under the [GNU Affero General Public License v3.0 or later](LICENSE) (AGPL-3.0-or-later). If you distribute a modified version, or make it available to users over a network, you must publish its source code under the same license.

The MiningCat logo ([docs/assets/logo/](docs/assets/logo/)) is © linlin56, under the [CC BY-SA 4.0](docs/assets/logo/LICENSE.md) license. The name and the logo stay the identity of this project: a fork must use its own.

MiningCat doesn't provide any book or video. Only use it with content you are allowed to use.

## Community
Join our [Discord server](https://discord.gg/w7kRrq6BVS)!
