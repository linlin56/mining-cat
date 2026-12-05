import argparse

from miningcat.application.converter.errors import ConverterError
from miningcat.interfaces.cli.command import Command


class AndroidCommand(Command):
    """The Android mirroring of the "Android (via USB or Wi-Fi)" capture source: its service, which MiningCat starts by
    itself (run alone, it stops with Ctrl+D, its standard input closing), the devices adb reaches, and the pairing of a
    device over the Wi-Fi."""

    name = "android"
    help = (
        "Android mirroring: the service (started by the video game source), `devices`, or `pair ADDRESS CODE` "
        "(Wireless debugging › Pair device with pairing code)"
    )

    def configure(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("action", nargs="?", choices=["service", "devices", "pair"], default="service")
        parser.add_argument("address", nargs="?", help="pair: the IP address and port the device shows")
        parser.add_argument("code", nargs="?", help="pair: the 6-digit code the device shows")

    def run(self, args: argparse.Namespace) -> None:
        if args.action == "service":
            from miningcat.infrastructure.capture.android.service import main

            return main()
        from miningcat.infrastructure.capture.android.adb import Adb
        from miningcat.infrastructure.capture.base import CaptureError

        try:
            adb = Adb()
            if args.action == "pair":
                if not args.address or not args.code:
                    raise ConverterError(
                        "pair needs the address and the code the device shows: "
                        "python -m miningcat android pair 192.168.1.20:37123 123456"
                    )
                adb.pair(args.address, args.code)
                print(f"Paired with {args.address}.")
            devices = adb.devices()
        except CaptureError as exc:
            raise ConverterError(str(exc)) from exc
        for device in devices:
            print(f"{device.label}  serial {device.serial}")
        if not devices:
            print("No device: plug one in with USB, or turn on Wireless debugging on it (Developer options).")
