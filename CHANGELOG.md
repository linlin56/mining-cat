# Changelog

MiningCat follows MAJOR.MINOR.PATCH versions (tags `vX.Y.Z`). Each release's notes come from the **Unreleased** section below. Add your entries there as you go, under Added, Changed or Fixed; the release workflow moves them under the new version.

## Unreleased

### Added

- **Hide the subtitles you have mastered.** Turn on **Hidden if mastered** in the player's settings: lines without a new or learning word are hidden over the video, and stay in the list. It's off by default.
- **The player's settings are in Settings too.** The new **Player** tab has the ones every video shares, so you can change them without opening a video.
- **Shorten the silences.** Press `G` in the player, or turn on **Shorten the silences** in its settings, to play the passages without subtitles faster (1.25× to 8×) or to skip them: handy to watch an episode again, or to go through a video quickly. It's off by default.

### Changed

### Fixed

- **MKV videos no longer stutter or freeze in Firefox.** If the picture stutters, or freezes while the sound goes on, turn on **Repackage MKV videos as MP4** in the player's settings. It's off by default.

## 0.16.0 (2027-01-02)

### Added

- **Export and import your words.** My words saves the words of the language you study in a CSV file, and merges the ones of another computer with yours: nothing is deleted, and the words you marked yourself come along.

## 0.15.1 (2027-01-01)

### Added

- **Sort and filter the characters you can write.** On the home page, group them by level, or only show the ones you know. MiningCat remembers your choice.
- **The writing cards follow your notes.** Edit a sentence in Anki, and the next sync updates the front of its writing card, which keeps its progress. Switching between pinyin and zhuyin updates them too.

### Changed

- **The grid of your characters looks like the rest of the app.** Modified the appearance of the new heatmap.

### Fixed

- **The rainbow heatmap colours your characters too.** They were all orange before.

## 0.15.0 (2026-12-29)

### Added

- **Writing cards.** In Mandarin, Cantonese, Taigi, Japanese and Korean, the words you know can get a second Anki card, in a deck of its own: the sentence shows the word's reading, you write its characters by hand, and the back draws their strokes. Turn them on in Settings > Anki.
- **Write the hanja of your Korean words.** The sentence stays in hangul, and the card asks for the hanja: □□하다 for 紹介하다. You can choose to only learn the 1,800 basic hanja. When two words are written the same in hangul, such as 사과 (apple or apology), the card creator asks which one you mean.
- **Stroke orders for Cantonese, Taigi and Korean.** Characters like 佢, 哋 or 𪜶 are now drawn stroke by stroke, and thousands of hanja in the Korean way. Install them in Settings > Dictionaries.
- **See how your handwriting grows.** The home page shows how many words and characters you can write, today's writing reviews and your success over 30 days. A grid colours each character by how well you know it: choose one to see its words and how often you missed them.
- **The writing cards tell the variants apart.** When a word is written with a variant, such as 裏 for 裡, the front says so, and you know which form to write. A character missing from your stroke order is drawn with the other one, Taiwan's or China's, if you installed it too, and the back says whose strokes they are.

### Changed

- **Japanese has a new stroke order.** It has more kanji, and it is drawn like the Chinese ones. KanjiVG is no longer in the list. If you have it, it still works: install Stroke order (Japan) in Settings > Dictionaries to get the new one.

### Fixed

- **The reading of 来た is right.** In a Japanese card made of several words, it was read くた instead of きた.
- **Apostrophes no longer leave a gap on the cards.** With some Chinese fonts, the ’ of a translation or a definition was as wide as a character. To fix your cards, update the note type in Settings > Anki.
- **The 兒 of 這兒 is read in zhuyin on the cards.** It showed r5 instead of ㄦ. To fix your cards, update the note type in Settings > Anki.

## 0.14.0 (2026-12-22)

### Changed

- **The interface has a new look!** The menu, the buttons and the achievements have MiningCat's own icons, the titles have a rounder font, the progress bars are filled with syrup, and a ball slides in the switches. You will also meet the cat here and there...
- **The dictionary popup is tidier.** The button that plays the sentence is now an icon next to the one that plays the word, instead of a line of its own.

### Fixed

- **The medals keep their colours in French.** A tier other than Bronze had the default colour in every language but English.

