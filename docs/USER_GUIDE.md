# User guide

This guide covers Whistle Dictation `v0.4.0`. For installation, start with the
[repository README](../README.md). This release is an experimental Windows tray
application; test your microphone and intended text fields before relying on it
for daily use.

Everything that could send data, keep data, or act on other applications is off
by default: typing (not pasting), no Enter key, no AI clean-up, history kept in
memory only, the microphone opened only while you dictate, and no Windows startup
entry. Each section below says how to turn a feature on and what it changes.

## Start and check your microphone

Open `WhistleDictation.exe` in a portable installation, or `Run.cmd` in a source
installation. You can start dictating as soon as the window appears; if the
speech model is still loading, your recording is transcribed once it is ready.
If the tray icon is hidden, look in the notification area's overflow menu.

1. Click **Test microphone**.
2. Speak a short, ordinary sentence and watch the level bars in the overlay.
3. Click **Stop recording**, or press the configured shortcut again.
4. Review the transcript. This preview never types into another application.

The overlay warns **very quiet** when the input stays below about -48 dBFS for
two seconds, and **too loud** (red bars) when the signal clips. Fix those first:
recognition cannot recover words the microphone did not capture. See
[troubleshooting](TROUBLESHOOTING.md) for permission and device problems.

## Find the model that understands you best

Click **Check my voice…**. Read the five sentences shown, one at a time, with the
microphone you dictate with (**Record**, read, **Stop**; **Record previous again**
redoes one). Then click **Compare models**: every downloaded model transcribes
your recordings in its own temporary worker, and a table shows the words each got
wrong, its error rate and its speed per sentence. Select a row and click **Use
selected model** to make it your dictation model.

The recordings stay in memory and are discarded when the window closes. The
scores compare the raw recognizer output, before any clean-up, against the exact
sentences. A handful of sentences from one session is a guide, not a guarantee;
repeat the check after changing microphones or rooms.

## Dictate into a field

1. Click the intended editable field, with the cursor at the desired position.
2. Hold **Ctrl+Alt+Shift+Space**, or your configured shortcut, and speak.
3. Let go of any key of the shortcut to stop, then wait for the text.
   A press shorter than 0.3 seconds is a tap: recording continues hands-free until
   you press the shortcut again. **Settings → General → Shortcut behaviour** can
   switch to press-to-toggle only or hold-to-talk only.
4. Press **Escape** while recording or transcribing to cancel, even while you are
   still holding the shortcut. Escape is claimed only during an active dictation
   and released straight away. (If your shortcut uses only Ctrl+Shift, let go of it
   first: Ctrl+Shift+Escape belongs to Task Manager and is left alone.)

Text follows the receiving application's normal cursor and selection behaviour.
Keep the same application and field focused through recording and processing:
the app checks that the window, field and process are unchanged before inserting
and keeps the text for copying if they changed. Visual fields in browsers and
Electron applications can share a native handle, so a switch between those fields
may go undetected. Start in a disposable Notepad document when trying insertion
for the first time.

Only the final transcript is inserted; partial text does not appear while you
speak. Control characters are removed and the result is delivered as one line;
phrases such as "new line" are not interpreted as commands.

## Inserting text: typing, pasting, Enter

**Settings → Output → Insert by** chooses how the text arrives:

- **Type it** (default): the text is sent as Unicode keystrokes. Your clipboard is
  never touched.
- **Paste it**: the text is placed on the clipboard, Ctrl+V is pressed, and your
  previous clipboard (text, images, files) is put back about 0.6 seconds later.
  The text is marked so Windows keeps it out of clipboard history (Win+V) and
  cloud sync. If you copy something yourself in between, your copy is kept and
  nothing is restored over it. Pasting is faster for long text and works in some
  applications that ignore typed input.

**After inserting** can press **Enter** or **Ctrl+Enter** once the whole text was
inserted successfully, for example to send a chat message. It is never pressed
after a failed or partial insertion, or after a microphone test. Leave it off for
forms and documents.

## AI clean-up and the rewrite command

**Settings → AI** can pass the transcript text (never audio) to a language model
that fixes punctuation, removes fillers and false starts, applies spoken
corrections such as "Friday, no wait, Thursday", and writes numbers as digits.

- **Off** (default), **Only when I use the AI shortcut** (`Ctrl+Alt+Shift+Enter`
  by default; it works like the dictation shortcut), or **For every dictation**.
- **Server address** defaults to `http://localhost:11434/v1`, Ollama on this
  computer, so nothing leaves it. **Find models** lists the models the server
  offers. Any OpenAI-compatible service also works; the tab then shows, in red,
  which host your transcripts are sent to.
- **API key variable** is the *name* of an environment variable holding the key,
  for example `OPENAI_API_KEY`. The key itself is never stored by the app.
- **Instructions** come with presets (clean up; clean up and translate to English;
  more formal) and can be edited.
- **Give up after** (default 30 seconds): if the AI is slow, unreachable or
  returns nothing, the plain transcript is inserted instead. A local model's first
  answer can take longer while it loads.

While the AI works, the dictation stays cancellable with Escape. The history
keeps both the raw transcript and the cleaned text.

