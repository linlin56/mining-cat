"""Cards and Anki: the card queue, the Anki setup, status sync with the user's decks, and .apkg export."""

from miningcat.application.anki import writing
from miningcat.application.anki.apkg_export import export_apkg
from miningcat.application.anki.card_media import card_media_dir, store_media
from miningcat.application.anki.cards import (
    count_waiting,
    create_card,
    delete_card,
    get_card,
    list_cards,
    send_card,
    send_pending,
)
from miningcat.application.anki.config import AUDIO_FORMATS, DEFAULT_TAG, card_audio, get_config, save_config
from miningcat.application.anki.connection import deck_fields, model_fields, status
from miningcat.application.anki.deck import create_deck
from miningcat.application.anki.note_fields import derived_fields, note_fields
from miningcat.application.anki.note_type import install_note_type
from miningcat.application.anki.sync import auto_sync, deleted_words, settle_deleted_words, sync
from miningcat.domain.cards.errors import AnkiError, AnkiUnavailable
from miningcat.domain.cards.fields import CARD_FIELDS, MEDIA_FIELDS, guess_field_templates

__all__ = [
    "AUDIO_FORMATS",
    "CARD_FIELDS",
    "DEFAULT_TAG",
    "MEDIA_FIELDS",
    "AnkiError",
    "AnkiUnavailable",
    "auto_sync",
    "card_audio",
    "card_media_dir",
    "count_waiting",
    "create_card",
    "create_deck",
    "deck_fields",
    "delete_card",
    "deleted_words",
    "derived_fields",
    "export_apkg",
    "get_card",
    "get_config",
    "guess_field_templates",
    "install_note_type",
    "list_cards",
    "model_fields",
    "note_fields",
    "save_config",
    "send_card",
    "send_pending",
    "settle_deleted_words",
    "status",
    "store_media",
    "sync",
    "writing",
]
