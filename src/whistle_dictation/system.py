"""Windows integration that is opt-in: speaker mute while recording, start with Windows, Start menu.

Speaker mute uses Core Audio (IMMDeviceEnumerator → default render endpoint →
IAudioEndpointVolume). The vtable slots below were checked against the Windows
SDK headers (endpointvolume.h, mmdeviceapi.h): GetDefaultAudioEndpoint = 4,
Activate = 3, SetMute = 14, GetMute = 15. Interfaces are created per call so a
changed default output device is always the one affected.

Start with Windows writes one value under HKCU\\...\\Run (current user only).

The Start menu entry is one shortcut file in the current user's Programs folder, written
through the shell's own IShellLinkW (slots from shobjidl_core.h: SetDescription = 7,
SetWorkingDirectory = 9, GetArguments = 10, SetArguments = 11, SetIconLocation = 17,
SetPath = 20, GetPath = 3) and IPersistFile (Load = 5, Save = 6).
"""
from __future__ import annotations

import ctypes
import os
import sys
import uuid
from pathlib import Path

APP_ID = "Whistle.App"  # groups the windows on the taskbar under the app's own icon
SHORTCUT_NAME = "Whistle.lnk"
# Until 0.7 the app was called Whistle Dictation. What it left in Windows under that name:
OLD_SHORTCUT_NAME, OLD_RUN_VALUE, OLD_PROGRAM = "Whistle Dictation.lnk", "WhistleDictation", "WhistleDictation.exe"
CLSID_SHELL_LINK = "00021401-0000-0000-c000-000000000046"
IID_ISHELL_LINK_W = "000214f9-0000-0000-c000-000000000046"
IID_IPERSIST_FILE = "0000010b-0000-0000-c000-000000000046"
CLSCTX_INPROC_SERVER = 1
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "Whistle"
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


def autostart_enabled(root: Path, registry=None) -> bool:
    """Whether Windows starts the copy of the app in `root` at sign-in. An entry left by a copy in
    another folder is not this one's: it shows as off here, and switching it on replaces it."""
    winreg = _registry(registry)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            command = winreg.QueryValueEx(key, RUN_VALUE)[0]
    except OSError:
        return False
    return str(command).strip().casefold() == autostart_command(root).casefold()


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


def identify_application() -> None:
    """Tell Windows this process is Whistle, so the taskbar shows its icon and name
    (and not Python's, when run from source). Harmless where it is not available."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_ID))
    except (AttributeError, OSError):
        pass


def launch_target(root: Path) -> tuple[str, str]:
    """What a shortcut starts, as (program, folder to start in): the portable exe, or Run.cmd."""
    if getattr(sys, "frozen", False):
        return sys.executable, str(Path(sys.executable).parent)
    return str(root / "Run.cmd"), str(root)


def start_menu_shortcut(name: str = SHORTCUT_NAME) -> Path:
    """Where this user's Start menu entry lives (it may not exist)."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise OSError("Windows did not say where the Start menu is (APPDATA is not set).")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / name


def _shell_link():
    if sys.platform != "win32":
        raise OSError("Shortcuts require Windows.")
    ole32 = ctypes.OleDLL("ole32")
    try:
        ole32.CoInitializeEx(None, 2)  # apartment threaded, as Qt's GUI thread already is
    except OSError as exc:
        if exc.winerror != RPC_E_CHANGED_MODE:
            raise
    link, persist = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ole32.CoCreateInstance(ctypes.byref(_GUID.parse(CLSID_SHELL_LINK)), None, CLSCTX_INPROC_SERVER,
                               ctypes.byref(_GUID.parse(IID_ISHELL_LINK_W)), ctypes.byref(link))
        _call(link, 0, (ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)),
              ctypes.byref(_GUID.parse(IID_IPERSIST_FILE)), ctypes.byref(persist))  # QueryInterface
    except Exception:
        for pointer in (persist, link):
            _release(pointer)
        raise
    return link, persist


