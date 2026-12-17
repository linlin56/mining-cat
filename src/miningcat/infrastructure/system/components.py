"""The optional parts of MiningCat: what the release's archive doesn't ship (requirements/base.txt is its base), installed from Settings › Components, offered by the page that needs one, or with `python -m miningcat install-component <id>` (`make install-<id>`).
PyTorch comes with the first component needing it, in the build that fits the computer (pip.pytorch_builds: CUDA with an NVIDIA GPU, else CPU; PyPI's on macOS), and serves the others.

The speech engines of Qwen3-ASR, Taigi and OmniVoice keep their own install (engine_install.py): they're components
here too, their commands coming from there."""

import importlib
import importlib.metadata
import importlib.util
import platform
import re
from dataclasses import dataclass

from miningcat.config.paths import PROJECT_ROOT
from miningcat.config.runtime import PYTHON
from miningcat.infrastructure.system import pip

SPEECH, EASYOCR, RAPIDOCR, MEIKIOCR, GOOGLE_VISION = "speech", "easyocr", "rapidocr", "meikiocr", "gvision"
QWEN, TAIGI, OMNIVOICE = "qwen", "taigi", "omnivoice"  # These are the same ids as engine_install's.
AIRPLAY, ANDROID = "airplay", "android"


@dataclass(frozen=True)
class Component:
    id: str
    label: str
    description: str
    # Roughly what the install downloads, in MB, without PyTorch (PYTORCH_MB) nor the models downloaded at first use.
    size_mb: int
    group: str  # It names the page's section: "speech", "ocr" or "capture".
    requires: tuple[str, ...] = ()  # These components are installed first.
    pytorch: bool = False
    requirements: str = ""  # It is a requirements file of the project root.
    packages: tuple[str, ...] = ()  # These go to pip install.
    no_deps: tuple[str, ...] = ()  # These go to pip install --no-deps.
    modules: tuple[str, ...] = ()  # These are importable once installed.
    systems: tuple[str, ...] = ("Windows", "Darwin", "Linux")  # These are platform.system() values.
    online: bool = False  # An online component sends what it reads to a company's servers.
    engines: str = ""  # These are installed by engine_install (QWEN, TAIGI, OMNIVOICE).
    # Packages its dependencies bring that only run on an NVIDIA GPU: uninstalled after it with PyTorch's CPU build.
    gpu_only: tuple[str, ...] = ()
    # This module downloads programs that aren't Python packages, after the packages.
    # It has installed(), install(log), remove() and supported(), which tells whether the programs run on this computer.
    tools: str = ""

    @property
    def supported(self) -> bool:
        return platform.system() in self.systems and (not self.tools or _tools(self).supported())


# These are the downloads in MB of PyTorch's builds (torch, torchaudio, torchvision) for Python 3.14, on torch 2.14 and 2.15.
# CPU takes 125 (Windows) to 200 (Linux), CUDA 13.0 takes 1900 on Windows and 530 plus the nvidia-* packages on Linux, macOS 140.
PYTORCH_MB = {pip.CPU: 200, pip.CUDA: 2000, pip.DEFAULT: 150}

