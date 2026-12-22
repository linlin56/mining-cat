import re
from pathlib import Path

import pytest

from miningcat.domain.achievements.catalog import ACHIEVEMENTS
from miningcat.domain.languages.study_language import LANGUAGES
from miningcat.interfaces.web import app as web_app
from miningcat.interfaces.web.jobs import AppState

STATIC_DIR = Path(web_app.__file__).parent / "static"
TEMPLATES_DIR = STATIC_DIR.parent / "templates"
RULE = re.compile(r"^(\.mc-nav-link )?\.bi-([a-z0-9-]+) \{ --mc-(?:candy-)?icon: url\(\"(icons/[^\"]+)\"\); \}$", re.M)
RULES = RULE.findall((STATIC_DIR / "icons.css").read_text(encoding="utf-8"))
ICONS = {name for coloured, name, _path in RULES if not coloured}
COLOURED_ICONS = {name for coloured, name, _path in RULES if coloured}


@pytest.fixture
def client():
    app = web_app.create_app(AppState())
    app.testing = True
    return app.test_client()


def test_the_stylesheet_and_the_folder_list_the_same_icons():
    files = {path.relative_to(STATIC_DIR).as_posix() for path in (STATIC_DIR / "icons").rglob("*.svg")}
    assert {path for _coloured, _name, path in RULES} == files


def test_the_icons_written_in_the_pages_exist():
    written = set()
    for path in [*TEMPLATES_DIR.rglob("*.html"), *STATIC_DIR.rglob("*.js")]:
        if "vendor" not in path.parts:
            # A name built by the code ends with a dash, such as bi-letter-, and is checked by the other tests.
            written |= set(
                re.findall(r"\bbi-([a-z0-9-]*[a-z0-9])(?![a-z0-9-]*-?[{$])", path.read_text(encoding="utf-8"))
            )
    assert written - ICONS - COLOURED_ICONS == set()


def test_each_achievement_has_an_icon():
    assert {achievement.icon for achievement in ACHIEVEMENTS} - ICONS == set()


def test_each_study_language_has_its_letter():
    assert {f"letter-{language}" for language in LANGUAGES} - ICONS == set()


@pytest.mark.parametrize("language", ["zh", "ko", "en"])
def test_the_menus_have_coloured_icons(client, language):
    client.post("/api/profile", json={"language": language}, headers={"X-MiningCat": "1"})
    for address in ("/", "/settings/"):
        page = client.get(address).get_data(as_text=True)
        names = re.findall(r'class="mc-nav-link[^>]*>\s*<i class="bi bi-([a-z0-9-]+)"', page)
        assert names and set(names) - COLOURED_ICONS == set()
