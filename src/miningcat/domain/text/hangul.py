HANGUL_OFFSET = 0xAC00

CHO = ["ㄱ", "ㄲ", "ㄴ", "ㄷ", "ㄸ", "ㄹ", "ㅁ", "ㅂ", "ㅃ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅉ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
# Complex vowels and final consonants are split too, as in ㅘ -> ㅗㅏ and ㄳ -> ㄱㅅ.
# fmt: off
JUNG = ["ㅏ", "ㅐ", "ㅑ", "ㅒ", "ㅓ", "ㅔ", "ㅕ", "ㅖ", "ㅗ", "ㅗㅏ", "ㅗㅐ", "ㅗㅣ", "ㅛ", "ㅜ", "ㅜㅓ", "ㅜㅔ", "ㅜㅣ",
        "ㅠ", "ㅡ", "ㅡㅣ", "ㅣ"]
# fmt: on
# fmt: off
JONG = ["", "ㄱ", "ㄲ", "ㄱㅅ", "ㄴ", "ㄴㅈ", "ㄴㅎ", "ㄷ", "ㄹ", "ㄹㄱ", "ㄹㅁ", "ㄹㅂ", "ㄹㅅ", "ㄹㅌ", "ㄹㅍ", "ㄹㅎ", "ㅁ",
        "ㅂ", "ㅂㅅ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
# fmt: on

CONSONANTS = "ㄱㄲㄳㄴㄵㄶㄷㄸㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅃㅄㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
COMPLETE_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
COMPLETE_JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
COMPLETE_JONG = ["", *"ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"]

COMPLEX_CONSONANTS = {
    ("ㄱ", "ㅅ"): "ㄳ",
    ("ㄴ", "ㅈ"): "ㄵ",
    ("ㄴ", "ㅎ"): "ㄶ",
    ("ㄹ", "ㄱ"): "ㄺ",
    ("ㄹ", "ㅁ"): "ㄻ",
    ("ㄹ", "ㅂ"): "ㄼ",
    ("ㄹ", "ㅅ"): "ㄽ",
    ("ㄹ", "ㅌ"): "ㄾ",
    ("ㄹ", "ㅍ"): "ㄿ",
    ("ㄹ", "ㅎ"): "ㅀ",
    ("ㅂ", "ㅅ"): "ㅄ",
}
COMPLEX_VOWELS = {
    ("ㅗ", "ㅏ"): "ㅘ",
    ("ㅗ", "ㅐ"): "ㅙ",
    ("ㅗ", "ㅣ"): "ㅚ",
    ("ㅜ", "ㅓ"): "ㅝ",
    ("ㅜ", "ㅔ"): "ㅞ",
    ("ㅜ", "ㅣ"): "ㅟ",
    ("ㅡ", "ㅣ"): "ㅢ",
}

_CHO_INDEX = {jamo: index for index, jamo in enumerate(COMPLETE_CHO)}
_JUNG_INDEX = {jamo: index for index, jamo in enumerate(COMPLETE_JUNG)}
_JONG_INDEX = {jamo: index for index, jamo in enumerate(COMPLETE_JONG) if jamo}
_JONG_INDEX[""] = 0


def _is_hangul(character: str) -> bool:
    return 0xAC00 <= ord(character) <= 0xD7A3


def _is_cho(character: str) -> bool:
    return character in _CHO_INDEX


def _is_jung(character: str) -> bool:
    return character in _JUNG_INDEX


def _is_jong(character: str) -> bool:
    return character in _JONG_INDEX and character != ""


def disassemble(text: str) -> str:
    """한 -> ㅎㅏㄴ, 와 -> ㅇㅗㅏ, 값 -> ㄱㅏㅂㅅ. Other characters are kept as they are."""
    out = []
    for character in text:
        if _is_hangul(character):
            code = ord(character) - HANGUL_OFFSET
            jong = code % 28
            jung = (code - jong) // 28 % 21
            cho = (code - jong) // 28 // 21
            out.append(CHO[cho] + JUNG[jung] + JONG[jong])
        elif character in CONSONANTS:
            out.append(CHO[_CHO_INDEX[character]] if _is_cho(character) else JONG[_JONG_INDEX[character]])
        elif _is_jung(character):
            out.append(JUNG[_JUNG_INDEX[character]])
        else:
            out.append(character)
    return "".join(out)


def _syllable(cho: str, jung: str, jong: str = "") -> str:
    return chr((_CHO_INDEX[cho] * 21 + _JUNG_INDEX[jung]) * 28 + _JONG_INDEX[jong] + HANGUL_OFFSET)


def assemble(text: str) -> str:
    """ㅎㅏㄴㄱㅡㄹ -> 한글: the reverse of disassemble(), with Hangul.js's state machine."""
    array = list(disassemble(text))
    result: list[str] = []
    state = {"complete": -1, "jong_joined": False}

    # Each call greedily builds one character from array[complete + 1 .. index].
    def make(index: int) -> None:
        state["jong_joined"] = False
        start = state["complete"] + 1
        if start > index:
            return
        cho = jung = jong = None
        hangul = ""
        step = 1
        while True:
            jamo = array[state["complete"] + step]
            if step == 1:
                if _is_jung(jamo):
                    next_jamo = array[start + 1] if start + 1 <= index else None
                    if next_jamo is not None and _is_jung(next_jamo):
                        result.append(COMPLEX_VOWELS.get((jamo, next_jamo), jamo + next_jamo))
                    else:
                        result.append(jamo)
                    state["complete"] = index
                    return
                if not _is_cho(jamo):
                    result.append(jamo)
                    state["complete"] = index
                    return
                cho = jamo
                hangul = jamo
            elif step == 2:
                if _is_cho(jamo):
                    result.append(COMPLEX_CONSONANTS.get((cho, jamo), cho + jamo))
                    state["complete"] = index
                    return
                jung = jamo
                hangul = _syllable(cho, jung)
            elif step == 3:
                if (jung, jamo) in COMPLEX_VOWELS:
                    jung = COMPLEX_VOWELS[(jung, jamo)]
                else:
                    jong = jamo
                hangul = _syllable(cho, jung, jong or "")
            elif step == 4:
                jong = COMPLEX_CONSONANTS.get((jong, jamo), jamo) if jong else jamo
                hangul = _syllable(cho, jung, jong)
            elif step == 5:
                jong = COMPLEX_CONSONANTS.get((jong, jamo), jong)
                hangul = _syllable(cho, jung, jong)
            if state["complete"] + step >= index:
                result.append(hangul)
                state["complete"] = index
                return
            step += 1

    stage = 0
    previous = None
    position = 0
    for position, jamo in enumerate(array):
        if not _is_cho(jamo) and not _is_jung(jamo) and not _is_jong(jamo):
            make(position - 1)
            make(position)
            stage = 0
            continue
        if stage == 0:
            if _is_cho(jamo):
                stage = 1
            elif _is_jung(jamo):
                stage = 4
        elif stage == 1:
            if _is_jung(jamo):
                stage = 2
            elif (previous, jamo) in COMPLEX_CONSONANTS:
                stage = 5
            else:
                make(position - 1)
        elif stage == 2:
            if _is_jong(jamo):
                stage = 3
            elif _is_jung(jamo):
                if (previous, jamo) not in COMPLEX_VOWELS:
                    make(position - 1)
                    stage = 4
            else:
                make(position - 1)
                stage = 1
        elif stage == 3:
            if _is_jong(jamo):
                if not state["jong_joined"] and (previous, jamo) in COMPLEX_CONSONANTS:
                    state["jong_joined"] = True
                else:
                    make(position - 1)
                    stage = 1
            elif _is_cho(jamo):
                make(position - 1)
                stage = 1
            elif _is_jung(jamo):
                make(position - 2)
                stage = 2
        elif stage == 4:
            if _is_jung(jamo):
                if (previous, jamo) in COMPLEX_VOWELS:
                    make(position)
                    stage = 0
                else:
                    make(position - 1)
            else:
                make(position - 1)
                stage = 1
        elif stage == 5:
            if _is_jung(jamo):
                make(position - 2)
                stage = 2
            else:
                make(position - 1)
                stage = 1
        previous = jamo
    make(len(array) - 1)
    return "".join(result)
