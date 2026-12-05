"""`python -m miningcat android`: the service, the devices adb reaches, the pairing over the Wi-Fi."""

import pytest

from miningcat.infrastructure.capture.android import adb as adb_module
from miningcat.infrastructure.capture.android import service
from miningcat.infrastructure.capture.android.adb import Device, Transport
from miningcat.infrastructure.capture.base import CaptureError
from miningcat.interfaces.cli.main import main

TABLET = Device("a64776ce", "Xiaomi Pad 7 Pro", Transport("a64776ce", "device", "", usb=True))


class FakeAdb:
    devices_found = [TABLET]
    paired = []

    def pair(self, address, code):
        if code != "568947":
            raise CaptureError("The pairing failed (Wrong password)")
        FakeAdb.paired.append(address)

    def devices(self):
        return self.devices_found


@pytest.fixture
def fake_adb(monkeypatch):
    FakeAdb.paired, FakeAdb.devices_found = [], [TABLET]
    monkeypatch.setattr(adb_module, "Adb", FakeAdb)
    return FakeAdb


def test_the_devices_are_listed(fake_adb, capsys):
    main(["android", "devices"])
    assert capsys.readouterr().out == "Xiaomi Pad 7 Pro (USB)  serial a64776ce\n"
    fake_adb.devices_found = []
    main(["android", "devices"])
    assert "No device" in capsys.readouterr().out


def test_a_device_is_paired(fake_adb, capsys):
    main(["android", "pair", "192.168.1.175:35201", "568947"])
    assert fake_adb.paired == ["192.168.1.175:35201"]
    assert capsys.readouterr().out.startswith("Paired with 192.168.1.175:35201.\nXiaomi Pad 7 Pro (USB)")
    with pytest.raises(SystemExit):
        main(["android", "pair", "192.168.1.175:35201", "000000"])
    assert "Wrong password" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["android", "pair"])
    assert "needs the address and the code" in capsys.readouterr().out


def test_the_service_is_the_default(monkeypatch):
    started = []
    monkeypatch.setattr(service, "main", lambda: started.append(True))
    main(["android"])
    assert started == [True]
