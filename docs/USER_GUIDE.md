# User guide

This guide covers Whistle `v0.8.2`. For installation, start with the
[repository README](../README.md). This release is an experimental Windows tray
application; test your microphone and intended text fields before relying on it
for daily use.

Everything that could send data, keep data, or act on other applications is off
by default: typing (not pasting), no Enter key, no AI clean-up, history kept in
memory only, the microphone opened only while you dictate, and no Windows startup
or Start menu entry. Each section below says how to turn a feature on and what it
changes.

## Start and run the quick check

Open `Whistle.exe` in a portable installation, or `Run.cmd` in a source
installation. You can start dictating as soon as the window appears; if the
speech model is still loading, your recording is transcribed once it is ready.
If the tray icon is hidden, look in the notification area's overflow menu.

### The window

Across the top of the window is the navigation. **Home** and **History** are on
its left; **Settings**, **Quick check**, **Compare models** and **Design** on its
right.

The home page shows your key and what to do with it, what the app is doing, your
last dictation and four figures: words today, words so far, words a minute and
minutes saved. On the History page, and while the first-run guide is shown, the
upper part of the window is a narrow ribbon that still shows what the app is doing.

### Designs

Whistle comes in four designs. A design is the whole look: the window, the
overlay, the buttons, the tray icon and the mark. Everything works the same in
each of them.

| Design | What you see |
| --- | --- |
| **Sand** | Gold sand on a night plate, arranged by your voice; see below. The only design with a light appearance. A new copy starts in this design, and a copy from version 0.7.0 keeps it |
| **Chrome** | One word in polished chrome on a pale floor says what the app is doing: *speak.*, *listening*, *writing*, *written.* The pointer turns the light on the metal, and the floor glows red while the microphone is on |
| **Departures** | A split-flap board. Your key, the state and your last dictation are set in flaps that turn over letter by letter; a lamp says *Your key*, *On air*, *One moment*, *Done* or *Attention* |
| **Terminal** | An airport sign in emerald with white pictograms: your key in very large letters, a plate for each state and small signs for what the key does |

To change the design, click **Design** in the navigation and pick one (the list
marks the one in use), or use **Design** in the tray menu, or **Settings → Output
→ Design**. The window, the
overlay and the tray icon change at once, and the choice is remembered. The design
cannot be changed while a dictation is running.

In Chrome, Departures and Terminal the last dictation on the home page is part of
the picture and cannot be selected there; **History** has the text to select and
copy. If you turn off **Animation effects** in Windows, every design shows its
states without animation.

### The plate of sand

This is the **Sand** design. A string runs across the top of the window and swings
in a loop under the page you are on. Below it the window is a plate of sand, and
your key stands in the middle of it.

A pure tone makes sand on a vibrating plate settle along the lines that stand
still, and that is what the plate shows. Once after each start, the first time the
window shows the key, the sand draws the app's mark, a W with a full stop, and then
makes room for the key. On a new installation that is when you click **Done** in the
first-run guide. If you start dictating meanwhile, the key is there at once.

| What you do | What the sand does |
| --- | --- |
| Nothing | It rests in a figure and slowly draws a new one |
| Hold your key and speak | It shakes with your voice; a pause lets it settle into a new figure |
| Dictate hands-free | It turns from gold to ice blue |
| Wait for the text | The figure travels sideways |
| Move the pointer over it | The grains move out of the way and run back when it has passed |
| Something goes wrong | The grains fall, tinted red, and the status under the plate says what happened; then they are thrown back into a figure |

The key drawn on the plate goes down while you hold your real key. If you turn
off **Animation effects** in Windows (Settings → Accessibility → Visual effects),
the app shows the same states without animation: the sand stands in its figure,
and only the level ribbon in the overlay still follows your voice. Nothing is drawn
while the window is hidden.

The first time, the home page shows a short guide:

1. **Your key.** Right Ctrl by default. **Change…** opens Settings, where
   **Press a key…** lets you choose another by pressing it.
2. **Your languages.** Tick every language you dictate in. See *Languages*.
3. **Try it.** Click in the box, hold your key, say a sentence and let go.

**Done** puts the statistics back on the home page.

On a PC whose graphics processor is sure to run Cohere Transcribe 2, a new copy
downloads that model by itself on its first start (see *The model that comes by
itself*). The guide then shows one more line, for example "Downloading Cohere
Transcribe 2: 37 % of 2.4 GB. Dictation works meanwhile.", with a **Stop** button.

When the graphics processor of this PC could run a better model than the one in
use, and that model is neither downloaded nor on its way, the line is an offer
instead, for example "Cohere Transcribe 2 is the most accurate model this PC can
run.", with a **Download 2.4 GB…** button. The button starts the download in the
background; the line then shows how far it is, and the model is used as soon as it
is there and no dictation is running. The offer appears only in this guide, never
afterwards. The model stays available under **Settings → Models**. While the line
is shown it takes the place of the guide's quick-check button; use **Quick check**
at the top of the window.

Click **Quick check** (in the guide or at the top of the window) once on a new computer. It
runs four real tests and tells you what to change when one fails:

| Test | What it proves |
| --- | --- |
| Speech engine | The chosen model is loaded |
| Your key | Windows delivers the press and the release of your key to the app |
| Microphone | Listens for three seconds and reports how loud you were; nothing is kept |
| Writing into a text field | Types and pastes a short sample into the box in the dialog, checks it arrived unchanged, and checks your clipboard was put back |

**Copy results** copies the four outcomes as text for a bug report. It contains no
audio and nothing you dictated.

**Test microphone** on the home page records a sentence and shows the transcript
without typing anywhere. The overlay warns **very quiet** when the input stays
below about -48 dBFS for two seconds, and **too loud** (red bars) when the signal
clips. Fix those first: recognition cannot recover words the microphone did not
capture. See [troubleshooting](TROUBLESHOOTING.md) for permission and device
problems.

## Find the model that understands you best

Click **Compare models**. Read the five sentences shown, one at a time, with the
microphone you dictate with (**Record**, read, **Stop**; **Record previous again**
redoes one). Then click **Compare models**: every downloaded model transcribes
your recordings in its own temporary worker, and a table shows the words each got
wrong, its error rate and its speed per sentence. When the comparison finishes,
the model with the fewest words wrong is shown in bold and is selected. A model
that could not run is named in the status line above the table. Click **Use
selected model** to make the selected row your dictation model, or select another
row first.

The recordings stay in memory and are discarded when the window closes. The
scores compare the raw recognizer output, before any clean-up, against the exact
sentences. A handful of sentences from one session is a guide, not a guarantee;
repeat the check after changing microphones or rooms.

## Dictate into a field

1. Click the intended editable field, with the cursor at the desired position.
2. Hold **Right Ctrl**, or your own key, and speak.
3. Let go and wait for the text. The overlay shows **Listening**, then
   **Writing…**, then a tick and **Inserted**.
4. Press **Escape** while recording or transcribing to cancel.

A short tap on its own does nothing: the recording is dropped and a hint reminds
you to hold the key or double-tap it. If your key is a modifier such as Right Ctrl
and you press another key with it (Right Ctrl+C), the shortcut works as usual and
the recording is dropped silently.

**Settings → General → What the key does** offers the other behaviours: hold, or
tap to keep recording until the next press; press to start and press again to
stop; hold to talk only.

Text follows the receiving application's normal cursor and selection behaviour.
Keep the same application and field focused through recording and processing:
the app checks that the window, field and process are unchanged before inserting
and keeps the text for you if they changed. If no text field could be identified
when you started, the text goes to the field that has the keyboard when it is
ready. Visual fields in browsers and Electron applications can share a native
handle, so a switch between those fields may go undetected.

Only the final transcript is inserted; partial text does not appear while you
speak. Control characters are removed and the result is delivered as one line;
phrases such as "new line" are not interpreted as commands.

### Hands-free

Double-tap your key and keep talking. The overlay turns ice blue and names the key
that ends it. Each time you pause (0.9 seconds by default) the sentence so far is
transcribed and written at the cursor while the microphone keeps listening.
Press the key once to finish; the last words are still written.

- Hands-free ends by itself after a minute without speech. **Settings → General →
  Hands-free** changes the pause and that limit, or turns the limit off.
- Enter is never pressed in this mode, whatever **After inserting** says.
- **Escape** ends hands-free and discards everything that is not yet written.
- Each sentence goes to the field that had the keyboard when the sentence ended,
  so you can click elsewhere between sentences.

### Languages

Tick the languages you dictate in, in the first-run guide or under **Settings →
General**. With one language, everything is written in it. With several, simply
speak: each dictation is matched to one of your ticked languages, and the overlay
shows which one it wrote (for example **DE**). Filler-word removal and the
punctuation style follow that language. Mixing languages inside one sentence is
written in the language that dominates.

The Whisper models keep their own language detection inside your ticked
languages. The Cohere models follow a single ticked language; with several ticked,
they write whatever language you speak and the app tells from the words which of
your languages it was. Parakeet always detects the language on its own, and the app
again tells from the words which of your languages it was. The English-only
Parakeet model ignores the choice, and Settings warns when it is chosen with
another language ticked.

### The overlay

The overlay is a small pill over your other windows. Each design has its own: a
chrome capsule, a row of flaps, a green sign, or a dark pill with grains of sand.
The words and their meaning are the same in all four.

| Overlay | Meaning |
| --- | --- |
| A level that follows your voice, **Listening** | Recording while you hold the key |
| The same in another colour, **Hands-free** | Recording until you press the key again |
| A moving level, **Writing…** | Transcribing, or polishing with AI |
| A tick, **Inserted** | The text was sent to the field |
| A warning, **Not inserted** | Nothing could be written; see *Recover a transcript* |

**Settings → Output → Recording overlay** puts it at the bottom or top of the
screen, hides it, or places it beside the text cursor. Only applications that
report their text cursor to Windows (classic edit boxes, Office) support the last
option; in browsers and most newer applications the overlay stays at the bottom.
The overlay never takes keyboard focus.

## Inserting text: typing, pasting, Enter

**Settings → Output → Insert by** chooses how the text arrives:

- **Type it** (default): the text is sent as Unicode keystrokes. Your clipboard is
  never touched.
- **Paste with Ctrl+V**: the text is placed on the clipboard, Ctrl+V is pressed, and
  your previous clipboard (text, images, files) is put back about 0.6 seconds later.
  The text is marked so Windows keeps it out of clipboard history (Win+V) and
  cloud sync. If you copy something yourself in between, your copy is kept and
  nothing is restored over it. Pasting works in some applications that ignore
  typed input.
- **Paste with Ctrl+Shift+V** or **Shift+Insert**: the same, for terminals that use
  those keys.
- **Only copy it**: the text is put on the clipboard and nothing is pressed; you
  paste it yourself.

Use the **Quick check** to see whether typing and pasting work on your computer.

**Write the last dictation again** (Alt+Shift+Z by default, changeable or off under
**Settings → Output**) inserts the most recent dictation at the cursor. Use it when
a dictation landed nowhere: click the field, then press the shortcut.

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
Advanced** sets 0–50, where 0 turns history off). Each row has two lines: the time
(or the date, for an earlier day) and the words, and under them the model, how
many seconds were spoken and how long writing took. A small label marks an entry
as *hands-free*, *not inserted*, *re-transcribed* or *microphone test*. An empty
history says what will appear there. Select an entry to see its text,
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

Every downloaded model that this PC can run has a **Use this model** button,
except the one that is already selected. The button selects the model, the same as
the **Speech model** list on the General tab, and the model is used after
**Save**. Each model shows its status:

| Status | Meaning |
| --- | --- |
| Installed · in use | The model that is running now |
| Installed · selected, Save to use it | Selected in this dialog; it is used after **Save** |
| Installed | Downloaded; **Use this model** selects it |
| Downloading… 37% | On its way; **Cancel** stops it |
| Partly downloaded | A download that was stopped or interrupted; **Continue download** goes on from where it was, **Remove** deletes the partial files |
| Not downloaded | **Download** fetches it |
| Needs a graphics processor this PC does not have | A GPU model this PC cannot run; no download is offered |

