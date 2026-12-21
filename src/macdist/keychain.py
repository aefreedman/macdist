"""Access a dedicated file keychain without placing passwords on argv."""

from contextlib import contextmanager
import ctypes as c
import os
from pathlib import Path

from .engine import DistributionError


@contextmanager
def signing_session(config, password):
    name = config.get("signing_keychain")
    if not name:
        if password is not None:
            raise DistributionError("Password supplied without a dedicated signing_keychain.")
        yield
        return
    if not password:
        raise DistributionError("Set MACDIST_SIGNING_KEYCHAIN_PASSWORD for the dedicated keychain.")
    path = Path(name)
    if (not path.is_file() or path.is_symlink() or path.name in ("login.keychain", "login.keychain-db")
            or path.stat().st_uid != os.getuid()):
        raise DistributionError("Expected a dedicated signing keychain owned by this user.")
    security = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
    core = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    security.SecKeychainOpen.argtypes = [c.c_char_p, c.POINTER(c.c_void_p)]
    security.SecKeychainGetStatus.argtypes = [c.c_void_p, c.POINTER(c.c_uint32)]
    security.SecKeychainUnlock.argtypes = [c.c_void_p, c.c_uint32, c.c_char_p, c.c_ubyte]
    security.SecKeychainLock.argtypes = [c.c_void_p]
    core.CFRelease.argtypes = [c.c_void_p]
    core.CFRelease.restype = None
    ref = c.c_void_p()
    status = c.c_uint32()

    def check(code):
        if code:
            raise DistributionError(f"Signing keychain operation failed (OSStatus {code}).")

    check(security.SecKeychainOpen(os.fsencode(path), c.byref(ref)))
    try:
        check(security.SecKeychainGetStatus(ref, c.byref(status)))
        if status.value & 1:
            raise DistributionError("Dedicated signing keychain already unlocked; check for another signer.")
        secret = password.encode("utf-8")
        check(security.SecKeychainUnlock(ref, len(secret), secret, 1))
        try:
            yield
        finally:
            check(security.SecKeychainLock(ref))
    finally:
        core.CFRelease(ref)
