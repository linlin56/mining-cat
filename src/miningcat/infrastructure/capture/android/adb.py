"""adb, the Android Debug Bridge (downloaded by tools.py), run as a program. It shares the computer's adb server (port
5037) with any other adb, Android Studio's for instance: a USB device belongs to one server, which another one couldn't
see. A device is reached over USB, or over the Wi-Fi once paired with Wireless debugging (Android 11+): adb finds the
paired devices on the Wi-Fi (mDNS) and connects to them by itself, MiningCat helps it when it doesn't."""

import os
import re
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

from miningcat.infrastructure.capture.android import tools
from miningcat.infrastructure.capture.base import CaptureError

_TIMEOUT_S = 20
# A Wi-Fi device answers quickly or not at all (an old address, Wireless debugging off).
CONNECT_TIMEOUT_S = 5
WIFI_SERVICE = "_adb-tls-connect._tcp"
# The name adb gives a device it connected to by itself: "adb-<serial>-<random>._adb-tls-connect._tcp".
_MDNS_NAME = re.compile(r"^adb-(?P<serial>.+)-[^-]+\._adb-tls-connect\._tcp\.?$")

NOT_AUTHORIZED = (
    "The device hasn't allowed this computer yet: unlock it, and answer “Allow USB debugging?” "
    "(check “Always allow from this computer”)."
)
NO_PERMISSIONS = (
    "Linux doesn't let MiningCat reach the device plugged in: install the Android udev rules "
    "(`sudo apt install android-sdk-platform-tools-common`), add yourself to the plugdev group "
    "(`sudo usermod -aG plugdev $USER`), log in again, and plug the device in again."
)


class AdbError(CaptureError):
    pass


@dataclass(frozen=True)
class Transport:
    """A way adb reaches a device: its USB serial, or an address over the Wi-Fi."""

    name: str  # This is what `adb -s` takes.
    state: str  # "device" when usable; "unauthorized", "offline"...
    model: str = ""
    usb: bool = False

    @property
    def ready(self) -> bool:
        return self.state == "device"


@dataclass(frozen=True)
class Service:
    """A device announcing Wireless debugging on the Wi-Fi."""

    name: str
    kind: str
    address: str


@dataclass(frozen=True)
class Device:
    """A phone or tablet, by its serial number, whichever way it's reached (USB first, being the fastest)."""

    serial: str
    model: str
    transport: Transport

    @property
    def label(self) -> str:
        return f"{self.model} ({'USB' if self.transport.usb else 'Wi-Fi'})"


def parse_devices(output: str) -> list[Transport]:
    """`adb devices -l`."""
    transports = []
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 2 or line.startswith(("List of devices", "*")):
            continue
        fields = dict(part.split(":", 1) for part in parts[2:] if ":" in part)
        # Windows' adb has no "usb:" field, so a USB device is recognized by a serial that isn't an address.
        usb = "usb" in fields or (":" not in parts[0] and mdns_serial(parts[0]) is None)
        transports.append(Transport(parts[0], parts[1], fields.get("model", "").replace("_", " "), usb))
    return transports


def parse_services(output: str) -> list[Service]:
    """`adb mdns services`."""
    services = []
    for line in output.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1].rstrip(".").startswith("_adb-tls"):
            services.append(Service(parts[0], parts[1].rstrip("."), parts[2]))
    return services


def mdns_serial(transport_name: str) -> str | None:
    """The serial in the name of a transport adb connected to by itself, None for another one."""
    match = _MDNS_NAME.match(transport_name)
    return match.group("serial") if match else None


