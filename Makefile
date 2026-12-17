.PHONY: help venv gui reader player install install-base install-speech install-easyocr install-airplay install-android update install-translation install-qwen install-taigi install-omnivoice test coverage lint lint-fix screenshots audio epub align export chapter1 chapter run clean video game-setup game

# Defaults
CHAPTER  ?= 1
N        ?= 1
MODEL    ?= tiny
LANGUAGE ?= mandarin_tw
PRESET   ?= ultrafast
RANGE    ?=
URL      ?=
FILE     ?=
APP_ID   ?= web
TRANSLATION ?= nllb-600m
HOTKEY   ?= F9
# On Windows, make runs the recipes with cmd.exe: no shell syntax in them (`VAR=x cmd`, `if [ ... ]`, `$$(...)`), make
# conditionals instead. The venv's Python has backslashes there, cmd.exe reading `.venv/...` as an option.
ifeq ($(OS),Windows_NT)
  _VENV_PYTHON := .venv/Scripts/python.exe
  _VENV_PYTHON_CMD := .venv\Scripts\python.exe
else
  _VENV_PYTHON := .venv/bin/python3
  _VENV_PYTHON_CMD := $(_VENV_PYTHON)
endif
ifeq ($(wildcard $(_VENV_PYTHON)),)
  PYTHON ?= python
else
  PYTHON ?= $(_VENV_PYTHON_CMD)
endif
# The package lives in src/: `python -m miningcat` runs the CLI, `python -m miningcat.interfaces.web` the web GUI.
# Exported by make itself, so that it also works with cmd.exe.
export PYTHONPATH := src
MAIN     := $(PYTHON) -m miningcat
WEB      := $(PYTHON) -m miningcat.interfaces.web

PORT     ?= 5050

# Creates .venv with Python 3.14, even when other versions are installed (`py -3.14` is the Windows launcher).
# On Linux, the game capture needs PyGObject from the system (python3-gi): the venv must see the system packages.
venv:
ifeq ($(OS),Windows_NT)
	py -3.14 -m venv .venv
else
	python3.14 -m venv $(if $(filter Linux,$(shell uname -s)),--system-site-packages) .venv
endif

# Web GUI (opens in your browser)
gui:
	$(WEB) --port $(PORT)

# Ebook reader (same server, opens the library)
reader:
	$(WEB) --port $(PORT) --reader

# Video player (same server, opens the video library)
player:
	$(WEB) --port $(PORT) --player

help:
	@echo "MiningCat"
	@echo ""
	@echo "Usage:"
	@echo "  make install                    Install dependencies (the base, Whisper, EasyOCR, AirPlay and the tests')"
	@echo "  make install-base               Install only the base (what the portable release ships)"
	@echo "  make install-speech             Install Whisper (transcription & alignment), with PyTorch"
	@echo "  make install-easyocr            Install EasyOCR, with PyTorch"
	@echo "  make install-airplay            Install the AirPlay receiver (an iPhone / iPad mirrored to the video game source)"
	@echo "  make install-android            Install Android mirroring (an Android phone / tablet for the video game source)"
	@echo "  python -m miningcat components  List the optional components (install-component <id> installs one)"
	@echo "  make update                     Update MiningCat (the newest version whose tests passed)"
	@echo "  make install-qwen               Install Qwen3-ASR, optional instead of Whisper (MODEL=qwen3-0.6b|qwen3-1.7b)"
	@echo "  make install-translation [TRANSLATION=nllb-1.3b|qwen3-4b] Install a translation model (nllb-600m by default)"
	@echo "  make install-taigi              Install Taigi's local speech engines (Qwen3-ASR and Meta's MMS)"
	@echo "  make install-omnivoice          Install OmniVoice, the local voice of every language (in .venv-omnivoice)"
	@echo "  make gui [PORT=5050]            Open the GUI in your browser"
	@echo "  make reader                     Open the ebook reader in your browser"
	@echo "  make player                     Open the video player in your browser"
	@echo "  make test                       Run tests"
	@echo "  make lint                       Lint and check the format of the Python (Ruff) and the JavaScript (Biome, through npx)"
	@echo "  make lint-fix                   Fix what the linters can fix by themselves, and format the code"
	@echo "  make screenshots [ONLY=reader] [FREQ=TOCFL]  Retake the docs' screenshots (needs Playwright)"
	@echo "  make audio                      Step 1: prepare audio chapters"
	@echo "  make epub [RANGE=4-9]           Step 2: extract epub text"
	@echo "  make align [CHAPTER=1|all]      Step 3: align chapter(s)"
	@echo "  make export [CHAPTER=1|all]     Step 4: export chapter(s) to MP4"
	@echo "  make chapter1                   Align + export chapter 1"
	@echo "  make chapter N=5                Align + export chapter N"
	@echo "  make run [RANGE=4-9]            Run all steps in sequence"
	@echo "  make video URL=...              Download an online video and generate subtitles"
	@echo "  make video FILE=...             Use a local video file and generate subtitles"
	@echo "  make game-setup                 Select the game window, screenshot area and text area"
	@echo "  make game [HOTKEY=F9]           Start the video game / screen share OCR page (capture with the key)"
	@echo "  make clean                      Delete everything the converter made"
	@echo ""
	@echo "Examples:"
	@echo "  make epub RANGE=4-9"
	@echo "  make align CHAPTER=all MODEL=large"
	@echo "  make export CHAPTER=all PRESET=superfast"
	@echo "  make run RANGE=4-9"
	@echo "  make video URL=https://www.instagram.com/reel/xxxxx/"

