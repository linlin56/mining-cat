"""FairPlay v3, as AirPlay screen mirroring uses it: the replies of the fp-setup handshake and the decryption of the
session key. From UxPlay (https://github.com/FDH2/UxPlay, GPL-3): lib/fairplay_playfair.c and lib/playfair."""

# The first fp-setup reply, one per mode (the request's byte 14).
_SETUP_REPLIES = (
    bytes.fromhex(
        "46504c59030102000000008202000f9f3f9e0a2521dbdf312ab2bfb29e8d232b6376a8c818701d22ae93d82737feaf9d"
        "b4fdf41c2dba9d1f49caaabf6591ac1f7bc6f7e0663d21afe01565953eab81f418ceed095adb7c3d0e254909a79831d4"
        "9c3982973434facb42c63a1cd911a6fe941a8a6d4a743b46c3a7649e44c78955e49d8155009549c4e2f7a3f6d5ba"
    ),
    bytes.fromhex(
        "46504c5903010200000000820201cf32a25714b2524f8aa0ad7af164e37bcf4424e200047efc0ad67afcd95ded1c2730"
        "bb591b962ed63a9c4ded88ba8fc78de64d91ccfd5c7b56da88e31f5cceafc7431995a01665a54e1939d25b94db64b9e4"
        "5d8d063e1e6af07e9656162b0efa404275ea5a44d9591c7256b9fbe6513898b80227721988571650942ad946688a"
    ),
    bytes.fromhex(
        "46504c5903010200000000820202c169a352eeed35b18cdd9c58d64f16c1519a89eb5317bd0d4336cd68f638ff9d016a"
        "5b52b7fa9216b2b65482c78444118121a2c7fed83db7119e9182aad7d18c7063e2a457555910af9e0efc76347d164043"
        "807f581ee4fbe42ca9dedc1b5eb2a3aa3d2ecd59e7eee70b3629f22afd161d877353ddb99adc8e07006e56f850ce"
    ),
    bytes.fromhex(
        "46504c59030102000000008202039001e1727e0f57f9f5880db104a6257a23f5cfff1abbe1e93045251afb97eb9fc001"
        "1ebe0f3a81df5b691d76acb2f7a5c708e3d328f56bb39dbde5f29c8a17f481487e3ae863c678325422e6f78e166d18aa"
        "7fd636258bce28726f661f738893ce44311e4be6c0535193e5ef72e8686233729c227d820c999445d89246c8c359"
    ),
)
_HANDSHAKE_HEADER = bytes.fromhex("46504c590301040000000014")


class FairPlayError(ValueError):
    pass


def setup_reply(request: bytes) -> bytes:
    """The reply to the first fp-setup request (16 bytes)."""
    if len(request) != 16 or request[4] != 3 or request[14] >= 4:
        raise FairPlayError("Unsupported FairPlay version: only v3 is.")
    return _SETUP_REPLIES[request[14]]


def handshake_reply(request: bytes) -> bytes:
    """The reply to the second fp-setup request (164 bytes, the key message, kept for decrypt())."""
    if len(request) != 164 or request[4] != 3 or request[12] >= 4:
        raise FairPlayError("Invalid FairPlay key message.")
    return _HANDSHAKE_HEADER + request[144:164]


def decrypt(key_message: bytes, ekey: bytes) -> bytes:
    """The session's 16-byte AES key, from the key message of fp-setup and the 72-byte `ekey` of SETUP."""
    from miningcat.infrastructure.capture.airplay.fairplay.playfair import decrypt as playfair_decrypt

    if len(key_message) != 164 or len(ekey) != 72:
        raise FairPlayError("Invalid FairPlay key.")
    return playfair_decrypt(key_message, ekey)
