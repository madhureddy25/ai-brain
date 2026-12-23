"""The security chip (TPM) of a Windows computer: a key that is made inside the chip and can never leave it.

What it is for: "aibrain code prove" gives somebody outside a signed statement: which code, which rules and which log this
brain has. Without the chip, the key for that is a file, and whoever copies the file can sign from another computer. With
the chip, only this computer can sign.

What it does not do: it does not prove that the computer is free of attackers. Someone with administrator rights could ask
the chip to sign a false statement. It only proves which computer signed.

Uses Windows' own functions (ncrypt.dll) and the "Microsoft Platform Crypto Provider", which is the chip. Written against
their documentation and tested with a stand-in; it has never been run with a real chip by the maker.
"""
from __future__ import annotations

import ctypes
import hashlib

from .util import IS_WIN, Refused, sha

PROVIDER, KIND, BLOB = "Microsoft Platform Crypto Provider", "ECDSA_P256", "ECCPUBLICBLOB"
NOT_THERE = 0x80090016                              # NTE_BAD_KEYSET
NAME = "aibrain-statement"
MAGIC = b"ECS1"                                     # how Windows marks a public key for ECDSA P-256


def _library():
    if not IS_WIN:
        raise Refused("The security chip can only be used on Windows so far.")
    n = ctypes.WinDLL("ncrypt")                                                                # type: ignore[attr-defined,unused-ignore]
    handle, text, number, out = ctypes.c_size_t, ctypes.c_wchar_p, ctypes.c_uint32, ctypes.POINTER
    for name, args in {"NCryptOpenStorageProvider": [out(handle), text, number], "NCryptOpenKey": [handle, out(handle), text, number, number],
                       "NCryptCreatePersistedKey": [handle, out(handle), text, text, number, number], "NCryptFinalizeKey": [handle, number],
                       "NCryptExportKey": [handle, handle, text, ctypes.c_void_p, ctypes.c_char_p, number, out(number), number],
                       "NCryptSignHash": [handle, ctypes.c_void_p, ctypes.c_char_p, number, ctypes.c_char_p, number, out(number), number],
                       "NCryptDeleteKey": [handle, number], "NCryptFreeObject": [handle]}.items():
        f = getattr(n, name)
        f.argtypes, f.restype = args, ctypes.c_int32
    return n


class Chip:
    """One key in the chip, found by its name. Use it with "with"."""

    def __init__(self, name: str = NAME, make: bool = True) -> None:
        self._n, self._handles = _library(), []
        provider, key = ctypes.c_size_t(), ctypes.c_size_t()
        try:
            self._ok(self._n.NCryptOpenStorageProvider(ctypes.byref(provider), PROVIDER, 0), "find a security chip")
            self._handles.append(provider)
            code = self._n.NCryptOpenKey(provider, ctypes.byref(key), name, 0, 0)
            if code & 0xFFFFFFFF == NOT_THERE and make:
                self._ok(self._n.NCryptCreatePersistedKey(provider, ctypes.byref(key), KIND, name, 0, 0), "make a key in the chip")
                self._handles.append(key)
                self._ok(self._n.NCryptFinalizeKey(key, 0), "make a key in the chip")
            else:
                self._ok(code, "open the key in the chip")
                self._handles.append(key)
            self._key = key
            blob = self._read(lambda buf, n, got: self._n.NCryptExportKey(key, 0, BLOB, None, buf, n, got, 0), 200, "read the public key")
            if blob[:4] != MAGIC or int.from_bytes(blob[4:8], "little") != 32 or len(blob) != 72:
                raise Refused("The chip gave back a public key of an unknown kind.")
            self.public = b"\x04" + blob[8:]                # the usual form: 4, then x and y
            self.id = sha(self.public)[:16]
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _ok(code: int, doing: str) -> None:
        if code:
            raise Refused(f"Could not {doing} (Windows error {code & 0xFFFFFFFF:#010x}).")

    def _read(self, call, size: int, doing: str) -> bytes:
        buf, got = ctypes.create_string_buffer(size), ctypes.c_uint32()
        self._ok(call(buf, size, ctypes.byref(got)), doing)
        return buf.raw[:got.value]

    def sign(self, message: bytes) -> bytes:
        """64 bytes: r and s. Made inside the chip."""
        digest = hashlib.sha256(message).digest()
        sig = self._read(lambda buf, n, got: self._n.NCryptSignHash(self._key, None, digest, 32, buf, n, got, 0), 64, "sign with the chip")
        if len(sig) != 64:
            raise Refused("The chip gave back a signature of an unknown kind.")
        return sig

    def delete(self) -> None:
        self._ok(self._n.NCryptDeleteKey(self._key, 0), "delete the key")
        self._handles.pop()                                 # Windows has taken this one back already

    def close(self) -> None:
        while self._handles:
            self._n.NCryptFreeObject(self._handles.pop())

    def __enter__(self) -> Chip:
        return self

    def __exit__(self, *_) -> None:
        self.close()


def good(public: bytes, message: bytes, signature: bytes) -> bool:
    """Checked with ordinary software, anywhere. Needs no chip."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    try:
        key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public)
        if len(signature) != 64:
            return False
        key.verify(encode_dss_signature(int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big")), message, ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError):
        return False
