"""Every achievement, by category, in the order the achievements page shows them."""

from miningcat.domain.achievements import Achievement
from miningcat.domain.languages.study_language import STUDY_LANGUAGES

CATEGORIES = (
    "Cards",
    "Vocabulary",
    "Reviews",
    "Goals",
    "Where you mine",
    "Library",
    "Converter",
    "Video games",
    "Dictionaries",
    "Languages",
    "Voices",
    "Setup",
    "Secrets",
)


def _cards() -> list[Achievement]:
    return [
        Achievement("cards", "Cards", "Miner", "Make {n} card{|s}", "cards", (1, 100, 1_000, 5_000, 20_000), "stack"),
        Achievement(
            "cards_day",
            "Cards",
            "Productive day",
            "Make {n} cards in a day",
            "cards_best_day",
            (10, 25, 50, 100, 200),
            "lightning-charge",
        ),
        Achievement(
            "cards_streak",
            "Cards",
            "Steady miner",
            "Make cards {n} days in a row",
            "cards_streak",
            (3, 7, 30, 100, 365),
            "calendar-check",
        ),
        Achievement(
            "cards_media",
            "Cards",
            "Multimedia",
            "Make {n} card{|s} with a picture, the word's audio and the sentence's",
            "cards_full_media",
            (1, 50, 500, 2_000, 10_000),
            "film",
        ),
        Achievement(
            "cards_translated",
            "Cards",
            "Translator",
            "Make {n} card{|s} with the sentence's translation",
            "cards_translated",
            (1, 100, 1_000, 5_000),
            "translate",
        ),
        Achievement(
            "cards_waited",
            "Cards",
            "Offline",
            "Send to Anki a card made while it was closed",
            "cards_sent_later",
            icon="cloud-arrow-up",
        ),
        Achievement(
            "apkg",
            "Cards",
            "Package",
            "Export your cards to an Anki package (.apkg)",
            "apkg_exports",
            icon="box-arrow-up",
        ),
    ]


def _vocabulary() -> list[Achievement]:
    return [
        Achievement(
            "known",
            "Vocabulary",
            "Vocabulary",
            "Know {n} words, all languages together",
            "known",
            (1_000, 5_000, 15_000, 30_000, 50_000),
            "book",
        ),
        Achievement(
            "learning",
            "Vocabulary",
            "In progress",
            "Learn {n} word{|s} at once",
            "learning",
            (50, 250, 1_000, 5_000),
            "hourglass-split",
        ),
        Achievement(
            "ignored",
            "Vocabulary",
            "Sorting",
            "Ignore {n} words",
            "ignored",
            (10, 100, 1_000),
            "eye-slash",
        ),
        Achievement(
            "known_week",
            "Vocabulary",
            "Good week",
            "Know {n} more words in 7 days",
            "known_best_week",
            (25, 50, 100, 250, 500),
            "graph-up-arrow",
        ),
        Achievement(
            "coverage",
            "Vocabulary",
            "Common words",
            "Know 90% of the {n} most frequent words of a language's frequency list",
            "coverage",
            (100, 500, 1_000, 2_000, 5_000),
            "bar-chart",
        ),
        Achievement(
            "rare",
            "Vocabulary",
            "Rare word",
            "Know a word ranked over 20,000 in the frequency list",
            "rare_known",
            icon="gem",
        ),
    ]


def _reviews() -> list[Achievement]:
    return [
        Achievement(
            "streak",
            "Reviews",
            "Streak",
            "Review in Anki {n} days in a row",
            "review_streak",
            (7, 30, 100, 365, 1_000),
            "fire",
        ),
        Achievement(
            "reviews",
            "Reviews",
            "Reviewer",
            "Review {n} cards in Anki",
            "reviews",
            (1_000, 10_000, 50_000, 100_000, 500_000),
            "arrow-repeat",
        ),
        Achievement(
            "reviews_day",
            "Reviews",
            "Big day",
            "Review {n} cards in a day",
            "reviews_best_day",
            (100, 300, 500, 1_000),
            "lightning",
        ),
        Achievement(
            "reviews_year",
            "Reviews",
            "Full year",
            "Review every day of a calendar year",
            "reviews_full_year",
            icon="calendar3",
        ),
        Achievement(
            "reviews_done",
            "Reviews",
            "All done",
            "Finish the day's reviews on {n} day{|s}",
            "reviews_done_days",
            (1, 30, 100, 365),
            "check2-all",
        ),
    ]


