"""The packages of the local speech engines, installed with `make install-qwen` / `make install-taigi` /
`make install-omnivoice` or by the converter, which offers it when a language needs them. Qwen3-ASR is optional for
the languages Whisper knows; Taigi needs it (its transcriber) and Meta's MMS (its voice and aligner). OmniVoice, the
local voice of every language, gets its own environment (.venv-omnivoice, see omnivoice_tts.py).

Qwen3-ASR and Taigi's run with the PyTorch and faster-whisper of the speech component: install them with
components.install (which installs it first), not with commands() alone."""

import importlib.util

from miningcat.config.paths import PROJECT_ROOT
from miningcat.config.runtime import PYTHON
from miningcat.infrastructure.speech import omnivoice_tts, qwen3_asr
from miningcat.infrastructure.system import pip

QWEN, TAIGI, OMNIVOICE = "qwen", "taigi", "omnivoice"
# Qwen3-ASR ran with this package, which pinned transformers 4.57.6, before transformers supported it.
# Its install removes it once the new transformers is in, as the Makefile does, so a failed install still finds it and updates retry.
LEGACY_QWEN_ASR = "qwen-asr"
# Installed apart, with --no-deps: it pins packages only its demo and its training use (gradio, tensorboardX...).
OMNIVOICE_REQUIREMENT = "omnivoice==0.2.1"
# Downloaded by the install (2.4 GB), not by the first sentence read, which would wait minutes with no word of it.
OMNIVOICE_MODEL = "k2-fsa/OmniVoice"  # This is the same as omnivoice_worker.MODEL.


def _omnivoice_commands() -> list[list[str]]:
    """.venv-omnivoice, then PyTorch, OmniVoice's packages, OmniVoice and its model in it."""
    python = str(omnivoice_tts.PYTHON)
    pytorch = pip.install("torch", "torchaudio", python=python)
    if pip.cpu_pytorch():
        pytorch += ["--index-url", pip.PYTORCH_CPU_INDEX]
    return [
        [PYTHON, "-m", "venv", str(omnivoice_tts.VENV)],
        pytorch,
        pip.install("-r", str(PROJECT_ROOT / "requirements/omnivoice.txt"), python=python),
        pip.install("--no-deps", OMNIVOICE_REQUIREMENT, python=python),
        [
            str(omnivoice_tts.PYTHON),
            "-c",
            f"from huggingface_hub import snapshot_download; snapshot_download({OMNIVOICE_MODEL!r})",
        ],
    ]


def commands(engines: str) -> list[list[str]]:
    """The commands installing `engines` (QWEN, TAIGI or OMNIVOICE): Taigi's start with Qwen3-ASR's."""
    if engines == OMNIVOICE:
        return _omnivoice_commands()
    qwen = [pip.install("-r", str(PROJECT_ROOT / "requirements/qwen.txt"))]
    if legacy_qwen_asr():
        qwen.append([PYTHON, "-m", "pip", "uninstall", "-y", LEGACY_QWEN_ASR])
    if engines == QWEN:
        return qwen
    if engines == TAIGI:
        return qwen + [pip.install("-r", str(PROJECT_ROOT / "requirements/taigi.txt"))]
    raise ValueError(f"Unknown engines: {engines!r}")


def installed(engines: str) -> bool:
    """Whether `engines` are installed: Qwen3-ASR, and for Taigi the transformers MMS's voice runs with; OmniVoice in
    its environment."""
    if engines == OMNIVOICE:
        return omnivoice_tts.installed()
    return qwen3_asr.installed() and (engines == QWEN or importlib.util.find_spec("transformers") is not None)


def legacy_qwen_asr() -> bool:
    """Whether Qwen3-ASR is still installed with qwen-asr (and transformers 4.57.6): updates install it again."""
    return importlib.util.find_spec("qwen_asr") is not None


def install(engines: str) -> int:
    """Installs the packages, pip's output going to this process's. Returns the exit code of the first command that
    fails, else 0."""
    return pip.run(commands(engines))
