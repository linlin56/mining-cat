"""The optional components (infrastructure/system/components.py): their install commands, PyTorch first and once."""

import pytest

from miningcat.infrastructure.speech import engine_install
from miningcat.infrastructure.system import components, pip


@pytest.fixture
def installed(monkeypatch):
    """The components installed, and PyTorch's build (None: not installed)."""
    state = {"components": set(), "pytorch": None}
    monkeypatch.setattr(components, "installed", lambda cid: cid in state["components"])
    monkeypatch.setattr(pip, "installed_pytorch_build", lambda: state["pytorch"])
    monkeypatch.setattr(pip, "pytorch_builds", lambda: [pip.CUDA, pip.CPU])
    monkeypatch.setattr(pip, "cuda_index", lambda: pip.PYTORCH_CUDA_INDEX)
    monkeypatch.setattr(components, "_needed_by_others", lambda names: set())
    return state


def pip_install(*args):
    return [components.PYTHON, "-m", "pip", "install", *args]


def test_pytorch_comes_first_in_the_best_build(installed):
    commands = components.commands(components.SPEECH)
    assert commands[0] == pip.install_pytorch(pip.CUDA)
    assert pip.PYTORCH_CUDA_INDEX in commands[0]
    assert commands[1] == pip_install("-r", str(components.PROJECT_ROOT / "requirements/speech.txt"))
    assert pip.PYTORCH_CPU_INDEX in components.commands(components.SPEECH, pip.CPU)[0]


def test_whisper_drops_tritons_gpu_kernels_with_the_cpu_build(installed, monkeypatch):
    monkeypatch.setattr(components.platform, "system", lambda: "Linux")
    uninstall = [components.PYTHON, "-m", "pip", "uninstall", "-y", "triton"]
    assert components.commands(components.SPEECH, pip.CPU)[-1] == uninstall
    assert uninstall not in components.commands(components.SPEECH, pip.CUDA)
    installed["pytorch"] = pip.CPU
    assert components.commands(components.SPEECH, dependencies=False)[-1] == uninstall  # An update uninstalls it too.


def test_pytorch_isnt_installed_twice(installed):
    installed["pytorch"] = pip.CPU
    assert components.commands(components.EASYOCR) == [
        pip_install("-r", str(components.PROJECT_ROOT / "requirements/easyocr.txt"))
    ]


def test_light_ocr_engines_need_no_pytorch(installed):
    assert components.commands(components.RAPIDOCR) == [pip_install("rapidocr>=3.4.0", "onnxruntime")]


def test_airplay_needs_no_pytorch(installed):
    assert components.commands(components.AIRPLAY) == [
        pip_install("-r", str(components.PROJECT_ROOT / "requirements/airplay.txt"))
    ]


def test_android_needs_no_pytorch_and_downloads_its_tools(installed, monkeypatch):
    assert components.commands(components.ANDROID) == [
        pip_install("-r", str(components.PROJECT_ROOT / "requirements/android.txt"))
    ]
    from miningcat.infrastructure.capture.android import tools

    done = []
    monkeypatch.setattr(pip, "run", lambda commands: done.append("pip") or 0)
    monkeypatch.setattr(tools, "install", lambda log: done.append("tools"))
    assert components.install(components.ANDROID) == 0 and done == ["pip", "tools"]

    def unreachable(log):
        raise tools.ToolsError("dl.google.com can't be reached")

    monkeypatch.setattr(tools, "install", unreachable)
    assert components.install(components.ANDROID) == 1


def test_android_is_installed_with_its_tools(monkeypatch):
    from miningcat.infrastructure.capture.android import tools

    monkeypatch.setattr(components, "_importable", lambda _module: True)
    monkeypatch.setattr(tools, "installed", lambda: False)
    assert not components.installed(components.ANDROID)
    monkeypatch.setattr(tools, "installed", lambda: True)
    assert components.installed(components.ANDROID)


def test_uninstalling_android_keeps_what_airplay_needs_and_removes_its_tools(installed, monkeypatch):
    from miningcat.infrastructure.capture.android import tools

    installed["components"] = {components.AIRPLAY, components.ANDROID}
    assert components.uninstall_commands(components.ANDROID) == []  # PyAV and sounddevice belong to AirPlay too.
    assert components.can_uninstall(components.ANDROID)
    removed = []
    monkeypatch.setattr(pip, "run", lambda commands: 0)
    monkeypatch.setattr(tools, "remove", lambda: removed.append(True))
    assert components.uninstall(components.ANDROID) == 0 and removed == [True]
    installed["components"] = {components.ANDROID}
    assert components.uninstall_commands(components.ANDROID) == [
        [components.PYTHON, "-m", "pip", "uninstall", "-y", "av", "sounddevice"]
    ]


def test_an_update_downloads_the_new_tools(monkeypatch):
    from miningcat.infrastructure.capture.android import tools

    installs = []
    monkeypatch.setattr(tools, "install", lambda log: installs.append(True))
    monkeypatch.setattr(tools, "outdated", lambda: False)
    assert components.update_tools() == 0 and installs == []
    monkeypatch.setattr(tools, "outdated", lambda: True)
    assert components.update_tools() == 0 and installs == [True]

    def unreachable(log):
        raise tools.ToolsError("github.com can't be reached")

    monkeypatch.setattr(tools, "install", unreachable)
    assert components.update_tools() == 1


