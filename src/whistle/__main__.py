from __future__ import annotations

import argparse
import ctypes
import json
import logging
import multiprocessing
import platform
import sys
import time
from pathlib import Path

from .runtime import app_directory, configure_environment, download_runtime, verify_runtime


def worker_check(root: Path, model_id: str, settings=None) -> dict:
    """Load a model the way the app does, in the speech worker, and have it hear one second
    without speech there. Returns {"load_seconds", "text"}, or {"error": why} when it fails.

    Nothing loads in this process: a GPU driver that crashes or hangs takes down only the
    worker, and the worker's own deadlines (90 s to load, then the inference limit) end the wait."""
    import numpy as np

    from .audio import CapturedAudio
    from .config import Settings
    from .engine import EngineService

    service = EngineService(root)
    service.recognizer = model_id
    # Faint noise, not zeros: zeros stop at the app's own silence gate, and this reaches the model's
    # voice filter the way a quiet room does. It must come back as no text.
    quiet = CapturedAudio((np.random.default_rng(0).standard_normal(16000) * 0.01).astype(np.float32), 16000)
    report: dict = {}
    started = time.perf_counter()
    try:
        service.start()
        while True:  # poll() reports a crashed worker and both deadlines as errors
            for message in service.poll():
                if message["kind"] == "error":
                    return {"error": message["message"]}
                if message["kind"] == "ready":
                    report["load_seconds"] = round(time.perf_counter() - started, 3)
                    service.submit("doctor", quiet, settings or Settings())
                elif message["kind"] == "result":
                    return {**report, "text": message["text"]}
            time.sleep(0.05)
    except Exception as exc:
        return {"error": str(exc)}
    finally:
        try:
            service.close()
        except Exception:  # the check's answer matters more than the cleanup
            pass


def doctor(root: Path) -> int:
    report = {"python": platform.python_version(), "os": platform.system(),
              "architecture": platform.machine(), "root": str(root), "ok": False}
    try:
        report["runtime"] = verify_runtime(root)
        configure_environment(root)
        from .audio import input_devices
        from .config import load_settings

        from . import models

        settings_path = root / "data" / "settings.json"
        settings = load_settings(settings_path)
        # Without a settings file the first start uses the best model this computer can run:
        # check that one, and the fallback the app would use when a GPU model cannot load here.
        # A saved pick the app made that has not run yet (settings.automatic_model) is checked
        # the same way. A model the user chose is never swapped: its failure is the result.
        automatic = not settings_path.exists() or settings.automatic_model
        chosen = settings.recognizer if settings_path.exists() else models.recommended(root)
        while True:
            check = worker_check(root, chosen, settings)
            if "error" not in check:
                break
            following = models.fallback(root, chosen) if automatic and models.get(chosen).needs_gpu else None
            if following is None:
                raise RuntimeError(check["error"])
            report.setdefault("gpu_model_warnings", []).append(f"{models.get(chosen).label}: {check['error']}")
            chosen = following
        report["recognizer"] = models.get(chosen).label
        report["load_seconds"] = check["load_seconds"]
        report["silence_result"] = {"text": check["text"]}
        report["microphones"] = input_devices()
        from .win32 import INPUT
        report["input_struct_bytes"] = ctypes.sizeof(INPUT)
        report["ok"] = check["text"] == ""
    except Exception as exc:
        report["error"] = str(exc)
    try:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    except UnicodeEncodeError:  # output redirected in a code page without "→" or a device name
        print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


def download(label: str, action) -> int:
    try:
        print(json.dumps(action(), indent=2))
        return 0
    except Exception as exc:
        print(f"{label} setup failed: {exc}", file=sys.stderr)
        return 1


OLD_COPY = ("The earlier version of this app, Whistle Dictation, is still running. "
            "Quit it from its tray menu, then start Whistle again.")


