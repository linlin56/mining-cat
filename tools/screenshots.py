"""Takes the documentation's screenshots (docs/assets/screenshots/).

MiningCat runs from a temporary copy of src/, on demo data: a short story, small Mandarin and Taigi dictionaries, a
generated video with its subtitles, and a fake AnkiConnect. The user's library never shows up: only the frequency list
given with --frequency is read from it (read-only), and the translation models already downloaded are linked into the
copy, so that the card creator and Settings › Translation work. Chrome (installed) is driven with Playwright.

    python tools/screenshots.py                          # every screenshot
    python tools/screenshots.py --only reader            # only the reader's (see GROUPS)
    python tools/screenshots.py --frequency TOCFL        # with a frequency list: a file, or the title of one of my-data/library/

Needs Playwright (pip install playwright, it uses the installed Chrome) and ffmpeg.
"""

import argparse
import datetime
import json
import os
import random
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "assets" / "screenshots"
# The "goal" group comes last because its Anki deck adds words that the other screenshots don't show.
GROUPS = ["home", "reader", "card", "player", "words", "tools", "settings", "taigi", "goal", "achievements"]

# This section holds the demo data.

TITLE = "書店的貓"
CHAPTERS = [
    (
        "第1章 書店的貓",
        [
            "在台北的一條小巷子裡，有一家很老的書店。書店的老闆姓林，他每天早上八點開門。",
            "店裡住著一隻橘色的貓，名字叫做「年糕」。年糕最喜歡睡在窗邊的書架上，曬著溫暖的太陽。",
            "客人來的時候，年糕會慢慢地抬起頭，看他們一眼，然後又睡著了。林老闆常常說：「這隻貓比我還懂書。」",
        ],
    ),
    (
        "第2章 下雨天",
        [
            "今天下了一整天的雨。巷子裡很安靜，書店裡一個客人也沒有。",
            "林老闆泡了一杯熱茶，坐在窗邊看書。年糕躺在他的腳邊，聽著雨聲。",
        ],
    ),
    (
        "第3章 新朋友",
        [
            "雨停了以後，一個小女孩走進了書店。她的頭髮濕濕的，手裡拿著一本舊書。",
            "年糕站起來，走到她的身邊。小女孩笑了：「你好，我可以跟你做朋友嗎？」",
        ],
    ),
]
CUES = [
    "在台北的一條小巷子裡，有一家很老的書店。",
    "店裡住著一隻橘色的貓，名字叫做「年糕」。",
    "年糕最喜歡睡在窗邊的書架上，曬著溫暖的太陽。",
    "林老闆常常說：「這隻貓比我還懂書。」",
    "今天下了一整天的雨。",
]
# This is the word looked up and made a card of, with its sentence and the sentence's translation.
WORD = "太陽"
SENTENCE_TRANSLATION = "Niangao loves to sleep on the bookshelf by the window, in the warm sun."

# fmt: off
TERMS = [  # Each term is (word, pinyin, definition).
    ("台北", "táiběi", "Taipei"), ("巷子", "xiàngzi", "lane, alley"), ("小", "xiǎo", "small, little"),
    ("很", "hěn", "very"), ("老", "lǎo", "old"), ("書店", "shūdiàn", "bookshop"), ("書", "shū", "book"),
    ("老闆", "lǎobǎn", "boss, shop owner"), ("姓", "xìng", "to be surnamed"), ("每天", "měitiān", "every day"),
    ("早上", "zǎoshang", "morning"), ("開門", "kāimén", "to open (a shop)"), ("住", "zhù", "to live"),
    ("橘色", "júsè", "orange (colour)"), ("貓", "māo", "cat"), ("名字", "míngzi", "name"),
    ("叫做", "jiàozuò", "to be called"), ("年糕", "niángāo", "nian gao, sticky rice cake eaten at New Year"),
    ("最", "zuì", "most"), ("喜歡", "xǐhuan", "to like"), ("睡", "shuì", "to sleep"),
    ("窗邊", "chuāngbiān", "by the window"), ("書架", "shūjià", "bookshelf"), ("曬", "shài", "to bask in the sun"),
    ("溫暖", "wēnnuǎn", "warm"), ("太陽", "tàiyáng", "sun"), ("客人", "kèrén", "customer, guest"),
    ("時候", "shíhou", "time, moment"), ("慢慢", "mànmàn", "slowly"), ("抬起", "táiqǐ", "to raise"),
    ("頭", "tóu", "head"), ("看", "kàn", "to look, to read"), ("然後", "ránhòu", "then, afterwards"),
    ("睡著", "shuìzháo", "to fall asleep"), ("常常", "chángcháng", "often"), ("說", "shuō", "to say"),
    ("懂", "dǒng", "to understand"), ("今天", "jīntiān", "today"), ("下雨", "xiàyǔ", "to rain"),
    ("雨", "yǔ", "rain"), ("安靜", "ānjìng", "quiet"), ("熱茶", "rèchá", "hot tea"), ("朋友", "péngyou", "friend"),
    ("女孩", "nǚhái", "girl"), ("學", "xué", "to learn"), ("舊", "jiù", "old (not new)"),
]
# fmt: on
# fmt: off
KNOWN = ["書", "看", "朋友", "學", "小", "很", "老", "說", "今天", "的", "在", "一", "有", "家", "他", "我", "這",
         "名字", "書店", "每天", "早上", "喜歡", "時候", "客人", "他們", "一眼", "還", "比", "林", "八點"]
