"""Windows integration that is opt-in: speaker mute while recording, start with Windows.

Speaker mute uses Core Audio (IMMDeviceEnumerator → default render endpoint →
IAudioEndpointVolume). The vtable slots below were checked against the Windows
SDK headers (endpointvolume.h, mmdeviceapi.h): GetDefaultAudioEndpoint = 4,
Activate = 3, SetMute = 14, GetMute = 15. Interfaces are created per call so a
changed default output device is always the one affected.

Start with Windows writes one value under HKCU\\...\\Run (current user only).
"""
from __future__ import annotations

import ctypes
import sys
import uuid
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "WhistleDictation"
CLSID_MM_DEVICE_ENUMERATOR = "bcde0395-e52f-467c-8e3d-c4579291692e"
IID_IMM_DEVICE_ENUMERATOR = "a95664d2-9614-4f35-a746-de8db63617e6"
IID_IAUDIO_ENDPOINT_VOLUME = "5cdf2c82-841e-4546-9722-0cf74078229a"
CLSCTX_ALL = 0x17
E_RENDER, E_CONSOLE = 0, 0
RPC_E_CHANGED_MODE = -2147417850


class _GUID(ctypes.Structure):
    _fields_ = [("data1", ctypes.c_uint32), ("data2", ctypes.c_uint16), ("data3", ctypes.c_uint16),
                ("data4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, text: str) -> _GUID:
        value = uuid.UUID(text)
        return cls(value.time_low, value.time_mid, value.time_hi_version, (ctypes.c_ubyte * 8)(*value.bytes[8:]))


def _call(pointer: ctypes.c_void_p, index: int, argtypes: tuple, *args):
    vtable = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)
    return prototype(vtable[index])(pointer, *args)


def _release(pointer: ctypes.c_void_p) -> None:
    if pointer:
        vtable = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])(pointer)


def _with_endpoint_volume(action):
    if sys.platform != "win32":
        raise OSError("Speaker control requires Windows.")
    ole32 = ctypes.OleDLL("ole32")
    try:
        ole32.CoInitializeEx(None, 2)  # apartment threaded, as Qt's GUI thread already is
    except OSError as exc:
        if exc.winerror != RPC_E_CHANGED_MODE:
            raise
    enumerator, device, volume = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ole32.CoCreateInstance(ctypes.byref(_GUID.parse(CLSID_MM_DEVICE_ENUMERATOR)), None, CLSCTX_ALL,
                               ctypes.byref(_GUID.parse(IID_IMM_DEVICE_ENUMERATOR)), ctypes.byref(enumerator))
        _call(enumerator, 4, (ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)),
              E_RENDER, E_CONSOLE, ctypes.byref(device))
        _call(device, 3, (ctypes.POINTER(_GUID), ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)),
              ctypes.byref(_GUID.parse(IID_IAUDIO_ENDPOINT_VOLUME)), CLSCTX_ALL, None, ctypes.byref(volume))
        return action(volume)
    finally:
        for pointer in (volume, device, enumerator):
            _release(pointer)


def speakers_muted() -> bool:
    def read(volume):
        state = ctypes.c_int32()
        _call(volume, 15, (ctypes.POINTER(ctypes.c_int32),), ctypes.byref(state))
        return bool(state.value)
    return _with_endpoint_volume(read)


def set_speakers_muted(muted: bool) -> None:
    _with_endpoint_volume(lambda volume: _call(volume, 14, (ctypes.c_int32, ctypes.c_void_p), int(muted), None))


def autostart_command(root: Path) -> str:
    """Command line for the Run key: the portable exe, or Run.cmd for a source install."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --hidden'
    return f'"{root / "Run.cmd"}" -Hidden'


def _registry(registry=None):
    if registry is not None:
        return registry
    import winreg

    return winreg


def autostart_enabled(registry=None) -> bool:
    winreg = _registry(registry)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_VALUE)
            return True
    except OSError:
        return False


def set_autostart(enabled: bool, command: str, registry=None) -> None:
    winreg = _registry(registry)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass
