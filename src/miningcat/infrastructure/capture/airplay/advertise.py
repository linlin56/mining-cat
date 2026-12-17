"""Announces the receiver on the local network (Bonjour / mDNS), so that phones list it in Screen Mirroring: an
_airplay._tcp service and a _raop._tcp one, with the TXT records UxPlay gives (lib/dnssd.c). With macOS's own dns-sd
(which also reaches the phone over AWDL, Apple's direct Wi-Fi), else with the zeroconf package."""

import shutil
import socket
import subprocess
import sys

from miningcat.infrastructure.capture.airplay.pairing import Identity

# The features of an Apple TV 3 that mirrors (H.264 video, AAC-ELD sound, FairPlay v3, legacy pairing).
FEATURES = (0x5A7FFFF7, 0x1E)
MODEL = "AppleTV3,2"
SOURCE_VERSION = "220.68"


class AdvertiseError(RuntimeError):
    pass


def features() -> int:
    return FEATURES[0] | (FEATURES[1] << 32)


def records(name: str, identity: Identity) -> list[tuple[str, str, dict[str, str]]]:
    """(instance name, service type, TXT records) of the two services."""
    features_text = f"0x{FEATURES[0]:X},0x{FEATURES[1]:X}"
    pk = identity.public_key.hex()
    airplay = {
        "deviceid": identity.device_id,
        "features": features_text,
        "flags": "0x4",
        "model": MODEL,
        "pi": identity.pi,
        "srcvers": SOURCE_VERSION,
        "vv": "2",
        "pk": pk,
    }
    raop = {
        "ch": "2",
        "cn": "0,1,2,3",
        "da": "true",
        "et": "0,3,5",
        "vv": "2",
        "ft": features_text,
        "am": MODEL,
        "md": "0,1,2",
        "rhd": "5.6.0.0",
        "pw": "false",
        "sr": "44100",
        "ss": "16",
        "sv": "false",
        "tp": "UDP",
        "txtvers": "1",
        "sf": "0x4",
        "vs": SOURCE_VERSION,
        "vn": "65537",
        "pk": pk,
    }
    return [(name, "_airplay._tcp", airplay), (f"{identity.device_id.replace(':', '')}@{name}", "_raop._tcp", raop)]


class Advertiser:
    """Announces the services until close()."""

    def __init__(self, name: str, port: int, identity: Identity):
        self._services = records(name, identity)
        self._port = port
        self._processes: list[subprocess.Popen] = []
        self._zeroconf = None
        self._infos = []

    def start(self) -> None:
        if sys.platform == "darwin" and shutil.which("dns-sd"):
            for name, kind, txt in self._services:
                self._processes.append(
                    subprocess.Popen(
                        [
                            "dns-sd",
                            "-R",
                            name,
                            kind,
                            "local",
                            str(self._port),
                            *(f"{key}={value}" for key, value in txt.items()),
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                )
            return
        try:
            from zeroconf import ServiceInfo, Zeroconf
        except ImportError as exc:
            raise AdvertiseError(
                "Announcing MiningCat to phones needs the zeroconf package: run `make install`."
            ) from exc
        address = socket.inet_aton(_local_address())
        self._zeroconf = Zeroconf()
        for name, kind, txt in self._services:
            info = ServiceInfo(
                f"{kind}.local.",
                f"{name}.{kind}.local.",
                port=self._port,
                properties=txt,
                addresses=[address],
                server=f"{socket.gethostname().split('.')[0]}.local.",
            )
            self._zeroconf.register_service(info)
            self._infos.append(info)

    def close(self) -> None:
        for process in self._processes:
            process.terminate()
        self._processes = []
        if self._zeroconf is not None:
            for info in self._infos:
                self._zeroconf.unregister_service(info)
            self._zeroconf.close()
            self._zeroconf = None


def _local_address() -> str:
    """The address of the interface that reaches the local network (no packet is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.168.0.1", 9))
        return probe.getsockname()[0]
