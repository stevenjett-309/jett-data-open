"""User-scoped credentials for optional video interpretation.

Only a confirmed operation may call load(). Never enumerate the vault or
persist secrets in settings, browser storage, subprocesses or a fallback file.
"""
from __future__ import annotations

from contextlib import ExitStack
import ctypes as c
import sys
import threading


_SERVICE = "com.jett.basketball.desktop.analytics"
_PROVIDERS = ("gemini", "qwen-cn", "qwen-intl")
_LIMIT = 2048
_LOCK = threading.Lock()
_PTR = c.c_void_p
_WORD = c.c_uint32


def _bind(lib, name, result, *arguments):
    fn = getattr(lib, name)
    fn.restype = result
    fn.argtypes = arguments
    return fn


class _Mac:
    """SecItem generic passwords in the user's local, non-synchronizing keychain."""
    _MISSING = -25300
    _DUPLICATE = -25299

    def __init__(self):
        base = "/System/Library/Frameworks/"
        cf = c.CDLL(base + "CoreFoundation.framework/CoreFoundation")
        sec = c.CDLL(base + "Security.framework/Security")
        self.release = _bind(cf, "CFRelease", None, _PTR)
        self.string = _bind(cf, "CFStringCreateWithCString", _PTR, _PTR, c.c_char_p, _WORD)
        self.data = _bind(cf, "CFDataCreate", _PTR, _PTR, c.c_char_p, c.c_long)
        self.length = _bind(cf, "CFDataGetLength", c.c_long, _PTR)
        self.pointer = _bind(cf, "CFDataGetBytePtr", _PTR, _PTR)
        self.dictionary = _bind(cf, "CFDictionaryCreate", _PTR, _PTR, _PTR,
                                _PTR, c.c_long, _PTR, _PTR)
        # These two exported symbols are structures, not pointer variables.
        self.callbacks = [c.addressof(c.c_byte.in_dll(cf, name)) for name in
                          ("kCFTypeDictionaryKeyCallBacks", "kCFTypeDictionaryValueCallBacks")]
        self.true = _PTR.in_dll(cf, "kCFBooleanTrue").value
        self.attrs = {name: _PTR.in_dll(sec, "kSec" + name).value for name in
                      ("Class", "ClassGenericPassword", "AttrService", "AttrAccount",
                       "ValueData", "ReturnData", "MatchLimit", "MatchLimitOne")}
        self.add = _bind(sec, "SecItemAdd", c.c_int32, _PTR, _PTR)
        self.update = _bind(sec, "SecItemUpdate", c.c_int32, _PTR, _PTR)
        self.copy = _bind(sec, "SecItemCopyMatching", c.c_int32, _PTR, c.POINTER(_PTR))
        self.delete = _bind(sec, "SecItemDelete", c.c_int32, _PTR)

    def perform(self, action, provider, secret):
        with ExitStack() as refs:
            def own(value):
                if not value:
                    raise MemoryError
                refs.callback(self.release, value)
                return value

            def mapping(values):
                array = _PTR * len(values)
                keys = array(*(self.attrs[k] for k in values))
                return own(self.dictionary(None, keys, array(*values.values()),
                                           len(values), *self.callbacks))

            utf8 = 0x08000100
            query = dict(Class=self.attrs["ClassGenericPassword"],
                         AttrService=own(self.string(None, _SERVICE.encode(), utf8)),
                         AttrAccount=own(self.string(None, provider.encode(), utf8)))
            if action == "store":
                data = dict(ValueData=own(self.data(None, secret, len(secret))))
                status = self.add(mapping(query | data), None)
                if status == self._DUPLICATE:
                    # Update in place so a failed save cannot erase a working key.
                    status = self.update(mapping(query), mapping(data))
            elif action == "load":
                result = _PTR()
                query.update(ReturnData=self.true, MatchLimit=self.attrs["MatchLimitOne"])
                status = self.copy(mapping(query), c.byref(result))
                if not status:
                    value = own(result.value)
                    size = self.length(value)
                    address = self.pointer(value)
                    if not address or not 0 < size <= _LIMIT:
                        raise ValueError
                    return c.string_at(address, size)
            elif action == "remove":
                status = self.delete(mapping(query))
            else:
                raise ValueError
            if status and not (status == self._MISSING and action != "store"):
                raise OSError
            return None