The best model for this PC is marked **Best for this PC**. That is the
first model this PC can run in the first-start order given below, whether it is
downloaded or not.

A download goes on when you close Settings, one at a time. While one runs, the
line under the status on the home page and the tray menu show how far it is, and
the tray menu has **Stop the download**.

### The model that comes by itself

Cohere Transcribe 2 (2.35 GB) makes the fewest errors and is too large for the
release file. On the first start of a new copy the app therefore downloads it from
Hugging Face without asking, when two things hold: the graphics driver of this PC
reports enough memory for the model (its size plus 20 %, about 2.8 GB), and the
disk has room for it and 1 GB to spare. You dictate with the model the app started
with meanwhile. When the file has passed its checksum and no dictation is running,
the app starts using it and says "Cohere Transcribe 2 is downloaded. Loading it…".
If it cannot start on this PC, the model before comes back, the app says so, and
that one is kept.

This is the only time the app goes online without a click. It does not happen:

- on a PC that is not sure to run the model (no suitable graphics processor, one
  with too little memory, or a driver that does not say how much it has);
- in a copy that already has settings, so an update keeps the model you use;
- after you stopped the download: it is then yours to start, with **Download** in
  the first-run guide or **Continue download** on the Models tab;
- after you chose a model yourself: a download that is running may finish, and the
  model is then a choice on the Models tab;
- after it failed on three starts of the app, for example without a connection.

The app asks the graphics driver once per start and waits at most 20 seconds. A
driver that gives no answer in that time decides nothing about this download: the
app starts on Parakeet v3, which needs no graphics processor, and asks again at
the next start, on three starts in all. If you finish the first-run guide on such
a start, Parakeet v3 stays the model in use until Cohere Transcribe 2 has arrived.
On a PC whose graphics processor has room for Nano only, the app does not move to
Nano by itself afterwards: choose it under **Settings → Models**.

A failed download is one quiet sentence, not a dialog; the app tries again at its
next start. The app cannot tell a metered connection from another one: stop the
download if 2.35 GB matters on yours. Quitting the app ends a download; the next
start goes on from where it was.

| Model | Size | Languages | Notes |
| --- | --- | --- | --- |
| Cohere Transcribe 2 · GPU | 2.35 GB | 14 | Fewest errors: half the German errors of Whisper large-v3-turbo; about 0.2 to 0.5 s per dictation on an Intel Arc GPU |
| Cohere Transcribe 2 Nano · GPU (default with a suitable GPU) | 0.53 GB | 14 | Fastest to answer: about 0.1 to 0.2 s per dictation on an Intel Arc GPU; as accurate as Whisper large-v3-turbo |
| Whisper large-v3-turbo · Intel GPU | 0.83 GB | 99 | Uses language and dictionary hints; about 0.3 s per dictation on an Intel Arc GPU |
| Whisper large-v3-turbo (default without a suitable GPU in a source installation) | 1.6 GB | 99 | Uses language and dictionary hints; about 5 to 6 s per dictation on a CPU |
| Parakeet TDT 0.6B v3 (default without a suitable GPU in the portable build) | 0.67 GB | 25 European | Several times faster than Whisper large-v3-turbo on a CPU; detects the language itself |
| Parakeet TDT 0.6B v2 | 0.66 GB | English | As fast as v3 |
| Whisper small | 0.49 GB | 99 | Can translate your speech into English text |
| Cactus Whistle | 17 MB | 7 | Tiny and fastest to load, least accurate |

The two Cohere models run on the graphics processor and need one with a Vulkan
driver; they have been tested on an Intel Arc GPU only. Their 14 languages are
English, French, German, Italian, Spanish, Portuguese, Greek, Dutch, Polish,
Chinese, Japanese, Korean, Vietnamese and Arabic, so they cover every language you
can tick. Setup downloads Nano when it finds a GPU with a Vulkan driver, and the
Intel-GPU Whisper model when it finds an Intel GPU; an Intel Arc laptop gets both.
Setup does not fetch the full Cohere Transcribe 2: the app fetches it on its first
start where this PC is sure to run it, and it has a **Download** button otherwise.

