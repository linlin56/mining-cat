_DECODE_CANDIDATES = ("big5", "gb18030", "shift_jis", "euc-kr", "cp1252")


def decode_text(data: bytes) -> str:
    """The text of a file in UTF-8 (with or without BOM), UTF-16, or a legacy CJK or Western encoding."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    # Several legacy encodings accept the same bytes, so the strict decoding with the most ordinary text wins.
    best, best_score = None, -1.0
    for encoding in _DECODE_CANDIDATES:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        sample = text[:20_000]
        ordinary = sum(
            1
            for character in sample
            if character.isascii()
            or "一" <= character <= "鿿"
            or "぀" <= character <= "ヿ"
            or "가" <= character <= "힯"
            or "　" <= character <= "〿"
            or "＀" <= character <= "￯"
        )
        score = ordinary / max(1, len(sample))
        if score > best_score:
            best, best_score = text, score
    return best if best is not None else data.decode("utf-8", errors="replace")