class Adb:
    def __init__(self, executable: Path | None = None):
        self.executable = executable or tools.adb_path()
        self.env = dict(os.environ)

    def command(self, *args: str, serial: str | None = None) -> list[str]:
        return [str(self.executable), *(["-s", serial] if serial else []), *args]

    def run(self, *args: str, serial: str | None = None, timeout: float = _TIMEOUT_S, check: bool = True) -> str:
        """The command's output (stdout). Raises AdbError when it fails, with adb's own message."""
        if not self.executable.is_file():
            raise AdbError("adb isn't installed: install the Android component from Settings › Components.")
        try:
            result = subprocess.run(
                self.command(*args, serial=serial),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=self.env,
            )
        except subprocess.TimeoutExpired as exc:
            raise AdbError(f"adb {args[0]} didn't answer in time.") from exc
        except OSError as exc:  # The program may not be executable, or be built for another system.
            raise AdbError(
                f"adb can't run here ({exc}): install the Android component again from Settings › Components."
            ) from exc
        if check and result.returncode != 0:
            message = re.sub(r"^(adb: )?(error: )?", "", result.stderr.strip() or result.stdout.strip(), flags=re.I)
            if "unauthorized" in message:
                message = NOT_AUTHORIZED
            raise AdbError(message or f"adb {args[0]} failed.")
        return result.stdout.strip()

    def start(self, *args: str, serial: str | None = None) -> subprocess.Popen:
        """A command running on, its output read line by line as text (the scrcpy server's)."""
        try:
            return subprocess.Popen(
                self.command(*args, serial=serial),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=self.env,
            )
        except OSError as exc:
            raise AdbError(
                f"adb can't run here ({exc}): install the Android component again from Settings › Components."
            ) from exc

    # This section lists the devices.

    def transports(self) -> list[Transport]:
        return parse_devices(self.run("devices", "-l"))

    def services(self) -> list[Service]:
        return parse_services(self.run("mdns", "services", check=False))

    def serial_of(self, transport: Transport) -> str:
        """The device's serial number: the same over USB and over the Wi-Fi."""
        if transport.usb:
            return transport.name
        return mdns_serial(transport.name) or self.run("get-serialno", serial=transport.name, timeout=CONNECT_TIMEOUT_S)

    def name_of(self, transport: Transport) -> str:
        """The device's name for people ("Xiaomi Pad 7 Pro"), where its model is a code ("24091RPADG")."""
        for prop in ("ro.product.marketname", "ro.product.vendor.marketname"):
            try:
                name = self.getprop(transport.name, prop)
            except AdbError:
                return ""
            if name:
                return name
        return ""

    def connect_paired(self) -> None:
        """Connects to the paired devices adb sees on the Wi-Fi but isn't connected to (adb does it by itself, not
        always: an address it announced may be an old one). One at a time is too slow: each may wait for nothing."""
        connected = {transport.name for transport in self.transports()}
        threads = [
            threading.Thread(target=self.connect, args=(service.address,), daemon=True)
            for service in self.services()
            if service.kind == WIFI_SERVICE
            and service.address not in connected
            and not any(name.startswith(service.name) for name in connected)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(CONNECT_TIMEOUT_S + 1)

    def connect(self, address: str) -> bool:
        try:
            output = self.run("connect", address, timeout=CONNECT_TIMEOUT_S, check=False)
        except AdbError:
            return False
        return output.startswith(("connected to", "already connected to"))

    def devices(self, connect: bool = True) -> list[Device]:
        """The usable devices, once each (USB rather than Wi-Fi). Raises AdbError for a device waiting for the user
        to allow this computer, when there's no other. `connect`: help adb reach the paired devices on the Wi-Fi."""
        if connect:
            self.connect_paired()
        transports = self.transports()
        devices: dict[str, Device] = {}
        for transport in sorted(
            (listed_transport for listed_transport in transports if listed_transport.ready),
            key=lambda candidate: not candidate.usb,
        ):
            try:
                serial = self.serial_of(transport)
            except AdbError:
                continue
            if serial not in devices:
                devices[serial] = Device(serial, self.name_of(transport) or transport.model or serial, transport)
        if not devices and any(listed_transport.state == "unauthorized" for listed_transport in transports):
            raise AdbError(NOT_AUTHORIZED)
        if not devices and any(
            listed_transport.state == "no" for listed_transport in transports
        ):  # The state reads "no permissions (… plugdev …)".
            raise AdbError(NO_PERMISSIONS)
        return list(devices.values())

    def find(self, serial: str) -> Device | None:
        """The device of this serial number, connecting to it over the Wi-Fi if needed."""
        try:
            # Another device waiting for the user to allow this computer raises when none is ready yet.
            # This one may only need connecting to.
            device = next(
                (listed_device for listed_device in self.devices(connect=False) if listed_device.serial == serial), None
            )
        except AdbError:
            device = None
        return device or next(
            (listed_device for listed_device in self.devices(connect=True) if listed_device.serial == serial), None
        )

    def pair(self, address: str, code: str) -> None:
        """Pairs with a device showing Wireless debugging › Pair device with pairing code (its address and code)."""
        address, code = address.strip(), re.sub(r"\D", "", code)
        if not re.fullmatch(r"[\w.\-\[\]:]+:\d+", address) or len(code) != 6:
            raise AdbError(
                "Enter the IP address and port the device shows (like 192.168.1.20:37123), and its 6-digit code."
            )
        try:
            output = self.run("pair", address, code, timeout=30)
        except AdbError as exc:  # Its reason is on stderr then.
            output = str(exc)
        if "Successfully paired" not in output:
            raise AdbError(
                f"The pairing failed ({output or 'no answer'}): the code is only valid while the device shows it."
            )

    # This section runs commands on a device.

    def getprop(self, serial: str, name: str) -> str:
        return self.run("shell", "getprop", name, serial=serial)

    def push(self, serial: str, local: Path, remote: str) -> None:
        self.run("push", str(local), remote, serial=serial, timeout=60)

    def forward(self, serial: str, local_port: int, remote: str) -> int:
        """Forwards a port of the computer to the device: `local_port` 0 for any free one. Returns the port."""
        output = self.run("forward", f"tcp:{local_port}", remote, serial=serial)
        return int(output) if output.isdigit() else local_port

    def remove_forward(self, serial: str, local_port: int) -> None:
        self.run("forward", "--remove", f"tcp:{local_port}", serial=serial, check=False)