The portable build comes with three models: Cactus Whistle, Nano and Parakeet TDT 0.6B
v3. Whisper large-v3-turbo for the CPU is no longer part of it; download it here,
like every other model.

On its first start the app chooses the best installed model this computer can run,
in this order: Cohere Transcribe 2, Nano, Whisper large-v3-turbo on the Intel GPU,
Whisper large-v3-turbo on the CPU, Parakeet TDT 0.6B v3, then the others. A fresh
portable copy therefore starts on Nano when this PC has a GPU with a Vulkan driver
that fits it, otherwise on Parakeet v3, and moves on to Cohere Transcribe 2 when that
model has arrived (see *The model that comes by itself*). If the model it picked needs
the GPU and cannot start there (an untested graphics driver, too little graphics
memory), it loads the next installed model further down that order, never one
above it, says so and keeps that one. After that it keeps your choice; change it
under **Settings → General → Speech model**, with **Use this model** on the Models
tab, or with **Compare models**.

Parakeet and the Cohere models take no dictionary hints; your dictionary still
applies through near-miss correction. They cannot translate: **Translate speech
into English text** (General tab) works with Whisper small only.

The speeds and the accuracy notes above were measured on one laptop with public
audiobook recordings. The German recordings are old literary German, half of them
from one novel, so your own results can differ; **Compare models** shows how each
model does with your voice. See [speed and accuracy](BENCHMARKS.md).

## Tray controls and cancellation

Double-click the tray icon to open the app. Right-click it to access its menu.

| Control | Behaviour |
| --- | --- |
| **Open Whistle** | Show the main window: home, history, settings, quick check |
| **Cancel dictation** / **Cancel** / Escape | Discard the active recording, transcription or AI step |
| **Copy last transcript** / **Copy transcript** | Replace the clipboard with the selected transcript |
| **Clear transcript** / **Clear all** | Remove all history entries |
| **Settings** | Change settings while the app is not recording or processing |
| **Design** | Choose Chrome, Departures, Terminal or Sand; see *Designs* |
| **Retry engine** | Start a fresh recognition worker after an engine error |
| **Quit** | Stop the microphone, unregister shortcuts, restore the clipboard and speakers, and close |

Cancelling while listening discards the audio. Cancelling during recognition
restarts the worker; cancelling during AI clean-up just drops its result. A
cancelled dictation can never insert its text later.

Closing the main window hides it while the tray app keeps running. **Settings →
Advanced → Start with Windows** adds the app to your sign-in programs (current
user only); it is off by default.

**Settings → Advanced → Windows → Show Whistle in the Start menu** adds
a Start menu entry for your user account; it is off by default too. The entry is
one shortcut file that opens this copy of the app: `Whistle.exe` in a
portable installation, `Run.cmd` in a source installation. Unticking the box and
saving removes it. Both boxes are about this copy of the app: they are ticked only
when the entry starts it. After you move its folder they are unticked, and ticking
them again and saving points the entries at the new place.

### Coming from Whistle Dictation

Until version 0.6.0 the app was called Whistle Dictation, and its program
`WhistleDictation.exe`. Version 0.7.0 is the same app under the name Whistle.

1. Quit Whistle Dictation from its tray menu. Only one copy runs at a time, old or
   new. If the old one is still running when you start `Whistle.exe`, a message
   says so and nothing else happens.
2. Extract the new release. To keep your settings, statistics, history and
   downloaded models, copy the `data` and `models` folders from the old folder into
   the new one.
3. Start `Whistle.exe`.

A Start menu entry or a **Start with Windows** entry that Whistle Dictation made
for the same folder is renamed to Whistle the first time the new version starts
there. If the old folder is somewhere else and still exists, its entries are left
alone: untick both boxes in the old version first, or tick them again in the new
one and delete the old folder. An entry whose program no longer exists is removed.
If you had pinned Whistle Dictation to the taskbar, unpin it and pin Whistle
instead: Windows treats the renamed program as a new one.

