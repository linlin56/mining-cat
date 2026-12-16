"""The stroke orders installed in one click (domain/dictionary/recommended.py): each one a dictionary of its language,
listed, enabled and deleted like the others, whose rows are its characters' strokes (the strokes table)."""

import json
from datetime import date
from pathlib import Path

from miningcat.application.mining.dictionaries.catalog import get_dictionary
from miningcat.application.mining.dictionaries.importer import Progress
from miningcat.domain.dictionary import recommended
from miningcat.domain.dictionary.errors import DictionaryError
from miningcat.infrastructure.dictionaries import strokes
from miningcat.infrastructure.persistence.database import database
from miningcat.infrastructure.persistence.dictionary_repository import DictionaryRepository

_BATCH = 500


def import_stroke_order(source: recommended.RecommendedSource, path: Path, language: str, progress: Progress) -> dict:
    """Imports a downloaded stroke order. Returns its dictionary."""
    revision = date.today().isoformat()
    progress(0, "Strokes")
    with database.session() as conn:
        repository = DictionaryRepository(conn)
        if repository.exists(source.title, revision):
            raise DictionaryError(f"“{source.title}” is already imported.")
        dict_id = repository.add(
            title=source.title,
            revision=revision,
            language=language,
            author=source.credit,
            url=source.source_url,
            description=source.description,
            attribution=source.attribution,
            stroke_standard=source.stroke_standard,
        )
        count, batch = 0, []
        for character, data, read in strokes.characters(source, path):
            batch.append((dict_id, character, json.dumps(data, separators=(",", ":"))))
            if len(batch) == _BATCH:
                repository.add_strokes(batch)
                count += len(batch)
                batch = []
                progress(read, f"Strokes: {count:,} characters")
        repository.add_strokes(batch)
        count += len(batch)
        if not count:
            raise DictionaryError(f"“{source.title}” has no characters: its format may have changed.")
        repository.set_counts(dict_id, strokes=count)
        repository.refresh_statistics()
    progress(1, "Done")
    return get_dictionary(dict_id)