**Rewrite command** (optional) runs after AI clean-up: a command line that reads
the text on standard input and prints the replacement, for example
`powershell -NoProfile -File C:\path\rewrite.ps1`. Empty output inserts nothing;
an error or a run longer than 30 seconds keeps the text unchanged.

## History and re-transcribing

The main window lists your recent dictations (5 by default; **Settings →
Advanced** sets 0–50, where 0 turns history off). Select an entry to see its text,
model and timing. **Copy transcript**, **Delete** and **Clear all** act on it.

Each entry keeps its recording in memory until the app quits, so **Re-transcribe**
can run it through another downloaded model in a separate worker. The result is
added as a new entry marked *re-transcribed*; it is never typed into another app.
If the speech engine fails, the recording is kept as a *not transcribed* entry so
it can be re-transcribed rather than lost.

Turn on **Save the history text** to keep entries between sessions in
`data/history.json`. Only text and timings are saved, never audio. Turning the
option off deletes that file.

## Choosing and downloading models

**Settings → Models** lists the offline models, their languages, size and licence,
whether they are installed, and download progress. Downloads are pinned to a fixed
upstream version and checked with SHA256 before use; **Remove** deletes a model
you do not use.

| Model | Size | Languages | Notes |
| --- | --- | --- | --- |
| Whisper large-v3-turbo (default) | 1.6 GB | 99 | Uses language and dictionary hints; about 5 s per dictation on a CPU |
| Parakeet TDT 0.6B v3 | 0.67 GB | 25 European | Several times faster on a CPU; detects the language itself |
| Parakeet TDT 0.6B v2 | 0.66 GB | English | As fast as v3 |
| Whisper small | 0.49 GB | 99 | Can translate your speech into English text |
| Whistle | 17 MB | 7 | Tiny and fastest to load, least accurate |

Parakeet ignores the language and dictionary hints; your dictionary still applies
through near-miss correction. **Translate speech into English text** (General tab)
works with Whisper small only.

## Tray controls and cancellation

Double-click the tray icon to open the app. Right-click it to access its menu.

| Control | Behaviour |
| --- | --- |
| **Open Whistle Dictation** | Show the main window and its history |
| **Cancel dictation** / **Cancel** / Escape | Discard the active recording, transcription or AI step |
| **Copy last transcript** / **Copy transcript** | Replace the clipboard with the selected transcript |
| **Clear transcript** / **Clear all** | Remove all history entries |
| **Settings** | Change settings while the app is not recording or processing |
| **Retry engine** | Start a fresh recognition worker after an engine error |
| **Quit** | Stop the microphone, unregister shortcuts, restore the clipboard and speakers, and close |

Cancelling while listening discards the audio. Cancelling during recognition
restarts the worker; cancelling during AI clean-up just drops its result. A
cancelled dictation can never insert its text later.

Closing the main window hides it while the tray app keeps running. **Settings →
Advanced → Start with Windows** adds the app to your sign-in programs (current
user only); it is off by default.

## Command line

A second launch controls the running copy instead of opening another one:

| Command | Effect |
| --- | --- |
| `WhistleDictation.exe --toggle` | Start or stop dictation, like a tap of the shortcut |
| `WhistleDictation.exe --toggle-ai` | The same, with AI clean-up for that dictation |
| `WhistleDictation.exe --cancel` | Cancel the current dictation |
| `WhistleDictation.exe` | Show the running app's window |

In a source installation use `.\.venv\Scripts\python.exe -m whistle_dictation`
with the same flags. If the app is not running, `--toggle` starts it and begins
dictating. Only your Windows user account can send these commands.

## Settings reference

Use **Settings** while idle. Each recording uses the settings captured when it
starts.

| Tab | Setting | Default | Meaning |
| --- | --- | --- | --- |
| General | Global shortcut | `Ctrl+Alt+Shift+Space` | Start and stop dictation from any application |
| General | Shortcut behaviour | Hold or tap | Hold-or-tap; press to start and again to stop; or hold to talk only |
| General | Spoken language | English | English, German, French, Spanish, Italian, Dutch, Polish, or automatic |
| General | Speech model | Whisper large-v3-turbo | See *Choosing and downloading models* |
| General | Translate into English | Off | Whisper small only |
| General | Microphone, recording limit | Windows default, 300 s | Limit 10–900 seconds |
| General | Escape cancels | On | Escape is held only during an active dictation |
| Text | Capitalization and cleanup | On | Capitalize the first character, tidy punctuation spacing |
| Text | Final period | Off | Add a period when terminal punctuation is missing |
| Text | Space after inserted text | On | Not added to the displayed or copied transcript |
| Text | Near-miss correction | On | See *Personal dictionary* |
| Text | Filler removal | On | "uh", "hmm" and similar; "um" (English), "äh" (German), "euh" (French) for the detected or chosen language; words said three or more times in a row |
| Text | Personal dictionary, exact replacements, extra filler words | Empty | Up to 128, 128 and 64 entries |
| Output | Insert by | Type | Or paste, with clipboard restore |
| Output | After inserting | Off | Or Enter / Ctrl+Enter |
| Output | Sound, volume | Off, Chime, 60 | Chime, Pop, Soft, or your own `data/sounds/custom-start.wav` and `custom-stop.wav` (16-bit PCM) |
| Output | Recording overlay | Bottom | Top, bottom or hidden; shows level and microphone hints |
| AI | AI clean-up and its options | Off | See *AI clean-up* |
| Models | Downloads | — | See *Choosing and downloading models* |
| Advanced | History size, save history text | 5, off | See *History* |
| Advanced | Unload the speech model when idle | Never | 2–60 minutes; the next dictation reloads it while you speak |
| Advanced | Keep the microphone open | Off | Instant start, plus the 0.3 s before the shortcut press |
| Advanced | Mute speakers while recording | Off | Restored afterwards; speakers you had muted stay muted |
| Advanced | Start with Windows | Off | Current-user sign-in entry |