install:
# On Linux without an NVIDIA GPU, PyTorch's default CUDA build drags several GB of useless nvidia-* packages: use the CPU one.
ifneq ($(OS),Windows_NT)
	@if [ "$$(uname -s)" = "Linux" ] && ! command -v nvidia-smi >/dev/null 2>&1; then \
		echo "No NVIDIA GPU detected: installing the CPU build of PyTorch"; \
		$(PYTHON) -m pip install torch torchaudio torchvision --index-url https://download.pytorch.org/whl/cpu; \
	fi
endif
	$(PYTHON) -m pip install -r requirements/base.txt -r requirements/speech.txt -r requirements/easyocr.txt -r requirements/airplay.txt -r requirements/dev.txt
# Install separately with --no-deps to avoid the PyGObject build error on Linux.
	$(PYTHON) -m pip install --no-deps "owocr>=1.26.8"
# The linters before each commit (.pre-commit-config.yaml).
	$(PYTHON) -m pre_commit install

# The base alone, as in the portable release: the components are then installed from Settings › Components.
install-base:
	$(PYTHON) -m pip install -r requirements/base.txt
	$(PYTHON) -m pip install --no-deps "owocr>=1.26.8"

# Components (infrastructure/system/components.py): PyTorch first when missing, in the build that fits the computer.
install-speech:
	$(MAIN) install-component speech

install-easyocr:
	$(MAIN) install-component easyocr

install-airplay:
	$(MAIN) install-component airplay

install-android:
	$(MAIN) install-component android

# The newest commit of main whose tests passed (the CI's), then the packages that changed.
# Same as the home page's update (infrastructure/system/updates.py).
update:
	$(MAIN) update

# The model translating sentences and subtitles (optional, large): the packages of its engine (requirements/nllb.txt or requirements/qwen.txt), then the model.
# Same as the settings' install (infrastructure/translation/install.py).
install-translation:
	$(MAIN) install-translation --model $(TRANSLATION)

# Local speech engines, not in the regular install because very large. Same commands as
# infrastructure/speech/engine_install.py (the converter's offer).
# Qwen3-ASR: optional instead of Whisper for the languages it knows.
# Both need the speech component (PyTorch, faster-whisper): installed first.
install-qwen: install-speech
	$(PYTHON) -m pip install -r requirements/qwen.txt
	$(PYTHON) -m pip uninstall --yes -qq qwen-asr  # what Qwen3-ASR ran with before transformers 5

# Taigi's: Qwen3-ASR transcribes it, Meta's MMS reads it and aligns its books.
install-taigi: install-qwen
	$(PYTHON) -m pip install -r requirements/taigi.txt

# OmniVoice, the local voice of every language (sentences of the cards, books read aloud), in its own environment
# .venv-omnivoice. Same commands as engine_install.py.
install-omnivoice:
	$(MAIN) install-omnivoice

test:
	$(PYTHON) -m pytest

coverage:
	$(PYTHON) -m pytest --cov=src/miningcat --cov-report=xml --cov-report=term-missing

# The linters and formatters, as the CI runs them: Ruff (ruff.toml) for the Python, Biome (biome.jsonc) for the JavaScript.
# Biome comes from npm, with Node.js: same version as the CI's.
BIOME    := npx --yes @biomejs/biome@2.6.10

lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) tools/check_conventions.py
	$(PYTHON) -m ruff format --check .
	$(BIOME) ci .

lint-fix:
	$(PYTHON) -m ruff check --fix .
	$(PYTHON) -m ruff format .
	$(BIOME) check --write .

# The docs' screenshots, on demo data. ONLY: one screen (home, reader, card, player, settings, converter, taigi, goal).
# FREQ: a frequency list for the popup and the card creator, a file or the title of a list of my-data/library/.
screenshots:
	$(PYTHON) tools/screenshots.py $(if $(ONLY),--only $(ONLY)) $(if $(FREQ),--frequency "$(FREQ)")

audio:
	$(MAIN) audio

epub:
	$(MAIN) epub $(if $(RANGE),--range $(RANGE))

align:
	$(MAIN) align --model $(MODEL) --language $(LANGUAGE) $(if $(filter-out all,$(CHAPTER)),--only $(CHAPTER))

export:
	$(MAIN) export $(if $(filter all,$(CHAPTER)),--all,--chapter $(CHAPTER)) --preset $(PRESET)

chapter1:
	$(MAIN) align --only 1 --model $(MODEL) --language $(LANGUAGE)
	$(MAIN) export --chapter 1 --preset $(PRESET)

# make chapter N=5
chapter:
	$(MAIN) align --only $(N) --model $(MODEL) --language $(LANGUAGE)
	$(MAIN) export --chapter $(N) --preset $(PRESET)

run:
	$(MAIN) run $(if $(RANGE),--range $(RANGE))

# make video URL=https://www.instagram.com/reel/xxxxx/
# make video FILE=path/to/movie.mp4
video:
ifneq ($(FILE),)
	$(MAIN) video --file "$(FILE)" --model $(MODEL) --language $(LANGUAGE)
else ifneq ($(URL),)
	$(MAIN) video --url "$(URL)" --model $(MODEL) --language $(LANGUAGE) --app-id $(APP_ID)
else
	$(error URL or FILE is required, e.g. make video URL=https://www.instagram.com/reel/xxxxx/)
endif

game-setup:
	$(MAIN) game setup

game:
	$(MAIN) game serve --language $(LANGUAGE) --hotkey $(HOTKEY)

clean:
	$(MAIN) clean
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
