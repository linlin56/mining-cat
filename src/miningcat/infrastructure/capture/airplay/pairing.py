"""The receiver's identity, and AirPlay's legacy pairing (pair-setup, pair-verify), which gives each connection a secret
shared with the phone: the key of the mirroring stream is derived from it. As UxPlay's lib/pairing.c does."""

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class PairingError(ValueError):
    pass


@dataclass(frozen=True)
class Identity:
    """Kept in user/airplay.json, so that a phone finds the receiver back as the same device."""

    device_id: str  # It looks like a MAC address.
    pi: str  # It is a UUID.
    private_key: bytes  # It is a raw Ed25519 key.

    @property
    def key(self) -> Ed25519PrivateKey:
        return Ed25519PrivateKey.from_private_bytes(self.private_key)

    @property
    def public_key(self) -> bytes:
        return _raw(self.key.public_key())

    @classmethod
    def load(cls, path: Path) -> Identity:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(data["device_id"], data["pi"], bytes.fromhex(data["private_key"]))
        except OSError, ValueError, KeyError:
            pass
        # A locally administered MAC address (second bit of the first byte), so that it can't be a real one.
        mac = bytes([secrets.randbits(8) & 0xFC | 0x02]) + secrets.token_bytes(5)
        identity = cls(
            ":".join(f"{byte:02X}" for byte in mac), str(uuid.uuid4()), Ed25519PrivateKey.generate().private_bytes_raw()
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {"device_id": identity.device_id, "pi": identity.pi, "private_key": identity.private_key.hex()},
                indent=2,
            ),
            encoding="utf-8",
        )
        return identity


def _raw(key) -> bytes:
    return key.public_bytes(Encoding.Raw, PublicFormat.Raw)


def _verify_cipher(secret: bytes):
    key = hashlib.sha512(b"Pair-Verify-AES-Key" + secret).digest()[:16]
    iv = hashlib.sha512(b"Pair-Verify-AES-IV" + secret).digest()[:16]
    return Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor()


class PairVerify:
    """One connection's pair-verify: two requests, then `secret` is the ECDH secret shared with the phone."""

    def __init__(self, identity: Identity):
        self._identity = identity
        self._ours: X25519PrivateKey | None = None
        self._theirs_x = self._theirs_ed = b""
        self.secret: bytes | None = None
        self.verified = False

    def answer(self, body: bytes) -> bytes:
        if len(body) == 68 and body[0] == 1:
            return self._start(body[4:36], body[36:68])
        if len(body) == 68 and body[0] == 0 and self.secret is not None:
            self._finish(body[4:68])
            return b""
        raise PairingError("Invalid pair-verify request.")

    def _start(self, theirs_x: bytes, theirs_ed: bytes) -> bytes:
        """Their X25519 and Ed25519 keys: our X25519 key, and our signature of both X25519 keys, encrypted."""
        self._ours = X25519PrivateKey.generate()
        ours_x = _raw(self._ours.public_key())
        self._theirs_x, self._theirs_ed = theirs_x, theirs_ed
        self.secret = self._ours.exchange(X25519PublicKey.from_public_bytes(theirs_x))
        signature = self._identity.key.sign(ours_x + theirs_x)
        return ours_x + _verify_cipher(self.secret).update(signature)

    def _finish(self, encrypted_signature: bytes) -> None:
        """Their signature of both X25519 keys, encrypted with the keystream that follows ours."""
        cipher = _verify_cipher(self.secret)
        cipher.update(bytes(64))
        signature = cipher.update(encrypted_signature)
        ours_x = _raw(self._ours.public_key())
        try:
            Ed25519PublicKey.from_public_bytes(self._theirs_ed).verify(signature, self._theirs_x + ours_x)
        except Exception as exc:
            raise PairingError("The phone's pairing signature is invalid.") from exc
        self.verified = True
