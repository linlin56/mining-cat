"""The colours of a line of text in a picture, to write another text in its place."""

import numpy as np
from PIL import Image

# The pixels furthest from the background are the inside of the characters: their outline, shadow and smoothed edges aren't.
_TEXT_SHARE = 0.05


def line_colours(image: Image.Image, box: tuple[float, float, float, float]) -> tuple[str, str]:
    """(background, text) colours, as #rrggbb, of the line read in `box` (x, y, width, height in pixels)."""
    box_left, box_top, box_width, box_height = box
    margin = max(1, round(box_height * 0.1))
    left, top = max(0, round(box_left) - margin), max(0, round(box_top) - margin)
    right = min(image.width, round(box_left + box_width) + margin)
    bottom = min(image.height, round(box_top + box_height) + margin)
    if right - left < 2 or bottom - top < 2:
        return "#000000", "#ffffff"
    pixels = np.asarray(image.crop((left, top, right, bottom)).convert("RGB"), dtype=np.int16)
    edge = np.concatenate([pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]])
    background = np.median(edge, axis=0)
    flat = pixels.reshape(-1, 3)
    distance = np.abs(flat - background).sum(axis=1)
    count = max(1, int(len(flat) * _TEXT_SHARE))
    text = np.median(flat[np.argpartition(distance, -count)[-count:]], axis=0)
    # A text as bright as its background, or a box cut too close, still gets a colour that can be read.
    if np.abs(text - background).sum() < 150:
        text = np.zeros(3) if background.mean() > 127 else np.full(3, 255)
    return _hex(background), _hex(text)


def _hex(colour) -> str:
    return "#" + "".join(f"{round(float(channel)):02x}" for channel in colour)
