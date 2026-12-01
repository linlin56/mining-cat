import argparse

from miningcat.interfaces.cli.command import Command


class AirPlayCommand(Command):
    """The AirPlay receiver of the "iPhone / iPad (AirPlay)" capture source, which MiningCat starts by itself: run alone,
    it stops with Ctrl+D (its standard input closing)."""

    name = "airplay"
    help = "AirPlay receiver: a phone or tablet mirrors its screen and sound to MiningCat (started by the video game source)"

    def run(self, args: argparse.Namespace) -> None:
        from miningcat.infrastructure.capture.airplay.service import main

        main()
