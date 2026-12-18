# Frequency lists

Frequency lists help you decide what to study: the most frequent words of a book are the ones worth learning first.

Open **Word lists** in the side menu, then pick where the words are:

- **From a book**: choose the book and tick its chapters (the list covers the chapters ticked);
- **From your last video**: the last subtitles made in [Subtitles](video.md) since MiningCat started.

Files are saved in `my-data/output/frequency/`.

## Word list

**Make the word list** generates a `.csv` file with each unique word and its number of occurrences, sorted from most to least frequent. Works for all languages.

Languages written without spaces are segmented with a dedicated tokenizer: jieba for Chinese, Janome for Japanese.

## Character list

For Chinese and Japanese. **List the characters** generates a `.json` file compatible with [Kanji Grid](https://github.com/Kuuuube/kanjigrid), grouping characters by frequency rank (top 1k, 2k, etc.). Import it in Kanji Grid to see which characters of the book you already know.