"""The colours of a line of text in a picture, to write another text in its place."""
import numpy as np
from PIL import Image

# The pixels furthest from the background are the inside of the characters: their outline, shadow and smoothed edges aren't.
_TEXT_SHARE = 0.05


def line_colours(image: Image.Image, box: tuple[float, float, float, float]) -> tuple[str, str]:
    """(background, text) colours, as #rrggbb, of the line read in `box` (x, y, width, height in pixels)."""
    x, y, w, h = box
    margin = max(1, round(h * 0.1))
    left, top = max(0, round(x) - margin), max(0, round(y) - margin)
    right, bottom = min(image.width, round(x + w) + margin), min(image.height, round(y + h) + margin)
    if right - left < 2 or bottom - top < 2:
        return "#000000", "#ffffff"
    pixels = np.asarray(image.crop((left, top, right, bottom)).convert("RGB"), dtype=np.int16)
    edge = np.concatenate([pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]])
    background = np.median(edge, axis=0)
    flat = pixels.reshape(-1, 3)
    distance = np.abs(flat - background).sum(axis=1)
    count = max(1, int(len(flat) * _TEXT_SHARE))
    text = np.median(flat[np.argpartition(distance, -count)[-count:]], axis=0)
    # a background as bright as its text (or a box cut too close): readable anyway
    if np.abs(text - background).sum() < 150:
        text = np.zeros(3) if background.mean() > 127 else np.full(3, 255)
    return _hex(background), _hex(text)


def _hex(colour) -> str:
    return "#" + "".join(f"{int(round(float(c))):02x}" for c in colour)
