# Files and folders

Everything that is yours is in one folder of MiningCat, `my-data/`, ignored by git.
To move MiningCat to another folder or another computer, copy `my-data/` into the new MiningCat folder: your books, dictionaries, words, cards and settings come along.
MiningCat versions before `my-data/` kept these folders at the root: the first launch moves them into `my-data/`.

With the app, this folder is in your user folder: open it from the Help menu.
Coming from the portable version? The File menu can bring your `my-data/` over.

```text
my-data/
├── sources/                 # your input files
│   ├── ebook/               #   the .epub or .txt file(s)
│   ├── audiobook/           #   the audio file(s)
│   └── game_ocr.json        #   the video game window and areas you selected
├── output/                  # everything the tools generate (Subtitles, Audiobooks, Word lists)
│   ├── chapters_audio/      #   one audio file per chapter
│   ├── earlier/             #   the audio, subtitles and videos of earlier audiobooks, set aside
│   ├── chapters_text/       #   one text file per chapter (chapter_001.txt...)
│   ├── srt/                 #   generated subtitles (.srt)
│   ├── videos/              #   downloaded online videos
│   ├── frequency/           #   word frequency (.csv) and character lists (.json)
│   ├── temp/                #   intermediate files (chapter metadata, OCR frames...)
│   └── final/               #   the videos you want
├── library/                 # the reader's books, the player's videos, dictionaries and cards
│   ├── books/               #   one folder per book
│   ├── videos/              #   one folder per video: the file, its subtitles, your position
│   └── miningcat.db         #   dictionaries, word statuses and cards
└── user/                    # your own settings
    ├── user-config.json     #   Settings › Preferences: theme, highlight colors, heatmap color, Discord status
    └── secret.key           #   encrypts the API keys kept in the database (ElevenLabs'): keep it with library/
```

When you pick files in the GUI, they're kept in `my-data/sources/.staging/` until the next start. A conversion only takes the files in its list, and never changes your own files in `audiobook/` and `ebook/`. With the [CLI](cli.md), put them there yourself.

!!! warning "Start from a clean slate"
    Converting another audiobook moves the files of the previous one to `my-data/output/earlier/`. They take room: run `make clean` (or **Clear output**) to delete everything generated. Move the videos you want to keep out of `my-data/output/` first. The [CLI](cli.md) steps run one by one don't do this: run `make clean` between two books.

!!! note "Copyright"
    `my-data/sources/` is ignored by git so that copyrighted books and audiobooks never end up in the repository. Don't commit them!
