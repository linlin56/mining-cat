"""C's 32-bit integer arithmetic (int and unsigned int, as clang does it on arm64 and x86-64), for code ported from C
whose result depends on it: promotions, usual arithmetic conversions, wrapping, truncating division, arithmetic right
shift of negative ints, and narrowing to unsigned char on assignment."""

_MASK = 0xFFFFFFFF


class CInt:
    """A C int (`unsigned` False) or unsigned int (`unsigned` True). Python ints never mix in: literals are wrapped
    with lit()."""

    __slots__ = ("unsigned", "value")

    def __init__(self, value: int, unsigned: bool):
        value &= _MASK
        if not unsigned and value >= 0x80000000:
            value -= 0x100000000
        self.value = value
        self.unsigned = unsigned

    def __repr__(self):
        return f"CInt({self.value}, {'unsigned' if self.unsigned else 'int'})"

    def __index__(self):
        if self.value < 0:
            raise IndexError(f"negative index {self.value}")
        return self.value

    # The usual arithmetic conversions make unsigned win, and the values are then taken modulo 2**32.
    def _pair(self, other):
        unsigned = self.unsigned or other.unsigned
        if unsigned:
            return self.value & _MASK, other.value & _MASK, True
        return self.value, other.value, False

    def __add__(self, other):
        left, right, is_unsigned = self._pair(other)
        return CInt(left + right, is_unsigned)

    def __sub__(self, other):
        left, right, is_unsigned = self._pair(other)
        return CInt(left - right, is_unsigned)

    def __mul__(self, other):
        left, right, is_unsigned = self._pair(other)
        return CInt(left * right, is_unsigned)

    def __truediv__(self, other):
        left, right, is_unsigned = self._pair(other)
        quotient = abs(left) // abs(right)
        return CInt(quotient if (left >= 0) == (right >= 0) else -quotient, is_unsigned)

    def __mod__(self, other):
        left, right, is_unsigned = self._pair(other)
        quotient = abs(left) // abs(right)
        quotient = quotient if (left >= 0) == (right >= 0) else -quotient
        return CInt(left - right * quotient, is_unsigned)

    def __and__(self, other):
        left, right, is_unsigned = self._pair(other)
        return CInt(left & right, is_unsigned)

    def __or__(self, other):
        left, right, is_unsigned = self._pair(other)
        return CInt(left | right, is_unsigned)

    def __xor__(self, other):
        left, right, is_unsigned = self._pair(other)
        return CInt(left ^ right, is_unsigned)

    # A shift result has the type of the promoted left operand.
    def __lshift__(self, other):
        return CInt(self.value << other.value, self.unsigned)

    def __rshift__(self, other):
        return CInt(self.value >> other.value, self.unsigned)  # Clang shifts a negative int arithmetically.

    def __invert__(self):
        return CInt(~self.value, self.unsigned)

    def __neg__(self):
        return CInt(-self.value, self.unsigned)


def lit(value: int) -> CInt:
    """A C integer literal: int when it fits, else unsigned int (hex literals; there are no larger decimal ones)."""
    return CInt(value, value > 0x7FFFFFFF)


def unsigned(value: CInt) -> CInt:
    """Assigned to an unsigned int variable."""
    return CInt(value.value, True)


class Bytes:
    """An unsigned char array: read as promoted ints, written narrowed to unsigned char."""

    __slots__ = ("data",)

    def __init__(self, data):
        self.data = bytearray(data)

    def __getitem__(self, index) -> CInt:
        return CInt(self.data[index.__index__()], False)

    def __setitem__(self, index, value: CInt) -> None:
        self.data[index.__index__()] = value.value & 0xFF


# These are the rotations of UxPlay's sap_hash.c and hand_garble.c, whose uint8_t parameter narrows the input to a byte.
# Their return type sets the result's type, either unsigned char promoted to int or uint32_t.


def rol8(value: CInt, count: CInt) -> CInt:
    byte, shift = value.value & 0xFF, count.value
    return CInt((((byte << shift) & 0xFF) | (byte >> (8 - shift))) & 0xFF, False)


def rol8x(value: CInt, count: CInt) -> CInt:
    byte, shift = value.value & 0xFF, count.value
    return CInt((byte << shift) | (byte >> (8 - shift)), True)


def weird_ror8(value: CInt, count: CInt) -> CInt:
    byte, shift = value.value & 0xFF, count.value
    if shift == 0:
        return CInt(0, True)
    return CInt(((byte >> shift) & 0xFF) | (byte << (8 - shift)), True)


def weird_rol8(value: CInt, count: CInt) -> CInt:
    byte, shift = value.value & 0xFF, count.value
    if shift == 0:
        return CInt(0, True)
    return CInt(((byte << shift) & 0xFF) | (byte >> (8 - shift)), True)


def weird_rol32(value: CInt, count: CInt) -> CInt:
    byte, shift = value.value & 0xFF, count.value
    if shift == 0:
        return CInt(0, True)
    return CInt((byte << shift) ^ (byte >> (8 - shift)), True)