COMPONENTS: dict[str, Component] = {
    declared.id: declared
    for declared in [
        Component(
            SPEECH,
            "Transcription & alignment (Whisper)",
            "Aligns a book on its audiobook and transcribes audio and videos without subtitles.",
            150,
            "speech",
            pytorch=True,
            requirements="requirements/speech.txt",
            modules=("stable_whisper", "faster_whisper"),
            gpu_only=("triton",),
        ),  # This is openai-whisper's size on Linux x86_64 (1 GB), with its CUDA kernels.
        Component(
            QWEN,
            "Qwen3-ASR",
            "Transcribes the languages it knows, instead of Whisper (optional).",
            600,
            "speech",
            requires=(SPEECH,),
            engines=QWEN,
            modules=("transformers",),
        ),
        Component(
            TAIGI,
            "Taigi speech engines",
            "Qwen3-ASR transcribes Taigi, Meta's MMS reads it and aligns its books.",
            700,
            "speech",
            requires=(SPEECH,),
            engines=TAIGI,
            modules=("transformers",),
        ),
        Component(
            OMNIVOICE,
            "OmniVoice",
            "The local voice of every language (sentences of the cards, books read aloud).",
            5000,
            "speech",
            engines=OMNIVOICE,
        ),
        Component(
            RAPIDOCR,
            "RapidOCR",
            "Light local OCR (ONNX), for Chinese, Japanese, Korean and the Latin alphabet.",
            40,
            "ocr",
            packages=("rapidocr>=3.4.0", "onnxruntime"),
            modules=("rapidocr", "onnxruntime"),
        ),
        Component(
            MEIKIOCR,
            "meikiocr",
            "Light local OCR made for Japanese video games.",
            40,
            "ocr",
            packages=("meikiocr>=0.3.2",),
            modules=("meikiocr",),
        ),
        Component(
            EASYOCR,
            "EasyOCR",
            "Local OCR of last resort, when no lighter engine works on this computer.",
            150,
            "ocr",
            pytorch=True,
            requirements="requirements/easyocr.txt",
            modules=("easyocr",),
        ),
        Component(
            GOOGLE_VISION,
            "Google Cloud Vision",
            "Google's OCR, online, with your own Google Cloud account (a service account key).",
            10,
            "ocr",
            packages=("google-cloud-vision",),
            modules=("google.cloud.vision",),
            online=True,
        ),
        Component(
            AIRPLAY,
            "AirPlay receiver",
            "Mirror an iPhone's or iPad's screen and sound to MiningCat, for the video game source.",
            45,
            "capture",
            requirements="requirements/airplay.txt",
            modules=("av", "zeroconf", "sounddevice"),
        ),
        Component(
            ANDROID,
            "Android mirroring",
            "Mirror an Android phone's or tablet's screen and sound to MiningCat (USB or Wireless debugging), for the "
            "video game source: Google's adb and scrcpy's server.",
            60,
            "capture",
            requirements="requirements/android.txt",
            modules=("av", "sounddevice"),
            tools="miningcat.infrastructure.capture.android.tools",
        ),
    ]
}


def _importable(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except ImportError, ValueError:  # A parent package is missing.
        return False


def _tools(component: Component):
    return importlib.import_module(component.tools)


def installed(component_id: str) -> bool:
    component = COMPONENTS[component_id]
    if component.engines:
        from miningcat.infrastructure.speech import engine_install

        return engine_install.installed(component.engines)
    return all(_importable(module) for module in component.modules) and (
        not component.tools or _tools(component).installed()
    )


def pytorch_installed() -> bool:
    return pip.installed_pytorch_build() is not None


def commands(component_id: str, pytorch_build: str | None = None, dependencies: bool = True) -> list[list[str]]:
    """The commands installing a component: the components it requires and PyTorch first when they're missing (unless
    not `dependencies`: an update installs again only what changed). `pytorch_build`: pip.CPU or pip.CUDA, the best
    this computer takes by default."""
    component = COMPONENTS[component_id]
    result: list[list[str]] = []
    if dependencies:
        for required in component.requires:
            if not installed(required):
                result += commands(required, pytorch_build)
        if component.pytorch and not pytorch_installed():
            result.append(pip.install_pytorch(pytorch_build))
    if component.engines:
        from miningcat.infrastructure.speech import engine_install

        return result + engine_install.commands(component.engines)
    if component.requirements:
        result.append(pip.install("-r", str(PROJECT_ROOT / component.requirements)))
    if component.packages:
        result.append(pip.install(*component.packages))
    if component.no_deps:
        result.append(pip.install("--no-deps", *component.no_deps))
    if (
        component.gpu_only
        and platform.system() == "Linux"
        and (pytorch_build or pip.installed_pytorch_build() or pip.pytorch_builds()[0]) == pip.CPU
    ):
        result.append([PYTHON, "-m", "pip", "uninstall", "-y", *component.gpu_only])
    return result


def install(component_id: str, pytorch_build: str | None = None) -> int:
    """Installs a component, pip's output going to this process's, then its tools. Returns the exit code of the first
    command that fails, else 0 (1 when its tools can't be downloaded)."""
    code = pip.run(commands(component_id, pytorch_build))
    component = COMPONENTS[component_id]
    if code == 0 and component.tools:
        try:
            _tools(component).install(log=print)
        except OSError as exc:
            print(f"Error: {exc}")
            return 1
    return code


def _name(spec: str) -> str:
    """A requirement's package name: "rapidocr>=3.4.0" -> "rapidocr"."""
    match = re.match(r"\s*([A-Za-z0-9._-]+)", spec)
    return match.group(1) if match else ""


def _normalized(name: str) -> str:
    """A package name as pip compares them: "Stable_TS" -> "stable-ts"."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _needed_by_others(names: set[str]) -> set[str]:
    """Those of `names` (normalized) another installed package needs, the extras' needs aside: onnxruntime is also
    pymupdf's, faster-whisper's. The packages of `names` don't count, being uninstalled together."""
    needed = set()
    for distribution in importlib.metadata.distributions():
        if _normalized(distribution.metadata["Name"] or "") in names:
            continue
        for requirement in distribution.requires or []:
            if not re.search(r"extra\s*==", requirement):
                needed.add(_normalized(_name(requirement)))
    return names & needed


def required_by(component_id: str) -> list[str]:
    """The installed components needing this one (Qwen3-ASR needs Whisper's): it can't be uninstalled before them."""
    return [
        component.label
        for component in COMPONENTS.values()
        if component_id in component.requires and component.supported and installed(component.id)
    ]


def uninstall_commands(component_id: str) -> list[list[str]]:
    """pip uninstall of the component's own packages, but those another installed package still needs. PyTorch,
    shared by several, stays; the engines of engine_install.py have no uninstall."""
    component = COMPONENTS[component_id]
    if component.engines:
        return []
    specs = [*component.packages, *component.no_deps]
    if component.requirements:
        specs += [
            line
            for line in (PROJECT_ROOT / component.requirements).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "-"))
        ]
    names = [name for name in map(_name, specs) if name]
    kept = _needed_by_others({_normalized(name) for name in names}) | _of_other_components(component_id)
    names = [name for name in names if _normalized(name) not in kept]
    return [[PYTHON, "-m", "pip", "uninstall", "-y", *names]] if names else []