The shortcuts accept combinations of `Ctrl`, `Alt`, and `Shift` with a letter,
digit, supported named key, or function key, and must include `Ctrl` or `Alt`.
If a new shortcut cannot be registered, the previous one stays active.

### Personal dictionary

Enter one word or phrase per line, for example:

```text
Whistle
Cactus
Project Atlas
```

Each phrase must be non-empty, single-line text of at most 120 characters.
Dictionary entries bias Whistle and give Whisper a short vocabulary prompt;
Parakeet accepts no such hint. None of this trains a model.

With **near-miss correction** on, one to three neighbouring words that are spelled
or sound almost like an entry are replaced by it after recognition, so "charge
bee" becomes "ChargeBee". Matching combines spelling distance with a sound-alike
code, the approach of the open-source Handy app. Know its limits:

- A common word that sounds like an entry is rewritten too. With `Lyft` in the
  dictionary, "lift" becomes "Lyft". Remove such entries or turn correction off.
- Only plain ASCII letters and digits are matched; entries such as `München` are
  still used as recognition hints but never as correction targets.
- Unlike Handy, a long entry never swallows the word before it ("to kubernetes"
  becomes "to Kubernetes", not "Kubernetes").

### Exact replacements

Enter one rule per line using `source => replacement`:

```text
project at less => Project Atlas
```

Rules match whole words or phrases, case-insensitively. Longer source phrases take
priority over overlapping shorter ones, and replacements are applied once. Sources
can contain up to 120 characters and replacements up to 500. An empty replacement
removes a matched term. Keep rules narrow: a broad source phrase can change valid
speech too.

The steps run in this order: recognition, near-miss correction, filler removal,
exact replacements, cleanup, then the optional AI clean-up and rewrite command.

### Settings file

Settings are saved to `data/settings.json` under the source project or beside the
portable executable; [settings.example.json](../settings.example.json) shows the
schema. An advanced `inference_timeout_seconds` field (default 300, range 15–600)
is available only in the file. Quit the app before editing it by hand, keep a
backup, and use valid JSON; unknown fields and invalid values are rejected. Files
from older versions load with the new options at their defaults.

## Longer recordings

The app resamples your recording to mono 16 kHz and divides it into clips no
longer than 28 seconds, preferring quieter split points. Results are combined and
cleaned up before one delivery attempt.

Capture ends at your duration limit or 24 million raw float32 samples (96 MB, about
500 seconds at 48 kHz), whichever comes first; the app then processes what it has
and shows a notice. Check words near split boundaries when testing long dictations.

## Recover a transcript

Every result appears in the history whether insertion succeeds or not. If the app
reports changed focus, lost audio, blocked input, or incomplete insertion:

1. Open the app and select the entry (marked *not inserted*).
2. Inspect the destination for a partially inserted prefix.
3. Click **Copy transcript**, return to the field, and paste what you need.

There is no automatic retry after partial insertion because it could duplicate
text. Lost microphone audio also suppresses automatic insertion.

## Privacy and files

| Location | Contents and retention |
| --- | --- |
| App memory | Recordings of recent dictations (for re-transcribing, up to 96 MB) and their text, until the app quits; with *Keep the microphone open*, the last 0.3 s of microphone audio |
| `data/settings.json` | Your settings, dictionary, replacements and the AI server address and model; never an API key |
| `data/history.json` | Only if *Save the history text* is on: text and timings of recent dictations; deleted when turned off |
| `data/app.log` and rotated copies | Operational events, durations, counts and error categories; no speech, transcript, dictionary or window content |
| `data/sounds/` | Generated sound-cue files, and your own custom cues |
| `models/` | Downloaded, checksum-verified models and the runtime |
| `HKCU\...\Run` value `WhistleDictation` | Only if *Start with Windows* is on |

Recognition always runs on this computer. With AI clean-up on, transcript text
(never audio) goes to the configured server; the default is Ollama on this
computer. Model downloads contact Hugging Face only when you click **Download**
or run setup. **Copy transcript** and the paste option use the Windows clipboard;
pasted dictations are excluded from clipboard history.

For desktop compatibility and speech evaluation, use the
[acceptance checklist](ACCEPTANCE.md).
