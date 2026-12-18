# How to contribute

Contributions are very welcome, whether it's a bug report, a new language, a new video platform or a fix in these docs!

## Ways to help

- **Report a bug or suggest a feature**: open an [issue](https://github.com/linlin56/mining-cat/issues). For bugs, include the language, the mode, your OS and the log shown in the GUI (or the terminal output).
- **Proofread a language**: some languages were added by people who don't speak them. If you do, check the punctuation handling and the subtitles, and report what's wrong.
- **Add a language**: see [Add a language](add-language.md).
- **Add a video platform**: see [Add a video platform](add-video-platform.md).
- **Support video game capture on another OS**: see [Add a capture backend](add-capture-backend.md).
- **Improve the docs**: see [Documentation](#documentation) below.

## Development setup

Follow the [installation steps](../how-to-use/index.md#installation-from-source), then check that everything works:

```bash
make test
```

The [Project structure](project-structure.md) page gives an overview of the code.

## Tests

Tests use [pytest](https://docs.pytest.org/) and live in `src/tests/`, in folders that mirror the layers of the package: `tests/domain/`, `tests/application/`, `tests/infrastructure/` and `tests/interfaces/`. Test files are named after what they test, as `<module>.test.py` (e.g. `tests/application/converter/ebook_extraction.test.py` tests `application/converter/steps/ebook_extraction.py`).

```bash
make test                              # run the tests
make coverage                          # run the tests with a coverage report
.venv/bin/python -m pytest src/tests/application/converter/ebook_extraction.test.py -k chapters   # run a subset
```

A few rules:

- **No network in tests.** Mock `yt_dlp.YoutubeDL`, edge-tts, etc. Never point a test at a real URL.
- **Keep mock files small and open.** Test books, texts and subtitles live in `src/tests/mock/`: a few sentences each, written by us, never copyrighted content. Document any new mock in `src/tests/mock/README.md`.
- Shared mock paths and `skipif` markers are declared in `src/tests/shared.py`, with test helpers (`redirect_path()`).
- **Never touch the user's files.** `conftest.py` points every folder of `paths` (my-data/: sources/, output/, library/ and its database) to a temporary folder in every test: use `paths.srt`, `paths.ebook`... rather than building paths yourself.
- **The layers are checked**: `architecture.test.py` fails when a module imports a layer above its own (see [Project structure](project-structure.md)).

### Coverage

The CI fails if coverage drops below **80%**. The rules are in `.coveragerc`.
PR with a failed CI will not be merged.

## Linters

The CI lints the Python with [Ruff](https://docs.astral.sh/ruff/) (rules in `ruff.toml`) and the JavaScript with [Biome](https://biomejs.dev/) (rules in `biome.jsonc`).
Both also format the code, like Prettier: the CI fails when a file isn't formatted, `make lint-fix` formats it.
The formatters put one element per line in any collection too long for one line: a table of data written densely on purpose (readings, codes, tags) is kept as written between `# fmt: off` and `# fmt: on` in Python, after `// biome-ignore format: <reason>` in JavaScript.

```bash
make lint                              # both linters and the format check, as the CI runs them
make lint-fix                          # fix what they can fix by themselves, and format the code
```

Ruff is installed with the tests (`requirements/dev.txt`); Biome runs through `npx`, so it needs [Node.js](https://nodejs.org/).
`make install` also sets up a [pre-commit](https://pre-commit.com/) hook (`.pre-commit-config.yaml`): before each commit, it lints and formats the staged files.
When it fixes or formats a file, the commit stops: look at the change, `git add` it and commit again.
`pre-commit run --all-files` runs it on the whole code, `git commit --no-verify` skips it once.
When a rule is wrong in one place, silence it there with a reason: `# noqa: B023 (only used in this iteration)` in Python, `// biome-ignore lint/<group>/<rule>: <reason>` in JavaScript.
The files in `static/` are classic scripts that share globals, not modules: a global used by another script is marked with such a comment.

The commit that formatted the whole code is listed in `.git-blame-ignore-revs`, so that `git blame` shows who really wrote each line: GitHub reads it by itself, run `git config blame.ignoreRevsFile .git-blame-ignore-revs` once to get the same locally.
A later commit that only changes the form of many files (a new rule, a new formatter version) goes in it too.

## Continuous integration

On every push and pull request, GitHub Actions (`.github/workflows/actions.yml`):

1. installs the project on Ubuntu with Python 3.14 (`make install`);
2. runs `make coverage`;
3. runs the linters, Ruff and Biome, in a job of its own.

On `main`, it then builds these docs and deploys them to GitHub Pages.

A pull request that changes the app (`desktop/`) also builds it and starts it on Windows, macOS and Linux. The
installers are kept with the run, to try them.

## The app

`desktop/` holds the app: a window around MiningCat, made with Electron. MiningCat itself doesn't change, the app
starts it and shows it.

```bash
cd desktop
npm install
npm start      # the app, with this folder's MiningCat
npm test       # its tests
```

More in [`desktop/README.md`](https://github.com/linlin56/mining-cat/blob/main/desktop/README.md).

## Components

`requirements/base.txt` is MiningCat's base: what the portable version ships.
The large, optional parts are components (`src/miningcat/infrastructure/system/components.py`): Whisper (`requirements/speech.txt`), EasyOCR (`requirements/easyocr.txt`), RapidOCR, meikiocr, Google Cloud Vision, the AirPlay receiver (`requirements/airplay.txt`), Android mirroring (`requirements/android.txt`, plus the programs its `tools` module, `infrastructure/capture/android/tools.py`, downloads), and the speech engines of `infrastructure/speech/engine_install.py` (Qwen3-ASR, Taigi, OmniVoice).
Each says what it installs, which components it needs first, and whether it needs PyTorch, installed once with the first component needing it.

```bash
make install-base                                  # the base alone, to run MiningCat as the portable version does
python -m miningcat components                     # the components, and which are installed
python -m miningcat install-component rapidocr     # one of them (--pytorch cpu|cuda with an NVIDIA GPU)
```

A new dependency goes in `requirements/base.txt` only if MiningCat's base needs it.
Code using a component imports it where it's used, and tells which component to install when it's missing.

## Releases

MiningCat follows MAJOR.MINOR.PATCH versions (tags `vX.Y.Z`). As you go, add an entry to the **Unreleased** section of
`CHANGELOG.md` for each change users will see, under *Added*, *Changed* or *Fixed*, one bullet each with a bold title.

To publish a release: **Actions › Release › Run workflow** (`.github/workflows/release.yml`), choosing which number to
raise (or an exact version), and *draft* to check it before publishing. The workflow:

1. computes the version and checks that *Unreleased* lists something;
2. builds a portable archive per system (`.github/scripts/build-portable.sh`: MiningCat's files, an embedded Python with
   the base, FFmpeg on Windows and Linux, the launcher of `packaging/`), unpacks it and starts it (`smoke-test.sh`);
3. builds the update archive (`build-update.sh`: the code alone, that a portable MiningCat downloads to update in place);
4. builds the app for each system and checks that it starts;
5. moves the *Unreleased* entries under the new version in `CHANGELOG.md` (a commit by `github-actions[bot]`), then
   publishes the release, its notes from those entries and `.github/release-footer.md`, with `SHA256SUMS.txt`;
6. announces it on Discord with those entries (`.github/workflows/announce.yml`, `.github/scripts/discord.py`).
   A draft is announced when it's published; **Actions › Announce › Run workflow** announces a version again.
   It posts through the webhook of a channel, kept in the repository's secret `DISCORD_WEBHOOK_URL`: without it, nothing is sent.

A portable MiningCat is a folder with a `VERSION` file and no `.git`: its updates come from the releases
(`infrastructure/system/updates.py`), a clone's from `main`. The app's MiningCat is one too.

## Pull requests

1. Fork the repository and create a branch from `main`, e.g. `feat/korean-support` or `fix/epub-toc`.
2. Make your changes, with tests.
3. Run `make test` and `make lint` locally.
4. Update the docs if the change is visible to users (new option, new language, new platform...).
5. Open a pull request against `main` and describe what you changed and how you tested it.

Commit messages follow a light [Conventional Commits](https://www.conventionalcommits.org/) style: `feat: bilibili support`, `fix: OCR for Korean`, `docs: ...`.

### GUI changes

You can improve the GUI, but try to keep a nice user experience and change as little as possible. A new option should have a sensible default so that the simple use case stays simple.

## Documentation

These docs are built with [Zensical](https://zensical.org/). The pages are Markdown files in `docs/`, and the navigation is defined in `zensical.toml`.

Preview your changes locally:

```bash
pip install zensical
zensical serve
```

Then open <http://localhost:8000>. When adding a page, add it to the `nav` in `zensical.toml`.

### Screenshots

The screenshots in `docs/assets/screenshots/` are taken by `tools/screenshots.py`. It runs the GUI from a temporary copy of `src/`, with demo data (a short story, small Mandarin and Taigi dictionaries, a generated video, a fake AnkiConnect), so your own library never shows up. Then it drives Chrome with [Playwright](https://playwright.dev/python/) (ffmpeg makes the video):

```bash
pip install playwright           # uses your installed Chrome, no browser download
make screenshots                 # every screenshot
make screenshots ONLY=reader     # only the reader's: home, reader, card, player, words, tools, settings, taigi or goal
make screenshots FREQ=TOCFL      # with a frequency list: a file, or the title of one in your my-data/library/
```

With `FREQ`, the popup and the card creator show the word's rank. A list of your library is only read (exported to the temporary copy), and the translation models you downloaded are linked into the copy, so that the card creator and Settings › Translation work.

Retake them when a screen changes. To add one, add a step in `tools/screenshots.py` and reference the image from the page: `![What it shows](../assets/screenshots/<name>.png)`.

## License

By contributing, you agree that your contributions are released under the project's [AGPL-3.0-or-later](https://github.com/linlin56/mining-cat/blob/main/LICENSE) license.