# fmt: on
LEARNING = ["安靜", "書架", "巷子", "老闆", "年糕"]

# This Taigi text has Hanji with their Tâi-lô reading, from the Ministry of Education's dictionary.
TAIGI_TEXT = "今仔日天氣真好。\n我欲去臺北食飯，你食飽未？\n阮阿媽愛啉茶。\nGóa beh khì Tâi-pak chia̍h-pn̄g."
# fmt: off
TAIGI_TERMS = [
    ("今仔日", "kin-á-ji̍t", "today"), ("天氣", "thinn-khì", "weather"), ("真", "tsin", "very; true"),
    ("好", "hó", "good"), ("我", "guá", "I, me"), ("欲", "beh", "to want to; about to"), ("去", "khì", "to go"),
    ("臺北", "Tâi-pak", "Taipei"), ("食飯", "tsia̍h-pn̄g", "to eat, to have a meal"), ("你", "lí", "you"),
    ("食飽", "tsia̍h-pá", "to have eaten one's fill"), ("未", "buē", "not yet (at the end of a question)"),
    ("阮", "guán", "we (not including you); my"), ("阿媽", "a-má", "grandmother"), ("愛", "ài", "to love, to like"),
    ("啉", "lim", "to drink"), ("茶", "tê", "tea"),
]
# fmt: on
TAIGI_KNOWN = ["好", "我", "你", "去", "真", "愛", "茶"]
TAIGI_LEARNING = ["今仔日", "天氣", "欲"]


