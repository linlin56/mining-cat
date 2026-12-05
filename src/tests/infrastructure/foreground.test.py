from unittest.mock import MagicMock, patch

from miningcat.infrastructure.system import foreground


def test_nothing_is_known_nor_raised_on_linux():
    with patch.object(foreground.sys, "platform", "linux"):
        assert foreground.foreground() is None
        assert foreground.activate(3) is False
        assert foreground.activate(None) is False


def test_macos_foreground_is_the_first_normal_window():
    quartz = MagicMock()
    quartz.CGWindowListCopyWindowInfo.return_value = [
        {"kCGWindowLayer": 25, "kCGWindowBounds": {"Height": 900}, "kCGWindowOwnerPID": 1},
        {"kCGWindowLayer": 0, "kCGWindowBounds": {"Height": 20}, "kCGWindowOwnerPID": 2},
        {"kCGWindowLayer": 0, "kCGWindowBounds": {"Height": 900}, "kCGWindowOwnerPID": 3},
    ]
    with patch.object(foreground.sys, "platform", "darwin"), patch.dict("sys.modules", {"Quartz": quartz}):
        assert foreground.foreground() == 3


def test_a_failure_raises_nothing():
    with (
        patch.object(foreground.sys, "platform", "darwin"),
        patch.dict("sys.modules", {"Quartz": None, "AppKit": None}),
    ):
        assert foreground.foreground() is None
        assert foreground.activate(3) is False