## 0.13.2 (2026-12-22)

### Fixed

- **Words from your cards become known.** A word mined with MiningCat stayed in learning after its first sync, unless its deck was in Words you know. It now follows its Anki card at each sync, and the words already stuck are fixed at the next one.
- **A card is no longer added twice to Anki.** This happened when a card was sent twice at once, or when Anki answered too late. Each note now gets a mining-cat-card tag, so MiningCat can find it again.
- **The .apkg export no longer loses media.** A card whose picture or sound can't be downloaded stays waiting, and MiningCat tells you how many were left out.
- **Older text files are read correctly.** Books and subtitles in Russian, Ukrainian, Polish, Czech, German, Japanese or Korean that are not in UTF-8 no longer turn into Chinese characters.
- **Audiobooks accept text files that are not in UTF-8.** They were refused with "Could not read the book".
- **A conversion only takes the audio files of its list.** A file you removed from the list could still be converted. Your own files in the audiobook and ebook folders are never deleted any more.
- **An audiobook whose videos fail says so.** The page said Done even when no video was made. A chapter without speech now gets its video, without subtitles.
- **A short failure of the Edge voice no longer stops a book.** When Edge fails on a chapter, MiningCat now tries twice more before using OmniVoice or stopping. Reading a book ahead of time in the reader also tries again, even with OmniVoice installed.
- **More of the interface is in French.** The error messages, the steps of a conversion, the voices, the components and the dictionaries to install stayed in English. Sizes and percentages are written the French way too. Three mistakes are fixed, in Cards, in the dictionary settings and in the popup.
- **Looking up a word no longer causes a hidden error.** Without a translation model, each word you clicked asked for a translation that was refused.
- **A second audiobook no longer gets the audio of the first.** A book read by a voice took the chapters already in `output`, even those of another book, another voice or another language. The files of an earlier audiobook are now moved to `output/earlier`. The same conversion started again still goes on where it stopped.
- **Settings and reading progress are always saved.** Saving the same file twice at once could fail.
- **Sentences are no longer cut at abbreviations.** "Mr. Smith", "M. Dupont" and "z. B." stay in one sentence, and so does an ellipsis followed by a small letter.

## 0.13.1 (2026-12-20)

### Fixed

- **Conjugated forms show their lemma and their grammar.** Clicking a conjugated form only pointed to the infinitive. The popup now opens the lemma's entry, with badges saying what the form is (first person, singular, imperfect...), in the interface language like the rest of the popup.

## 0.13.0 (2026-12-20)

### Added
- **Change the UI language** The menus, buttons and messages can now be in French, chosen in Settings > Preferences > Interface language. English stays the default. More languages will be added later on.
- **See how up to date each interface language is.** The language choice in Settings > Preferences shows, next to each language's name, the percentage of the English keys it translates.
- **Choose the interface language from the first screen.** The first-run screen offers the interface language, with its coverage, before the language to study.

### Fixed
- **The study languages' names are translated too.** The name under each language of the first screen follows the interface language.

## 0.12.0 (2026-12-18)

### Added
- **Achievements.** Unlock achievements by mining, reading, watching, playing and reviewing, each from Bronze to Diamond, and climb from Curious cat to Legend. A popup tells you when you reach one, and the Achievements page shows them all with the way to the next tier. Off by default: the home page offers them, and Settings › Preferences turns them on or off. Turned on, your cards, words, books and reviews so far count too; the rest counts from then on.
- **Continue on the home page.** The books, comics and videos you opened last are on the home page, with how far you are.
- **This week on the home page.** See how many words you learned each of the last 7 days.