def write_epub(path: Path) -> None:
    def chapter(title, paragraphs):
        body = "".join(f"<p>{paragraph}</p>" for paragraph in paragraphs)
        return (
            f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh-TW">'
            f"<head><title>{title}</title></head><body><h1>{title}</h1>{body}</body></html>"
        )

    numbers = range(1, len(CHAPTERS) + 1)
    manifest = "".join(
        f'<item id="c{number}" href="c{number}.xhtml" media-type="application/xhtml+xml"/>' for number in numbers
    )
    spine = "".join(f'<itemref idref="c{number}"/>' for number in numbers)
    toc = "".join(
        f'<li><a href="c{number}.xhtml">{chapter_title}</a></li>'
        for number, (chapter_title, _) in enumerate(CHAPTERS, 1)
    )
    opf = (
        f'<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
        f'unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="id">miningcat-demo</dc:identifier><dc:title>{TITLE}</dc:title>'
        f"<dc:creator>MiningCat</dc:creator><dc:language>zh-TW</dc:language></metadata>"
        f'<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f"{manifest}</manifest><spine>{spine}</spine></package>"
    )
    nav = (
        f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" '
        f'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>{TITLE}</title></head>'
        f'<body><nav epub:type="toc"><ol>{toc}</ol></nav></body></html>'
    )
    container = (
        '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
        "</rootfiles></container>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr("META-INF/container.xml", container)
        archive.writestr("OEBPS/content.opf", opf)
        archive.writestr("OEBPS/nav.xhtml", nav)
        for number, (title, paragraphs) in enumerate(CHAPTERS, 1):
            archive.writestr(f"OEBPS/c{number}.xhtml", chapter(title, paragraphs))


def write_dictionary(path: Path, title: str, language: str, terms: list[tuple[str, str, str]]) -> None:
    index = {"title": title, "revision": "1", "format": 3, "sourceLanguage": language, "targetLanguage": "en"}
    bank = [
        [word, reading, "", "", 0, [definition], number, ""]
        for number, (word, reading, definition) in enumerate(terms, 1)
    ]
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("index.json", json.dumps(index, ensure_ascii=False))
        archive.writestr("term_bank_1.json", json.dumps(bank, ensure_ascii=False))


def write_video(path: Path, srt: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "gradients=s=1280x720:c0=0x274466:c1=0xe39a63:x0=300:y0=0:x1=900:y1=720:d=20:speed=0.004",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:duration=20:sample_rate=44100",
            "-filter:a",
            "volume=0.05",
            "-t",
            "20",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        check=True,
    )
    srt.write_text(
        "\n".join(
            f"{number}\n00:00:{4 * (number - 1):02d},000 --> 00:00:{4 * number:02d},000\n{cue}\n"
            for number, cue in enumerate(CUES, 1)
        ),
        encoding="utf-8",
    )


def write_audio(path: Path, text: str, seconds: float) -> None:
    """The text read by macOS's Taiwanese voice, else a quiet tone: only its player shows in the card creator."""
    aiff = path.with_suffix(".aiff")
    if shutil.which("say") and subprocess.run(["say", "-v", "Meijia", "-o", str(aiff), text]).returncode == 0:
        source = ["-i", str(aiff), "-af", f"adelay=200,apad=whole_dur={seconds}"]
    else:
        source = ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-af", "volume=0.1"]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *source, str(path)], check=True)


def user_library() -> Path:
    """The user's library: my-data/library/, or library/ at the root while MiningCat hasn't moved it there yet."""
    legacy = ROOT / "library"
    return legacy if legacy.is_dir() and not (ROOT / "my-data" / "library").exists() else ROOT / "my-data" / "library"


def frequency_list(name: str, folder: Path) -> Path:
    """The frequency list: a file, or a list of the user's library exported to JSON (most frequent first)."""
    if Path(name).is_file():
        return Path(name)
    database = user_library() / "miningcat.db"
    with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as db:
        row = db.execute("SELECT id FROM dictionaries WHERE title = ? AND meta_count > 0", (name,)).fetchone()
        if row is None:
            sys.exit(f"No frequency list {name!r} in {database}, and no such file.")
        ranks = db.execute("SELECT expression, data FROM term_meta WHERE dict_id = ? AND mode = 'freq'", row).fetchall()

    def rank(data: str) -> float:
        value = json.loads(data)
        if isinstance(value, dict):
            value = value.get("value", value.get("frequency", 0))
            value = value.get("value", 0) if isinstance(value, dict) else value
        return float(value)

    words = list(dict.fromkeys(word for word, _ in sorted(ranks, key=lambda ranked: rank(ranked[1]))))
    path = folder / f"{name}.json"
    path.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    return path


# This section runs the fake servers.


def demo_reviews() -> list[list]:
    """The home page's heatmap: reviews of Mining::Chinese on most days of the last 10 months, the last 23 in a row,
    as AnkiConnect's cardReviews gives them ([review id = time in ms, ..., review type])."""
    rng = random.Random(7)
    noon = datetime.datetime.combine(datetime.date.today(), datetime.time(12))
    rows = []
    for day in range(300):
        count = rng.randint(5, 140)
        if day < 23 or (day > 23 and rng.random() < 0.75):
            start = int((noon - datetime.timedelta(days=day)).timestamp() * 1000)
            rows += [[start + offset, 1, -1, 3, 10, 5, 2500, 6000, 1] for offset in range(34 if day == 0 else count)]
    return rows


def demo_deck() -> dict:
    """The vocabulary goal's Anki deck (Mining::Chinese): six months of new cards, more of them a day lately, each with
    its reviews as cardReviews gives them; some known at once (answered Easy), most after weeks, some never; and new
    cards waiting. {notes: {note id: (word, card id)}, cards: {card id: (note id, interval, new)}, reviews: [...]}."""
    rng = random.Random(11)
    today = datetime.date.today()
    noon = lambda day: int(datetime.datetime.combine(day, datetime.time(12)).timestamp() * 1000)
    notes, cards, reviews = {}, {}, []

    def add(note, interval, new=False):
        word = chr(0x4E00 + len(notes) // 200) + chr(0x4E00 + 400 + len(notes) % 200)
        notes[note] = (word, note + 500)
        cards[note + 500] = (note, interval, new)
        return note + 500

    for back in range(180, -1, -1):
        day = today - datetime.timedelta(days=back)
        for index in range(8 + (180 - back) // 15):
            card = add(noon(day) + index * 1000, 0)
            luck = rng.random()
            delay = 0 if luck < 0.22 else None if luck > 0.92 else max(3, min(120, round(rng.lognormvariate(2.9, 0.6))))
            reviews.append(
                [noon(day) + index * 1000, card, -1, 4 if delay == 0 else 3, 25 if delay == 0 else 1, 0, 2500, 6000, 0]
            )
            if delay and back - delay >= 0:
                later = noon(today - datetime.timedelta(days=back - delay)) + index * 1000
                reviews.append([later, card, -1, 3, 25, 10, 2500, 6000, 1])
            known = delay is not None and back - delay >= 0
            cards[card] = (cards[card][0], 30 if known else rng.randint(1, 15), False)
    for index in range(300):  # These cards wait, made today and never seen.
        add(noon(today) + 100_000 + index * 1000, 0, new=True)
    return {"notes": notes, "cards": cards, "reviews": sorted(reviews)}


class FakeAnki(BaseHTTPRequestHandler):
    """AnkiConnect with a few decks and note types; notes are not kept. Once DECK is set (the goal's screenshot), it
    holds the notes of Mining::Chinese, their cards and their reviews."""

    MODELS = {
        "Chinese sentence mining": ["Hanzi", "Zhuyin", "Meaning", "Sentence", "Picture", "Sentence Audio"],
        "Basic": ["Front", "Back"],
    }
    ANSWERS = {
        "version": 6,
        "deckNames": ["Default", "Mining::Chinese", "Mining::Japanese"],
        "modelNames": sorted(MODELS),
        "findNotes": [],
        "findCards": [],
        "notesInfo": [],
        "cardsInfo": [],
        "requestPermission": {"permission": "granted"},
    }
    REVIEWS = demo_reviews()
    DECK = None

    def deck(self, action, params):
        """The answer of the goal's deck, or None for the usual one."""
        deck = self.DECK
        if action == "cardReviews":
            return (
                [row for row in deck["reviews"] if row[0] > params["startID"]]
                if params.get("deck") == "Mining::Chinese"
                else []
            )
        if action == "findNotes":
            query = params.get("query", "")
            if query.startswith("nid:"):
                return [int(note) for note in query[4:].split(",") if int(note) in deck["notes"]]
            return list(deck["notes"]) if "Mining::Chinese" in query else []
        if action == "findCards":
            query = params.get("query", "")
            if "is:new" in query and "-is:suspended" not in query and "is:suspended" in query:
                return []  # No new card is suspended.
            if "is:new" in query:
                return (
                    [card for card, (_, _, new) in deck["cards"].items() if new] if "Mining::Chinese" in query else []
                )
            if "prop:ivl>0" in query:
                return [card for card, (_, interval, _) in deck["cards"].items() if interval]
            if query.startswith("nid:"):
                return [deck["notes"][int(note)][1] for note in query[4:].split(",") if int(note) in deck["notes"]]
            return list(deck["cards"]) if "Mining::Chinese" in query else []
        if action == "getIntervals":
            return [deck["cards"][card][1] if card in deck["cards"] else 0 for card in params.get("cards", [])]
        if action == "notesModTime":
            return [{"noteId": note, "mod": 1} for note in params.get("notes", []) if note in deck["notes"]]
        if action == "notesInfo":
            return [
                {
                    "noteId": note,
                    "fields": {"Hanzi": {"value": deck["notes"][note][0], "order": 0}},
                    "cards": [deck["notes"][note][1]],
                }
                for note in params.get("notes", [])
                if note in deck["notes"]
            ]
        if action == "cardsInfo":
            return [
                {
                    "cardId": listed_card,
                    "note": deck["cards"][listed_card][0],
                    "interval": deck["cards"][listed_card][1],
                    "queue": 0 if deck["cards"][listed_card][2] else 2,
                }
                for listed_card in params.get("cards", [])
                if listed_card in deck["cards"]
            ]
        if action == "getDeckConfig":
            return {"new": {"perDay": 20}}
        if action == "getActiveProfile":
            return "User 1"
        return None

    def answer(self, action, params):
        if action == "multi":
            return [
                {"result": self.answer(call["action"], call.get("params") or {}), "error": None}
                for call in params["actions"]
            ]
        answer = self.deck(action, params) if self.DECK else None
        if answer is not None:
            return answer
        if action == "modelFieldNames":
            return self.MODELS.get(params.get("modelName"), [])
        if action == "getDeckStats":  # The home page shows some reviews left today.
            return {
                str(index): {
                    "deck_id": index,
                    "name": name,
                    "new_count": 0,
                    "learn_count": 0,
                    "review_count": 21 if name == "Mining::Chinese" else 0,
                }
                for index, name in enumerate(params.get("decks") or [])
            }
        if action == "cardReviews":
            return (
                [row for row in self.REVIEWS if row[0] > params["startID"]]
                if params.get("deck") == "Mining::Chinese"
                else []
            )
        return self.ANSWERS.get(action)

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        result = self.answer(request.get("action"), request.get("params") or {})
        body = json.dumps({"result": result, "error": None}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Demo:
    """The GUI on its own copy of src/, and its API."""

    def __init__(self, folder: Path):
        self.root = folder / "root"
        self.data = folder / "data"
        self.data.mkdir()
        shutil.copytree(ROOT / "src", self.root / "src", ignore=shutil.ignore_patterns("__pycache__", "tests"))
        models = user_library() / "translation_models"
        copy = self.root / "my-data" / "library" / "translation_models"
        if models.is_dir():
            copy.mkdir(parents=True)
            for model in models.iterdir():
                try:
                    (copy / model.name).symlink_to(model, model.is_dir())
                except OSError:  # Without symbolic links (Windows without the right), there is no translation.
                    pass
        self.anki = HTTPServer(("127.0.0.1", free_port()), FakeAnki)
        threading.Thread(target=self.anki.serve_forever, daemon=True).start()
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.server = subprocess.Popen(
            [sys.executable, "-m", "miningcat.interfaces.web", "--port", str(self.port), "--no-browser"],
            cwd=self.root,
            env={**os.environ, "PYTHONPATH": str(self.root / "src")},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(100):
            try:
                self.call("/api/profile")
                break
            except OSError:
                time.sleep(0.2)
        else:
            sys.exit("MiningCat didn't start.")

    def stop(self):
        self.server.terminate()
        self.server.wait()
        self.anki.shutdown()

    def call(self, path, body=None, data=None, content_type=None):
        headers = {"X-MiningCat": "1"}
        if body is not None:
            data, content_type = json.dumps(body).encode(), "application/json"
        if content_type:
            headers["Content-Type"] = content_type
        request = urllib.request.Request(
            self.base + path, data=data, headers=headers, method="POST" if data is not None else "GET"
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.loads(response.read())

    def upload(self, path, field, file: Path):
        boundary = uuid.uuid4().hex
        data = (
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{file.name}"\r\n'
                f"Content-Type: application/octet-stream\r\n\r\n"
            ).encode()
            + file.read_bytes()
            + f"\r\n--{boundary}--\r\n".encode()
        )
        return self.call(path, data=data, content_type=f"multipart/form-data; boundary={boundary}")

    def import_dictionary(self, file: Path):
        job = self.upload("/api/dict/import", "file", file)["job"]
        for _ in range(300):
            status = self.call(f"/api/dict/import/{job}")
            if status.get("done"):
                if status.get("error"):
                    sys.exit(f"{file.name}: {status['error']}")
                return status
            time.sleep(0.2)
        sys.exit(f"{file.name}: the import didn't finish.")

    def study(self, language):
        self.call("/api/profile", {"language": language})

    def statuses(self, language, known, learning):
        for status, words in (("known", known), ("learning", learning)):
            for word in words:
                self.call("/api/words/status", {"language": language, "expression": word, "status": status})

    def seed(self, frequency: Path | None):
        """Mandarin: the dictionary, the words, the book, the video, Anki; Taigi: its dictionary and words."""
        write_epub(self.data / f"{TITLE}.epub")
        write_dictionary(self.data / "demo-mandarin.zip", "Demo Mandarin dictionary", "zh", TERMS)
        write_dictionary(self.data / "demo-taigi.zip", "Demo Taigi dictionary", "nan", TAIGI_TERMS)
        write_video(self.data / f"{TITLE}.mp4", self.data / f"{TITLE}.srt")
        write_audio(self.data / "word.mp3", WORD, 1.3)
        write_audio(self.data / "sentence.mp3", CUES[2], 4.5)

        self.study("nan")
        self.import_dictionary(self.data / "demo-taigi.zip")
        self.statuses("nan", TAIGI_KNOWN, TAIGI_LEARNING)

        self.call("/api/preferences", {"achievements": "off"})  # The home page would offer them otherwise.
        self.study("zh")
        self.call("/api/mining/script", {"language": "zh", "script": "both"})
        self.import_dictionary(self.data / "demo-mandarin.zip")
        if frequency:
            title = self.import_dictionary(frequency)["dictionary"]["title"]
            lists = self.call("/api/frequency/lists?language=zh")["lists"]
            self.call(
                "/api/frequency/list",
                {"language": "zh", "ids": [listed["id"] for listed in lists if listed["title"] == title]},
            )
        self.statuses("zh", KNOWN, LEARNING)
        self.book = self.upload("/reader/api/books", "files", self.data / f"{TITLE}.epub")["added"][0]["id"]
        name = urllib.parse.quote(f"{TITLE}.mp4")
        self.video = self.call(
            f"/player/api/videos?name={name}", data=(self.data / f"{TITLE}.mp4").read_bytes(), content_type="video/mp4"
        )["video"]["id"]
        self.upload(f"/player/api/videos/{self.video}/subtitles", "files", self.data / f"{TITLE}.srt")
        anki = f"http://127.0.0.1:{self.anki.server_address[1]}"
        self.call("/api/anki/config", {"url": anki})
        guess = self.call("/api/anki/fields?model=Chinese%20sentence%20mining&language=zh")["guess"]
        self.call(
            "/api/anki/config",
            {
                "notes": {
                    "zh": {
                        "deck": "Mining::Chinese",
                        "model": "Chinese sentence mining",
                        "fields": guess,
                        "tags": "mining-cat",
                    }
                }
            },
        )

    def goal(self):
        """Mandarin's Anki deck synced with its words, and two goals: a near one, a bit high for the current pace, and
        a far one."""
        FakeAnki.DECK = demo_deck()
        self.call(
            "/api/anki/config", {"sync": {"zh": [{"deck": "Mining::Chinese", "field": "Hanzi", "reading_field": ""}]}}
        )
        self.call("/api/anki/sync", {})
        known = self.call("/api/mining/languages")["counts"]["zh"]["known"]
        today = datetime.date.today()
        for more, days in ((500, 35), (2000, 150)):
            self.call(
                "/api/goals",
                {
                    "language": "zh",
                    "words": round((known + more) / 100) * 100,
                    "by": (today + datetime.timedelta(days=days)).isoformat(),
                },
            )

    def ensure_card(self):
        """The card waiting for Anki, when the card creator didn't make it (--only)."""
        if not self.call("/api/cards?language=zh")["cards"]:
            self.call(
                "/api/cards",
                {
                    "language": "zh",
                    "send": False,
                    "fields": {
                        "word": WORD,
                        "reading": "tàiyáng",
                        "definition": "sun",
                        "sentence": CUES[2],
                        "sentence_translation": SENTENCE_TRANSLATION,
                    },
                },
            )


# This section takes the screenshots.

# Clicks a character of a text: the popup looks the word up where it's clicked.
TEXT_POSITION = """([root, text, nth]) => {
  const walker = document.createTreeWalker(document.querySelector(root), NodeFilter.SHOW_TEXT);
  const nodes = []; let all = "", node;
  while ((node = walker.nextNode())) { nodes.push([node, all.length]); all += node.data; }
  let index = -1;
  for (let i = 0; i <= nth; i++) index = all.indexOf(text, index + 1);
  if (index < 0) return null;
  for (const [n, start] of nodes) if (index < start + n.data.length) {
    const range = document.createRange(); range.setStart(n, index - start); range.setEnd(n, index - start + 1);
    const box = range.getBoundingClientRect(); return {x: box.x + box.width / 2, y: box.y + box.height / 2};
  }
}"""


class Shooter:
    def __init__(self, demo: Demo, page):
        self.demo, self.page = demo, page

    def go(self, path, wait=1200):
        self.page.goto(self.demo.base + path)
        self.page.wait_for_load_state("networkidle")
        self.page.wait_for_timeout(wait)

    def shot(self, name, full=False, down_to=None):
        """The page (`full`: all of it), or from its top down to an element (`down_to`, a selector) and a margin."""
        self.page.wait_for_timeout(400)
        clip = None
        if down_to:
            box = self.page.locator(down_to).bounding_box()
            clip = {"x": 0, "y": 0, "width": self.page.viewport_size["width"], "height": box["y"] + box["height"] + 16}
        window = self.page.viewport_size
        if full:
            # The background and the button bar follow the window, so the window grows to hold the whole page.
            height = self.page.evaluate("document.documentElement.scrollHeight")
            self.page.set_viewport_size({"width": window["width"], "height": max(height, window["height"])})
            self.page.wait_for_timeout(300)
        self.page.screenshot(path=str(OUT / f"{name}.png"), full_page=bool(clip), clip=clip)
        self.page.set_viewport_size(window)
        print(f"  {name}.png")

    def click_text(self, root, text, nth=0, wait=1500):
        position = self.page.evaluate(TEXT_POSITION, [root, text, nth])
        if not position:
            sys.exit(f"{text!r} isn't in {root}.")
        self.page.mouse.click(position["x"], position["y"])
        self.page.wait_for_timeout(wait)

    def home(self):
        self.go("/")
        self.shot("home-hub")

    def achievements(self):
        self.demo.call("/api/preferences", {"achievements": "on"})
        self.go("/achievements/")
        self.page.evaluate("document.querySelector('.mc-achievements')?.remove()")  # The popups cover the page.
        self.shot("achievements")

    def goal(self):
        """The vocabulary goal, on the home page, its counts unfolded."""
        self.demo.goal()
        self.go("/", wait=1500)
        self.page.wait_for_selector("#goal-details", timeout=60_000)
        self.page.wait_for_selector(
            "#goal-updating", state="hidden", timeout=60_000
        )  # This asks for the new plan, not the cached one.
        self.page.click("#goal-details")
        self.page.wait_for_timeout(600)
        viewport = self.page.viewport_size
        height = self.page.evaluate("document.documentElement.scrollHeight")
        self.page.set_viewport_size({"width": viewport["width"], "height": max(height, viewport["height"])})
        self.page.wait_for_timeout(300)
        self.page.locator("#goal").screenshot(path=str(OUT / "home-goal.png"))
        self.page.set_viewport_size(viewport)
        print("  home-goal.png")

    def reader(self):
        self.go("/reader/")
        self.shot("reader-library")
        self.go(f"/reader/{self.demo.book}", 1500)
        self.shot("reader-reading")
        self.page.click("#toc-btn")
        self.shot("reader-contents")
        self.page.keyboard.press("Escape")
        self.page.click("#settings-btn")
        self.shot("reader-settings")
        self.page.locator("#settings-panel [data-bs-dismiss='offcanvas']").click()
        self.page.locator("#settings-panel").wait_for(state="hidden")
        self.click_text("#content", WORD)
        self.page.wait_for_selector("#mc-popup:not([hidden])", timeout=10_000)
        self.shot("reader-lookup")

    def card(self):
        self.go(f"/reader/{self.demo.book}", 1500)
        self.click_text("#content", WORD)
        self.page.get_by_role("button", name="Card").first.click()
        self.page.wait_for_timeout(6000)  # This waits for the readings and the translation.
        translation = self.page.get_by_label("Sentence translation")
        translation = translation if translation.count() else self.page.locator("textarea").first
        translation.fill(SENTENCE_TRANSLATION)  # It is the same in every screenshot.
        translation.evaluate("t => t.spellcheck = false")
        audio = self.page.locator('input[type=file][accept*="audio"]')
        audio.nth(0).set_input_files(str(self.demo.data / "word.mp3"))
        audio.nth(1).set_input_files(str(self.demo.data / "sentence.mp3"))
        self.page.wait_for_function(
            "() => [...document.querySelectorAll('audio')].filter(a => a.duration > 0).length >= 2"
        )
        self.page.evaluate("() => document.activeElement && document.activeElement.blur()")
        self.shot("card-creator")
        self.page.get_by_role("button", name="Save for later").click()
        self.page.wait_for_timeout(1500)

    def player(self):
        self.demo.ensure_card()
        self.go("/player/")
        self.shot("player-library")
        self.go(f"/player/{self.demo.video}", 1500)
        self.page.evaluate("() => { const v = document.querySelector('#video'); v.pause(); v.currentTime = 9.5; }")
        self.page.wait_for_timeout(1200)
        self.shot("player-watch")
        self.click_text("#sub-primary", WORD)
        self.shot("player-lookup")

    def settings(self):
        self.demo.ensure_card()
        for tab, name, full in [
            ("dictionaries", "settings-dictionaries", True),
            ("characters", "settings-characters", True),
            ("anki", "settings-anki", True),
            ("translation", "settings-translation", False),
            ("voice", "settings-voice", False),
            ("preferences", "settings-preferences", True),
        ]:
            self.go("/settings/")
            self.page.click(f'[data-tab="{tab}"]')
            self.page.wait_for_timeout(2000)
            self.shot(name, full)

    def words(self):
        self.demo.ensure_card()
        self.go("/words/")
        self.shot("words")
        self.go("/cards/")
        self.shot("cards")

    def tools(self):
        self.go("/audiobooks/")
        self.page.set_input_files("#ebook-input", str(self.demo.data / f"{TITLE}.epub"))
        self.page.wait_for_timeout(3000)
        self.shot("audiobooks", True)
        self.go("/subtitles/")
        self.shot("subtitles", True)
        self.go("/games/", 1200)
        self.shot("games", True)

    def taigi(self):
        self.demo.study("nan")
        self.go("/clipboard/")
        self.page.fill("#editor", TAIGI_TEXT)
        self.page.click("label[for=clip-mode-2]")
        self.page.wait_for_timeout(1500)
        self.click_text("#text", "食飯")
        self.shot("taigi-lookup")
        self.page.evaluate("() => MiningCatMining.hide()")
        self.click_text("#text", "chia̍h")
        self.shot("taigi-lookup-romanized")
        self.page.evaluate("() => MiningCatMining.hide()")
        self.page.click("label[for=clip-mode-1]")  # This clicks Edit.
        self.page.select_option("#taigi-convert", "poj")
        self.page.wait_for_function("() => document.querySelector('#editor').value.startsWith('Kin')")
        self.page.evaluate("() => document.activeElement && document.activeElement.blur()")
        self.shot("taigi-convert")
        self.go("/settings/")
        self.page.click('[data-tab="characters"]')
        self.page.wait_for_timeout(2000)
        self.shot("taigi-settings")
        self.page.click('[data-tab="voice"]')
        self.page.wait_for_timeout(2000)
        self.shot("taigi-voice")
        self.demo.study("zh")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", choices=GROUPS, help="take only the screenshots of one screen")
    parser.add_argument(
        "--frequency", help="a frequency list: a file, or the title of a frequency list of my-data/library/"
    )
    args = parser.parse_args()
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="miningcat-screenshots-") as folder:
        demo = Demo(Path(folder))
        try:
            frequency = frequency_list(args.frequency, demo.data) if args.frequency else None
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="chrome")
                page = browser.new_context(
                    viewport={"width": 1280, "height": 800}, device_scale_factor=2, color_scheme="light", locale="en-US"
                ).new_page()
                shooter = Shooter(demo, page)
                OUT.mkdir(parents=True, exist_ok=True)
                if args.only in (None, "home"):  # The home page is taken before a language is chosen.
                    shooter.go("/")
                    shooter.shot("home-language-picker", True)
                print("Demo data...")
                demo.seed(frequency)
                for group in GROUPS:
                    if args.only in (None, group):
                        print(f"{group}:")
                        getattr(shooter, group)()
                browser.close()
        finally:
            demo.stop()


if __name__ == "__main__":
    main()