def hand_over(verb: str | None, tell) -> bool:
    """Another copy is running: pass it the command, or ask it to show its window.

    A copy from before 0.7 still has the old name. Showing its window would look as if this
    one had not started, so `tell` gets a sentence that says what to do instead. It is asked
    twice, so that one lost answer is never taken for an old copy. Returns False when no copy
    took the command."""
    from .control import running_version, send_command

    if verb is None and running_version() == "" and running_version() == "":
        tell(OLD_COPY)
        return True
    return send_command(verb or "show")


def main(argv: list[str] | None = None) -> int:
    multiprocessing.freeze_support()
    from .models import CATALOG
    parser = argparse.ArgumentParser(description="Local Windows hotkey dictation with offline speech models.")
    parser.add_argument("--root", type=Path, default=app_directory(), help="Portable app directory")
    parser.add_argument("--download-model", action="store_true", help="Download verified runtime; setup only")
    parser.add_argument("--download-turbo", action="store_true", help="Download the pinned Whisper Turbo model during setup")
    parser.add_argument("--download-parakeet", action="store_true", help="Download the pinned Parakeet model during setup")
    parser.add_argument("--download", choices=sorted(CATALOG), help="Download one pinned speech model")
    parser.add_argument("--download-gpu", action="store_true",
                        help="Download the fast GPU speech models this computer can run")
    parser.add_argument("--doctor", action="store_true", help="Check native engine and microphone devices")
    parser.add_argument("--hidden", action="store_true", help="Start in the tray")
    parser.add_argument("--hotkey", help="Override the shortcut for this launch")
    parser.add_argument("--design", choices=("chrome", "departures", "terminal", "sand"),
                        help="Wear this design for this launch")
    parser.add_argument("--smoke-test", action="store_true", help="Offscreen UI/engine test, never record or insert")
    parser.add_argument("--transcribe", type=Path, help="Transcribe a WAV file to stdout without inserting")
    control = parser.add_mutually_exclusive_group()
    control.add_argument("--toggle", action="store_true", help="Start or stop dictation in the running app")
    control.add_argument("--toggle-ai", action="store_true", help="Like --toggle, with AI clean-up")
    control.add_argument("--cancel", action="store_true", help="Cancel the current dictation")
    args = parser.parse_args(argv)
    verb = "toggle" if args.toggle else "toggle-ai" if args.toggle_ai else "cancel" if args.cancel else None
    root = args.root.resolve()
    if args.download_model:
        return download("Runtime", lambda: download_runtime(root))
    if args.download_gpu:
        from . import models
        wanted = [model_id for model_id in ("cohere_nano", "turbo_gpu") if models.usable(model_id)]
        if not wanted:
            print("No suitable GPU found: the GPU speech models are skipped and the CPU models are used.")
            return 0
        return max(download(models.get(model_id).label, lambda model_id=model_id: models.download(root, model_id))
                   for model_id in wanted)
    model_id = args.download or ("turbo" if args.download_turbo else
                                 "parakeet" if args.download_parakeet else None)
    if model_id:
        from . import models
        return download(models.get(model_id).label, lambda: models.download(root, model_id))
    if args.doctor:
        return doctor(root)
    configure_environment(root)
    if args.transcribe:
        try:
            import wave
            import numpy as np
            from .audio import CapturedAudio
            from .config import load_settings
            from .engine import load_recognizer, transcribe_recording
            settings = load_settings(root / "data" / "settings.json")
            with wave.open(str(args.transcribe), "rb") as source:
                if source.getsampwidth() != 2 or source.getnchannels() != 1:
                    raise ValueError("Use mono 16-bit PCM WAV for this diagnostic.")
                samples = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
                captured = CapturedAudio(samples.astype(np.float32) / 32768, source.getframerate())
            result = transcribe_recording(load_recognizer(root, settings.recognizer), captured, settings)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        except Exception as exc:
            print(f"Transcription failed: {exc}", file=sys.stderr)
            return 1
    if sys.platform != "win32":
        print("The tray app requires Windows. Pure unit tests can run on other platforms.", file=sys.stderr)
        return 1
    if verb is not None and not args.smoke_test:
        # Fast path: a running copy takes the command; no window or model is loaded here.
        from .control import send_command
        if send_command(verb):
            return 0
        if verb == "cancel":
            print("Whistle is not running; there is nothing to cancel.", file=sys.stderr)
            return 0
    if args.smoke_test:
        import os
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon
    from .app import TrayApplication, setup_logging
    from .session import State
    from .ui import STYLE
    from .control import ControlServer
    from .win32 import NativeError, SingleInstance

    from .system import identify_application

    identify_application()
    application = QApplication([sys.argv[0]])
    application.setQuitOnLastWindowClosed(False)
    application.setApplicationName("Whistle")
    application.setStyleSheet(STYLE)
    controller = None
    instance = None
    result = 0
    try:
        if not args.smoke_test and not QSystemTrayIcon.isSystemTrayAvailable():
            raise RuntimeError("A Windows desktop session with a notification tray is required.")
        # The lock keeps the name the app had before 0.7, so that a copy from then and this one
        # never run side by side: both would take the dictation key.
        instance = SingleInstance("Local\\WhistleDictation.Smoke" if args.smoke_test
                                  else "Local\\WhistleDictation.SingleInstance")
        try:
            instance.__enter__()
        except NativeError:
            # Already running: hand the command (or "show") to that copy instead.
            instance = None
            if not args.smoke_test and hand_over(verb, lambda text: QMessageBox.information(None, "Whistle", text)):
                return 0
            raise
        setup_logging(root)
        if not args.smoke_test:
            from .system import adopt_old_name
            try:
                for line in adopt_old_name(root):  # entries this copy made while it was called Whistle Dictation
                    logging.getLogger("whistle").info("Old name, %s", line)
            except Exception as exc:  # a leftover entry is never a reason not to start
                logging.getLogger("whistle").warning("Old name, entries left as they are: %s",
                                                               type(exc).__name__)
        if not args.smoke_test:
            # What this computer's GPU can run is asked in the background, so that Settings and
            # the first-run guide never wait for a graphics driver.
            import threading
            from . import models
            threading.Thread(target=models.warm_gpus, name="whistle-gpu-warm-up", daemon=True).start()
        controller = TrayApplication(application, root, hidden=args.hidden or args.smoke_test or bool(verb),
            hotkey_override=args.hotkey or ("Ctrl+Alt+Shift+F24" if args.smoke_test else None),
            design_override=args.design,
            automatic_download=not args.smoke_test)  # a start test never goes online
        if not args.smoke_test:
            control_server = ControlServer(controller.remote_command)
            application.aboutToQuit.connect(control_server.close)
        if verb in ("toggle", "toggle-ai"):
            # Not running before: start, then begin dictating (the model loads meanwhile).
            QTimer.singleShot(0, lambda: controller.remote_command(verb))
        if args.smoke_test:
            timer = QTimer()
            timer.setInterval(100)
            deadline = time.monotonic() + 30

            def finish_smoke():
                nonlocal result
                if controller.session.state == State.READY and not controller._hotkey_error:
                    print("Smoke test passed: UI, registered hotkey, worker, model load, clean shutdown.")
                    controller.quit()
                elif (controller.session.state == State.ERROR or controller._hotkey_error
                      or time.monotonic() > deadline):
                    print("Smoke test failed: " + controller.window.status.text(), file=sys.stderr)
                    result = 1
                    controller.quit()

            timer.timeout.connect(finish_smoke)
            timer.start()
        application.exec()
    except Exception as exc:
        if args.smoke_test:
            print(str(exc), file=sys.stderr)
        else:
            QMessageBox.critical(None, "Whistle could not start", str(exc))
        result = 1
    finally:
        if controller:
            controller.shutdown()
        if instance:
            instance.close()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