## Command line

A second launch controls the running copy instead of opening another one:

| Command | Effect |
| --- | --- |
| `Whistle.exe --toggle` | Start or stop dictation, like a tap of the shortcut |
| `Whistle.exe --toggle-ai` | The same, with AI clean-up for that dictation |
| `Whistle.exe --cancel` | Cancel the current dictation |
| `Whistle.exe` | Show the running app's window |

`Whistle.exe --design chrome` (or `departures`, `terminal`, `sand`) starts the app
in that design; it has no effect on a copy that is already running.

In a source installation use `.\.venv\Scripts\python.exe -m whistle`
with the same flags. If the app is not running, `--toggle` starts it and begins
dictating. Only your Windows user account can send these commands.

## Settings reference

Use **Settings** while idle. Each recording uses the settings captured when it
starts.

| Tab | Setting | Default | Meaning |
| --- | --- | --- | --- |
| General | Your dictation key | `RightCtrl` | One key (press it after **Press a key…**) or a combination typed in |
| General | What the key does | Hold, double-tap for hands-free | Or hold-or-tap, press-to-toggle, hold only |
| General | Languages you dictate in | English | Tick one or several of English, German, French, Spanish, Italian, Dutch, Polish |
| General | Speech model | Best installed for this PC | See *Choosing and downloading models* |
| General | Translate into English | Off | Whisper small only |
| General | Microphone, recording limit | Windows default, 300 s | Limit 10–900 seconds |
| General | Hands-free pause and silence limit | 0.9 s, 1 minute | When a sentence is written, and when listening stops by itself |
| General | Escape cancels | On | Escape is held only during an active dictation |
| Text | Capitalization and cleanup | On | Capitalize the first character, tidy punctuation spacing |
| Text | Final period | Off | Add a period when terminal punctuation is missing |
| Text | Space after inserted text | On | Not added to the displayed or copied transcript |
| Text | Near-miss correction | On | See *Personal dictionary* |
| Text | Filler removal | On | "uh", "hmm" and similar; "um" (English), "äh" (German), "euh" (French) for the detected or chosen language; words said three or more times in a row |
| Text | Personal dictionary, exact replacements, extra filler words | Empty | Up to 128, 128 and 64 entries |
| Output | Insert by | Type | Or paste (three keystrokes to choose from, clipboard restored), or copy only |
| Output | Write the last dictation again | `Alt+Shift+Z` | Empty turns it off |
| Output | After inserting | Off | Or Enter / Ctrl+Enter |
| Output | Sound, volume | Off, Chime, 60 | Chime, Pop, Soft, or your own `data/sounds/custom-start.wav` and `custom-stop.wav` (16-bit PCM) |
| Output | Recording overlay | Bottom | Bottom, top, beside the text cursor, or hidden |
| Output | Design | Sand | Or Chrome, Departures, Terminal; see *Designs* |
| Output | Appearance | Dark | Shown for the Sand design only: or light, or match Windows. In the light theme the plate shows dark sand on a pale ground; the overlay is dark in every theme |
| AI | AI clean-up and its options | Off | See *AI clean-up* |
| Models | Downloads, **Use this model** | — | See *Choosing and downloading models* |
| Advanced | History size, save history text | 5, off | See *History* |
| Advanced | Unload the speech model when idle | Never | 2–60 minutes; the next dictation reloads it while you speak |
| Advanced | Keep the microphone open | Off | Instant start, plus the 0.3 s before the shortcut press |
| Advanced | Mute speakers while recording | Off | Restored afterwards; speakers you had muted stay muted |
| Advanced | Start with Windows | Off | Current-user sign-in entry |
| Advanced | Show Whistle in the Start menu | Off | Current-user shortcut to this copy of the app |

