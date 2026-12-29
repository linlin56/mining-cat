import base64
import json
import re
import threading
import zlib
from fnmatch import fnmatchcase
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def check_fields(fields: list[str], template: dict) -> None:
    """Anki refuses a card template that asks for a field its note type lacks."""
    special = {"FrontSide", "Tags", "Type", "Deck", "Subdeck", "Card", "CardFlag"}
    for side in ("Front", "Back"):
        for tag in re.findall(r"{{[#^/]?([^}]+)}}", template.get(side, "")):
            name = tag.rpartition(":")[2].strip()
            if name not in fields and name not in special:
                raise ValueError(f"{side} template: Found '{{{{{tag}}}}}', but there is no field called '{name}'")


class FakeAnki:
    def __init__(self):
        self.lock = threading.RLock()  # The multi action handles its actions within the lock.
        self.decks = {"Default": 1, "Mining::Chinese": 2, "Mining::Japanese": 3}
        self.models = {
            "Basic": ["Front", "Back"],
            "Chinese (MiningCat test)": ["Hanzi", "Zhuyin", "Meaning", "Sentence", "Picture", "Sentence Audio"],
        }
        self.templates: dict[str, dict] = {}  # It maps a model to {"css", "templates": {name: {"Front", "Back"}}}.
        self.notes: dict[int, dict] = {}
        self.cards: dict[int, dict] = {}
        self.media: dict[str, dict] = {}
        self.next_id = 1_700_000_000_000
        # The review log holds (review id = time in ms, deck, review type[, card id, interval]) tuples.
        # The decks' due counts are {deck: {"new_count", "learn_count", "review_count"}}, and unlisted decks have none.
        self.revlog: list[tuple] = []
        self.deck_stats: dict[str, dict] = {}
        self.new_per_day: dict[str, int] = {}  # These are the decks' limits of new cards a day, 20 when not listed.
        self.profile: str | None = "User 1"  # None stands for an AnkiConnect too old to tell it.
        self.review_reads: list[tuple[str, int]] = []  # These are the cardReviews calls as (deck, startID).
        self.calls: list[tuple[str, dict]] = []  # These are every request as (action, params).
        # This is the last interval logged of the deleted cards, since Anki keeps their review log.
        self.deleted_logged: dict[int, int] = {}
        self.has_mod_times = True  # False stands for an AnkiConnect too old for notesModTime.

    def media_text(self, name: str) -> str:
        return base64.b64decode(self.media[name]["data"]).decode()

    def _id(self) -> int:
        self.next_id += 1
        return self.next_id

    def add_existing(self, deck: str, model: str, fields: dict, interval: int = 0, suspended: bool = False) -> int:
        with self.lock:
            note_id = self._id()
            card_id = self._id()
            self.notes[note_id] = {"deck": deck, "model": model, "fields": fields, "cards": [card_id], "tags": []}
            self.cards[card_id] = {"note": note_id, "interval": interval, "queue": -1 if suspended else 2, "deck": deck}
            return note_id

    def _find_writing_cards(self, query: str) -> list[int]:
        """All of them, or the new ones of some notes or decks that are out of another deck."""
        cards = [
            card_id
            for card_id, card in self.cards.items()
            if card.get("template") == "Writing" and _in_language(self.notes[card["note"]], query)
        ]
        if "is:new" not in query:
            return cards
        if "is:suspended" in query:
            return [card_id for card_id in cards if self.cards[card_id].get("new_suspended", False)]
        listed = re.search(r"nid:([\d,]+)", query)
        note_ids = {int(note_id) for note_id in listed.group(1).split(",")} if listed else set()
        places, excluded = _searched_decks(query), _searched_decks(query, excluded=True)
        if not note_ids and not places:
            return [card_id for card_id in cards if self.cards[card_id]["queue"] == 0]
        return [
            card_id
            for card_id in cards
            if self.cards[card_id]["queue"] == 0
            and (self.cards[card_id]["note"] in note_ids or _in_decks(self.cards[card_id]["deck"], places))
            and not _in_decks(self.cards[card_id]["deck"], excluded)
        ]

    def _find_mature_notes(self, query: str) -> list[int]:
        """The search of application/anki/writing.py: the notes of some decks with a mature Recognition card."""
        interval = int(re.search(r"prop:ivl>=(\d+)", query).group(1))
        return [
            card["note"]
            for card in self.cards.values()
            if self.notes[card["note"]]["model"] == "MiningCat"
            and _in_language(self.notes[card["note"]], query)
            and card.get("template") != "Writing"
            and card["interval"] >= interval
            and card["queue"] != -1
            and _in_decks(card["deck"], _searched_decks(query))
        ]

    def _mod(self, note_id: int) -> int:
        """A note's mod time: it changes with its fields or cards (the tests edit them in place)."""
        note = self.notes[note_id]
        return zlib.crc32(json.dumps([note["fields"], note["cards"]], sort_keys=True).encode())

    def handle(self, action: str, params: dict):
        with self.lock:
            if action == "multi":
                replies = []
                for call in params["actions"]:
                    try:
                        replies.append({"result": self.handle(call["action"], call.get("params") or {}), "error": None})
                    except Exception as exc:
                        replies.append({"result": None, "error": str(exc)})
                return replies
            self.calls.append((action, params))
            if action == "version":
                return 6
            if action == "getActiveProfile":
                if self.profile is None:
                    raise ValueError("unsupported action")
                return self.profile
            if action == "deckNames":
                return list(self.decks)
            if action == "modelNames":
                return list(self.models)
            if action == "modelFieldNames":
                if params["modelName"] not in self.models:
                    raise ValueError(f"model was not found: {params['modelName']}")
                return self.models[params["modelName"]]
            if action == "createDeck":
                return self.decks.setdefault(params["deck"], self._id())
            if action == "createModel":
                if params["modelName"] in self.models:
                    raise ValueError("Model name already exists")
                self.models[params["modelName"]] = list(params["inOrderFields"])
                self.templates[params["modelName"]] = {
                    "css": params.get("css", ""),
                    "templates": {
                        card_template["Name"]: {"Front": card_template["Front"], "Back": card_template["Back"]}
                        for card_template in params["cardTemplates"]
                    },
                }
                return {"name": params["modelName"]}
            if action == "modelFieldAdd":
                self.models[params["modelName"]].insert(
                    params.get("index", len(self.models[params["modelName"]])), params["fieldName"]
                )
                return None
            if action == "updateModelTemplates":
                model = params["model"]
                existing = self.templates.setdefault(model["name"], {"css": "", "templates": {}})["templates"]
                for name, template in model["templates"].items():
                    if name not in existing:
                        raise ValueError(f"template not found: {name}")
                    check_fields(self.models[model["name"]], template)
                    existing[name].update(template)
                return None
            if action == "modelTemplates":
                return self.templates.get(params["modelName"], {"templates": {}})["templates"]
            if action == "modelTemplateAdd":
                template = params["template"]
                check_fields(self.models[params["modelName"]], template)
                self.templates[params["modelName"]]["templates"][template["Name"]] = {
                    "Front": template["Front"],
                    "Back": template["Back"],
                }
                return None
            if action == "updateNoteFields":
                note_id = params["note"]["id"]
                note = self.notes[note_id]
                note["fields"].update(params["note"]["fields"])
                # Anki makes the writing card of a note once its field is filled.
                if note["fields"].get("Writing") and len(note["cards"]) == 1:
                    card_id = self._id()
                    note["cards"].append(card_id)
                    self.cards[card_id] = {
                        "note": note_id,
                        "interval": 0,
                        "queue": 0,
                        "deck": note["deck"],
                        "template": "Writing",
                    }
                return None
            if action == "changeDeck":
                self.decks.setdefault(params["deck"], self._id())
                for card_id in params["cards"]:
                    self.cards[card_id]["deck"] = params["deck"]
                return None
            if action == "deleteMediaFile":
                self.media.pop(params["filename"], None)
                return None
            if action == "getMediaFilesNames":
                return [name for name in self.media if name.startswith(params["pattern"].rstrip("*"))]
            if action == "updateModelStyling":
                self.templates.setdefault(params["model"]["name"], {"css": "", "templates": {}})["css"] = params[
                    "model"
                ]["css"]
                return None
            if action == "retrieveMediaFile":
                return self.media.get(params["filename"], {}).get("data", False)
            if action == "storeMediaFile":
                self.media[params["filename"]] = {key: value for key, value in params.items() if key != "filename"}
                return params["filename"]
            if action == "addNote":
                note = params["note"]
                if note["deckName"] not in self.decks:
                    raise ValueError(f"deck was not found: {note['deckName']}")
                fields = self.models.get(note["modelName"])
                if fields is None:
                    raise ValueError(f"model was not found: {note['modelName']}")
                first = note["fields"].get(fields[0], "")
                if not first:
                    raise ValueError("cannot create note because it is empty")
                allowed = (note.get("options") or {}).get("allowDuplicate")
                for existing in self.notes.values():
                    if (
                        not allowed
                        and existing["deck"] == note["deckName"]
                        and existing["fields"].get(fields[0]) == first
                    ):
                        raise ValueError("cannot create note because it is a duplicate")
                note_id = self._id()
                card_id = self._id()
                self.notes[note_id] = {
                    "deck": note["deckName"],
                    "model": note["modelName"],
                    "fields": note["fields"],
                    "cards": [card_id],
                    "tags": note.get("tags", []),
                }
                self.cards[card_id] = {"note": note_id, "interval": 0, "queue": 0, "deck": note["deckName"]}
                return note_id
            if action == "findNotes" and "prop:ivl>=" in params["query"]:
                return self._find_mature_notes(params["query"])
            if action == "findNotes" and '"Writing:_*"' in params["query"]:
                return [
                    note_id
                    for note_id, note in self.notes.items()
                    if note["fields"].get("Writing") and _in_language(note, params["query"])
                ]
            if action == "findNotes" and params["query"].startswith("nid:"):
                return [
                    int(note_fields) for note_fields in params["query"][4:].split(",") if int(note_fields) in self.notes
                ]
            if action == "findNotes" and (tag_search := re.fullmatch(r'"tag:([^"]+)"', params["query"])):
                # Anki ignores the case of tags.
                tag = _unescape(tag_search.group(1)).lower()
                return [nid for nid, note in self.notes.items() if tag in (own.lower() for own in note["tags"])]
            if action == "findNotes":
                match = re.search(r'deck:((?:\\.|[^"])+)', params["query"])
                deck = _unescape(match.group(1)) if match else None
                return [
                    nid
                    for nid, note_fields in self.notes.items()
                    if deck is None or note_fields["deck"] == deck or note_fields["deck"].startswith(deck + "::")
                ]
            if action == "notesInfo":
                return [
                    {
                        "noteId": nid,
                        "modelName": self.notes[nid]["model"],
                        "tags": self.notes[nid]["tags"],
                        "fields": {
                            key: {"value": value, "order": index}
                            for index, (key, value) in enumerate(self.notes[nid]["fields"].items())
                        },
                        "cards": self.notes[nid]["cards"],
                        "mod": self._mod(nid),
                    }
                    for nid in params["notes"]
                    if nid in self.notes
                ]
            if action == "notesModTime":
                if not self.has_mod_times:
                    raise ValueError("unsupported action")
                return [{"noteId": nid, "mod": self._mod(nid)} for nid in params["notes"] if nid in self.notes]
            if action == "getIntervals":
                # As in AnkiConnect, a new card gives 0, and others give the last interval logged.
                # A card's "logged" interval differs from its own in a relearning step (below 0), and None means no review logged, which is refused.
                intervals = []
                for cid in params["cards"]:
                    card = self.cards.get(cid)
                    logged = (
                        self.deleted_logged.get(cid)
                        if card is None
                        else 0
                        if card["queue"] == 0
                        else card.get("logged", card["interval"])
                    )
                    if logged is None:
                        raise ValueError("list index out of range")
                    intervals.append(logged)
                return intervals
            if action == "findCards" and params["query"].startswith('"note:MiningCat" "card:Writing"'):
                return self._find_writing_cards(params["query"])
            if action == "findCards" and "is:new" in params["query"]:
                query = params["query"]
                decks = [_unescape(wanted_deck) for wanted_deck in re.findall(r'(?<!-)"deck:((?:\\.|[^"])+)"', query)]
                own = '-"deck:' in query  # This searches the deck without its subdecks.
                # A suspended new card has queue -1 and was never reviewed.
                suspended = " is:suspended" in query and "-is:suspended" not in query
                return [
                    cid
                    for cid, card_info in self.cards.items()
                    if (card_info.get("new_suspended", False) if suspended else card_info["queue"] == 0)
                    and not ('-("note:MiningCat" "card:Writing")' in query and card_info.get("template") == "Writing")
                    and any(
                        card_info["deck"] == wanted_deck
                        or (not own and card_info["deck"].startswith(wanted_deck + "::"))
                        for wanted_deck in decks
                    )
                ]
            if action == "findCards" and params["query"] == "is:suspended":
                return [cid for cid, card_info in self.cards.items() if card_info["queue"] == -1]
            if action == "findCards" and params["query"] == "prop:ivl>0":
                return [cid for cid, card_info in self.cards.items() if card_info["interval"] > 0]
            if action == "findCards" and params["query"].startswith('"deck:'):
                deck = _unescape(params["query"][len('"deck:') : -1])
                return [
                    cid
                    for cid, card_info in self.cards.items()
                    if card_info["deck"] == deck or card_info["deck"].startswith(deck + "::")
                ]
            if action == "findCards":
                ids = {int(number) for number in re.findall(r"\d+", params["query"])}
                return [cid for cid, card_info in self.cards.items() if card_info["note"] in ids]
            if action == "cardsInfo":
                return [
                    {
                        "cardId": cid,
                        "note": self.cards[cid]["note"],
                        "interval": self.cards[cid]["interval"],
                        "queue": self.cards[cid]["queue"],
                        "deckName": self.cards[cid]["deck"],
                    }
                    for cid in params["cards"]
                    if cid in self.cards
                ]
            if action == "getDecks":
                decks: dict[str, list[int]] = {}
                for cid in params["cards"]:
                    decks.setdefault(self.cards[cid]["deck"], []).append(cid)
                return decks
            if action == "cardReviews":  # These are the reviews of the deck itself, not of its subdecks.
                self.review_reads.append((params["deck"], params["startID"]))
                rows = [(*row, 1, 10)[:5] for row in self.revlog]
                return [
                    [rid, card, -1, 3, interval, 5, 2500, 6000, kind]
                    for rid, deck, kind, card, interval in rows
                    if deck == params["deck"] and rid > params["startID"]
                ]
            if action == "getDeckConfig":
                return {"name": "Default", "new": {"perDay": self.new_per_day.get(params["deck"], 20)}}
            if action == "getDeckStats":
                empty = {"new_count": 0, "learn_count": 0, "review_count": 0}
                return {
                    str(self.decks[name]): {
                        "deck_id": self.decks[name],
                        "name": name,
                        **empty,
                        **self.deck_stats.get(name, {}),
                    }
                    for name in params["decks"]
                }
            raise ValueError(f"unsupported action: {action}")


