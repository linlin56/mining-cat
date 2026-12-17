"""Frames of a video, extracted with ffmpeg: previews of the subtitle area, and the frames read by OCR."""

from pathlib import Path

import ffmpeg

from miningcat.domain.ocr.sampling import OCR_FPS_DEFAULT


def probe_dimensions(video_file: Path) -> tuple[int, int]:
    probe = ffmpeg.probe(str(video_file))
    stream = next(probed_stream for probed_stream in probe["streams"] if probed_stream["codec_type"] == "video")
    return int(stream["width"]), int(stream["height"])


def probe_duration(video_file: Path) -> float:
    probe = ffmpeg.probe(str(video_file))
    return float(probe["format"]["duration"])


# This grabs one frame at a fraction of the video's duration, for the region-selection preview.
def grab_sample_frame(video_file: Path, output_path: Path, at_fraction: float = 0.25) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = probe_duration(video_file) * at_fraction
    (ffmpeg.input(str(video_file), ss=timestamp).output(str(output_path), vframes=1).overwrite_output().run(quiet=True))
    return output_path


# Spread across the middle of the video (avoiding the very start/end, which are more likely to be black frames, logos, or credits without any dialogue).
DEFAULT_PREVIEW_FRACTIONS: tuple[float, ...] = tuple(number / 11 for number in range(1, 11))


# This grabs several preview frames for a small carousel in the GUI's region-selection dialog.
# A single frame might land on a moment with no dialogue on screen.
def grab_sample_frames(
    video_file: Path,
    output_dir: Path,
    fractions: tuple[float, ...] = DEFAULT_PREVIEW_FRACTIONS,
) -> list[Path]:
    return [
        grab_sample_frame(video_file, output_dir / f"preview_{index:02d}.jpg", at_fraction=fraction)
        for index, fraction in enumerate(fractions)
    ]


# This extracts frames already cropped to `region_px` at `fps` frames per second, so Python never crops full frames.
# It returns paths sorted by frame index, where frame N (0-indexed) is at N / fps seconds.
def extract_cropped_frames(
    video_file: Path,
    output_dir: Path,
    region_px: tuple[int, int, int, int],
    fps: int = OCR_FPS_DEFAULT,
) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    left, top, crop_width, crop_height = region_px
    (
        ffmpeg.input(str(video_file))
        .filter("fps", fps=fps)
        .filter("crop", crop_width, crop_height, left, top)
        .output(str(output_dir / "frame_%06d.jpg"), start_number=0, **{"q:v": 2})
        .overwrite_output()
        .run(quiet=True)
    )
    return sorted(output_dir.glob("frame_*.jpg"))