def _goals() -> list[Achievement]:
    return [
        Achievement(
            "goals",
            "Goals",
            "Goal reached",
            "Reach {n} vocabulary goal{|s}",
            "goals_reached",
            (1, 3, 10, 25),
            "flag",
        ),
        Achievement(
            "goal_size",
            "Goals",
            "Ambitious",
            "Reach a vocabulary goal of {n} words",
            "goal_biggest",
            (1_000, 5_000, 10_000),
            "flag-fill",
        ),
        Achievement(
            "goal_early",
            "Goals",
            "Ahead of time",
            "Reach a vocabulary goal 30 days before its date",
            "goal_early",
            icon="stopwatch",
        ),
        Achievement(
            "goal_rebound",
            "Goals",
            "Rebound",
            "Reach a vocabulary goal after missing one",
            "goal_rebound",
            icon="arrow-up-right",
        ),
    ]


# Each page cards are made from: (its key, as sent by the page, and its name).
ORIGINS = (
    ("reader", "the Reader"),
    ("player", "the Player"),
    ("game", "video games"),
    ("comic", "comics"),
    ("clipboard", "the Clipboard"),
    ("inbox", "the e-reader inbox"),
)


def _origins() -> list[Achievement]:
    titles = {
        "reader": "Reader",
        "player": "Film buff",
        "game": "Gamer",
        "comic": "Manga reader",
        "clipboard": "Copy and paste",
        "inbox": "E-reader",
    }
    icons = {
        "reader": "book-half",
        "player": "play-btn",
        "game": "controller",
        "comic": "chat-square-quote",
        "clipboard": "clipboard",
        "inbox": "tablet",
    }
    return [
        *(
            Achievement(
                f"origin_{key}",
                "Where you mine",
                titles[key],
                f"Make {{n}} card{{|s}} in {name}",
                f"cards_from:{key}",
                (1, 100, 1_000, 5_000),
                icons[key],
            )
            for key, name in ORIGINS
        ),
        Achievement(
            "origins",
            "Where you mine",
            "Jack of all trades",
            "Make cards in {n} different places",
            "origins",
            (3, 4, 5, len(ORIGINS)),
            "grid",
        ),
        Achievement(
            "sources",
            "Where you mine",
            "Many sources",
            "Make cards from {n} different sources (books, games…)",
            "sources",
            (5, 20, 50, 100),
            "collection",
        ),
    ]


def _library() -> list[Achievement]:
    return [
        Achievement("books", "Library", "Bookworm", "Add {n} book{|s}", "books", (1, 10, 50, 100), "journals"),
        Achievement(
            "books_read",
            "Library",
            "The end",
            "Finish {n} book{|s}",
            "books_finished",
            (1, 5, 25, 100),
            "book",
        ),
        Achievement(
            "characters",
            "Library",
            "Big reader",
            "Read {n} characters of books",
            "characters_read",
            (100_000, 1_000_000, 5_000_000, 20_000_000),
            "fonts",
        ),
        Achievement(
            "comics_read",
            "Library",
            "Volume after volume",
            "Finish {n} comic{|s}",
            "comics_finished",
            (1, 10, 50),
            "images",
        ),
        Achievement(
            "videos_watched",
            "Library",
            "Binge-watcher",
            "Watch {n} video{|s} to the end",
            "videos_finished",
            (1, 10, 100, 500),
            "camera-reels",
        ),
        Achievement(
            "vertical",
            "Library",
            "Top to bottom",
            "Finish a book in vertical text",
            "vertical_finished",
            icon="text-center",
        ),
        Achievement(
            "read_along",
            "Library",
            "Read along",
            "Listen to a book's audiobook or voice in the Reader",
            "book_audio",
            icon="headphones",
        ),
        Achievement(
            "folders",
            "Library",
            "Tidy",
            "Make {n} folder{|s} in the Reader",
            "folders",
            (1, 5, 20),
            "folder",
        ),
    ]


