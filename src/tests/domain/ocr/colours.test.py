from PIL import Image, ImageDraw

from miningcat.domain.ocr.colours import line_colours


def test_background_and_text_colours():
    image = Image.new("RGB", (200, 60), (20, 30, 60))
    draw = ImageDraw.Draw(image)
    for column in range(20, 180, 20):
        draw.rectangle((column, 15, column + 8, 44), fill=(250, 240, 200))
    assert line_colours(image, (15, 10, 170, 40)) == ("#141e3c", "#faf0c8")


def test_text_stays_readable_when_its_colour_is_not_found():
    assert line_colours(Image.new("RGB", (100, 40), "white"), (0, 0, 100, 40)) == ("#ffffff", "#000000")
    assert line_colours(Image.new("RGB", (100, 40), "black"), (200, 200, 10, 10)) == ("#000000", "#ffffff")