### Changed
- **MiningCat has a new look.** A side menu opens every screen from everywhere, and the home page shows your progress first: your known words, your goal, your reviews and your week.
- **New look for the books and the videos.** Each cover shows how far you are and how many words you know. In the Reader, you can show only the books or only the comics.
- **Change language from the side menu.** Click the language at the top of the menu.
- **One screen for each thing.** Games, Subtitles, Audiobooks, Word lists and CSV to cards each have their own screen. They replace the Converter.
- **Your words and your cards have their own screens.** They are in the side menu, and no longer in the settings. The menu shows how many cards are waiting for Anki.
- **The settings have their own menu**, on the left. The characters and the goals have their own page there.
- **Simpler settings.** Each page says less and shows more. Drag your dictionaries to change their order, and get new ones with one button. See how far you are from each goal. Choose your main voice in Voice.
- **New look for the pages where you read and watch.** The books, the comics and the videos leave more room for what you read, and have the same buttons. The video player has its own controls, with the speed, the volume and picture in picture.
- **New look for the dictionary popup and the new card.** The word comes first, then its status and its definitions.
- **Games show everything on one screen.** The game is on the left, and the lines read are on the right.
- **Paste a text in one click** in the Clipboard.
- **The E-reader page shows how each word is read**, and has a button to make its card.
- **A job goes on when you change screen.** The other screens tell you what is running, and MiningCat tells you when it is done.

### Fixed
- **CSV to cards works again.** Choosing a file did nothing since 0.10.0.
- **Fix a bug with audiobook creation.** MiningCat deleted the files of `sources/audiobook` when you added others to them, and the job failed.

## 0.11.0 (2026-12-17)

### Added
- **Ukrainian, Czech and Dutch.** You can now study Ukrainian, Czech and Dutch: subtitles, audio, OCR, voices and cards, like the other languages. The guided setup offers Wiktionary and a frequency list made from subtitles.
- **Taigi dictionaries.** The guided setup now offers two Taigi dictionaries: Taigi English and Taigi 華語, with definitions in Mandarin. They come from the Maryknoll and Embree dictionaries. You can also install them from Settings › Dictionaries.

### Fixed
- **OCR on Mac keeps the accents of Polish, Czech and Dutch.** Apple's OCR doesn't know these languages and dropped their accents (ł read as t). MiningCat now uses Chrome Screen AI for them, unless you chose an engine in Settings › Components. On an older Mac, other languages Apple doesn't know get the same fix.
- **No more crash with Chrome Screen AI.** A second OCR session (a game or a video) could close MiningCat when it read with Chrome Screen AI. This happened on Windows without OneOCR, or on Mac when you chose Screen AI yourself.

## 0.10.0 (2026-12-17)

### Added
- **MiningCat is now an app** for Windows, macOS and Linux. Install it like any other app and MiningCat opens in its own window: no terminal, no browser. If you used the portable version, the app offers to bring your data over. The portable version is still available.

### Changed
- **Qwen3-ASR runs with transformers itself.** Its former package pinned an old transformers with known security flaws: the update installs a recent one and downloads Qwen3-ASR's model again (1.6 GB for 0.6B, 4.1 GB for 1.7B) the next time it transcribes.

## 0.9.0 (2026-12-16)

### Added
- **Dictionaries and frequency lists install in one click.** The guided setup of a language now offers open dictionaries and lists, ticked for you: click **Install** and MiningCat downloads them from their makers' sites, with their size and source shown first.
Level lists rank the easiest words first, and the popup shows their level (TBCL 3, JLPT N5, 초급).
- **Japanese words colored by their pitch accent.** With a pitch accent dictionary, the cards of MiningCat's note type color the word and its furigana by the pattern of its accent, with colors on the card. The back also adds the reading's graph after the word (たべꜜる). The popup's pitch graphs take the same colors.
In the card creator, **Pitch accent** shows the accents your dictionaries give, drawn as in the popup, to pick the card's (or none). It's written on the card in the word's brackets (`食[た;k2]べる`, MiningCat's note type only), and a `{pitch}` marker gives the downstep position to other note types. Update the MiningCat note type in Settings › **Cards** to see the colors.

