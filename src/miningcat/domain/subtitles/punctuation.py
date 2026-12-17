"""Punctuation that Whisper misplaces at the boundaries of the segments, and text prepared for an alignment."""

import re

from miningcat.domain.languages import Language
from miningcat.domain.subtitles.segment import Segment


# Whisper puts some closing punctuation at the start of the next segment, where it belongs to the previous one.
def fix_leading_punct(segs: list[Segment], lang: Language = Language.MANDARIN_TW) -> list[Segment]:
    closing_punct = lang.profile.closing_punct
    result: list[Segment] = []
    for seg in segs:
        text = seg.text
        leading_length = 0
        while leading_length < len(text) and text[leading_length] in closing_punct:
            leading_length += 1
        leading = text[:leading_length]
        remainder = text[leading_length:].lstrip()

        if leading and result:
            prev = result[-1]
            result[-1] = Segment(prev.index, prev.start, prev.end, prev.text + leading)
            if remainder:
                result.append(Segment(seg.index, seg.start, seg.end, remainder))
        else:
            result.append(seg)

    return result


# Whisper may align an opening ¿ or ¡ to the end of the previous segment instead of the start of its question or exclamation.
def fix_trailing_opening_punct(segs: list[Segment], lang: Language = Language.MANDARIN_TW) -> list[Segment]:
    opening_punct = lang.profile.opening_punct
    if not opening_punct:
        return segs
    result: list[Segment] = list(segs)
    for index in range(len(result) - 1):
        text = result[index].text
        body_end = len(text)
        while body_end > 0 and text[body_end - 1] in opening_punct:
            body_end -= 1
        trailing = text[body_end:]
        if not trailing:
            continue
        body = text[:body_end].rstrip()
        next_seg = result[index + 1]
        current = result[index]
        result[index] = Segment(current.index, current.start, current.end, body) if body else current
        result[index + 1] = Segment(next_seg.index, next_seg.start, next_seg.end, trailing + next_seg.text)
        if not body:
            result[index] = None  # type: ignore[assignment]
    return [segment for segment in result if segment is not None]


# Stable-whisper silently drops opening punctuation like ¿, ¡ or « from aligned segments, so it is taken back from the reference text.
def restore_opening_punct(segs: list[Segment], reference: str, lang: Language) -> list[Segment]:
    opening_punct = lang.profile.opening_punct
    if not opening_punct:
        return segs
    result = []
    ref_pos = 0
    for seg in segs:
        text = seg.text.lstrip()
        if not text or text[0] in opening_punct:
            result.append(Segment(seg.index, seg.start, seg.end, text))
            ref_pos = max(ref_pos, reference.find(text[:12], ref_pos) + 1) if text else ref_pos
            continue
        key = text[:12]
        idx = reference.find(key, ref_pos)
        if idx == -1:
            idx = reference.find(key)
        if idx > 0:
            pre = idx - 1
            while pre >= 0 and reference[pre] in " \t\n\r":
                pre -= 1
            if pre >= 0 and reference[pre] in opening_punct:
                text = reference[pre] + text
        if idx != -1:
            ref_pos = idx + len(text)
        result.append(Segment(seg.index, seg.start, seg.end, text))
    return result


# The alignment needs the text of a chapter without vocabulary annotations or empty lines.
def prepare_text(raw: str, lang: Language = Language.MANDARIN_TW) -> str:
    text = re.sub(lang.profile.vocab_annotation_pattern, "", raw)
    lines = [line for line in text.splitlines() if line.strip()]
    return "\n".join(lines).strip()
