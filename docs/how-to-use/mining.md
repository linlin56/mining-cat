# Dictionaries & Anki cards

MiningCat has its own dictionary popup and card creator, so you don't need to install Yomitan. Everything is set up in **Settings** (at the bottom of the side menu, or <http://127.0.0.1:5050/settings/>).

## 1. Import dictionaries

The guided setup of a language (home page › **Guided setup**, opened by itself while the language has no dictionary)
and Settings › **Dictionaries** › **Get dictionaries** (or **Get lists**) install open dictionaries and frequency lists in one click: tick them and click **Install**. MiningCat downloads them
from their makers' sites; each one shows its size and a link to its source. Their definitions are in
English.

| Language | Dictionaries | Frequency and level lists |
|---|---|---|
| Mandarin | CC-CEDICT (pinyin or zhuyin), CC-CEDICT Hanzi, Unihan, stroke order (Taiwan or China), Wiktionary | TBCL word list 2026 (levels 1-7), NAER's general word frequency (通用詞頻表) |
| Cantonese | CC-Canto, CC-CEDICT with Cantonese readings, Words.hk (non-commercial license), Unihan, stroke order (Cantonese, with Taiwan's or China's) | |
| Taigi | Taigi English, Taigi 華語 (Maryknoll and Embree, non-commercial license), stroke order (Taigi, with Taiwan's or China's) | |
| Japanese | Jitendex, KANJIDIC, Unihan, stroke order (Japan), Wiktionary | JLPT levels (Jonathan Waller's lists) |
| Korean | KRDICT, Unihan, stroke orders (Korea, with Taiwan's or China's), Wiktionary | KRDICT levels (beginner, intermediate, advanced), subtitle frequencies |
| Russian | OpenRussian, Wiktionary | subtitle frequencies |
| English | Wiktionary (English definitions) | NGSL, subtitle frequencies |
| French, German, Dutch, Spanish, Italian, Portuguese, Polish, Czech, Ukrainian, Vietnamese | Wiktionary | subtitle frequencies (FrequencyWords) |

A level list ranks its words by level, the easiest first: the popup shows the level (TBCL 3, JLPT N5, 초급) instead
of a rank. For other dictionaries, search the web for dictionaries made for Yomitan, and import them yourself:

Settings › **Dictionaries** › *Import a .zip*

![Settings › Dictionaries](../assets/screenshots/settings-dictionaries.png)

MiningCat reads dictionaries in [Yomitan's format](https://github.com/yomidevs/yomitan), so the dictionaries made for Yomitan work as they are: for example [CC-CEDICT](https://github.com/MarvNC/cc-cedict-yomitan/releases) (Mandarin, also in a zhuyin version), words.hk (Cantonese), [JMdict](https://github.com/yomidevs/jmdict-yomitan/releases) (Japanese), [Wiktionary dictionaries](https://github.com/yomidevs/wiktionary-to-yomitan) (Korean and many more), and frequency lists.

Character dictionaries work too: KANJIDIC (Japanese), CC-CEDICT Hanzi (Mandarin) and Unihan (Unicode's database of Chinese characters, for Mandarin, Cantonese, Japanese and Korean). The characters of the word in the popup are then underlined with dots: click one to see its readings, meanings, stroke count, levels and traditional or simplified form, and **Back** to return to the word. Unihan fills in what the other dictionaries lack: its readings and meanings only show for the characters they don't have, its stroke counts and forms always. In Korean, the word's hanja (學校 for 학교, from KRDICT) are shown greyed next to it, and each one opens its sheet too. With a stroke order installed (in one click), the sheet draws the character stroke by stroke; ↻ draws it again. Mandarin's stroke order follows the standard chosen in Settings › **Characters** (Taiwan or China): the other one never stands in for it. Japanese uses animCJK. Cantonese and Taigi use Taiwan's or China's for the usual characters, and a small file of their own for the others: install both. Korean uses its own two files first, animCJK's then HanjaMaster's, and Taiwan's or China's for the hanja they lack. Taiwan's and China's are shared: installed for one language, they work for the others too.

- Frequency lists are imported the same way, or in their own panel (see [frequency list](#frequency-list)).
- Dictionaries are imported for the language you study. A dictionary whose words are clearly in another language is refused: choose that language on the home page first.
- Results are shown in the order of the list: drag a dictionary by its dots to move it, or use the arrow keys on them. Turn a dictionary off to hide it without deleting it. The sliders button chooses what the popup and the cards show of it.
- When you've imported a frequency list, more frequent words come first in the results.

Dictionaries are stored in `my-data/library/miningcat.db`, with your words and cards.

## 2. Look up words in the reader

Click a word in the reader. The popup shows:

![The dictionary popup: reading, rank in the frequency list, status, definitions and the + Card button](../assets/screenshots/reader-lookup.png)

- the word, its reading, and how it was conjugated when you clicked an inflected form (Japanese, Korean, French, Spanish…: 泣いていた gives 泣く « -て « -いる « -た, 먹었어요 gives 먹다 « -았/었 « -아/어요);
- the definitions of every dictionary. A word has one entry per pronunciation (行 xíng and 行 háng are two entries, 行動 another one), whatever the dictionary and however it writes the reading: 行 xíng, 行 xing2 and 行 ㄒㄧㄥˊ are one entry. Its definitions are merged without repeats: "walk, OK" and "walk, go" give "walk, OK, go". Senses a dictionary tags differently (parts of speech, numbered senses) stay apart;
- the word's **status**: new, learning, known or ignored. Click to change it;
- its pitch accent (Japanese, with a pitch accent dictionary: たべꜜる [2]) or IPA, and its frequency ranks (hover the last chip for the others);
- **🔊** plays the word: JapanesePod101 for Japanese, and recordings from Wiktionary and Lingua Libre for every language. Click again for the next recording. These come from the Internet: nothing is sent until you click;
- the word's characters, with a character dictionary: click one for its sheet (and in Korean, the word's hanja next to it);
- a **+ Card** button.

With the keyboard, while the popup is open:

| Key | Action |
| --- | ------ |
| `↑` `↓` (or `K` `J`) | Pick a result |
| `Enter` or `C` | Make a card from it |
| `A` | Play the word |
| `P` | Play the sentence (books with audio) |
| `1` `2` `3` `4` | Status: new, learning, known, ignored |
| `Esc` | Close |

In the reader's settings, *Look up words* can be set to *Shift + hover* (like Yomitan), or *Off* if you prefer to keep using Yomitan.

To look up several words as one, **select them with the mouse and press `Shift`**: in 你好嗎, a click gives 你, 你好, 好 or 嗎, a selection gives 好嗎. When no dictionary has it, the popup says so but still has **+ Card**. Its reading is made from the readings of its words when your dictionaries have them all (好嗎 hǎo ma, 食べたい店 たべたいみせ; Taigi with taibun): check it, write the definition yourself, and let the voice of the settings read the word when no recording exists.

## Word colours

The reader colours the words of the book by status, so you see at a glance what you don't know yet:

| Status   | Colour |
| -------- | ------ |
| New      | blue   |
| Learning | yellow |
| Known, ignored | none |

When two coloured words touch (Chinese, Japanese), every other one is a bit darker, so you can see where each word ends.

The text is split into words with your dictionaries, like the popup does: the longest word found from each character, conjugated forms included (泣いていた is the word 泣く). In Korean, the particles after a noun aren't coloured (친구와 is 친구 + 와). Words missing from your dictionaries (names, typos...) aren't coloured, and neither are rare or dialect words when a split into common words fits. Change a status in the popup, or make a card, and every occurrence of the word changes colour.

In the reader's settings, *Colour words* can be turned *Off*. The colours don't change the page itself, so Yomitan or other tools work on it as usual.

Your words and their statuses are listed in **My words**, in the side menu. **Next words to learn** shows the most frequent words you don't have yet:

![My words: the words known, in learning and ignored](../assets/screenshots/words.png)

**Export** saves your words in the language you study in a CSV file, with their reading, status and dates.
To export another language, choose it on the home page first.
**Import** merges such a file with your words, for instance when you use MiningCat on two computers:

- the words you don't have are added, and none is deleted;
- a word you marked *known* or *ignored* yourself replaces the status that comes from Anki;
- when you marked a word on both computers, the last change wins.

If you edit the file in a spreadsheet, save it as *CSV UTF-8*, and leave its dates as they are: without a date it can read, MiningCat keeps the mark you already have.

The file only holds words: your cards are in Anki, and your books, settings and achievements are in [`my-data/`](files.md).

## Comprehension and recommended sentences

MiningCat tells you how much of a text you understand, and which sentences are the best ones to mine. Both come from your word statuses, so from your cards: a word is *learning* once you made its card, *known* when the card is mature in Anki (see [words you know from Anki](#5-words-you-know-from-anki)), or as you marked it.

- **Comprehension**: the share of the text's running words that you know. Only words found in your dictionaries count (a name no dictionary knows can't have a status), ignored words excepted. A word seen ten times counts ten times.
- **Recommended sentences (i+1)**: sentences where you know every word but one, and that word is new. Its card is the next one to make, with a sentence you otherwise fully understand. A sentence whose only unknown word is already *learning* isn't recommended: that word has a card already. With a [frequency list](#frequency-list), the new word must also be frequent enough.

| Where | What you see |
| ----- | ------------ |
| Reader library | Each book's comprehension and number of i+1 sentences |
| Reader | The chapter's comprehension at the bottom, i+1 sentences underlined in green, and their list with `R` or the *i+1* button (click one to go to it) |
| Player library | Each video's comprehension and number of i+1 lines |
| Player | The comprehension above the subtitle list, i+1 lines marked in it (*Only i+1* to see only them), `N` to jump to the next one. A subtitle line counts as one sentence |
| Video game page | i+1 captures are marked |

Everything is updated as you go: make a card or mark a word known, and the numbers and the recommendations change.

## Frequency list

A frequency list tells MiningCat which words are worth learning first. Import it in **Settings › Dictionaries › Frequency lists**:

- a Yomitan frequency dictionary (`.zip`), rank-based or occurrence-based;
- a JSON frequency list (`.json`): an array of the words, the most frequent first (`["的", "是", ...]`, or `[["的", "de"], ...]` with readings);
- a text file with a word per line, the most frequent first.

When several are imported, turn on the ones used for recommendations (a list imported in that panel is turned on at once). These lists are combined into one: a word ranks by its best rank in any of them, then by its average rank, and the ranks are numbered again from #1. A word frequent in one list is frequent, and the words frequent in all of them come first. Turn them all off to recommend every i+1 sentence. The bin next to a list deletes it (a dictionary with definitions too is deleted entirely: you're warned first). For Chinese, a list in one script also ranks the words of the other, and combined lists are first written in the script you learn (Traditional if you learn both), so that 说 in a Simplified list and 說 in a Traditional one are the same word.

With a frequency list, a sentence is only recommended when its new word ranks high enough. The limit grows with the words of the list you know (as *known*): **1,000 + 2 per word you know**, of the lists combined when you use several. A beginner gets the most frequent words; knowing 3,000 words of the list, recommendations go up to #7,000. The settings show where you are. Sentences with a rarer new word are still counted, but not recommended.

The rank is also shown:

- in the dictionary popup: `★ #1,234` in green when the word is within your limit, `#12,345` beyond it, *Not in your frequency list* for a rare word;
- in the card creator, in the *Frequency* field. It goes to the `{frequency}` marker of your note type (MiningCat proposes it for a field named *Frequency*, *Freq* or *Rank*).

## 3. Make cards

**+ Card** opens the card creator, filled in with the word, its reading, the definition of the first dictionary, the sentence (the word in bold) and the book's title. Everything can be edited before sending:

![The card creator: word, reading, frequency rank, definition, sentence with its readings and translation, audio](../assets/screenshots/card-creator.png)

- tick other dictionaries to add their definitions;
- add an image: *Choose a file*, drop one on the window, paste one with Ctrl+V, or paste a link;
- add the word's audio or the sentence's audio the same way. The word's audio is filled in when an online recording exists (when there are several, pick another one under *Recording*); when there's none, the word is read by the voice of the settings, as below (pick another voice under *Word audio* and click **Generate**), and for a book [converted with its audio](reader.md#the-audio-of-a-conversion), so is the sentence's;
- when the sentence has no audio, it is read by the voice chosen for its language in **Settings › Anki** (*Voice of the sentences without audio*) or **Settings › Voice**, with the same voices as for generating a book's audio (Edge-TTS needs an Internet connection; OmniVoice and Taigi's voice are local; [ElevenLabs](index.md#elevenlabs-optional-paid) uses your credits). Pick another voice under *Sentence audio* and click **Generate** to try it; choose *None* in the settings to only generate by hand;
- the sentence's translation is filled in, offline, in the language chosen in **Settings › Translation** (English by default, *None* to turn it off), see [Translation](#translation);
- edit the translation, add notes and tags.
- Mandarin: under the sentence, *Readings* shows the reading of every word of the sentence, chosen from your dictionaries by the context (跑得快 *de*, 我得走 *děi*, 長得高 *zhǎng*, 很長 *cháng*). A dotted word has other readings in your dictionaries: click it for the next one.

**Add to Anki** sends the card straight away. **Save for later** keeps it in MiningCat.

The word becomes *learning* as soon as the card is made.

### Translation

Sentences, and [second subtitles](video.md#second-subtitles-translation), are translated on your computer. Choose the model in **Settings › Translation** (*Model*); each translates every language, directly from one to the other:

![Settings › Translation: the model, the language sentences are translated to, and the models downloaded](../assets/screenshots/settings-translation.png)

- **NLLB-200 600M** (630 MB, default) and **NLLB-200 1.3B** (1.4 GB, more accurate, slower): Meta's [No Language Left Behind](https://ai.meta.com/research/no-language-left-behind/), fast, a line at a time. Cantonese included, not Taiwanese Hokkien. It runs with [CTranslate2](https://github.com/OpenNMT/CTranslate2), on the CPU (or an NVIDIA GPU). Its license (CC-BY-NC 4.0) only allows non-commercial use.
- **Qwen3 4B** (8 GB): [Qwen3-4B-Instruct](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) (Alibaba, Apache 2.0), a language model. It translates subtitles 16 lines at a time, with the 8 lines before them and their translations as context: it understands who speaks and what is meant (omitted subjects, pronouns, a sentence cut over two lines, slang) much better than NLLB. It also translates Taiwanese Hokkien written in Hanji, roughly (words that mean something else in Mandarin, like 俗 *cheap* or 歹勢 *sorry*, are often mistaken), not in Tâi-lô or Pe̍h-ōe-jī. But it's slower (about a second per line on an Apple M2: some minutes for an episode, in the background), and it needs an NVIDIA GPU or an Apple Silicon Mac with 16 GB of memory. It runs with [transformers](https://github.com/huggingface/transformers), like [Qwen3-ASR](audiobook-ebook.md#qwen3-asr-optional).

    With Qwen3, the cards' sentences are still translated by NLLB-200, fast (the 1.3B model when it's downloaded, else the 600M one): turn on *Use Qwen3 for the cards too* to use it there too (the first card then waits for it to load, about 15 seconds, and each sentence takes a second or two).

The models aren't part of the regular install: when you choose one, MiningCat offers to download it (with the packages of its engine if they're missing). You can also download and remove them under *On this computer*, in the same tab. Your choices are saved right away. They're kept in `my-data/library/translation_models/`. From the terminal:

```bash
make install-translation                         # NLLB-200 600M
make install-translation TRANSLATION=nllb-1.3b   # NLLB-200 1.3B
make install-translation TRANSLATION=qwen3-4b    # Qwen3 4B
```

### Sentence audio format

The sentence's audio cut from a video, an audiobook or a game is written in the format chosen in **Settings › Anki › Sentence audio**:

| Format         | Quality (kb/s)              | Default  |
|----------------|-----------------------------|----------|
| MP3 (`.mp3`)   | 64, 96, 128, 192, 256, 320  | 96       |
| AAC (`.m4a`)   | 64, 96, 128, 192, 256       | 128      |
| Opus (`.opus`) | 32, 48, 64, 96, 128         | 64       |

MP3 plays everywhere; AAC and Opus sound better at the same size.
Before choosing Opus, check that it plays in every Anki app you use, AnkiMobile especially.
The choice is saved right away and applies to the next cards; the cards already in Anki keep their audio.

**Bring the voices forward** is on by default: the audio is made mono, the centre channel of films (the one with the dialogue) comes first, the rumble is removed, and the volume is brought to the loudness of speech.
Turn it off to keep the sound as it is in the source (only brought down to stereo when it has more channels).
The waveform of the card creator always shows the voices brought forward, whatever this setting.

## 4. Connect Anki

Settings › **Anki**

1. In Anki, install the AnkiConnect add-on: *Tools › Add-ons › Get Add-ons…*, code `2055492159`, then restart Anki.
2. Click *Test*: the panel says *Connected*.
3. Under **New cards**, choose the deck and the note type of the language you study. No deck for it yet? **Create a deck** adds one to Anki, named after the language: *Mandarin (traditional) - MiningCat*, *Japanese - MiningCat*… (for Mandarin, the characters chosen in Settings › **Characters**). MiningCat proposes what goes in each field of your note type from the field names (Hanzi → Word, Pinyin → Reading, Meaning → Definition…); click *Fields of the card* to change anything that doesn't fit, then *Save*.

![Settings › Anki: connection, deck, note type and fields](../assets/screenshots/settings-anki.png)

### No note type yet?

Click **Create MiningCat's** above the note type: MiningCat adds a note type called “MiningCat” to Anki, selects it and fills in its fields. Choose a deck, then *Save*. It works for every language:

- **front**: the sentence, the card's word in bold (or the word alone when the card has no sentence). The readings are hidden: hover a word, or tap it on a phone, to see its own;
- **back**: the image, the sentence with its readings, its audio and translation, then the word with its reading, its audio and its definition, your notes and the source;
- **readings in brackets**: a reading written in brackets after its word is shown above it, for example `字[zi4]`, `日本[にほん]` (with Anki's space before the word: `今日は 日本[にほん]`), `台語[Tâi-gí]`, `peut-être[pø.tɛtʁ]`. A word in Chinese characters is the run of characters before the bracket; another word goes back to the last space or punctuation mark. Brackets with only a number (`[1]`) are left alone;
- **Mandarin**: readings with tone numbers are shown in pinyin with tone marks or in zhuyin, as chosen in Settings › **Characters**, and colored by tone. MiningCat fills the sentence and the word with their readings (see below). Cantonese readings in jyutping are colored by tone too;
- **Japanese pitch accent**: with a pitch accent dictionary, the word is colored by the pattern of its accent, with the tone colors: **heiban** (flat, blue), **atamadaka** (drop after the first mora, red), **nakadaka** (drop inside the word, orange), **odaka** (drop after the last mora, green) and **kifuku** (a verb or an i-adjective with a drop, purple, since its drop moves as it conjugates). The back shows the reading's graph after the word: たべꜜる, high morae overlined. The accent is written in the word's brackets after a `;`, as its downstep position: `日本[にほん;2]`, a `k` before it for kifuku (`食[た;k2]べる`), and brackets of its own for a word in kana (`ここ[ここ;0]`). Only MiningCat's note type gets the accent in the brackets: other note types' *Word with its reading* stays `食[た]べる`. In the card creator, **Pitch accent** shows the accents your dictionaries give, drawn as in the popup: the first is chosen, pick another one or **None**;
- **fonts**: the *Language* field (filled by MiningCat) picks the fonts of the language, so that the same character is drawn the Japanese, the traditional Chinese or the simplified Chinese way;

Once it is in Anki, the same button **updates** it: after a new MiningCat version (the pitch accent colors need it), or after switching between pinyin and zhuyin. Changes you made to its templates in Anki are then replaced; your notes and the fields you added are kept.

!!! tip "Zhuyin"
    CC-CEDICT only gives pinyin. A *Zhuyin* or *Bopomofo* field gets **Zhuyin (Mandarin, from the reading)**: MiningCat converts the pinyin (說話 shuōhuà → ㄕㄨㄛ ㄏㄨㄚˋ). The pronunciation is the dictionary's, unless **Force Taiwanese pronunciation** is on (see below).

!!! tip "Pitch accent in other note types"
    A *Pitch*, *Pitch position* or *Pitch accent* field (*PitchPosition*, not *PitchCategories*) gets **Pitch accent** (`{pitch}`): the downstep position alone (`2`, `0` for flat).

!!! tip "Readings of the whole sentence"
    For Mandarin, two markers write the reading of every word in brackets after it, a format many Anki note types read: **Sentence with the reading of every word** (`{sentence_readings}`: `<b>繁體字[fan2 ti3 zi4]</b>你[ni3]都[dou1]看[kan4]得[de5]懂[dong3]嗎[ma5]？`) and **Word with its reading** (`{word_readings}`: `繁體字[fan2 ti3 zi4]`). Put them in the fields of your note type that hold the sentence and the word. The readings are those of the card creator's *Readings*: one per word, with tone numbers (5 for the neutral tone).

### When Anki is closed

Cards wait in **Cards**, in the side menu (with a counter), and are sent at the next sync, or with **Send to Anki**. You can also export them as an `.apkg` file and open it in Anki, AnkiDroid or AnkiMobile. Exported cards use the “MiningCat” note type described above. A card whose picture or sound can't be downloaded is left out of the file and keeps waiting.

![Cards: a card waiting for Anki](../assets/screenshots/cards.png)

## 5. Words you know from Anki

Under **Words you know**, add the decks that hold the words you already study, with the name of the field that contains the word (and optionally the reading). At each **Sync now**, MiningCat:

1. sends the cards that were waiting;
2. reads these decks: a word is *learning* while its card is young, and *known* once its interval reaches the number of days you chose (21 by default, Anki's “mature”). Suspended cards are ignored;
3. updates the words of the cards made in MiningCat, wherever they are.

Words you marked *known* or *ignored* yourself are never changed by a sync.

## 6. Writing cards

To remember how your words are written by hand in Mandarin, Cantonese, Taigi, Japanese or Korean, Settings › **Anki** › **Writing cards** gives each word you know a second card:

- **front**: the sentence and its audio, with the word's reading (such as pinyin or zhuyin) in place of its characters. The definition is hidden behind a hint. Write the word on paper, or on AnkiDroid's whiteboard;
- **back**: the word and its audio, and its characters drawn stroke by stroke. Tap one to draw it again.

In Japanese, the word is asked in the form of the sentence: 食べた shows たべた. The back draws its kanji.

In Korean, the sentence stays in hangul and you write the hanja of the word: 소개하다 shows □□하다, with its meaning. The back draws 紹 and 介 with their hangul under them. The hanja come from KRDICT. A word that KRDICT writes in several ways (사과 is 沙果 or 謝過) only gets a card when its note says which one, in its **Hanja** field. The cards you make from the popup fill this field once the Korean writing cards are installed. When a word has several meanings like this one, the card creator asks which one your sentence uses. For the others, write the hanja there yourself. With **Only the 1,800 basic hanja**, a word with one other hanja gets no card.

It needs MiningCat's note type, and a stroke order for your language (Settings › **Dictionaries**). Cantonese, Taigi and Korean need Taiwan's or China's, and their own files complete it. A hanja drawn with Taiwan's or China's strokes says so on the card. The cards are made from the notes you have, the most frequent words of your frequency lists first. They go to a deck of their own, one for each language, whose limit of new cards a day sets your pace.

- A word is known once its card reaches the interval chosen in **Words you know**. With **Add the new words at each sync**, **Sync now** also makes the cards of the words newly known, 100 at most each time.
- The first time, making thousands of cards takes a few minutes and can slow Anki down: leave it open in the background. **Stop** keeps the cards already made, and you can create the others later.
- A word with several notes gets one writing card.
- You can already write a word? Suspend its writing card: it isn't made again.
- The home page shows how many words and characters you can write, and a grid of your characters, darker as their longest interval grows. A character counts as known once one of its words is. Choose one to see its words, and how many times you missed them. The list above the grid puts the characters found in the most words first, or groups them by level, and the switch next to it only shows the known ones. A writing card suspended before its first review counts as a word you can write.
- Writing cards never change a word's status, and don't count in your goals: only the other cards tell which words you know.
- After another stroke order is chosen in the settings, the next sync draws the earlier cards with it too.
- In Mandarin, a character missing from the stroke order chosen, such as 裏 in Taiwan's (which writes 裡), is drawn with the other stroke order when you installed it too (Settings › **Dictionaries**), else shown whole in a dashed box. The back says whose strokes they are, in the other languages too. The front says which character it is a variant of, so that you know which form to write. After you install a stroke order or change the language of the interface, the next sync updates the earlier cards.
- When Anki refuses a note, the others still get their card, and MiningCat tells you how many were refused.
- After you edit a note in Anki (its sentence, word, reading or definition), the next sync updates the front of its writing card, which keeps its progress. The home page syncs when it opens. The same goes for the reading after you switch between pinyin and zhuyin. A sync updates 100 cards at most, those of the notes edited last first, and the next ones do the rest.
- Don't edit the **Writing** and **Writing hint** fields themselves: MiningCat makes them again from the rest of the note. When you change the word of a note or its reading, change its **Word with reading** field too, since both cards show it, and in Korean its **Hanja** field.
- Deleting a word's note in Anki deletes its writing card too, and its characters leave the home page's grid unless another word has them.

!!! warning "Full sync"
    The first time, MiningCat adds a card type and three fields to its note type. Anki then asks for a full sync: sync your other devices before, then choose *Upload to AnkiWeb* on this computer.

## Languages and Chinese characters

Each language has its own words: knowing 說 in Mandarin says nothing about Cantonese. **My words** lists them.

When you study a Chinese language, choose the characters you learn: **Traditional**, **Simplified** or **Both**.

- Words whose characters are the same in both scripts count for both.
- If you learn Traditional and look up 说话 in a simplified book, the word is saved as 說話, with Taiwan's characters for Mandarin (里面 is saved as 裡面) and Hong Kong's for Cantonese.
- Words written the same way in both scripts are saved as they are: 了解 and 台灣 are already traditional.
- When you know a word in the other script, the popup tells you (“You know this word in Simplified: 说话”).

For Taigi, choose the romanization of readings: **Tâi-lô** or **Pe̍h-ōe-jī** (see [Taigi](taigi.md)).

For Mandarin, also choose how readings are shown: **Pinyin** or **Zhuyin**. With Zhuyin, the popup and the card's *Reading* field show ㄕㄨㄛ ㄏㄨㄚˋ instead of shuōhuà, and with Pinyin a dictionary written in zhuyin is shown in pinyin. Words keep their status whichever you choose.

**Force Taiwanese pronunciation** (Mandarin): dictionaries often give the reading of China, with its neutral tones (時候 shíhou, 垃圾 lājī). Checked, the words of MiningCat's own list of Taiwan readings are read the Taiwan way (時候 shíhòu, 垃圾 lèsè) in the popup, the cards and their sentences, whatever your dictionaries say. In the popup, such a reading is colored, the dictionaries' one struck through after it, with a **TW reading** badge. Optional, but recommended if you learn the Mandarin of Taiwan.

## Current limits

- Words are found from the longest dictionary match, without grammar analysis: a Japanese sentence can now and then be split in an unexpected place.