class _Credential(c.Structure):
    """CREDENTIALW. Use fixed-width scalars, including both FILETIME words."""
    _fields_ = [
        ("Flags", _WORD), ("Type", _WORD), ("TargetName", c.c_wchar_p),
        ("Comment", c.c_wchar_p), ("LastWritten", _WORD * 2),
        ("CredentialBlobSize", _WORD), ("CredentialBlob", _PTR),
        ("Persist", _WORD), ("AttributeCount", _WORD), ("Attributes", _PTR),
        ("TargetAlias", c.c_wchar_p), ("UserName", c.c_wchar_p),
    ]


class _Windows:
    _GENERIC = 1
    _LOCAL_MACHINE = 2  # Persist across this user's logons on this computer only.
    _MISSING = 1168

    def __init__(self):
        lib = c.WinDLL("Advapi32.dll", use_last_error=True)
        ptr = c.POINTER(_Credential)
        self.write = _bind(lib, "CredWriteW", c.c_int, ptr, _WORD)
        self.read = _bind(lib, "CredReadW", c.c_int, c.c_wchar_p, _WORD, _WORD, c.POINTER(ptr))
        self.delete = _bind(lib, "CredDeleteW", c.c_int, c.c_wchar_p, _WORD, _WORD)
        self.free = _bind(lib, "CredFree", None, _PTR)
        self.error = c.get_last_error

    def perform(self, action, provider, secret):
        target = _SERVICE + "/" + provider
        if action == "store":
            buf = c.create_string_buffer(secret)
            try:
                item = _Credential(Type=self._GENERIC, TargetName=target, UserName=provider,
                                   Persist=self._LOCAL_MACHINE, CredentialBlobSize=len(secret),
                                   CredentialBlob=c.addressof(buf))
                if not self.write(c.byref(item), 0):
                    raise OSError
            finally:
                c.memset(buf, 0, c.sizeof(buf))
        elif action == "load":
            ptr = c.POINTER(_Credential)()
            if not self.read(target, self._GENERIC, 0, c.byref(ptr)):
                if self.error() == self._MISSING:
                    return None
                raise OSError
            try:
                size = ptr.contents.CredentialBlobSize
                address = ptr.contents.CredentialBlob
                if not address or not 0 < size <= _LIMIT:
                    raise ValueError
                return c.string_at(address, size)
            finally:
                self.free(ptr)
        elif action == "remove":
            if not self.delete(target, self._GENERIC, 0) and self.error() != self._MISSING:
                raise OSError
        else:
            raise ValueError
        return None


def _backend():
    if sys.platform == "darwin":
        return _Mac()
    if sys.platform == "win32":
        return _Windows()
    raise OSError


def available() -> bool:
    """Check the OS API only. No keychain queries or permission prompts."""
    try:
        _backend()
        return True
    except Exception:
        return False


def _validate(key):
    if (not isinstance(key, str) or not 0 < len(key) <= _LIMIT or
            not key.isascii() or not key.isprintable() or " " in key):
        raise ValueError("密钥格式无效，请检查空格、换行或长度。")


def _perform(action, provider, secret=None):
    if provider not in _PROVIDERS:
        raise ValueError("请选择支持的服务商和地区。")
    try:
        with _LOCK:
            value = _backend().perform(action, provider, secret)
        if value is not None:
            key = value.decode("ascii")
            _validate(key)
            return key
        return None
    except Exception:
        # Do not let library errors or malformed secret bytes reach HTTP logs.
        raise ValueError("无法访问系统凭据，请检查钥匙串或凭据管理器的权限。") from None


def store(provider: str, key: str) -> None:
    _validate(key)
    _perform("store", provider, key.encode("ascii"))


def load(provider: str) -> str | None:
    return _perform("load", provider)


def remove(provider: str) -> None:
    _perform("remove", provider)
