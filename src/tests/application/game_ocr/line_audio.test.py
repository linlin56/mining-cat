import pytest

from miningcat.application.game_ocr import line_audio
from miningcat.domain.library.errors import AudioError


@pytest.mark.parametrize("start, end", [("nan", 1), (0, "inf"), (2, 1), (None, 1)])
def test_invalid_spans_are_refused_before_asking_the_capture(start, end, monkeypatch):
    monkeypatch.setattr(line_audio, "_request", lambda *_args, **_kwargs: pytest.fail("the capture was asked"))
    with pytest.raises(AudioError, match="Invalid time span"):
        line_audio.clip("http://localhost:1/", "1", start, end)
