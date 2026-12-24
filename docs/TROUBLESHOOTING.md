# Troubleshooting

Start with **Test microphone**. A successful preview separates recognition from
text insertion; a successful Notepad trial then checks native delivery. For
installation and normal use, see the [README](../README.md) and
[user guide](USER_GUIDE.md).

## Setup or startup

| Symptom | Action |
| --- | --- |
| Setup asks for Python 3.12 | Install 64-bit Python 3.12 and rerun `Setup.ps1`. The setup script intentionally checks this exact version. |
| Download or dependency installation fails | Check connectivity and rerun setup. Model and runtime downloads use fixed revisions and hash verification. |
| Runtime is not ready or a checksum mismatch is reported | For a source install, rerun `Setup.ps1` while connected. For portable use, extract a fresh complete release archive. |
| Permission error creating settings/logs | Move the complete app folder to a directory writable by your account. The app writes `data/` beside its executable or under the source project. |
| Portable app fails after moving the EXE | Restore the whole release folder, including `_internal/` and `models/`. The executable is not a standalone single-file package. |
| The Start menu entry points at an old folder | The entry stores the place of the copy that created it. Start the app from its new folder and open **Settings → Advanced → Windows**. **Show Whistle in the Start menu** is unticked there, because the entry is not this copy's: tick it and save. Do the same for **Start with Windows** if you use it. If you want no entry at all, tick the box and save, then untick it and save: that removes the old one. |
| Another instance is already running | Use the existing tray icon, or quit that instance before launching again. Only one ordinary app instance is supported in the Windows session. |
| A message says the earlier version, Whistle Dictation, is still running | Version 0.6.0 and older run under the old name, and only one copy runs at a time. Right-click the old tray icon, choose **Quit**, then start `Whistle.exe` again. |
| Two Start menu entries, *Whistle* and *Whistle Dictation* | The old entry belongs to a copy of the old version in another folder that still exists. Untick **Show Whistle Dictation in the Start menu** in that copy, or delete that folder and start Whistle once: an entry whose program is gone is removed. |
| Notification tray unavailable | Run in an interactive Windows desktop session. The tray app is not designed as a headless service. |
| Engine enters an error state | Use **Retry engine**. If it fails again, inspect the status and run source diagnostics when available. |

The AMD64 build is the validated platform. The downloader includes ARM64 artifacts,
but that execution path has not been validated by this project.

If Windows warns about the unsigned portable build, review the release origin
and published checksums. This project does not supply code signing.

## Shortcut does not start listening

Open the main window and confirm that the engine is **Ready** and the Settings
dialog is closed. With the default behaviour, letting go of a held shortcut stops
recording, and after a quick tap the next press stops it; presses while the engine
is processing do not start another session.

If recording stops as soon as you let go but you meant to keep talking, tap the
shortcut instead of holding it, or choose **Press to start, press again to stop**
under **Shortcut behaviour** in Settings. Recording ends when you let go of any key
of the shortcut, not only the last one.

If the status says **Shortcut unavailable**, choose a different combination in
**Settings**. Windows or another application may already own the requested
shortcut. Saving a conflicting replacement shortcut does not discard the previous
working configuration.

The default is **Right Ctrl** on its own. With a key combination, release the
modifier keys after stopping: input delivery waits briefly for held modifiers and
can stop if they remain pressed.

### The key does nothing

Run **Quick check** from the top of the window and press your key when it asks.

- If the check never sees the key, something is consuming it before Windows hands it
  on: a keyboard utility, a remapping tool, a game overlay or security software.
  Choose another key with **Settings → General → Press a key…**, or use a
  combination such as `Ctrl+Alt+D`, which does not need the keyboard hook.
- A window running as administrator does not let a normal application see keys
  pressed in it. Dictation into such windows needs the app to run elevated too.
- On German and most European keyboards Right Alt is AltGr; choose a different key.
- A short tap is ignored on purpose. Hold the key while speaking, or double-tap it
  for hands-free.

### The text does not appear

- Click into the field and press **Alt+Shift+Z** to write the last dictation again.
- Run **Quick check** and use **Test writing**. If typing fails and pasting works
  (or the other way round), choose the working one under **Settings → Output →
  Insert by**. Terminals may need **Ctrl+Shift+V** or **Shift+Insert**.
- The transcript is always kept under **History**, marked *not inserted*.

## Microphone does not record