A single key can be Right Ctrl, Right Shift, Right Alt, Caps Lock, Pause, Scroll
Lock, Insert, the Menu key, the Copilot key, Home, End, Page Up, Page Down or F1 to
F24. Settings explains what each choice means: Caps Lock no longer switches
capitals while the app runs, and Right Alt is AltGr on German and most European
keyboards, where it types @, € and braces, so choose another key there.
Combinations use `Ctrl`, `Alt` and `Shift` with a letter, digit, supported named
key or function key, and must include `Ctrl` or `Alt`. If a new shortcut cannot be
registered, the previous one stays active.

### Personal dictionary

Enter one word or phrase per line, for example:

```text
Whistle
Cactus
Project Atlas
```

Each phrase must be non-empty, single-line text of at most 120 characters.
Dictionary entries bias Cactus Whistle and give Whisper a short vocabulary prompt;
Parakeet and the Cohere models accept no such hint. None of this trains a model.

With **near-miss correction** on, one to three neighbouring words that are spelled
or sound almost like an entry are replaced by it after recognition, so "charge
bee" becomes "ChargeBee". Matching combines spelling distance with a sound-alike
code, the approach of the open-source Handy app. Know its limits:

- A common word that sounds like an entry is rewritten too. With `Lyft` in the
  dictionary, "lift" becomes "Lyft". Remove such entries or turn correction off.
- Accented letters are folded before matching, so `Müller` also corrects "Muller"
  and "Mueller". Entries in other scripts, such as Cyrillic or Chinese, are never
  used as correction targets.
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
from older versions load with the new options at their defaults. A file saved by
this version has the field `design`, which version 0.7.0 and older do not know: they
refuse to start with it, so remove that line before going back. Besides your own
saves, the app writes only `recognizer` and `automatic_model` by itself: when a
GPU model it picked has run, and after it had to move on from a model that could
not start. `automatic_model` is true while a model the app picked has not run yet.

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

1. Click the field where the text belongs and press **Alt+Shift+Z** to write the
   last dictation again. The overlay names this shortcut when it reports
   **Not inserted**.
2. Or open the app, choose **History**, and select the entry (marked *not
   inserted*). Inspect the destination for a partially inserted prefix, click
   **Copy transcript**, return to the field, and paste what you need.

There is no automatic retry after partial insertion because it could duplicate
text. Lost microphone audio also suppresses automatic insertion.

## Privacy and files

| Location | Contents and retention |
| --- | --- |
| App memory | Recordings of recent dictations (for re-transcribing, up to 96 MB) and their text, until the app quits; with *Keep the microphone open*, the last 0.3 s of microphone audio |
| `data/settings.json` | Your settings, dictionary, replacements and the AI server address and model; never an API key |
| `data/stats.json` | Five numbers for the home page: words in total and today, speaking time, number of dictations, and the date of the "today" count. Never any text; delete the file to reset |
| `data/cache/openvino/` | OpenVINO's compiled copy of the Intel-GPU model, so later starts are fast |
| `data/history.json` | Only if *Save the history text* is on: text and timings of recent dictations; deleted when turned off |
| `data/app.log` and rotated copies | Operational events, durations, counts and error categories; no speech, transcript, dictionary or window content |
| `data/sounds/` | Generated sound-cue files, and your own custom cues |
| `models/` | Downloaded, checksum-verified models and the runtime |
| `HKCU\...\Run` value `Whistle` | Only if *Start with Windows* is on |
| `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Whistle.lnk` | Only if *Show Whistle in the Start menu* is on |

Recognition always runs on this computer. With AI clean-up on, transcript text
(never audio) goes to the configured server; the default is Ollama on this
computer. Model downloads contact Hugging Face when you click **Download**, when
you run setup, and once by itself on the first start of a new copy (see *The model
that comes by itself*); Hugging Face then sees your IP address, the file asked for
and the versions of the download library and of Python, and no account, audio or text. What
became of that first download is kept in `data/model-download.json`. **Copy transcript**, the paste options and copy-only use the Windows
clipboard; pasted dictations are excluded from clipboard history.

For desktop compatibility and speech evaluation, use the
[acceptance checklist](ACCEPTANCE.md).
