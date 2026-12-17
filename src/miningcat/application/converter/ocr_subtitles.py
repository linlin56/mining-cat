import shutil
from pathlib import Path

from PIL import Image

from miningcat.application import user_preferences
from miningcat.config.paths import paths
from miningcat.domain.languages import Language
from miningcat.domain.ocr import segment_builder
from miningcat.domain.ocr.frame_similarity import frames_are_similar
from miningcat.domain.ocr.plausibility import is_plausible_text
from miningcat.domain.ocr.regions import region_to_pixels
from miningcat.domain.ocr.sampling import DEFAULT_REGION, OCR_FPS_DEFAULT
from miningcat.domain.subtitles.segment import Segment
from miningcat.infrastructure.media import video_frames
from miningcat.infrastructure.ocr.engine import OcrEngine


def generate_segments(
    video_file: Path,
    language: Language,
    region: tuple[float, float, float, float] | None = None,
    fps: int = OCR_FPS_DEFAULT,
) -> list[Segment]:
    """The subtitles burned into a video: frames of the subtitle area are sampled, read by OCR (a frame like the
    previous one isn't read again), and the readings become segments."""
    region = region or DEFAULT_REGION
    width, height = video_frames.probe_dimensions(video_file)
    region_px = region_to_pixels(region, width, height)

    frames_dir = paths.ocr_frames / video_file.stem
    frame_records: list[tuple[float, str]] = []
    prev_image: Image.Image | None = None
    prev_text = ""

    try:
        # Extract frames cropped to the specified region and sampled at the given FPS, then perform OCR on each frame.
        frame_paths = video_frames.extract_cropped_frames(video_file, frames_dir, region_px, fps=fps)
        engine = OcrEngine(language, preferred=user_preferences.ocr_engine())
        print(f"OCR engine: {engine.engine_name}")
        for frame_index, frame_path in enumerate(frame_paths):
            image = Image.open(frame_path)
            # If the current frame is visually similar to the previous one, reuse the previous OCR result to avoid redundant processing.
            if prev_image is not None and frames_are_similar(image, prev_image):
                text = prev_text
            # Otherwise, perform OCR on the current frame and check if the detected text is plausible for the specified language.
            else:
                text = engine.read_text(frame_path)
                if not is_plausible_text(text, language):
                    text = ""
            frame_records.append((frame_index / fps, text))
            prev_image, prev_text = image, text
            if (frame_index + 1) % 30 == 0 or frame_index == len(frame_paths) - 1:
                print(f"  OCR progress: {frame_index + 1}/{len(frame_paths)} frames")
    finally:
        # Clean up the temporary frames directory after processing to free up disk space.
        shutil.rmtree(frames_dir, ignore_errors=True)
    segments = segment_builder.build_segments(frame_records, frame_duration=1 / fps)
    return segment_builder.merge_near_duplicates(segments)