def create_shortcut(path: Path, target: str, *, folder: str = "", arguments: str = "", icon: str = "",
                    description: str = "") -> None:
    """Write a Windows shortcut (.lnk) at `path` that starts `target`."""
    link, persist = _shell_link()
    try:
        _call(link, 20, (ctypes.c_wchar_p,), target)
        _call(link, 11, (ctypes.c_wchar_p,), arguments)
        if folder:
            _call(link, 9, (ctypes.c_wchar_p,), folder)
        if description:
            _call(link, 7, (ctypes.c_wchar_p,), description)
        if icon:
            _call(link, 17, (ctypes.c_wchar_p, ctypes.c_int), icon, 0)
        path.parent.mkdir(parents=True, exist_ok=True)
        _call(persist, 6, (ctypes.c_wchar_p, ctypes.c_int), str(path), 1)
    finally:
        for pointer in (persist, link):
            _release(pointer)


def read_shortcut(path: Path) -> tuple[str, str]:
    """The (program, arguments) a shortcut starts."""
    link, persist = _shell_link()
    try:
        _call(persist, 5, (ctypes.c_wchar_p, ctypes.c_uint32), str(path), 0)
        target, arguments = ctypes.create_unicode_buffer(1024), ctypes.create_unicode_buffer(1024)
        _call(link, 3, (ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32), target, 1024, None, 0)
        _call(link, 10, (ctypes.c_wchar_p, ctypes.c_int), arguments, 1024)
        return target.value, arguments.value
    finally:
        for pointer in (persist, link):
            _release(pointer)


def _same_file(left: str, right: str) -> bool:
    return os.path.normcase(os.path.normpath(left)) == os.path.normcase(os.path.normpath(right))


def start_menu_enabled(root: Path, shortcut: Path | None = None) -> bool:
    """Whether this user's Start menu entry starts the copy of the app in `root`. One that points
    at another folder (the app was moved, or a second copy made it) shows as off here."""
    try:
        shortcut = shortcut or start_menu_shortcut()
        return shortcut.is_file() and _same_file(read_shortcut(shortcut)[0], launch_target(root)[0])
    except OSError:
        return False


def set_start_menu(enabled: bool, root: Path, shortcut: Path | None = None) -> None:
    """Add or remove this user's Start menu entry for the app in `root`."""
    shortcut = shortcut or start_menu_shortcut()
    if not enabled:
        shortcut.unlink(missing_ok=True)
        return
    target, folder = launch_target(root)
    icon = target if getattr(sys, "frozen", False) else str(root / "assets" / "whistle.ico")
    create_shortcut(shortcut, target, folder=folder, icon=icon,
                    description="Dictate into any text field with one key")


def _old_self(target: str, root: Path) -> bool:
    """Whether `target` is what this copy was started with while it was called Whistle Dictation:
    the same Run.cmd, or the program under its old name in the same folder."""
    program, folder = launch_target(root)
    return _same_file(target, program) or _same_file(target, str(Path(folder) / OLD_PROGRAM))


def adopt_old_name(root: Path, registry=None, shortcut: Path | None = None, old_shortcut: Path | None = None) -> list[str]:
    """Rename what this copy left in Windows under the name Whistle Dictation, and say what was done.

    An entry is touched only if it starts this copy (as it was called then), or starts nothing
    any more. One that starts this copy is renamed, so the choice the user made stays. One whose
    program is gone is removed. An entry that starts another copy, which still exists, is left
    alone: it is that copy's."""
    done: list[str] = []
    winreg = _registry(registry)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            command = str(winreg.QueryValueEx(key, OLD_RUN_VALUE)[0]).strip()
    except OSError:
        command = ""
    if command:
        program = command[1:].split('"', 1)[0] if command.startswith('"') else command.split(" ", 1)[0]
        mine = _old_self(program, root)
        if mine or not Path(program).exists():
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                if mine:
                    winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, autostart_command(root))
                winreg.DeleteValue(key, OLD_RUN_VALUE)
            done.append("start with Windows: renamed" if mine else "start with Windows: removed, its program is gone")
    try:
        old_shortcut = old_shortcut or start_menu_shortcut(OLD_SHORTCUT_NAME)
        if old_shortcut.is_file():
            program = read_shortcut(old_shortcut)[0]
            mine = _old_self(program, root)
            if mine or not Path(program).exists():
                if mine:
                    set_start_menu(True, root, shortcut)
                old_shortcut.unlink(missing_ok=True)
                done.append("Start menu: renamed" if mine else "Start menu: removed, its program is gone")
    except OSError:
        pass
    return done
