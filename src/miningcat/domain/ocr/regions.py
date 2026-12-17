"""Areas of a frame, as (x, y, width, height) fractions: they survive resizes and Retina scaling."""

Region = tuple[float, float, float, float]

# This region covers the whole frame.
FULL_REGION: Region = (0.0, 0.0, 1.0, 1.0)


# The pixel box is clamped so that the crop never runs past the edges of the frame.
def region_to_pixels(
    region: tuple[float, float, float, float],
    width: int,
    height: int,
) -> tuple[int, int, int, int]:
    x_fraction, y_fraction, width_fraction, height_fraction = region
    left = max(0, min(round(x_fraction * width), width))
    top = max(0, min(round(y_fraction * height), height))
    box_width = max(1, min(round(width_fraction * width), width - left))
    box_height = max(1, min(round(height_fraction * height), height - top))
    return left, top, box_width, box_height


def valid_region(value) -> Region:
    """A region of the frame as (x, y, width, height) fractions between 0 and 1. Raises ValueError otherwise."""
    region = tuple(float(coordinate) for coordinate in value)
    if (
        len(region) != 4
        or not all(0.0 <= coordinate <= 1.0 for coordinate in region)
        or region[2] <= 0
        or region[3] <= 0
    ):
        raise ValueError(f"invalid region: {value!r}")
    return region
