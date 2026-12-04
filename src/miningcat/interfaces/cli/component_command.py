"""The optional components (infrastructure/system/components.py): `python -m miningcat install-component speech`,
`uninstall-component`, and the list of them."""

from miningcat.application.converter.errors import ConverterError
from miningcat.infrastructure.system import components, pip
from miningcat.interfaces.cli.command import Command


class ComponentInstallCommand(Command):
    name, help = "install-component", "Install an optional component (Whisper, an OCR engine, Qwen3-ASR...)"

    def configure(self, parser):
        parser.add_argument("component", choices=list(components.COMPONENTS))
        parser.add_argument(
            "--pytorch",
            choices=[pip.CPU, pip.CUDA],
            default=None,
            help="PyTorch's build, when the component needs it (default: CUDA with an NVIDIA GPU)",
        )

    def run(self, args):
        component = components.COMPONENTS[args.component]
        if not component.supported:
            raise ConverterError(f"{component.label} doesn't run on this system.")
        if components.install(args.component, args.pytorch) != 0:
            raise ConverterError("The install failed: see pip's output above.")
        print(f"{component.label} is installed.")


class ComponentUninstallCommand(Command):
    name, help = "uninstall-component", "Uninstall an optional component (PyTorch stays)"

    def configure(self, parser):
        parser.add_argument("component", choices=list(components.COMPONENTS))

    def run(self, args):
        needing = components.required_by(args.component)
        if needing:
            raise ConverterError(f"{', '.join(needing)} need it: uninstall them first.")
        commands = components.uninstall_commands(args.component)
        if not commands:
            raise ConverterError("This component can't be uninstalled from MiningCat.")
        if pip.run(commands) != 0:
            raise ConverterError("The uninstall failed: see pip's output above.")


class ComponentListCommand(Command):
    name, help = "components", "List the optional components and whether they're installed"

    def run(self, args):
        for item in components.status():
            mark = "x" if item["installed"] else " "
            print(f"[{mark}] {item['id']:<10} {item['label']}")
        pytorch = components.pytorch_status()
        print(
            f"PyTorch: {pytorch['installed'] or 'not installed'} (this computer takes: {', '.join(pytorch['builds'])})"
        )


COMPONENT_COMMANDS: list[Command] = [ComponentInstallCommand(), ComponentUninstallCommand(), ComponentListCommand()]