def _converter() -> list[Achievement]:
    return [
        Achievement(
            "conversions",
            "Converter",
            "Factory",
            "Convert {n} audiobook{|s}, ebook{|s} or video{|s}",
            "conversions",
            (1, 10, 50, 200, 1_000),
            "gear",
        ),
        Achievement(
            "transcriptions",
            "Converter",
            "Whisperer",
            "Make subtitles from speech {n} time{|s}",
            "transcriptions",
            (1, 10, 100),
            "mic",
        ),
        Achievement(
            "alignments",
            "Converter",
            "In sync",
            "Align {n} ebook{|s} on {its|their} audiobook",
            "alignments",
            (1, 5, 25),
            "align-middle",
        ),
        Achievement(
            "narrations",
            "Converter",
            "Narrator",
            "Make the audio of {n} book{|s} with a voice",
            "narrations",
            (1, 5, 25),
            "soundwave",
        ),
        Achievement(
            "burned_subtitles",
            "Converter",
            "Burned-in",
            "Read the subtitles of {n} video{|s} with OCR",
            "subtitles_ocr",
            (1, 10, 50),
            "badge-cc",
        ),
        Achievement(
            "platforms",
            "Converter",
            "Streamer",
            "Download videos from {n} platform{|s} (YouTube, Bilibili, Instagram)",
            "platforms",
            (1, 2, 3),
            "cloud-download",
        ),
        Achievement(
            "frequency_list",
            "Converter",
            "Statistician",
            "Make a frequency list with the converter",
            "frequency_lists",
            icon="sort-numeric-down",
        ),
    ]


def _games() -> list[Achievement]:
    return [
        Achievement(
            "lines",
            "Video games",
            "Player one",
            "Capture {n} game line{|s}",
            "game_lines",
            (1, 1_000, 10_000, 50_000, 100_000),
            "controller",
        ),
        Achievement(
            "profiles",
            "Video games",
            "Collection",
            "Make {n} game profile{|s}",
            "game_profiles",
            (1, 5, 20, 50),
            "joystick",
        ),
        Achievement(
            "android",
            "Video games",
            "Android",
            "Capture an Android device",
            "capture:android",
            icon="android2",
        ),
        Achievement(
            "airplay",
            "Video games",
            "AirPlay",
            "Capture an iPhone or iPad through AirPlay",
            "capture:airplay",
            icon="apple",
        ),
        Achievement(
            "second_screen",
            "Video games",
            "Second screen",
            "Open the capture page next to your game",
            "game_page",
            icon="phone",
        ),
        Achievement(
            "ocr_engines",
            "Video games",
            "OCR engineer",
            "Read games with {n} different OCR engines",
            "ocr_engines",
            (2, 4, 6),
            "cpu",
        ),
        Achievement(
            "game_audio",
            "Video games",
            "Voice acting",
            "Make {n} card{|s} of a game with the line's audio",
            "game_audio_cards",
            (1, 100, 1_000),
            "volume-up",
        ),
    ]


def _dictionaries() -> list[Achievement]:
    return [
        Achievement(
            "dictionaries",
            "Dictionaries",
            "Lexicographer",
            "Import {n} dictionar{y|ies}",
            "dictionaries",
            (1, 3, 10, 25),
            "journal-text",
        ),
        Achievement(
            "terms",
            "Dictionaries",
            "Heavy volumes",
            "Have {n} terms in your dictionaries",
            "terms",
            (100_000, 500_000, 1_000_000, 5_000_000),
            "journal-bookmark",
        ),
        Achievement(
            "lookups",
            "Dictionaries",
            "Curious",
            "Look up {n} words",
            "lookups",
            (100, 1_000, 10_000, 50_000, 100_000),
            "search",
        ),
        Achievement(
            "strokes",
            "Dictionaries",
            "Calligrapher",
            "Install the stroke orders of characters",
            "strokes",
            icon="brush",
        ),
        Achievement(
            "i_plus_one",
            "Dictionaries",
            "i+1",
            "Make {n} card{|s} from recommended sentences",
            "recommended_cards",
            (1, 50, 500),
            "lightbulb",
        ),
        Achievement(
            "comprehension",
            "Dictionaries",
            "Understood",
            "Open a text you understand at {n}%",
            "comprehension",
            (90, 95, 98),
            "emoji-smile",
        ),
    ]


