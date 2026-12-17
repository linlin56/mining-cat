"""Transcription with Qwen3-ASR (Alibaba, Apache 2.0), which knows Minnan among its Chinese dialects: it writes Taigi
speech in Chinese characters. It also knows the other languages of the app: it can replace Whisper for them, when it's
installed (`make install-qwen`), with its own model names (qwen3-0.6b, qwen3-1.7b). The audio is cut into utterances by a voice activity detector (Silero, shipped with
faster-whisper), each one transcribed: its subtitles take the utterance's times, shared between its sentences.
It runs with transformers, which has had the model since 5.13 (the qwen-asr package pinned transformers 4.57.6)."""

import importlib.metadata
import importlib.util
import re

from tqdm import tqdm

from miningcat.domain.languages import Language, WordSegmentation
from miningcat.domain.subtitles.segment import Segment
from miningcat.domain.text.sentences import split_sentences
from miningcat.infrastructure.speech.local_models import (
    SAMPLE_RATE,
    SpeechError,
    load_audio,
    local_model,
    require,
    torch_device,
)

# Their transformers checkpoints (the original ones were for qwen-asr).
MODELS = {"qwen3-0.6b": "Qwen/Qwen3-ASR-0.6B-hf", "qwen3-1.7b": "Qwen/Qwen3-ASR-1.7B-hf"}
DEFAULT_MODEL = "qwen3-0.6b"
# The CLI's Whisper sizes, for a language transcribed by Qwen3-ASR: the large ones get the large model.
_FROM_WHISPER_SIZE = {"medium": "qwen3-1.7b", "large": "qwen3-1.7b", "turbo": "qwen3-1.7b"}
# This maps our languages to Qwen3-ASR's, where Minnan is one of its Chinese dialects.
# No context is given, since Qwen3-ASR writes it out as is on music and silences ("臺語（閩南語）。").
# fmt: off
QWEN_LANGUAGES = {
    "zh": "Chinese", "yue": "Cantonese", "nan": "Chinese", "ja": "Japanese", "ko": "Korean", "vi": "Vietnamese",
    "en": "English", "fr": "French", "de": "German", "es": "Spanish", "it": "Italian", "pt": "Portuguese",
    "pl": "Polish", "ru": "Russian", "cs": "Czech", "nl": "Dutch",
}
# fmt: on

MAX_UTTERANCE_SECONDS = 20
# Above this speech probability, the voice activity detector hears speech.
# Its default of 0.5 misses lines shouted or spoken over music (anime, films), while this one still skips songs and silences.
VAD_THRESHOLD = 0.2
BATCH_SIZE = 8
MAX_NEW_TOKENS = 256
# The first transformers with Qwen3-ASR and the security fixes (same as requirements/qwen.txt).
MIN_TRANSFORMERS = (5, 27)


def model_name(name: str | None) -> str:
    """A Qwen3-ASR model for a model name given to the CLI (qwen3-1.7b, or a Whisper size)."""
    name = (name or "").lower()
    return name if name in MODELS else _FROM_WHISPER_SIZE.get(name, DEFAULT_MODEL)


class _Model:
    """Qwen3-ASR's processor and model: transcribe() gives the text of each piece of audio."""

    def __init__(self, processor, model):
        self.processor = processor
        self.model = model

    def transcribe(self, audio: list, language: str | None = None) -> list[str]:
        """The text of each (samples, sample rate) of `audio`, in `language` (one of QWEN_LANGUAGES' names)."""
        import torch

        samples = [samples_item for samples_item, _ in audio]
        inputs = self.processor.apply_transcription_request(
            audio=samples, language=language, processor_kwargs={"sampling_rate": SAMPLE_RATE}
        ).to(self.model.device, self.model.dtype)
        with torch.no_grad():
            output = self.model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False)
        return self.processor.decode(output[:, inputs["input_ids"].shape[1] :], return_format="transcription_only")


def load_model(name: str | None = None) -> _Model:
    transformers = require("transformers", "Transcription with Qwen3-ASR")
    torch = require("torch", "Transcription with Qwen3-ASR")
    if not hasattr(transformers, "Qwen3ASRForConditionalGeneration"):
        raise SpeechError(
            f"Qwen3-ASR needs transformers 5.27 or later (this is {transformers.__version__}): install it again "
            "with `make install-qwen`."
        )
    device = torch_device()
    # NVIDIA GPUs use bfloat16 and others float32, since half precision is slow on CPUs and unreliable on Apple's GPUs.
    dtype = torch.bfloat16 if device == "cuda" else torch.float32
    repo = MODELS[model_name(name)]
    print(f"Loading Qwen3-ASR ({repo}) on {device}...")
    path = local_model(repo)
    processor = transformers.AutoProcessor.from_pretrained(path)
    # The model is loaded on the CPU, then moved, because loading it straight on Apple's GPU crashes transformers 5.27.
    model = transformers.Qwen3ASRForConditionalGeneration.from_pretrained(path, dtype=dtype).to(device).eval()
    return _Model(processor, model)


