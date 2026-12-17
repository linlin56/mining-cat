"""Whether two frames (or crops of the subtitle area) show the same thing."""

from PIL import Image, ImageChops, ImageStat

MAX_PIXEL_DIFF_RATIO = 0.02

# A pixel that changed by more than this, out of 255, changed for real and not from compression noise.
STRONG_PIXEL_DIFF = 64

# A subtitle appearing on a plain background barely moves the mean difference, so this share of strongly changed pixels is enough.
MAX_STRONG_DIFF_RATIO = 0.005

# Thumbnails this large keep subtitle text distinguishable, so that a real change is not taken for the same frame.
_DIFF_MAX_DIM = 256


def _downscale_for_diff(image: Image.Image) -> Image.Image:
    width, height = image.size
    scale = _DIFF_MAX_DIM / max(width, height)
    if scale < 1:
        image = image.resize((max(1, round(width * scale)), max(1, round(height * scale))))
    return image.convert("L")


# Lossy compression changes the bytes of identical frames, so grayscale thumbnails are compared with a threshold.
def frames_are_similar(first: Image.Image, second: Image.Image, threshold: float = MAX_PIXEL_DIFF_RATIO) -> bool:
    first_small = _downscale_for_diff(first)
    second_small = _downscale_for_diff(second)
    diff = ImageChops.difference(first_small, second_small)
    mean_diff = ImageStat.Stat(diff).mean[0]
    if mean_diff / 255 > threshold:
        return False
    strong = sum(diff.histogram()[STRONG_PIXEL_DIFF + 1 :])
    return strong / (diff.width * diff.height) <= MAX_STRONG_DIFF_RATIO