def _unescape(deck: str) -> str:
    """A deck name as written in an Anki search (_search_text: \\ before " * _ \\)."""
    return re.sub(r"\\(.)", r"\1", deck)


def _searched_decks(query: str, excluded: bool = False) -> list[str]:
    """The decks an Anki search names, or the ones it excludes."""
    return [_unescape(deck) for deck in re.findall(rf'(?<{"=" if excluded else "!"}-)"deck:((?:\\.|[^"])+)"', query)]


def _in_language(note: dict, query: str) -> bool:
    """Whether a note has one of the languages an Anki search names, when it names some: zh, zh-* or none."""
    searched = re.findall(r'"Language:([^"]*)"', query)
    return not searched or any(fnmatchcase(note["fields"].get("Language", ""), language) for language in searched)


def _in_decks(name: str, decks: list[str]) -> bool:
    return any(name == deck or name.startswith(deck + "::") for deck in decks)


def serve(port: int = 0, anki: FakeAnki | None = None):
    """Starts the server in a thread. Returns (server, anki, url)."""
    anki = anki or FakeAnki()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            try:
                result, error = anki.handle(body.get("action"), body.get("params") or {}), None
            except Exception as exc:
                result, error = None, str(exc)
            payload = json.dumps({"result": result, "error": error}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, anki, f"http://127.0.0.1:{server.server_address[1]}"


if __name__ == "__main__":
    import sys
    import time

    server, anki, url = serve(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
    anki.add_existing(
        "Mining::Chinese",
        "Chinese (MiningCat test)",
        {"Hanzi": "我們", "Zhuyin": "", "Meaning": "we", "Sentence": "", "Picture": "", "Sentence Audio": ""},
        interval=40,
    )
    anki.add_existing(
        "Mining::Chinese",
        "Chinese (MiningCat test)",
        {"Hanzi": "天氣", "Zhuyin": "", "Meaning": "weather", "Sentence": "", "Picture": "", "Sentence Audio": ""},
        interval=3,
    )
    print(f"Fake AnkiConnect on {url}")
    while True:
        time.sleep(3600)
