import os

from miningcat.config.paths import KEEP_LEGACY_DATA_ENV, move_legacy_data


def test_the_old_folders_move_into_my_data(tmp_path):
    """sources/, output/, library/ and user/ of the root move into my-data/, with their files."""
    for name in ("sources", "output", "library", "user"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "file.txt").write_text(name)
    assert move_legacy_data(tmp_path) == ["sources", "output", "library", "user"]
    for name in ("sources", "output", "library", "user"):
        assert not (tmp_path / name).exists()
        assert (tmp_path / "my-data" / name / "file.txt").read_text() == name


def test_nothing_to_move(tmp_path):
    """A new install, or one already moved: nothing happens, my-data/ isn't even made."""
    assert move_legacy_data(tmp_path) == []
    assert not (tmp_path / "my-data").exists()


def test_a_folder_already_in_my_data_stays_apart(tmp_path, capsys):
    """my-data/ already has a library/: neither is touched (the user merges them), the others still move."""
    (tmp_path / "library").mkdir()
    (tmp_path / "library/old.txt").write_text("old")
    (tmp_path / "my-data/library").mkdir(parents=True)
    (tmp_path / "my-data/library/new.txt").write_text("new")
    (tmp_path / "user").mkdir()
    assert move_legacy_data(tmp_path) == ["user"]
    assert (tmp_path / "library/old.txt").read_text() == "old"
    assert sorted(p.name for p in (tmp_path / "my-data/library").iterdir()) == ["new.txt"]
    assert "Merge them by hand" in capsys.readouterr().out


def test_a_file_of_the_same_name_isnt_moved(tmp_path):
    """Only folders move: a file named `output` at the root isn't MiningCat's."""
    (tmp_path / "output").write_text("not a folder")
    assert move_legacy_data(tmp_path) == []
    assert (tmp_path / "output").is_file()


def test_the_tests_never_move_the_developers_data():
    """conftest.py sets KEEP_LEGACY_DATA_ENV before MiningCat is imported, for the tests and their subprocesses."""
    assert os.environ.get(KEEP_LEGACY_DATA_ENV)
