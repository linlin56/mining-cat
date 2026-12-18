import argparse
import sys

from miningcat.application import activity
from miningcat.application.converter.errors import ConverterError
from miningcat.interfaces.cli.airplay_command import AirPlayCommand
from miningcat.interfaces.cli.android_command import AndroidCommand
from miningcat.interfaces.cli.command import Command
from miningcat.interfaces.cli.component_command import COMPONENT_COMMANDS
from miningcat.interfaces.cli.converter_commands import CONVERTER_COMMANDS
from miningcat.interfaces.cli.game_command import GameCommand
from miningcat.interfaces.cli.translation_command import TranslationInstallCommand
from miningcat.interfaces.cli.update_command import UpdateCommand

COMMANDS: list[Command] = [
    *CONVERTER_COMMANDS,
    *COMPONENT_COMMANDS,
    GameCommand(),
    AirPlayCommand(),
    AndroidCommand(),
    TranslationInstallCommand(),
    UpdateCommand(),
]


def build_parser(commands: list[Command] = COMMANDS) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m miningcat", description="MiningCat: audiobook, video and game to mineable material"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for command in commands:
        command.configure(sub.add_parser(command.name, help=command.help))
    return parser


def main(argv: list[str] | None = None, commands: list[Command] = COMMANDS) -> None:
    args = build_parser(commands).parse_args(argv)
    command = next(candidate for candidate in commands if candidate.name == args.command)
    # The GUIs run these commands too, their output in a log: only a terminal's count for the achievements.
    if sys.stdin.isatty() and sys.stdout.isatty():
        activity.record("cli", detail=command.name, once=True)
    try:
        command.run(args)
    except ConverterError as exc:
        print(f"Error: {exc}")
        sys.exit(1)