def utterances(samples, max_seconds: float = MAX_UTTERANCE_SECONDS) -> list[tuple[int, int]]:
    """(start, end) sample positions of the speech of the audio, no longer than max_seconds each."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    options = VadOptions(
        threshold=VAD_THRESHOLD, min_silence_duration_ms=300, max_speech_duration_s=max_seconds, speech_pad_ms=200
    )
    return [
        (chunk["start"], chunk["end"]) for chunk in get_speech_timestamps(samples, options, sampling_rate=SAMPLE_RATE)
    ]


def is_model(name: str | None) -> bool:
    """Whether a model name given to the CLI is Qwen3-ASR's (rather than a Whisper size)."""
    return (name or "").lower() in MODELS


def supports(lang: Language) -> bool:
    return lang.profile.key in QWEN_LANGUAGES


def installed() -> bool:
    """Whether a transformers with Qwen3-ASR is installed (`make install-qwen`), with the speech component it runs with
    (faster-whisper finds the utterances): it's optional, its models and packages are large. The Qwen3 translation
    model brings the same transformers, not the speech component."""
    importlib.invalidate_caches()  # It may have been installed while the server runs.
    if importlib.util.find_spec("transformers") is None or importlib.util.find_spec("faster_whisper") is None:
        return False
    try:
        version = importlib.metadata.version("transformers")
    except importlib.metadata.PackageNotFoundError:
        return False
    return _version_tuple(version) >= MIN_TRANSFORMERS


def _version_tuple(version: str) -> tuple[int, ...]:
    """(5, 27) for "5.27.1": its first two numbers."""
    return tuple(int(number) for number in re.findall(r"\d+", version)[:2])


def max_subtitle_chars(lang: Language) -> int:
    """The length of a subtitle cut from an utterance: a line of characters, or of words separated by spaces."""
    return 80 if lang.profile.word_segmentation is WordSegmentation.SPACES else 30


def _split_times(text: str, start: float, end: float, max_chars: int = 30) -> list[tuple[float, float, str]]:
    """The text of an utterance cut into sentences (the commas of a long one), its time shared between them."""
    pieces = split_sentences(text, max_chars)
    total = sum(len(text_piece) for text_piece in pieces) or 1
    timed, position = [], start
    for piece in pieces:
        length = (end - start) * len(piece) / total
        timed.append((position, position + length, piece))
        position += length
    return timed


def transcribe(model, audio_file, language: str = "nan", progress: bool = True, max_chars: int = 30) -> list:
    """Subtitles of an audio file."""
    samples = load_audio(audio_file)
    spans = utterances(samples)
    if not spans:
        return []
    segments = []
    batches = range(0, len(spans), BATCH_SIZE)
    for first in tqdm(batches, desc="Transcription", unit="batch", disable=not progress):
        batch = spans[first : first + BATCH_SIZE]
        try:
            results = model.transcribe(
                audio=[(samples[batch_start:batch_end], SAMPLE_RATE) for batch_start, batch_end in batch],
                language=QWEN_LANGUAGES.get(language),
            )
        except Exception as exc:  # This covers running out of memory or a model that couldn't be downloaded.
            raise SpeechError(f"Qwen3-ASR couldn't transcribe the audio: {exc}") from exc
        for (batch_start, batch_end), result in zip(batch, results):
            text = (result or "").strip()
            for start, end, piece in (
                _split_times(text, batch_start / SAMPLE_RATE, batch_end / SAMPLE_RATE, max_chars) if text else ()
            ):
                segments.append(Segment(0, round(start, 3), round(end, 3), piece))
    return segments


class Qwen3Asr:
    """Qwen3-ASR, as the converter uses a transcription model (like infrastructure/speech/whisper.py's Whisper)."""

    name = "Qwen3-ASR"

    def __init__(self, model):
        self._model = model

    @classmethod
    def load(cls, model_name: str | None = None) -> Qwen3Asr:
        return cls(load_model(model_name))

    def transcribe(self, audio_file, lang: Language) -> list[Segment]:
        return transcribe(self._model, audio_file, language=lang.profile.key, max_chars=max_subtitle_chars(lang))
