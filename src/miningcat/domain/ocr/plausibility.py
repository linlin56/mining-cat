from miningcat.domain.languages import Language


# Frames without a real subtitle still give some OCR text, and text without a single character of the language's script is a cheap way to reject it.
def is_plausible_text(text: str, language: Language) -> bool:
    if not text:
        return False
    return bool(language.profile.ocr_script.search(text))