def _languages() -> list[Achievement]:
    every = len(STUDY_LANGUAGES)
    return [
        Achievement(
            "polyglot",
            "Languages",
            "Polyglot",
            "Know 100 words in {n} languages",
            "languages_100",
            (2, 3, 5, 10, every),
            "globe",
        ),
        Achievement(
            "explorer",
            "Languages",
            "Explorer",
            "Study words in {n} languages",
            "languages",
            (2, 5, 10, every),
            "compass",
        ),
        *(
            Achievement(
                f"known_{language.key}",
                "Languages",
                language.name,
                f"Know {{n}} words of {language.name}",
                f"known:{language.key}",
                (100, 500, 1_000, 5_000, 10_000),
                "translate",
            )
            for language in STUDY_LANGUAGES
        ),
    ]


def _voices() -> list[Achievement]:
    return [
        Achievement(
            "voices",
            "Voices",
            "Many voices",
            "Hear {n} {voice|different voices}",
            "voices",
            (1, 5, 20),
            "megaphone",
        ),
        Achievement(
            "elevenlabs",
            "Voices",
            "Studio",
            "Set up ElevenLabs",
            "elevenlabs",
            icon="mic-fill",
        ),
        Achievement(
            "omnivoice",
            "Voices",
            "Local voice",
            "Hear a voice of OmniVoice",
            "voice_engine:omnivoice",
            icon="pc-display",
        ),
        Achievement(
            "word_audio",
            "Voices",
            "Pronunciation",
            "Make {n} card{|s} with the word's audio",
            "cards_word_audio",
            (1, 100, 1_000, 5_000),
            "volume-up-fill",
        ),
    ]


def _setup() -> list[Achievement]:
    return [
        Achievement(
            "welcome", "Setup", "Welcome", "Finish the guided setup of a language", "onboarding", icon="door-open"
        ),
        Achievement("anki", "Setup", "Connected", "Choose your Anki deck", "anki", icon="plug"),
        Achievement(
            "components",
            "Setup",
            "Equipped",
            "Install {n} optional component{|s}",
            "components",
            (1, 3, 5, 10),
            "box-seam",
        ),
        Achievement(
            "translation",
            "Setup",
            "Offline translator",
            "Install a translation model",
            "translation_models",
            icon="translate",
        ),
        Achievement("ereader", "Setup", "Linked", "Link an e-reader", "ereader", icon="tablet"),
        Achievement("discord", "Setup", "On air", "Show your status on Discord", "discord", icon="discord"),
        Achievement("update", "Setup", "Up to date", "Update MiningCat", "updates", icon="arrow-up-circle"),
        Achievement(
            "portable",
            "Setup",
            "Moving in",
            "Import the data of the portable version",
            "portable_import",
            icon="truck",
        ),
        Achievement("colours", "Setup", "Your colours", "Change the theme or the colours", "colours", icon="palette"),
        Achievement("cli", "Setup", "Terminal", "Run a MiningCat command in a terminal", "cli", icon="terminal"),
        Achievement(
            "tour",
            "Setup",
            "Grand tour",
            "Open every page of MiningCat",
            "pages_all",
            icon="map",
        ),
    ]


def _secrets() -> list[Achievement]:
    return [
        Achievement(
            "night_owl",
            "Secrets",
            "Night owl",
            "Make a card between 2 and 5 a.m.",
            "night_card",
            icon="moon",
            secret=True,
        ),
        Achievement(
            "early_bird",
            "Secrets",
            "Early bird",
            "Make a card between 5 and 7 a.m.",
            "morning_card",
            icon="sunrise",
            secret=True,
        ),
        Achievement(
            "new_year",
            "Secrets",
            "New Year",
            "Review in Anki on January 1st",
            "new_year_reviews",
            icon="stars",
            secret=True,
        ),
        Achievement(
            "comeback",
            "Secrets",
            "Comeback",
            "Make cards again after 30 days without any",
            "comeback",
            icon="arrow-counterclockwise",
            secret=True,
        ),
        Achievement(
            "marathon",
            "Secrets",
            "Marathon",
            "Make 50 cards from the same source in a day",
            "marathon",
            icon="trophy-fill",
            secret=True,
        ),
    ]


ACHIEVEMENTS: tuple[Achievement, ...] = (
    *_cards(),
    *_vocabulary(),
    *_reviews(),
    *_goals(),
    *_origins(),
    *_library(),
    *_converter(),
    *_games(),
    *_dictionaries(),
    *_languages(),
    *_voices(),
    *_setup(),
    *_secrets(),
)
BY_KEY = {achievement.key: achievement for achievement in ACHIEVEMENTS}