def test_androids_modules_are_its_requirements():
    requirements = (components.PROJECT_ROOT / "requirements/android.txt").read_text(encoding="utf-8")
    packages = {components._name(line) for line in requirements.splitlines() if line and not line.startswith("#")}
    assert packages == set(components.COMPONENTS[components.ANDROID].modules)


def test_airplays_modules_are_its_requirements():
    """installed() checks the modules the requirements file installs (sounddevice, zeroconf, av for PyAV)."""
    requirements = (components.PROJECT_ROOT / "requirements/airplay.txt").read_text(encoding="utf-8")
    packages = {components._name(line) for line in requirements.splitlines() if line and not line.startswith("#")}
    assert packages == set(components.COMPONENTS[components.AIRPLAY].modules)


def test_taigi_brings_the_speech_component_first(installed):
    commands = components.commands(components.TAIGI)
    assert commands[0] == pip.install_pytorch(pip.CUDA)
    assert commands[-len(engine_install.commands(engine_install.TAIGI)) :] == engine_install.commands(
        engine_install.TAIGI
    )
    installed["components"].add(components.SPEECH)
    installed["pytorch"] = pip.CUDA
    assert components.commands(components.TAIGI) == engine_install.commands(engine_install.TAIGI)


def test_an_update_installs_again_only_what_changed(installed):
    installed["components"] |= {components.SPEECH, components.RAPIDOCR}
    assert components.reinstall_commands({"requirements/base.txt"}, False) == []
    assert components.reinstall_commands({"requirements/speech.txt"}, False) == [
        pip_install("-r", str(components.PROJECT_ROOT / "requirements/speech.txt"))
    ]  # PyTorch is not installed again.
    assert len(components.reinstall_commands(set(), True)) == 2  # The install lines of components.py changed.


def test_uninstall_leaves_pytorch(installed):
    assert components.uninstall_commands(components.RAPIDOCR) == [
        [components.PYTHON, "-m", "pip", "uninstall", "-y", "rapidocr", "onnxruntime"]
    ]
    assert components.uninstall_commands(components.SPEECH)[0][-2:] == ["stable-ts", "faster-whisper"]
    assert components.uninstall_commands(components.TAIGI) == []


def test_uninstall_keeps_what_another_package_needs(installed, monkeypatch):
    monkeypatch.setattr(
        components, "_needed_by_others", lambda names: names & {"onnxruntime"}
    )  # This is what pymupdf needs.
    assert components.uninstall_commands(components.RAPIDOCR) == [
        [components.PYTHON, "-m", "pip", "uninstall", "-y", "rapidocr"]
    ]


class FakeDistribution:
    def __init__(self, name, requires):
        self.metadata, self.requires = {"Name": name}, requires


def test_packages_needed_by_others(monkeypatch):
    monkeypatch.setattr(
        components.importlib.metadata,
        "distributions",
        lambda: [
            FakeDistribution("PyMuPDF", ["onnxruntime"]),
            FakeDistribution("owocr", ['easyocr; extra == "easyocr"']),  # An extra's need doesn't count.
            FakeDistribution("rapidocr", ["shapely"]),  # These are uninstalled together.
        ],
    )
    assert components._needed_by_others({"onnxruntime", "easyocr", "shapely", "rapidocr"}) == {"onnxruntime"}


def test_a_component_another_needs_stays(installed):
    assert components.required_by(components.SPEECH) == []
    installed["components"].add(components.QWEN)
    assert components.required_by(components.SPEECH) == ["Qwen3-ASR"]


def test_cuda_index_from_the_driver_and_the_gpu(monkeypatch):
    def nvidia_smi(output):
        monkeypatch.setattr(pip.subprocess, "run", lambda *args, **kwargs: type("R", (), {"stdout": output})())

    nvidia_smi("580.82.07, 8.6\n")
    assert pip.cuda_index() == pip.PYTORCH_CUDA_INDEX
    nvidia_smi("570.10, 12.0\n")  # This RTX 50 has a driver too old for CUDA 13.
    assert pip.cuda_index() == pip.PYTORCH_OLD_CUDA_INDEX
    nvidia_smi("590.1, 6.1\n")  # CUDA 13 dropped Pascal GPUs (GTX 10).
    assert pip.cuda_index() == pip.PYTORCH_OLD_CUDA_INDEX
    nvidia_smi("garbage")
    assert pip.cuda_index() == pip.PYTORCH_OLD_CUDA_INDEX


def test_pytorch_build_from_its_version(monkeypatch):
    versions = {"torch": "2.9.0+cu128"}
    monkeypatch.setattr(pip.importlib.metadata, "version", lambda name: versions[name])
    assert pip.installed_pytorch_build() == pip.CUDA
    versions["torch"] = "2.9.0+cpu"
    assert pip.installed_pytorch_build() == pip.CPU
    versions["torch"] = "2.9.0"
    assert pip.installed_pytorch_build() == pip.DEFAULT