def _requirements(component: Component) -> set[str]:
    """The normalized names of the packages a component installs itself."""
    specs = [*component.packages, *component.no_deps]
    if component.requirements:
        specs += [
            line
            for line in (PROJECT_ROOT / component.requirements).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "-"))
        ]
    return {_normalized(_name(spec)) for spec in specs if _name(spec)}


def _of_other_components(component_id: str) -> set[str]:
    """The packages another installed component installs too: PyAV is AirPlay's and Android's."""
    return set().union(
        *(
            _requirements(component)
            for component in COMPONENTS.values()
            if component.id != component_id
            and not component.engines
            and component.supported
            and installed(component.id)
        )
    )


def update_tools() -> int:
    """After an update: downloads again the tools of the components installed whose tools changed (a new scrcpy
    server), which would count as not installed else. Returns 1 when a download fails, else 0."""
    code = 0
    for component in COMPONENTS.values():
        if component.tools and component.supported and _tools(component).outdated():
            try:
                _tools(component).install(log=print)
            except OSError as exc:
                print(f"Error: {exc}")
                code = 1
    return code


def can_uninstall(component_id: str) -> bool:
    return bool(uninstall_commands(component_id)) or bool(COMPONENTS[component_id].tools)


def uninstall(component_id: str) -> int:
    """Uninstalls a component's packages (those no other needs) and its tools. Returns pip's exit code."""
    code = pip.run(uninstall_commands(component_id))
    component = COMPONENTS[component_id]
    if code == 0 and component.tools:
        _tools(component).remove()
    return code


def reinstall_commands(changed: set[str], changed_components_file: bool) -> list[list[str]]:
    """After an update: the commands installing again the components already installed whose requirements changed
    (`changed`: the files the update changed; `changed_components_file`: this file's install lines changed). The
    engines of engine_install.py are left to updates.engine_commands."""
    result: list[list[str]] = []
    for component in COMPONENTS.values():
        if component.engines or not component.supported or not installed(component.id):
            continue
        if changed_components_file or (component.requirements and component.requirements in changed):
            result += commands(component.id, dependencies=False)
    return result


def status() -> list[dict]:
    """The components of this computer's system, for Settings › Components."""
    return [
        {
            "id": component.id,
            "label": component.label,
            "description": component.description,
            "group": component.group,
            "online": component.online,
            "size_mb": component.size_mb,
            "pytorch": component.pytorch or any(COMPONENTS[required].pytorch for required in component.requires),
            "requires": list(component.requires),
            "installed": installed(component.id),
        }
        for component in COMPONENTS.values()
        if component.supported
    ]


def pytorch_status() -> dict:
    """PyTorch: its build when installed, the builds this computer takes and their download sizes."""
    builds = pip.pytorch_builds()
    return {
        "installed": pip.installed_pytorch_build(),
        "builds": builds,
        "sizes_mb": {build: PYTORCH_MB[build] for build in builds},
        "nvidia": pip.nvidia_gpu(),
    }
