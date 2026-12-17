"""pip's commands, as `make install` and the installs of the engines run them: one at a time, pip's output going to
this process's."""

import importlib.metadata
import platform
import shutil
import subprocess

from miningcat.config.runtime import PYTHON

# On Linux without an NVIDIA GPU, PyTorch's default build drags several GB of useless CUDA packages (as `make install`).
PYTORCH_CPU_INDEX = "https://download.pytorch.org/whl/cpu"
# This index serves NVIDIA GPUs on Windows and Linux, since PyPI's Windows build is the CPU one.
# PyTorch builds new versions for a few CUDA releases only, and cu128 stopped at 2.11.
# CUDA 13.0 covers Blackwell GPUs (RTX 50) but needs a 580+ driver and a Turing GPU or newer.
# CUDA 12.6 runs the older Maxwell, Pascal and Volta GPUs.
PYTORCH_CUDA_INDEX = "https://download.pytorch.org/whl/cu130"
PYTORCH_OLD_CUDA_INDEX = "https://download.pytorch.org/whl/cu126"
CUDA_13_MIN_DRIVER = 580
CUDA_13_MIN_COMPUTE = (7, 5)
# These are installed together because stable-ts and MMS need torchaudio, and EasyOCR needs torchvision.
# One install keeps their versions in step, since torchvision and torchaudio pin the torch they were built with.
PYTORCH_PACKAGES = ("torch", "torchaudio", "torchvision")
CPU, CUDA, DEFAULT = "cpu", "cuda", "default"


def install(*args: str, python: str = PYTHON) -> list[str]:
    """The command installing packages with pip (`args`: pip install's)."""
    return [str(python), "-m", "pip", "install", *args]


def nvidia_gpu() -> bool:
    """Whether the computer has an NVIDIA GPU (its driver's nvidia-smi is there)."""
    return shutil.which("nvidia-smi") is not None


def cuda_index() -> str:
    """PyTorch's CUDA index for this computer's GPU and driver (nvidia-smi's), CUDA 12.6's when it can't tell."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=driver_version,compute_cap", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
    except OSError, subprocess.SubprocessError:
        return PYTORCH_OLD_CUDA_INDEX
    return (
        PYTORCH_CUDA_INDEX
        if out.strip() and all(_cuda_13(line) for line in out.strip().splitlines())
        else PYTORCH_OLD_CUDA_INDEX
    )


def _cuda_13(line: str) -> bool:
    """Whether a GPU of nvidia-smi's listing ("580.82.07, 8.6") runs CUDA 13."""
    try:
        driver, compute = (part.strip() for part in line.split(","))
        return (
            int(driver.split(".")[0]) >= CUDA_13_MIN_DRIVER
            and tuple(map(int, compute.split("."))) >= CUDA_13_MIN_COMPUTE
        )
    except ValueError:
        return False


def cpu_pytorch() -> bool:
    """Whether PyTorch's CPU build is the one to install: Linux without an NVIDIA GPU."""
    return platform.system() == "Linux" and not nvidia_gpu()


def pytorch_builds() -> list[str]:
    """The PyTorch builds this computer can take, the best first: PyPI's on macOS (Metal), CUDA then CPU with an
    NVIDIA GPU, else CPU."""
    if platform.system() == "Darwin":
        return [DEFAULT]
    return [CUDA, CPU] if nvidia_gpu() else [CPU]


def installed_pytorch_build() -> str | None:
    """The build of the PyTorch installed (from its version's local part: 2.9.0+cpu, 2.9.0+cu128), None without it."""
    try:
        version = importlib.metadata.version("torch")
    except importlib.metadata.PackageNotFoundError:
        return None
    local = version.partition("+")[2]
    return CUDA if local.startswith("cu") else CPU if local == "cpu" else DEFAULT


def install_pytorch(build: str | None = None, python: str = PYTHON) -> list[str]:
    """The command installing PyTorch's packages, in `build` (by default the best this computer takes)."""
    build = build or pytorch_builds()[0]
    if build == DEFAULT:
        return install(*PYTORCH_PACKAGES, python=python)
    index = cuda_index() if build == CUDA else PYTORCH_CPU_INDEX
    return install(*PYTORCH_PACKAGES, "--index-url", index, python=python)


def run(commands: list[list[str]]) -> int:
    """Runs the commands one after the other. Returns the exit code of the first one that fails, else 0."""
    for command in commands:
        returncode = subprocess.run(command, check=False).returncode
        if returncode != 0:
            return returncode
    return 0