- **Click a character for its sheet.** In the popup, the kanji and hanzi of a word are underlined with dots: click one to see its readings, meanings, stroke count, levels and traditional or simplified form. Korean words show their hanja next to them, each one clickable too.
Settings › **Dictionaries** now offers the same one-click installs as the guided setup, once it's done. Both now offer Unihan, Unicode's database of Chinese characters, for Mandarin, Cantonese, Japanese and Korean. It completes KANJIDIC and CC-CEDICT Hanzi, and gives Cantonese and Korean their first character sheets.
- **Stroke order on the character sheets.** Install a stroke order in one click (KanjiVG for Japanese; Taiwan's Ministry of Education or Make Me a Hanzi for Mandarin) and the sheet draws the character stroke by stroke. Choose Mandarin's standard, Taiwan or China, in Settings › **Languages**.
- **Dictionaries you imported yourself show as installed** in the one-click lists, and aren't installed a second time.

### Changed
- **The popup's Characters section is gone:** click a character of the word instead. Mandarin characters' readings follow your choice of pinyin or zhuyin.

### Fixed
- **Japanese word audio plays in Anki.** The recordings of JapanesePod101 were saved as `.php` files, which Anki doesn't play: they're now `.mp3` files, like any linked sound whose address doesn't end with a sound's extension.

## 0.8.1 (2026-12-16)

### Fixed
- **The home page updates much faster with a big Anki deck.** Its Anki sync and statistics took about 25 seconds with a deck of 9,000 cards; they now take about 2!
The sync reads again only the notes you changed in Anki since the last one, and asks Anki for fewer, lighter requests. Your word statuses stay the same.

## 0.8.0 (2026-12-15)

### Added
- **The goal chart goes on past your goals, with the rest of your decks' cards.** When your decks hold more new cards than your goals take, the forecast goes on, fainter, past a tick where the last goal is reached, until all of them are seen and known.
The new cards you suspended in Anki get their own dotted line, seen after the others: hover its end to see how many words you'd know with them too.
Both lines go on until the last cards seen are known about as much as they ever will be, from your own share of cards known within each number of days.
- **Goal chart colours for colour blindness.** The suspended cards' line takes a colour set apart from your heatmap colour for every colour vision (deuteranopia, protanopia, tritanopia), and is dotted, so as not to be told by its colour alone.

### Fixed
- **The Linux launcher on systems without `/bin/bash`.** `MiningCat.sh` now finds bash wherever it is.

## 0.7.0 (2026-12-09)

### Added
- **An audiobook added from the reader.** In **Aa › Audio › Add its audiobook…**, pick its audio files as they are (one per chapter, CD tracks, an .m4b, one long file): MiningCat finds what each one reads in the book and aligns the book on it, in the background, without going through the converter.
- **Reading aloud in the reader.** Click 🎧 (or press **P**) to hear the book read aloud: by its own audio (its audiobook, or a conversion linked to it), or by a voice.
The sentence read is highlighted, the pages turn by themselves, and the reading goes on into the next chapter.
Go to the previous or next sentence (**Shift + ← →**), pause with **Space**, change the speed from 0.5× to 2× with a slider without making the audio again, or click **▶ Read from here** in a word's popup to read from its sentence.
With a voice, read a chapter or the whole book ahead of time, to listen without waiting; a voice that uses credits is never chosen for you.
A card made while a voice reads the book gets the audio you heard.

### Changed
- **Video game history: only the lines with a new word.** The lines read by the Live view and by continuous capture now go in the history only when they have at least one word you don't know yet.
Menus, names, numbers and the lines you already understand stay out of it, even with the whole screen read.
The captures you ask for (the capture key or the **Capture** button) and the screenshots of a folder are all kept, as before.
- **Video game history: the last 200 captures.** The page now shows the last 200 captures, as many as MiningCat keeps, so that it doesn't use more and more memory during a long session.
The counter still gives the total.

### Fixed
- **Live view: the word colours no longer flicker.** The words on screen kept losing their colours for a moment each time the text was read again, even when it hadn't changed.
They now keep them: only a line whose text changes is coloured again.
A character misread or a line missed in one reading no longer shows either, nor goes in the history: a line's new text is shown once the next reading confirms it.
A number that changes next to a text (a quest's distance) no longer takes the colours of its words away, and no longer puts the text in the history again each time.
A text read again stays where it is instead of moving by a few pixels with each reading, unless it really moved.

## 0.6.0 (2026-12-06)

### Added
- **Folder of screenshots (video game).** Pick **Folder of screenshots** in the **Capture** list to mine a console without a capture card: every screenshot of the folder you pick is read, in the order they were taken, and the page shows them all, ready to be mined.
The screenshots put in the folder while the capture runs are read too, as they arrive.
- **Names replaced in a game's lines.** Each game profile can replace its characters' names in the lines it reads, by a pronoun of the language or your own text, so that the cards teach the language rather than the names.
The names stay on your computer, with the profile.
- **Sentence audio format.** In **Settings › Anki › Sentence audio**, choose the format of the sentence cut from a video, an audiobook or a game for your cards: MP3, AAC (.m4a) or Opus, and its quality.
Nothing changes until you pick one: the default stays MP3 at 96 kb/s.
You can also turn off the voice filter (mono, voices forward, volume brought to the loudness of speech) to keep the sound as it is in the source.

### Changed
- **Faster dictionary lookup.**
Until now, it read through every word of your dictionaries each time, so the more dictionaries you had, the slower the popup opened.  
It now uses SQLite ANALYZE to optimize queries.  
The bigger your dictionaries, the bigger the difference!  
There is nothing to do: MiningCat sets it up by itself the first time you open it after updating, and again each time you add or remove a dictionary.  
Here's the before/after based on tests:
  - Japanese: (tested on 1,4 M entries) 358 ms -> **15 ms, ×24**
  - French: (550 k entries) 115 ms -> **11 ms, ×10**
  - Korean: (390 k entries) 82 ms -> **9 ms, ×9**
  - Mandarin: (400 k entries) 80 ms -> **19 ms , ×4**

### Fixed
- **Language picker: frequency lists are no longer counted as dictionaries.**
Each language now shows its number of dictionaries and its number of frequency lists apart, each on its own line.

## 0.5.0 (2026-12-05)

### Added
- **Android phones and tablets (video game).** Pick **Android (via USB or Wi-Fi)** in the **Capture** list to mine a game on an Android device: MiningCat shows its screen at the game's frame rate and records its sound, over USB or the Wi-Fi.
Its sound plays on the device or on the computer, as you choose.
It needs the device's Developer options, turned on once (Android has no open equivalent of AirPlay), and the new **Android mirroring** component (Google's adb and scrcpy's server); nothing is installed on the device.
Pair it over the Wi-Fi from **Select device…** with the code shown in **Wireless debugging**.

### Changed
- **All your data in one folder, `my-data/`.** Your books, videos, dictionaries, words, cards and settings were spread over four folders of MiningCat (`sources/`, `output/`, `library/` and `user/`): they're now all in `my-data/`.
To move MiningCat to another folder or another computer, copy `my-data/` into the new MiningCat folder.
MiningCat moves the four folders into `my-data/` by itself the first time you open it after updating: there is nothing to do, and nothing is copied or deleted.
If another MiningCat is still open, or if Windows can't move a folder because a file of it is open in another program, MiningCat keeps using it where it is and moves it the next time you open MiningCat.

### Fixed
- **The KOReader plugin in the portable version.** The portable version didn't have the `koreader/` folder the [e-reader guide](https://linlin56.github.io/mining-cat/how-to-use/ereader/) tells you to copy: it's now there.

## 0.4.1 (2026-12-04)

### Added
- **Releases announced on Discord.** Each new version is now posted on Discord with its notes, as soon as it is published.

### Changed
- **Code checked and formatted automatically.** MiningCat's Python and JavaScript are now checked by linters (Ruff and Biome) and formatted the same way everywhere, before each commit and on each change.
They caught a few small mistakes on the way, none of them visible in the app.
Nothing changes in how MiningCat works: this release is behind the scenes.

### Fixed
- **Documentation updates.** When publishing the documentation site failed, trying again could never succeed; it now can.

## 0.4.0 (2026-12-04)

### Added
- **Choose what each dictionary shows.** You can now fine-tune dictionaries (in settings, dictionaries, click the options icon next to it) to only display what you need. There are 2 settings, one for the pop-up dictionary (what you see when you click on a word) and one for the card editor (what goes in your anki card) so that you can get rid of clutter. This should work with most yomitan dictionaries.
- **Guided setup.** A language without a dictionary or an Anki deck opens a guided setup on the home page: import a Yomitan dictionary and a frequency list, install Anki and AnkiConnect (with a connection test), create a deck or use one of yours, then the components. It doesn't open again once finished or closed; the **Guided setup** button brings it back until the language has a dictionary, a frequency list and a deck.

### Changed
- **Japanese words are also looked up by their kana reading.** 食べる also finds the dictionaries' entry for たべる after 食べる's own entries, with a 食べる badge, and its card is made for 食べる (たべる its reading).
An entry that only links to other words ("→ たべる") is no longer shown.
Furigana are only shown over the kanji (食[た]べる), in the popup and on the back of the cards of MiningCat's note type.
The front of a card without a sentence shows the word alone, with no reading to give it away.

### Fixed
- **A non-Japanese dictionary may contain kana.** The system was binary: if the dictionary contains kana as headword, it is Japanese.
This is not always true, some dictionaries had kana for other languages (e.g. の sometimes has entries in Mandarin/Cantonese dictionaries!)
Now the baseline is 10% kana to be flagged as Japanese.
- **Cleaner definitions from the common Yomitan dictionaries.** Checked with 40 of them (CC-CEDICT, Words.hk, Jitendex, JMdict, KRDICT, STDICT, Wiktionary in every language, caocaochan's Chinese dictionaries): their examples go to the Examples block with their translation, their headword line (【學習・学习】, 學習学习, 가1) is no longer repeated in the definition, their own sense numbers (① ❶) are gone, Wiktionary's "non-lemma" links (casa → casar) get a box of their own, unticked in cards, the Japanese Wiktionary's senses that only name another spelling (たべるの漢字表記) are gone, their related words and labels go to the notes, and the cards spell tags out once ("Ichidan verb" rather than "v1" on every sense, without JMdict's ⭐ ichi news13k).

## 0.3.0 (2026-12-03)

### Added
- **Profiles (video game).** Each game keeps its window, areas, language, conversion and source name: pick its profile to play it again. An iPhone or iPad that no longer mirrors is asked to connect again, the profile stays as it is.
- **Live view (video game).** The **Live** button of the video game page shows the captured window, camera or phone live. Click a word of the text area to look it up: the image stays while the popup is open, and goes on the card. In Chinese, the text can be shown in traditional or simplified characters, over the game's own. A click anywhere else reads the whole image. The cards have the voice of the line. The lines go in the history (hidden until asked for) as you play, the i+1 ones are outlined, and **Full screen** shows only the game. The **freeze key** (F8) freezes the image and brings the page to the front; again, it gives the game back.

### Fixed
- **Video game page: other websites kept out.** A website open in the browser could connect to the running capture, and get its text and screenshots.
- **iPhone and iPad: the sound on time.** The sound played on the computer could stay up to 2 seconds behind the image.
- **iPhone and iPad: a lost mirroring is told.** When the phone went quiet, its last image was still given as if it were live.
- **macOS: full screen windows.** The video game source finds windows that are full screen or on another Space.

## 0.2.0 (2026-12-01)

### Added
- **The line's voice on the video game cards.** MiningCat records the sound of what it captures (a window on macOS, a capture card's audio input, an iPhone or iPad) and gives each card the voice of its line, to adjust on a waveform. **▶** plays a line again in the page.
- **iPhone and iPad.** The video game source receives an iPhone's or iPad's screen mirroring with AirPlay, its sound with it. The AirPlay receiver is a component, offered when the source is picked.

## 0.1.0 (2026-12-01)

### Added
- **Ready-to-run downloads.** Windows, macOS (Apple Silicon) and Linux builds on the Releases page: unzip and double-click, Python and FFmpeg included.
- **Components.** Whisper, EasyOCR, RapidOCR, meikiocr, Google Cloud Vision, Qwen3-ASR, Taigi's engines and OmniVoice are installed from Settings › Components, or offered when a page needs one. With an NVIDIA GPU, PyTorch's CUDA or CPU build is yours to choose.
- **OCR engines.** MiningCat reads with what your system has first (Apple Live Text and Vision, Windows' OneOCR and Windows OCR), then Chrome Screen AI and the light engines (RapidOCR comes with the Linux download); EasyOCR is the last resort. Google Lens, Bing and Google Cloud Vision can be chosen, online.
- **Updates of the downloaded MiningCat.** The home page offers each new release; only the files that changed are downloaded, your library, settings and components stay, and a copy of the database is kept in `library/backups/` first.

### Changed
- **A lighter base.** Whisper and EasyOCR aren't in `requirements.txt` anymore.  
`make install` still installs everything, `make install-base` the base alone.

### Fixed
- **Jobs started from the interface on Windows.** An install, a conversion or an update could wait forever before starting.