1. Confirm that the device is connected, unmuted, and working in Windows sound
   settings or a recording application.
2. Allow microphone access for desktop applications in Windows privacy settings.
3. In **Settings**, select the correct input device or **Windows default microphone**.
4. Run **Test microphone**, speak, and stop the recording.

Device indices can change after unplugging devices, restarting drivers, or changing
audio hardware. Reselect the microphone when necessary; a saved unavailable device
is displayed as such rather than silently treated as a different microphone.
The model doctor enumerates devices but does not record from them.

If the app reports **Microphone lost audio**, review the transcript. Automatic
insertion is suppressed because the recording may contain gaps. Reduce competing
workload, check the device/driver, and retry with a short preview.

## Recognition is empty, inaccurate, or slow

- Choose the intended spoken language explicitly when establishing a baseline.
  The available languages are English, German, French, Spanish, Italian, Dutch,
  and Polish. Urdu is not supported by this app's language configuration.
- Check microphone placement and input level with a short preview in a quiet room.
- Add recurring names or technical terms to the personal dictionary, then compare
  otherwise identical recordings. Use exact replacements only for narrow,
  repeatable errors.
- Use shorter dictations while investigating delays. The app transcribes completed
  recordings; it does not stream text into your editor while you speak.
- Review words near 28-second segment boundaries in long recordings. Current
  synthetic-speech validation does not establish your voice's recognition quality.

If the inference deadline expires, the engine enters an error state; **Retry engine**
starts a new worker. Advanced users can adjust `inference_timeout_seconds` in the
settings file while the app is closed. A longer timeout changes the failure
deadline, not processing speed. The displayed duration is worker processing time,
not the full time from pressing Stop until the destination accepts the text.

The publisher's model benchmarks and the project's synthetic results are not
latency guarantees for your machine. Use the [acceptance procedure](ACCEPTANCE.md)
for repeatable local measurements.

## Transcript appears in the app but not in the textbox

First test a new Notepad document using the global shortcut. **Test microphone**
is intentionally a preview and never inserts text into another application.

For ordinary dictation, the destination must remain focused. The app checks the
original foreground window, native focused control, and process before and during
delivery; changing those can stop insertion. It does not reactivate the original
window. Open the app, review the transcript, and copy it explicitly when needed.

Some applications do not accept simulated Unicode keyboard input. Elevated
applications can reject input from this normal-user app. Use manual copy/paste as
the fallback and record the field as unsupported for automatic insertion until
it passes a desktop trial.

The focus checks cannot identify every visual textbox within a browser or Electron
window. Avoid switching fields, tabs, or editor surfaces during recording and
processing, even if the foreground window appears unchanged.

## Only part of the text appears

Focus can change or Windows can block input midway through delivery. The app
stops and keeps the complete transcript; it does not retry automatically.
Inspect the destination before pasting, because it may already contain a prefix.
If replacing it with the full transcript, remove the prefix first to avoid
duplication.

Windows accepting simulated input packets does not prove that the destination
processed every character. Repeat the application's acceptance trials with
disposable text before declaring it compatible.

## Settings are invalid

The Settings dialog checks values before saving. For manual JSON edits, quit the
app first and check the supported schema in
[settings.example.json](../settings.example.json). Unknown keys, malformed JSON,
invalid shortcut syntax, and out-of-range values are rejected.

To recover, rename `data/settings.json` while the app is closed and restart to
use defaults. Keep the renamed file to recover dictionary entries. This operation
does not require deleting the model files or reinstalling dependencies.

## Source diagnostics

From the source repository root, after setup, run:

```powershell
$env:PYTHONPATH = Join-Path $PWD 'src'
.\.venv\Scripts\python.exe -m whistle --doctor
.\.venv\Scripts\python.exe -m whistle --smoke-test
```

The doctor verifies model/runtime hashes and loads the speech model the app uses
inside the speech worker, as the app does. On a first start that is the model the
app would pick; when that is a GPU model that cannot start, the doctor moves down
to the next installed model and lists the failure under `gpu_model_warnings`. It
sends the model one second of faint noise and expects empty text, enumerates input
devices, and prints a JSON report. It does not open the
microphone or type text. The offscreen smoke check exercises GUI startup, a
temporary native shortcut, the worker, and shutdown; it also does not record or
insert text. The portable executable is a windowed build, so source commands are
the documented way to obtain visible diagnostic output in a console.

To isolate recognition on an existing short WAV file:

```powershell
.\.venv\Scripts\python.exe -m whistle --transcribe .\sample.wav
```

This diagnostic prints raw recognition output without applying the app's saved
dictionary/replacements or inserting text. Supply a WAV of no more than 30 seconds;
the tray app's long-recording segmentation is not applied by this command.

## Pasting, Enter, and AI clean-up

| Symptom | Action |
| --- | --- |
| "Windows denied clipboard access" | A policy or restricted session blocks the clipboard. Use **Type it** under Settings → Output. |
| Pasted text missing in one app | Some apps read the clipboard slowly. Use **Type it** for that app, or report the app name. |
| Enter was pressed when you did not want it | Set **After inserting** to Off. It is never pressed after a failed insertion. |
| History notes "AI skipped: AI service unreachable" | Start Ollama (or your server), check the address in Settings → AI, and use **Find models**. |
| History notes "AI service answered 404" | The model name is wrong for that server; pick one with **Find models**. |
| AI is slow the first time | A local model loads into memory on first use; raise **Give up after** if needed. |
| "rewrite skipped" in history | Run the command yourself with some text on standard input to see its error. |

## Models, history, and command line

| Symptom | Action |
| --- | --- |
| A model says "not downloaded" | Settings → Models → Download, then wait for **Installed**. **Use this model** selects it and **Save** starts using it. |
| The first-run guide offers a download | The graphics processor of this PC could run a better model than the one in use, and that model is not downloaded. The button downloads it in the background (this needs an internet connection), and the app starts using it when it is there and no dictation is running. You can leave the offer alone: it appears only in the first-run guide, and the model stays under Settings → Models. |
| The app downloads a model without being asked | A new copy fetches Cohere Transcribe 2 (2.35 GB) on its first start when this PC is sure to run it. **Stop** in the first-run guide, **Stop the download** in the tray menu or **Cancel** under Settings → Models ends it, and the app does not start it again. **Remove** on the Models tab deletes what was downloaded so far. |
| "Cohere Transcribe 2 could not be downloaded" | No connection, or Hugging Face could not be reached. Dictation goes on with the model in use. The app tries again at its next start, three starts in all; after that, or at once, use **Download** or **Continue download** under Settings → Models, where the reason is shown. |
| "Cohere Transcribe 2 was not downloaded: it needs … of free disk space" | Free that much space on the disk the app is on, plus 1 GB, and start the app again, or use **Download** under Settings → Models. |
| The model changed by itself after a few minutes | On a new copy the app moves from the bundled model to Cohere Transcribe 2 when its download is finished. To keep another model, choose it under Settings → Models; the app does not replace a model you chose. |
| A GPU model says "Needs a graphics processor this PC does not have" | The Cohere models need a graphics processor with a Vulkan driver and room for the model (its size plus 20 %); the Intel-GPU Whisper model needs an Intel GPU. The app asks the graphics driver once per start and waits at most 20 seconds in total. Without an answer in that time the GPU models count as not available until the app is started again, so quit and restart the app to ask again. A new copy's own download of Cohere Transcribe 2 is then decided at the next start, not ruled out. If the model is available then, download it if needed and choose it with **Use this model** and **Save**. Otherwise use a CPU model such as Parakeet TDT 0.6B v3 or Whisper large-v3-turbo. |
| "checksum mismatch" | The file is damaged or changed. After a download the app removes such a file itself, so **Download** fetches it again; for a model that was already installed, Remove it and download it again. |
| Re-transcribe is greyed out | The entry has no recording (saved from an earlier session) or another job is running. |
| `--toggle` does nothing | Start the app first, or run `--toggle` once to start it; commands only reach your own user's copy. |
| Speakers stay muted | Quit and restart the app, or unmute in Windows; the app only unmutes what it muted itself. |

## Report a problem

Open an issue in the issue tracker of this repository with the app
version, Windows version and architecture, installation method, steps to reproduce,
expected result, actual status message, and destination application/version if
insertion is involved. Mention whether **Test microphone**, Notepad insertion,
doctor, and smoke checks succeeded when applicable. For device problems, include
the microphone model and whether you selected a device or the Windows default.

Review diagnostics before sharing them. Doctor output contains the local root
path and device names; the settings file can contain personal dictionary entries.
Normal app logs omit speech content, but any screenshots, WAV files, or sample
transcripts you attach can contain private information. A redacted short example
and the exact status message are usually enough to start investigating.
