from miningcat.application.anki.config import anki
from miningcat.application.mining import preferences
from miningcat.domain.cards import note_type
from miningcat.domain.cards.errors import AnkiError
from miningcat.infrastructure.anki.ankiconnect import AnkiConnect
from miningcat.infrastructure.persistence.settings_store import settings

# Whether the note type has its writing cards, as Anki last told: the .apkg export must match it with Anki closed.
_WRITING_INSTALLED = "anki_writing_installed"


def _remember_writing_cards(installed: bool) -> None:
    if installed != has_writing_cards():
        settings.set(_WRITING_INSTALLED, installed)


def has_writing_cards() -> bool:
    return bool(settings.get(_WRITING_INSTALLED, False))


def note_type_templates() -> dict:
    """The card types and CSS of MiningCat's note type, Mandarin readings in the system chosen in the settings."""
    return note_type.templates({"zh": preferences.reading_system("zh")})


def _add_missing_fields(client: AnkiConnect, names: list[str]) -> None:
    fields = client.invoke("modelFieldNames", modelName=note_type.NAME)
    for name in names:
        if name not in fields:
            client.invoke("modelFieldAdd", modelName=note_type.NAME, fieldName=name, index=len(fields))
            fields.append(name)


def writing_cards_installed(client: AnkiConnect) -> bool:
    """Whether MiningCat's note type has its writing cards. Raises AnkiError without the note type."""
    models, fields, templates = client.multi(
        [
            ("modelNames", {}),
            ("modelFieldNames", {"modelName": note_type.NAME}),
            ("modelTemplates", {"modelName": note_type.NAME}),
        ],
        allow_errors=True,
    )
    if isinstance(models, AnkiError):
        raise models
    if note_type.NAME not in models:
        raise AnkiError("Writing cards need MiningCat's note type: create it first, and use it for your cards.")
    for answer in (fields, templates):
        if isinstance(answer, AnkiError):
            raise answer
    # An earlier version of the card type counts as missing, and is brought up to date like it is added.
    installed = set(note_type.WRITING_FIELDS) <= set(fields) and note_type.is_current_writing_template(
        templates.get(note_type.WRITING_TEMPLATE_NAME, {})
    )
    _remember_writing_cards(installed)
    return installed


def install_writing_cards(client: AnkiConnect) -> None:
    """Adds the writing cards to MiningCat's note type, or brings them up to date. No card is made yet."""
    if writing_cards_installed(client):
        return
    _add_missing_fields(client, note_type.WRITING_FIELDS)
    templates = note_type_templates()
    name = note_type.WRITING_TEMPLATE_NAME
    card = templates["cards"][name]
    if name in client.invoke("modelTemplates", modelName=note_type.NAME):
        client.invoke("updateModelTemplates", model={"name": note_type.NAME, "templates": {name: card}})
    else:
        client.invoke("modelTemplateAdd", modelName=note_type.NAME, template={"Name": name, **card})
    client.invoke("updateModelStyling", model={"name": note_type.NAME, "css": templates["css"]})
    _remember_writing_cards(True)


def install_note_type(language: str) -> dict:
    """Creates MiningCat's note type in Anki, or brings it up to date (its templates, and the fields it lacks:
    the user's own fields are kept). Returns its name, fields and what they receive for the cards of `language`."""
    client = anki()
    templates = note_type_templates()
    cards = templates["cards"]
    if note_type.NAME not in client.invoke("modelNames"):
        name = note_type.TEMPLATE_NAME
        client.invoke(
            "createModel",
            modelName=note_type.NAME,
            inOrderFields=note_type.FIELDS,
            css=templates["css"],
            isCloze=False,
            cardTemplates=[{"Name": name, **cards[name]}],
        )
        _remember_writing_cards(False)
    else:
        # The writing cards are only updated for the users who have them, and Anki refuses a card that asks for a field it lacks.
        installed = client.invoke("modelTemplates", modelName=note_type.NAME)
        has_writing = note_type.WRITING_TEMPLATE_NAME in installed
        _add_missing_fields(client, note_type.FIELDS + (note_type.WRITING_FIELDS if has_writing else []))
        updated = {name: card for name, card in cards.items() if name == note_type.TEMPLATE_NAME or name in installed}
        client.invoke("updateModelTemplates", model={"name": note_type.NAME, "templates": updated})
        client.invoke("updateModelStyling", model={"name": note_type.NAME, "css": templates["css"]})
        _remember_writing_cards(has_writing)
    fields = client.invoke("modelFieldNames", modelName=note_type.NAME)
    known = note_type.field_templates(language)
    return {"model": note_type.NAME, "fields": fields, "templates": {name: known.get(name, "") for name in fields}}
