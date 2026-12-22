import threading

import pytest

from miningcat.infrastructure.files.json_files import read_json, write_json


def test_concurrent_writes_of_a_file_all_succeed(tmp_path):
    path = tmp_path / "progress.json"
    errors = []

    def write(writer):
        for number in range(200):
            try:
                write_json(path, {"writer": writer, "number": number})
            except OSError as exc:
                errors.append(exc)

    writers = [threading.Thread(target=write, args=(writer,)) for writer in range(4)]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join()
    assert errors == []
    assert read_json(path, None)["number"] == 199
    assert list(tmp_path.iterdir()) == [path]


def test_a_failed_write_keeps_the_file(tmp_path):
    path = tmp_path / "progress.json"
    write_json(path, {"page": 3})
    with pytest.raises(TypeError):
        write_json(path, {"page": object()})
    assert read_json(path, None) == {"page": 3}
    assert list(tmp_path.iterdir()) == [path]
