from miningcat.domain.dictionary import recommended
from miningcat.domain.languages import LANGUAGES


def test_every_language_but_taigi_has_a_dictionary_and_a_list():
    for language in LANGUAGES:
        kinds = {source.kind for source in recommended.for_language(language)}
        if language == "nan":
            assert not kinds  # There is no open Taigi dictionary in Yomitan's format.
        elif language == "yue":
            assert kinds == {recommended.DICTIONARY}  # There is no open Cantonese frequency list.
        else:
            assert kinds == {recommended.DICTIONARY, recommended.FREQUENCY}, language


def test_sources_say_where_they_come_from_and_their_license():
    ids = [source.id for source in recommended.SOURCES]
    assert len(ids) == len(set(ids))
    for source in recommended.SOURCES:
        name, address = source.license
        assert name and address.startswith("https://")
        assert source.source_url.startswith("https://") and source.size_mb > 0
        download = source.download
        assert sum(bool(url) for url in (download.url, download.index_url, download.github)) == 1, source.id
        # The lists MiningCat builds carry their makers' names, as their licenses ask.
        if source.format != recommended.YOMITAN:
            assert source.attribution, source.id
        assert set(source.as_dict()) == {"id", "kind", "title", "description", "size_mb", "source_url", "note"}
    assert recommended.get("tbcl-levels").languages == ("zh",)
    assert recommended.get("nothing") is None


def test_mandarin_offers_cc_cedict_in_pinyin_and_in_zhuyin():
    systems = {source.id: source.reading_system for source in recommended.for_language("zh") if source.reading_system}
    assert systems == {"cc-cedict": "pinyin", "cc-cedict-zhuyin": "zhuyin"}
    # Each language's subtitle list has its own title, since a dictionary's title is unique.
    titles = [source.title for source in recommended.SOURCES if source.format == recommended.WORD_COUNTS]
    assert len(titles) == len(set(titles))
