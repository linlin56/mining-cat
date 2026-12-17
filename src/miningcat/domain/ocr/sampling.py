"""How a video is sampled for the OCR of its subtitles."""

# The bottom third of the frame gives less OCR noise from the picture than the bottom half does.
DEFAULT_REGION: tuple[float, float, float, float] = (0.0, 2 / 3, 1.0, 1 / 3)

# These bound the OCR sampling rate chosen with the GUI slider or the --ocr-fps flag.
OCR_FPS_MIN = 2
OCR_FPS_MAX = 12
OCR_FPS_DEFAULT = 4
