# Videos

Open **Subtitles** in the side menu. You get an `.mp4` with embedded subtitles in `my-data/output/final/`, from an online video or a video already on your computer.

## Input source

![The Subtitles screen](../assets/screenshots/subtitles.png)

### From a link

Pick **From a link** and paste the link of the video.

| Platform  | Supported content          | Existing subtitles reused       |
| --------- | -------------------------- | ------------------------------- |
| YouTube   | Regular videos and Shorts  | Yes, manual or auto-generated captions in the selected language |
| Instagram | Reels                      | No                              |
| Bilibili  | Regular videos             | No                              |

More platforms to come (or [add one yourself](../how-to-contribute/add-video-platform.md)!). Downloaded videos are kept in `my-data/output/videos/`, so processing the same URL again doesn't download it twice.

### From a file

Pick **From a file** and choose a video file, or drop it there.

If the file has several audio tracks (e.g. several dubs), an **Audio track** dropdown appears: pick the one matching the selected language.

## How it works

1. Provide the video and click **Make the subtitles**.
2. The audio is transcribed with Whisper, or [Qwen3-ASR](audiobook-ebook.md#qwen3-asr-optional) when it's installed and selected in Precision (using the selected Language, Precision and audio track), into a `_whisper.srt` subtitle file (`_qwen.srt` with Qwen3-ASR).
3. If the video already has subtitles, they're kept as a `_source.srt` file:
    - **YouTube**: captions in the target language are downloaded alongside the video.
    - **Local file**: a sidecar `.srt` with the same name next to the video (e.g. `movie.mp4` + `movie.en.srt`) is reused, or else a text subtitle track already inside the video is extracted. Image-based subtitles (PGS, VobSub) can't be extracted this way, use [OCR](#burned-in-subtitles-ocr) instead.
    - Instagram and Bilibili don't provide usable subtitles, so their videos only get the Whisper track.
4. The final video contains one subtitle track per source, labelled **Source**, **Whisper** (or **OCR**) in players like VLC.

When it's done, **Watch in the Player** opens the video in MiningCat's [video player](player.md): click a word in the subtitles to look it up, and make Anki cards with a screenshot and the line's audio.

Subtitle files are saved in `my-data/output/srt/`, so **Convert the text to** and the [frequency lists](frequency-lists.md) work just like for audiobooks (computed from the Whisper transcript).

## Burned-in subtitles (OCR)

Many videos have subtitles drawn directly on the image ("hardsubs"). They're often better than a Whisper transcription, and MiningCat can read them with OCR instead of transcribing the audio.

1. Turn on **The subtitles are in the image**.
2. Click **Show where they are…** and draw a box around the area where the subtitles appear. If you skip this step, the bottom third of the video is used.
3. Adjust **Images read per second** (2 to 12, default 4). Higher values catch short subtitles better but take longer.
4. Click **Make the subtitles**.

MiningCat extracts frames from the region, reads their text, merges identical consecutive frames and builds an `_ocr.srt` subtitle track. Whisper isn't used in this mode, so the precision setting is hidden.

!!! info "OCR engine"
    On macOS, OCR uses Apple Vision (built into the system). On other platforms, it uses EasyOCR, which is slower and downloads its models on first use.

## Second subtitles (translation)

Learners often want the subtitles in their own language too. Turn on **Add a translation**: a subtitle track is translated, offline, to the language chosen in **Settings › Translation**. The language and the model (NLLB-200 or Qwen3 4B, chosen in the same place) are written under the switch.

- **Translated from**: the subtitles translated: one of the subtitle tracks of the local file, or **The subtitles made here** (the Whisper or OCR ones, always offered, and the only choice for a URL).
- The translation keeps the numbers, timestamps, line breaks and formatting of the original, line by line. It's saved as `_translated_<language>.srt` and added to the video as a track labelled e.g. **English (translated)**, with its own language.
- The translation model must be downloaded first (see [Translation](mining.md#translation)). If the translation fails, the video still gets its other subtitles.

## From the terminal

```bash
make video URL="https://www.youtube.com/watch?v=xxxxx"
make video FILE="path/to/movie.mp4" LANGUAGE=japanese MODEL=small
```

See the [CLI reference](cli.md#video) for all options (OCR, audio track, conversion...).

## Troubleshooting

- **Instagram downloads start failing**: try another app id with `--app-id ios` (or a numeric id) in the CLI.
- **YouTube captions are missing**: YouTube sometimes rate-limits caption downloads. MiningCat then continues without them and you still get the Whisper track. Try again later if you need the source captions.
- **Wrong language in the transcript**: check the **Language** setting and, for local files with several dubs, the **Audio track**.
- **"No subtitles read"** (OCR): nothing in the selected region was read as text in the selected language. Draw the subtitle region again (a bit larger), and check the **Language**. With no subtitles at all to add, the run stops with an error instead of making a video without subtitles.
