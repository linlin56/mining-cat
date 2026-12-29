import time
from dataclasses import dataclass
from pathlib import Path

from miningcat.application.anki.card_media import card_media_dir, media_file
from miningcat.application.anki.cards import get_card, list_cards, set_card
from miningcat.application.anki.config import DEFAULT_TAG
from miningcat.application.anki.note_fields import note_fields
from miningcat.application.anki.note_type import has_writing_cards, note_type_templates
from miningcat.config.paths import paths
from miningcat.domain.cards import note_type
from miningcat.domain.cards.errors import AnkiError, MediaUnavailable
from miningcat.domain.languages import LANGUAGES
from miningcat.infrastructure.anki.apkg import ApkgWriter


@dataclass(frozen=True)
class ApkgExport:
    path: Path
    # The number of cards the file lacks, because their media can't be had.
    left_out: int


def _media_files(card: dict) -> list[Path]:
    """The files of a card's media. Raises MediaUnavailable when one can't be downloaded, or is gone."""
    files = [media_file(media) for media in card["media"].values()]
    for path in files:
        if not path.is_file():
            raise MediaUnavailable(f"The media file {path.name} is missing.")
    return files


def _writer() -> ApkgWriter:
    """The writer of a note type like the user's: its writing cards only when it has them."""
    templates = note_type_templates()
    fields, cards = [*note_type.FIELDS], dict(templates["cards"])
    if has_writing_cards():
        fields += note_type.WRITING_FIELDS
    else:
        del cards[note_type.WRITING_TEMPLATE_NAME]
    return ApkgWriter(fields, cards, templates["css"])


def export_apkg(card_ids: list[int] | None = None, language: str | None = None) -> ApkgExport:
    """Writes the given cards, or the ones waiting (of a language), to an .apkg file with MiningCat's own note type. The
    cards whose media can't be had are left out: they wait, with the error, as when they're sent to Anki."""
    writer = _writer()
    cards = (
        [get_card(card_id) for card_id in card_ids]
        if card_ids
        else [card for status in ("pending", "failed") for card in list_cards(status, 10_000, language=language)]
    )
    if not cards:
        raise AnkiError("There are no cards to export.")
    card_media_dir().mkdir(parents=True, exist_ok=True)
    exported, first_error = [], ""
    for card in cards:
        try:
            files = _media_files(card)
        except MediaUnavailable as exc:
            first_error = first_error or str(exc)
            # A card already in Anki or in a file doesn't wait again, or it would be added twice.
            if card["status"] in ("pending", "failed"):
                set_card(card["id"], status="pending", error=str(exc))
            continue
        exported.append(card)
        for path in files:
            writer.add_media(path)
        setup = {"fields": note_type.field_templates(card["language"])}
        writer.add_note(
            f"MiningCat::{LANGUAGES.get(card['language'], card['language'])}",
            sorted(LANGUAGES).index(card["language"]),
            note_fields(setup, card["fields"], card["media"], card["language"]),
            (card["language"], card["expression"], card["reading"], card["id"]),
            f"{DEFAULT_TAG} {card['tags']}",
        )
    if not exported:
        raise AnkiError(f"No card could be exported. {first_error}")
    out = paths.card_exports / f"miningcat_{time.strftime('%Y-%m-%d_%H%M%S')}.apkg"
    writer.write(out)
    for card in exported:
        set_card(card["id"], status="exported", error=None)
    return ApkgExport(out, left_out=len(cards) - len(exported))
