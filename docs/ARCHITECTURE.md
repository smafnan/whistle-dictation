# Whistle architecture and delivery plan

The app is called Whistle; until 0.6.0 it was called Whistle Dictation. In the
sections below, "the Whistle model", "the Whistle recognizer" and "Whistle
weights" mean Cactus Whistle, the 17 MB speech model the app took its name from.

## The model a new copy fetches by itself (0.8.1) — 23 December 2026

**Why.** The most accurate model, Cohere Transcribe 2 (2.35 GB), does not fit the
release ZIP beside the other files (the 2 GiB limit for a release file). A new copy therefore
starts on a bundled model and fetches `models.AUTOMATIC` (`cohere`) in the
background. It is the only network request the app makes without a click.

**The gate** (`TrayApplication._begin_automatic`, once per start, after the speech
engine is ready and `models.gpus_known()`):

| Condition | Result |
| --- | --- |
| The copy had a settings file at its first start, or the controller was built without `automatic_download` (`--smoke-test`, the unit tests) | No state file is ever written: nothing happens |
| The graphics check for the model's engine gave no answer in this run (`not models.gpus_answered("gguf")`: too slow, or its process failed), and no GGUF model failed to load (since 0.8.2) | Counts as a failed start: the state stays `pending` and the question is asked again at the next start. 0.8.1 wrote `unsuitable` here, which ruled out a PC whose driver was only slow once |
| No GGUF model failed to load in this run, and `models.surely_usable` (a GPU whose driver *reports* at least size × 1.2 of memory; unknown memory is not enough here, as it is for a download the user asks for) | Download |
| Otherwise | State `unsuitable`; never asked again |
| The disk has less free space than the missing bytes plus 1 GB | Counts as a failed start |

**State.** `data/model-download.json` holds `{"model", "state", "failures"}`,
written through a `.partial` file. It is not in `settings.json`, whose loader
rejects unknown fields: a settings file with a new field could no longer be read
by 0.8.0. States: `pending` (fetch and use), `stopped` (the user stopped it),
`chosen` (the user chose a model), `done`, `failed` (`AUTOMATIC_TRIES` = 3 failed
starts) and `unsuitable`. Only `pending` ever starts a download, so Stop and the
user's own choice end it for good, and a copy first started by an older version
has no file and gets none.

**One downloader.** `ui.ModelFetch` runs the app's own `--download <id>` in a child
process (`QProcess`), one at a time. The controller owns it for the whole run and
hands it to `SettingsDialog`, so the Models tab shows and cancels the same
download and closing Settings does not end it; `shutdown()` kills it. A
`ModelsPanel` built without one (tests) makes its own. The panel's Cancel, the
guide's Stop and the tray's *Stop the download* all call `ModelFetch.stop()`,
which emits `stopped`; quitting calls `close()`, which emits nothing, so the state
stays `pending` and the next start goes on.

**Plain HTTPS.** `models.download` sets `HF_HUB_DISABLE_XET=1` and passes
`token=False`. With the hub library's Xet transport a killed download started the
file again from zero (measured: 89 MB fell back to 18 MB) and a chunk cache was
kept in the user's profile; over HTTPS the partial file under
`models/<folder>/.cache/` is continued (measured: 220 MB went on to 294 MB) and no
stored account token is sent. A download whose bytes fail the checksum has those
files removed (`_drop_wrong_files`), so the next one fetches them again.

**The switch** (`_use_fetched`, from `tick()`). Only when the session is `READY`,
nothing is queued, no dialog is open and the side runner is idle. The model
becomes the app's own pick again (`automatic_model=True`, saved with
`_save_model_choice`, which writes nothing else), the engine is restarted, and a
model that cannot load goes through `_fall_back` to the best installed one below
it, exactly as on a first start. The user's own choice (`_user_chose_model`, from
Settings and from Compare models) clears the pending switch.

**Showing it.** `MainWindow.show_fetch(model, percent)` feeds the guide's line
(with *Stop*), the line under the status in Sand, and `Facts.fetch` for the three
scenes, where `base.line` puts it in the model's place; the number comes first
("37 % of Cohere Transcribe 2 downloaded") so that a narrow window cuts the tail,
not the number. While a download runs the privacy sentence reads "Voice and text
stay on this computer." instead of "Nothing leaves this computer.". The tray menu
has two entries that are visible only then. Progress is read from the disk once a
second.

**Failure.** One status sentence, no dialog; the reason is shown on the Models tab
when the user tries there. Not checked: a metered connection (the app has no way
to know), and the windowed first start of a packaged copy with the download in
one piece. The controller was run offscreen with the real download process to the
finished, verified model and the switch, and a packaged build downloaded the model
from its command line and loaded it; the changelog has the details.

## Four designs (0.8.0) — 23 December 2026

**One window, four looks.** There is still one `MainWindow`, one overlay
(`Indicator`), one Settings dialog and one controller. What changes with the design
is who paints. `designs.use(name)` chooses a `Design` and `designs.active()` is
what the window, the pill, the buttons, the key and the navigation ask when they
paint or measure themselves. The setting is `Settings.design` (`chrome`,
`departures`, `terminal` or `sand`; a new copy starts in `designs.DEFAULT`).

**What a design gives** (`designs/base.py`). A palette and a style sheet for the
ordinary Qt widgets; `nav` (how the navigation bar and its names are painted);
`pill` (the height and width of the overlay and its painting, from `PillFacts`);
`paint_button`, `button_size` and `paint_keycap`; `mark`, `pixmap` and `icon`;
and, optionally, `scene(host)`, a widget that paints the upper part of the
window. Sand returns no scene and hooks nothing: the window then draws the plate
and its own controls exactly as in 0.7.0.

**Scenes.** A `Scene` is given the state (`idle`, `loading`, `listening`,
`handsfree`, `working`, `done`, `problem`), the microphone level and a frozen
`Facts` record with everything it may show: the key and what it does, the status
sentence, the last dictation and its word count, whether the result was written or
only copied, the figures and the page. It never reads the window. On the home
page the scene fills the window below the navigation and the window's own labels
are hidden; on History and in the first-run guide it is a ribbon (`Scene.RIBBON`
pixels) above the page. The window's real buttons (cancel, retry, test
microphone) are seated in the scene by `Scene.seat`, so their behaviour, their
focus order and the tests that click them do not depend on the design.
`MainWindow.wear_design` swaps scenes on an open window and hands the buttons
back when Sand returns.

**State.** `TrayApplication._resting` decides what the window shows while the
pill is quiet: `loading` while the model loads, `problem` while the engine has
stopped, otherwise `idle`. The heading for a state comes from `base.title`, which
says *Copied* instead of *Written* when the text waits on the clipboard.

**Saying a thing once.** A scene shows the state as a picture, so the status row
beside it must not repeat it. `base.aside` gives the app's sentence without the
heading and, while the microphone is on, only the way out (*Escape cancels.*);
`base.line` gives languages and model apart and leaves the model out while the
sentence names it. How the recording ends is a fact, not a guess from the key's
mode: the controller sets `MainWindow.ends` to `release` or `press` when a
recording starts (a microphone test and hands-free end with a press), and scenes
word their instruction from `Facts.ends`.

**The last line.** Under the first-run guide a design with a scene draws the
window's last line itself: `Design.FOOT` is its height and `paint_foot` paints it
into a strip the window keeps at its lower edge (`ui._Foot`). Sand keeps the
window's own words there. Buttons carry the name of a pictogram for their action
in the `sign` property (`mic`, `check`); Terminal puts it on the button's plate.

**Chrome.** `metal.py` turns the outline of a word into a relief and lights it
with a small studio (numpy only). Relief, rim and shadow come from the same
mask, and the word stands on its floor with a contact shadow and a faint
reflection. A cast is at most 420,000 pixels and is cached per word. On a real screen it runs on one worker thread and the scene collects it
with a timer; under the offscreen platform and a hand-driven clock it is cast at
once. The words that are likely next are cast ahead, the light is re-rendered only
when it changed and at most about thirty times a second, and a resize recasts once
the window has held still.

**Departures.** The board is a grid of flaps whose number of columns follows the
width (21 at 820 pixels, 24 at 980, at most 32). A change of text turns the flaps
over in a cascade; text is upper-cased, wrapped by words into at most four rows
and cut with an ellipsis.

**Terminal.** One sign colour, one ink, one night plate and one live colour
(`SIGN`, `INK`, `NIGHT`, `LIVE`) make the palette; every other colour is mixed
from them, which is what a recolouring would change. A stopped engine has a
field of its own (`HALT`), as sign systems keep one colour for warnings.

**Motion.** Every design animates on the shared clock (`motion.py`), so Windows'
*Animation effects* setting and `WHISTLE_MOTION=off` stop all four the same way,
and each shows its settled state.

**Marks and icons.** Each design draws its own mark at the icon sizes in
`base.ICON_SIZES`, with a second version for the tray while recording. The window
icon and the tray icon follow the design in use; `assets/whistle.ico` is written
by `scripts/make_icon.py` from the default design's mark.

## Name, mark and window (0.7.0) — 23 December 2026

**Name.** Everything a user sees says Whistle: `Whistle.exe`, `dist\Whistle`,
`Whistle.spec`, `Whistle-v<version>-windows-x64.zip`, the Start menu shortcut
`Whistle.lnk`, the `Run` value `Whistle` and the AppUserModelID `Whistle.App`.
The Python package, the distribution with its command and the repository are
called `whistle` too (until 0.6.0: `whistle_dictation` and `whistle-dictation`).
The model identifier `whistle` in `settings.json` is unchanged; its label is now
*Cactus Whistle*.

**One copy at a time, old or new.** The single-instance lock
(`Local\WhistleDictation.SingleInstance`) and the control pipe
(`WhistleDictation.Control.<user>`) keep their old names on purpose, so that
0.6.0 and 0.7.0 exclude each other: both would otherwise take the same key and
the same microphone. The pipe answers one new word, `version`, with the running
version. A copy older than 0.7 does not know the word and closes the connection
without answering; `control.running_version` returns `""` for that, and
`__main__` then shows a message that asks the user to quit Whistle Dictation.

**Entries left under the old name.** `system.adopt_old_name` runs once at each
start, after logging is set up. An old-named `Run` value or Start menu shortcut
is renamed when it starts this copy (the same `Run.cmd`, or `WhistleDictation.exe`
in the same folder), removed when its program no longer exists, and left alone
when it starts another copy that still exists. What it did goes to `app.log`.

**The mark.** `brand.py` draws a W that is a standing wave (`wave_points`: a
cosine with part of a triangle wave's third harmonic, so the turns stay round and
the strokes straight) and a full stop. `paint_mark` has two cuts: a bold one
below 40 pixels, and one from 40 pixels that adds the other end of the swing
behind the letter. `paint_sand_mark`, from 96 pixels, lays grains where
`sand_points` says they settle. `icon_pixmap` puts the mark on a rounded night
plate; the tray icon, the window icon and `assets/whistle.ico` all come from it.

**The window is the plate.** `MainWindow` no longer uses layouts for its three
parts. `_place` gives the string (`StringNav`), the plate and the page under it
their rectangles, and a spring (`_plate_height`) moves the border between plate
and page when the page changes: the plate takes what the home page leaves free,
84 pixels above the history and 104 above the first-run guide. The key and its
words (`hero`) are children of the plate, placed in its middle.

**Clearings.** `Plate.set_clearings` takes rounded rectangles in pixels and
`SandField` keeps the sand out of them: fresh grains never land inside, grains
inside are swept to the edge, and `settle` (animation off) simply moves them.
`Plate._line_up` asks about a third of the grains, at most, to lie along the
edges of the clearings (`SandField.form`), evenly spaced, which is what draws
the outline of the key's clearing and the line the sand rests on above the
status. The same `form` draws the mark (`Plate.show_mark`) once after each
start, the first time the key is on show: `MainWindow._open_with_the_mark` runs
when the window is first shown and when the first-run guide is finished, and does
nothing unless the plate is idle or showing that the model is loading. While the
mark is drawn the plate holds still and strews no fresh sand; any other state
(listening, a problem) lets go of it on the next frame. Sand that has fallen (the problem state) is let go of.

**Day plate.** In the light theme `Plate.set_day` switches to `DAY_TINTS`: ink
on a pale ground, with a fainter halo and no pool of light under the pointer.
The pill does not change.

**String.** `StringNav` paints one string across its width and a standing-wave
loop under the chosen name; three springs hold where the loop is, how wide it is
and how disturbed the string is. `StringTabs` puts the same string above a
stacked widget and answers to the few `QTabWidget` names the app uses, so
`SettingsDialog.tabs` kept its interface. The string swings only while its
window is the active one.

## Portable build, Start menu and model choice (0.6.0) — 22 December 2026

**Portable build.** `Build.ps1` bundles three models: Cactus Whistle (17 MB), Cohere
Transcribe 2 Nano (0.53 GB, GPU) and Parakeet TDT 0.6B v3 (0.67 GB, CPU). CPU
Whisper large-v3-turbo (1.62 GB) is no longer bundled, so that the ZIP stays under
the 2 GiB limit for a release file; every other model is downloaded in the
app under Settings → Models. With the first-start order described below, a fresh
portable copy starts on Nano when the PC has a GPU with a Vulkan driver that fits
it, and on Parakeet v3 otherwise. PyInstaller empties its output folder, so
`Build.ps1` first moves the `data` folder and the models of an existing build
aside to `dist\Whistle.kept` and puts them back afterwards. It refuses
to run while the app is running from `dist\Whistle`, and while a `.kept`
folder is left over from an interrupted build. `-LocalModels` hard-links, or
copies, every other model folder of the project's `models\` into the build, for
use on the development PC without downloading again. `PackageRelease.ps1` still
packages only the three bundled models, by name, prints the size of the ZIP and
warns at 2 GiB or more. `collect_licenses.py` now also ships
`licenses\Cohere-Transcribe-Apache-2.0.txt` and
`licenses\Cohere-Transcribe-NOTICE.txt`; the notice comes from
`models/COHERE-NOTICE.txt`, which is kept in git.

**Icon and taskbar identity.** The executable's icon is `assets/whistle.ico`,
named in the spec and written by `scripts/make_icon.py` from `ui.icon_pixmap`,
the drawing the tray icon uses (since 0.8.0 from the mark of the default design). `system.identify_application` sets the Windows
AppUserModelID (`Whistle.Dictation` in this version, `Whistle.App` since 0.7.0) before the `QApplication` is created, so the
app's windows group under its own taskbar icon, also when it runs from source.

**Start menu.** Settings → Advanced → Windows has the checkbox *Show Whistle in
the Start menu*. `system.set_start_menu` writes or removes one
per-user shortcut,
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Whistle.lnk`,
which starts this copy of the app: the executable in a portable build, `Run.cmd`
from source. `create_shortcut` and `read_shortcut` call the
shell's `IShellLinkW` and `IPersistFile` through ctypes, with the vtable slots
taken from `shobjidl_core.h`. `start_menu_enabled(root)` and
`autostart_enabled(root)` answer for this copy only: the shortcut's target, or the
command in the `Run` key, must be the one this copy would write. After the folder
has moved, or in a second copy of the app, both boxes therefore show as unticked,
and ticking one and saving replaces the old entry. The controller writes only when
a box differs from that answer, so saving other settings in one copy never removes
or redirects the entry of another. A shortcut that cannot be written is reported,
and the other settings are still saved.

**Model choice.** On the Models tab every downloaded model this PC can run,
except the one already selected, has a *Use this model* button. It sets the Speech model list of the General tab
(`SettingsDialog._use_model`), so there is one selection, and it is used after
Save. `ModelsPanel` keeps `selected`, the model running now, and `chosen`, the
one Save would write; a card's status is *Installed · in use*, *Installed ·
selected, Save to use it*, *Installed* or *Not downloaded*. The card of
`models.best_here()`, the first model in the preference order that this PC can
run, installed or not, is marked *Best for this PC*. A GPU model for which
`models.known_usable` answers False says *Needs a graphics processor this PC does
not have* and offers no download.

**First-run offer.** `models.upgrade(root, current)` returns `best_here()` when
that model needs a GPU, ranks above the model in use and is not downloaded;
otherwise None. While the first-run guide is open, the controller shows it as one
line (for example "Cohere Transcribe 2 is the most accurate model this PC can
run.") with a button such as *Download 2.4 GB…*. In the guide the line takes the
place of the quick-check button, which the top of the window has as well. Since
0.8.1 the button starts the download in the controller's own downloader and the
model is used when it is there (before, it opened Settings on the Models tab);
while a download runs, the line shows its progress and the button reads *Stop*.
The offer is not shown for the model the app is about to fetch by itself. The
controller works the offer out again after Settings closes, after settings change
and after a download ends, and never shows it once the guide is done.

**GPU questions in the background.** `__main__.main` starts a thread that calls
`models.warm_gpus`, which asks both GPU questions (GGUF and OpenVINO) once per
start through the short-lived probe process described below. `models.gpus` holds
a lock, so the thread and a window that asks meanwhile share one probe.
`gpus_known`, `known_usable`, `best_here` and `upgrade` never ask: they answer
from what is known, and the last three return None while a question is open. The
Models tab and the first-run guide use only these and look again until the
answers are there, so they never wait for a graphics driver. The first-start
choice (`recommended`) and the model note on the General tab still call `usable`,
which waits for an open question.

**First-start fallback.** `models.fallback(root, failed)` returns the first
installed and usable model below `failed` in the preference order (`cohere`,
`cohere_nano`, `turbo_gpu`, `turbo`, `parakeet`, `whisper_small`, `parakeet_en`,
`whistle`), or None when nothing is left. `recommended(root)` is `fallback(root)`
without a failed model, with `turbo` when none is installed.
`TrayApplication._fall_back` uses `fallback` when the automatically picked GPU
model cannot start. The choice only moves down, so a later start cannot climb back
to a model that failed before. The new pick is saved at once, still marked
`automatic_model` until it has run, so quitting while it loads does not bring the
failed model back at the next start.

**Doctor.** `--doctor` no longer loads a model in its own process.
`__main__.worker_check` starts an `EngineService` worker for the model, the same
process type and deadlines the app uses (90 seconds to load, then the inference
limit), waits until it is ready, sends it one second of faint noise and expects
empty text. Faint noise is used because zeros stop at the app's own silence gate
and never reach the model's voice filter. The model is loaded once. Without a
settings file the doctor checks the model a first start would use; with a saved
pick still marked automatic it checks that pick. When such a model needs a GPU
and fails, the doctor follows `models.fallback` downwards and reports each
failure under `gpu_model_warnings`. A model the user chose, or a CPU model, is
never replaced: its failure is the result.

**GPU model warm-up.** While loading, `GgufRecognizer` already made one short run
to prepare the GPU programs. It now also runs once on `WARM_SECONDS` (28) seconds
of silence, the longest piece a dictation is cut into. Running out of graphics
memory in this second run does not fail the load. Measured on the development
laptop (Intel Arc 140V): the first dictation after loading Cohere Transcribe 2
took 1.9 s after an 8-second recording before, and 0.3 s now; loading takes about
0.6 s longer. Nano was not affected (0.2 s both ways).

## One key, hands-free and the new interface (0.5.0) — 15 December 2026

**Key input.** `keyhook.py` adds a second listener beside `GlobalHotkey`: a
`WH_KEYBOARD_LL` hook for shortcuts that are a single key, which `RegisterHotKey`
cannot bind and never reports the release of. Windows removes a hook whose callback
is slow, so the callback only classifies the event and queues it; a dispatcher
thread calls the controller, and the hook is re-installed every two minutes while
the key is up. Injected events are ignored. A trigger that is a modifier (Right
Ctrl) is passed through to applications, and another key during the hold reports
an abort instead of a release; any other trigger key is swallowed. The controller
chooses the listener from the shortcut text, so both kinds share one code path.

**Gestures.** Hold records and stops on release. A release shorter than 0.3 seconds
starts a 0.45-second window: a second press locks hands-free on the same recording,
so nothing said in between is lost; otherwise the recording is dropped with a hint.

**Hands-free.** The recorder tracks speech against an adaptive noise floor. At each
pause the controller takes the audio so far as one utterance, captures the focused
field at that moment, and queues it. Utterances go through the single-flight engine
one at a time and are inserted in order; a normal dictation started meanwhile waits
its turn. Guard rails: no automatic Enter, an idle limit, a 26-second cut for
speech without a pause, and Escape drops everything queued or in flight.

**Languages.** Settings hold the languages the user speaks. With several,
`language` is None and recognizers that accept candidates (both Whisper engines)
are kept inside that list; `language.choose_language` then settles the language of
the transcript from the recognizer's report or, failing that, from function words
and letters in the text. Formatting and filler removal use that language.

**Intel GPU engine.** `ovwhisper.py` runs the OpenVINO INT8 export of Whisper
large-v3-turbo through OpenVINO GenAI's Whisper pipeline. Silence is removed with
the existing voice-activity detector first, because the model writes a word for
pure silence. The compiled model is cached under `data/cache/openvino/`. The
catalog marks the model as needing an Intel GPU.

**GGUF engine.** `transcribecpp.py` runs Cohere Transcribe 2 and Cohere Transcribe 2
Nano, each a single pinned Q8_0 GGUF file, through transcribe.cpp 0.6.0 (MIT), the
engine the Handy app uses, on a graphics processor through Vulkan. `gpu_devices`
lists the devices transcribe.cpp reports as a separate (`gpu`) or built-in
(`igpu`) graphics processor, separate first and then by memory; it is empty when
there is none or the engine is missing. `gpu_device(need)` takes the first with
room for the model file plus 20 % working space (`HEADROOM`); a device that
reports no memory counts as large enough. `GgufRecognizer` refuses to load
without such a device, with a message that tells a GPU that is too small from no
GPU, and turns the engine's out-of-memory error, while loading or while writing,
into the same kind of message. The loader passes `smaller`, the model to suggest
instead (Nano for the full model; none for Nano, so a CPU model is suggested). It
opens the model on the device and makes the first run while loading, because the
very first run on a computer prepares the GPU programs; it loads the voice filter
at the same time. When the engine stops a run early (`OutputTruncated`, also for a
run that repeats itself), the partial text is kept. Each recording passes through the Silero voice filter before decoding,
because for pure digital silence both models write stock phrases when a language
is given. The models take no vocabulary prompt, so dictionary words are applied
after recognition by near-miss correction, as for Parakeet. They report no
language: with several languages ticked the language is passed as None and
`language.choose_language` decides from the text; a fixed language the model does
not list is also left to the model. The native library lists its devices on
stderr while it loads and logs every later step, so stderr is muted while the
engine is imported and lists its devices, and the log callback is switched off.
Measurements are in [BENCHMARKS.md](BENCHMARKS.md).

**First-start model.** Only when there is no settings file yet,
`models.recommended` picks the first installed and usable model in this order:
`cohere`, `cohere_nano`, `turbo_gpu`, `turbo`, `parakeet`, `whisper_small`,
`parakeet_en`, `whistle`; with none of them it returns `turbo`, which is still the
default in `config.py`. `--download-gpu`, run by Setup, fetches Nano where a GPU
with a Vulkan driver is found and the Intel GPU Whisper model where an Intel GPU
is found; the full Cohere Transcribe 2 (2.35 GB) comes only from Settings → Models
or `--download cohere`. A fresh install on an Intel Arc laptop therefore starts
with Nano.

`models.usable` answers from `models.gpus(engine)`, which asks once per app run in
a short-lived spawned process (`_probe_gpus`) and keeps the answer, so neither the
Vulkan nor the OpenVINO GPU driver loads into the tray app and a driver fault
cannot take it down. The probe waits for the answer or for the child to end,
whichever comes first, and stops a child still running when its time is up. All
probes of one app run share `PROBE_SECONDS` (20 seconds) of waiting
(`_probe_waited`), so a hanging driver cannot hold up the start once per engine;
an engine asked after the time is used up, or whose probe does not answer within
what is left, counts as having no GPU for the run. `gpus()` keeps an empty
`_NoAnswer` list for such an engine, and `gpus_answered(engine)` tells it apart
from the answer that there is no GPU: nothing runs on a GPU that did not answer,
but nothing is decided for good from it either. For
GGUF models it also checks the memory, with the same rule as `gpu_device`. The
settings dialog asks the same cached question. Since 0.6.0 both questions are
asked in a background thread when the app starts and the Models tab does not wait
for them (see the 0.6.0 section above); a GPU model picked in the Speech model
list of the General tab still waits for a probe that has not answered yet (0.3 to
0.8 seconds measured).

A first-start model that needs a GPU and then fails to load is replaced:
`TrayApplication._fall_back` loads `models.fallback(root, failed)`, the next
installed model below the failed one in the order and never one above it (since
0.6.0; before that, `recommended(root, exclude=…)`), keeps a waiting dictation
queued for it, and says so in the status line. It does this only while `settings.automatic_model` is set and before any
model has loaded in this run. A first start sets the flag with the recommended
model; it is saved with any settings save, so a quit or crash during the first
load leaves the pick automatic for the next start. Only a successful load or a
user's pick of a model clears it: `_apply_settings(new, chose_model=…)` treats a
changed model as a pick, `edit_settings` also a model changed in the dialog that
equals the one now running, and `voice_check` also choosing the model that is
still loading. A saved choice is never swapped, and a failure after the model has
run goes through Retry as before. A recording, queued
dictation or hands-free segment made while the failed model loaded is relabelled
with the new model, so history names the model that wrote it. The new model is
saved at once, still marked automatic until it has run (since 0.6.0; before that,
once it was ready, or at once if a settings file already existed), so the
next start does not try the failed model again. An automatic GPU pick that loads
is saved too, even without a settings file, so a later start keeps it after a
passing failure (Retry) instead of switching models for good; an automatic CPU
pick, which never falls back, leaves no settings file, as before. `_save_model_choice` writes only
the model and its flag onto the saved settings, never a shortcut given with
`--hotkey` for one launch. If starting the next model itself raises, the error is
shown as usual, without another fallback. A settings
dialog that was open during the switch and is saved without a model change keeps
the new model: `edit_settings` compares the dialog's model with the one it was
opened with, not with the current one.

`--doctor` with no settings file checks the same first-start choice; with a saved
pick still marked `automatic_model` it checks that saved pick, as the app would
load it. Since 0.6.0 it loads the model once, in a real speech worker
(`worker_check`, through `EngineService`, with the worker's 90-second load
deadline), and makes its check there with one second of faint noise, so a driver
crash or hang ends only the worker and no model loads in the doctor's own
process. From a GPU model that fails it moves down the order as the app does and
lists the failed models under `gpu_model_warnings`.

**Text delivery.** `capture_target` now accepts a focused control in another
process when it is a child of the foreground window (Store apps) and a window
that reports no focused control; a dictation whose start has no identifiable
field resolves its target when the text is ready. `ensure_target` still verifies
window, control and process before every packet. Delivery methods are typing,
three paste keystrokes, and copy-only; `paste_last` re-delivers the last text.

**Interface.** `theme.py` holds the palettes and the one style sheet; widgets name
a style instead of carrying colours, and `tests/test_theme.py` keeps every text
colour at a contrast of at least 4.5:1. The overlay is a frameless, never-focused
pill with a state (listening, hands-free, working, done, problem), a ribbon of
grains and a language badge; temporary messages expire into a callback or hide.
`stats.py` keeps word counts and durations, never text.

**Motion.** `motion.py` has one frame clock for the whole interface and springs
that widgets move towards a target; the clock runs only while something is moving.
With animations switched off (Windows *Animation effects* off, the environment
variable `WHISTLE_MOTION=off`, or Qt's offscreen platform used by the tests) every
spring jumps to its target at once, so a state change is complete when the call
returns. `plate.py` simulates a few thousand grains on a vibrating plate with
numpy: each grain is pulled towards the still lines of the current figure and
shaken in proportion to the microphone level, and the widget draws them into a
trail buffer that fades from frame to frame. The plate stops its own frames when
the window is hidden or the sand is at rest. `widgets.py` holds the controls that
paint themselves because a style sheet cannot animate: buttons, the string, the key
cap, the counting numbers and the page fade. The overlay reports what it
shows through one signal, and the controller passes that and the microphone level
to the plate. Only while the overlay shows nothing does the controller use the
plate for news of its own: the speech model is loading, or failed to load.

**Quick check.** `SelfTestDialog` exercises the real key hook (the controller
routes key events to it while it is open), a real microphone stream that is
discarded, and real typing and pasting into its own text box, comparing what
arrived and whether the clipboard was restored.

## Handy parity update (0.4.0) — 7 December 2026

New modules and the boundaries they keep:

| Module | Role |
| --- | --- |
| `models.py` | Catalog of the offline models; pinned revision and SHA256 per file; download, verify, remove, load; what this computer's GPU can run; the model a new copy fetches by itself and the state of that download. `engine.load_recognizer` delegates here. |
| `vad.py` | Silero VAD from faster-whisper; `FilteredRecognizer` wraps Whistle so every model decodes voiced audio only. |
| `sidecar.py` | `SideRunner` runs recordings through other models in short-lived `EngineService` workers, one model at a time; used by re-transcription and the voice check, never touching the dictation worker or session. |
| `history.py` | Recent dictations; audio in memory under a 96 MB budget; optional text-only `data/history.json`. |
| `postprocess.py` | Optional AI clean-up (OpenAI-compatible chat endpoint) and rewrite command; runs on a worker thread and reports back through a Qt signal; output reduced to one line. |
| `clipboard.py` | Optional paste: message-only owner window, snapshot of memory-based formats, clipboard-history exclusion formats, focus checks, sequence-checked restore. |
| `control.py` | `QLocalServer` restricted to the current user; fixed verbs; second launches write to the pipe synchronously. |
| `system.py` | Core Audio speaker mute (vtable slots checked against the SDK headers) and the HKCU Run value. |
| `feedback.py` | Synthesized cue themes with volume, or user WAV files. |

Controller changes: the session gains `SLEEPING`, and `start(early=True)` lets a
recording begin while the model loads or sleeps; the audio is queued and
submitted when the worker reports ready. Results go through optional
post-processing while the session stays `PROCESSING` (so Escape and cancel still
apply), then delivery (type or paste, optional Enter) and history. Escape and the
AI shortcut are separate `GlobalHotkey` listeners with their own ids, held only
while needed. Engine failures keep the recording as a history entry.

## Handy-style update (0.3.0) — 7 December 2026

Behaviour adopted from the open-source Handy dictation app, reimplemented here:

- **Parakeet recognizer.** `parakeet.py` loads the pinned Parakeet TDT 0.6B v3
  ONNX INT8 export through onnx-asr in the same isolated worker, after checking the
  SHA256 of all five files. Parakeet has no voice-activity filter, so audio first
  passes through the Silero VAD bundled with faster-whisper and only voiced spans
  are decoded. `engine.load_recognizer` is the single loader for the worker,
  `--doctor`, `--transcribe` and `scripts/compare_recognizers.py`. Since 0.6.0
  `--doctor` no longer calls it itself: it starts the worker, which does.
- **Hold-or-toggle shortcut.** `RegisterHotKey` reports only presses, so after each
  press the hotkey thread polls the main key with `GetAsyncKeyState` and emits a
  release signal with the hold time. The controller only lets the release that
  belongs to the press which started the current recording stop it; a hold of
  0.3 s or more stops on release, a shorter tap keeps recording.
- **Correction before formatting.** `correction.py` (ported from Handy, MIT) applies
  near-miss vocabulary correction and filler/stutter removal in the worker, before
  exact replacements and cleanup. `engine.recognize_samples` returns the raw text so
  benchmarks score recognition without this clean-up.
- **Sound cues.** `feedback.py` synthesizes two short tones, writes them under
  `data/sounds/` and plays them asynchronously. The start cue plays after the
  microphone has opened.

On the development machine, seven generated English clips (98.7 s) took 8.4 s with
Parakeet and 41.0 s with Whisper Turbo after warm-up; Turbo's beam size 1 was not
faster. Whisper Turbo stays the default until Parakeet is measured on the user's
own voice and accent.

## Whisper Turbo update — 7 October 2026

_Historical; the 0.3.0 and 0.4.0 sections above supersede its open items: Turbo download, inference and latency were later verified on the development machine. Since 0.6.0 the portable build no longer bundles this model; see the 0.6.0 section at the top._

New source installs default to `turbo`: a revision-pinned
Whisper large-v3-turbo CTranslate2 checkpoint, loaded on CPU with INT8 through
faster-whisper in the existing serialized worker. The download verifies the
1.62 GB `model.bin` against its upstream SHA256; runtime loading is offline.
Settings can select the original Whistle recognizer as a compact fallback.

The app bundles the inference runtime and model in portable builds. The Windows
bundle therefore grows by about 1.6 GB. The current build environment cannot
reach PyPI or Hugging Face, so dependency installation, checkpoint download,
portable rebuild, inference latency, and live speech accuracy remain unverified.
The previous v0.1.0 release remains the Whistle-only build until a verified new
portable release is produced. Source-level personal-voice WER comparisons require
examples selected by the user; no meeting recordings are automatically collected.

Baseline: 5 October 2026. This document describes the implemented Windows
dictation prototype and the work required to establish reliable use on the
intended computer. Implementation and automated contracts are distinct from
microphone quality and application compatibility, which require desktop trials.

Final source validation passed 156 tests plus 19 subtests in 3.80 seconds;
Ruff and dependency checks were clean. The final rebuilt Windows AMD64 portable
executable passed doctor and offscreen smoke checks. These checks include the
current shared-memory transport and settings guards. Detailed verification is
recorded in [VALIDATION.md](VALIDATION.md).

## Product contract

The primary interaction is: select a text field, press the global shortcut,
speak, press the shortcut again, and receive the final transcript in that same
destination. The application stays in the Windows notification tray. A passive
indicator shows listening and processing without deliberately activating a
window. Recognition runs locally after explicit setup downloads.

The first release processes completed recordings. It supports configurable
language, microphone, shortcut, personal dictionary, deterministic phrase
replacements, and optional punctuation cleanup. Whistle supports English,
German, French, Spanish, Italian, Dutch, and Polish; automatic detection is
available. Translation and the separate meeting-caption product belong to a
later application.

| Requirement | Implemented behavior | Owner |
| --- | --- | --- |
| R1: Global toggle shortcut | Default `Ctrl+Alt+Shift+Space`; configurable; native registration reports conflicts | `win32.py`, `app.py` |
| R2: Preserve target focus | Capture original native foreground/control/process; indicator requests no focus | `win32.py`, `ui.py` |
| R3: Bounded microphone capture | Native-rate mono float32; duration and sample budget; automatic stop on capacity | `audio.py`, `app.py` |
| R4: Offline speech recognition | Explicit local weights/DLL; one persistent serialized worker | `runtime.py`, `engine.py` |
| R5: Long recordings | Resample once to 16 kHz; exact sample coverage in clips of at most 28 seconds | `audio.py`, `engine.py` |
| R6: Insert final text | Unicode `SendInput`; check unchanged focus before/after bounded batches | `win32.py`, `app.py` |
| R7: Controlled failure | Keep transcript for review; avoid automatic retries after partial insertion | `app.py`, `win32.py` |
| R8: Personal vocabulary | Forward decoding keywords; apply deterministic single-pass replacements | `config.py`, `text.py`, `engine.py` |
| R9: Cancellation | Discard capture or replace inference worker; invalidate request identity | `session.py`, `app.py`, `engine.py` |
| R10: Minimal retained data | Settings and operational logs on disk; latest transcript in memory | `config.py`, `app.py` |
| R11: Explicit lifecycle | Single instance; close window to tray; Quit releases devices/hotkey/worker | `__main__.py`, `app.py`, `win32.py` |
| R12: Reviewable evidence | Hardware-free tests, doctor, offscreen smoke check, desktop acceptance matrix | `tests/`, `__main__.py`, `ACCEPTANCE.md` |

## Component and execution boundaries

```mermaid
flowchart LR
    User[User selects text field] --> Native[Win32 shortcut thread]
    Native -->|Qt signal| Controller[Qt tray controller and Session]
    Controller --> Indicator[Passive listening indicator]
    Controller --> Recorder[PortAudio microphone callback]
    Recorder -->|Copied bounded native-rate samples| Controller
    Controller -->|One owned float32 copy| Shared[Per-recording shared memory]
    Controller -->|Request ID, mapping name, settings| Requests[Bounded metadata queue]
    Requests --> Worker[Isolated persistent speech process]
    Shared -->|Read-only array view| Worker
    Worker --> Resample[soxr HQ to 16 kHz]
    Resample --> Segment[Silence gate and clips at most 28 s]
    Segment --> Model[Local Whistle model and native DLL]
    Model --> Format[Deterministic cleanup and replacements]
    Format -->|Progress / final text / error| Controller
    Controller -->|Valid request and unchanged native target| Delivery[Unicode SendInput]
    Delivery --> Field[Original active text destination]
    Controller --> Preview[Last transcript and explicit Copy]
    Config[Validated settings.json] --> Controller
    Runtime[Verified local model/runtime] --> Worker
```

The Qt main thread owns widgets, session state, microphone lifecycle, response
polling, and text delivery. It polls every 100 ms. The hotkey listener owns its
Win32 message loop on a dedicated daemon thread and emits Qt signals for the
press and, after polling the key, its release; it does not manipulate widgets. PortAudio owns audio callbacks. Callbacks copy samples
from reusable device buffers under a lock and enforce capture limits, without
model calls or stream lifecycle operations.

The speech process starts using Windows-compatible `spawn`. It imports Needle
after configuring local paths and telemetry settings, verifies artifacts, and
loads one Whistle instance. It handles one recording at a time. Process
isolation contains a native crash and lets cancellation/timeout terminate an
unresponsive native call. The publisher runtime has global state and is not
thread-safe; using one serialized model process respects that constraint.

The request queue has one slot and the service rejects concurrent submissions.
The parent owns one shared-memory block for the active recording and copies
validated contiguous float32 audio into it once. The queue carries only the
mapping name, sample count/rate, overflow flag, settings, and unique recording
ID. The worker attaches a read-only NumPy view and closes that attachment before
sending a final result or error. The parent releases its allocation after a
matching result/error or failed submission; cancellation, timeout, crash, and
shutdown terminate/join the child before releasing active audio. Queue teardown
also closes the parent's unused reader before scheduling feeder shutdown so
blocked metadata writes can finish after worker termination, waits up to
0.5 seconds for the feeder, and closes the writer once it has stopped.

Progress updates and final results are accepted only while the controller is
processing that same recording ID. Native target handles remain in the UI
process; the worker has no text-delivery capability. Audio is not serialized
through `multiprocessing.Queue`. A concrete large-audio cancellation stress
found that this older approach could strand a feeder thread and retain its
audio buffer, which motivated the shared-memory transport.

## Session lifecycle

```mermaid
stateDiagram-v2
    [*] --> LOADING
    LOADING --> READY: worker ready
    LOADING --> ERROR: startup failure / timeout
    READY --> RECORDING: hotkey or microphone preview
    RECORDING --> PROCESSING: stop / capacity reached
    RECORDING --> READY: cancel / too short / capture failure
    PROCESSING --> READY: valid result retained or delivered
    PROCESSING --> LOADING: cancel and replace worker
    PROCESSING --> ERROR: worker failure / timeout
    READY --> ERROR: worker exits
    RECORDING --> ERROR: worker failure
    ERROR --> LOADING: Retry engine
    LOADING --> CLOSED: Quit
    READY --> CLOSED: Quit
    RECORDING --> CLOSED: Quit
    PROCESSING --> CLOSED: Quit
    ERROR --> CLOSED: Quit
    CLOSED --> [*]
```

At recording start the controller captures the target and snapshots settings.
Changes apply to the next recording. A recording below 150 ms is discarded.
The preview button records without an insertion target, so the result remains
in the app for inspection. Repeated shortcuts during processing are rejected
with a status notice rather than starting another capture.

Recording cancellation aborts the microphone and discards its buffers.
Processing cancellation clears the target/ID, destroys the worker, releases
shared audio and queues, and loads a new worker. The app remains unavailable
until that worker reports
ready. A timeout or crash enters `ERROR`; Retry engine starts a fresh worker.
If initial shortcut registration conflicts, settings and microphone preview
remain available so another shortcut can be chosen. Startup has a 90-second
service deadline; per-recording inference defaults to
180 seconds and settings permit 15–600 seconds.

Closing the main window hides it; the tray app continues running. Quit closes
the session, unregisters the shortcut, discards active capture, terminates the
worker, and hides the tray. A named per-Windows-session mutex prevents duplicate
instances. Installation does not add a startup task or run the app at boot.

## Audio correctness and resource budget

`CapturedAudio` contains one-dimensional float32 samples, their original integer
sample rate, and an input-overflow flag. The recorder queries the selected
device's default rate and requests one input channel. It starts and stops the
device only around a recording. Callback and lifecycle locks prevent buffer
mutation during teardown. A stopped recorder releases chunk references;
failure paths close the stream. No audio file is written for normal dictation.

The effective capture length is:

```text
sample_count <= min(native_sample_rate * configured_seconds, 24,000,000)
native float32 sample storage <= 96,000,000 bytes
```

Settings expose 10–900 seconds, defaulting to 300. The absolute sample budget
can stop a high-rate microphone earlier: 24 million samples are 500 seconds at
48 kHz, or 125 seconds at 192 kHz. The UI reports that recording capacity was
reached and processes the retained audio. The 96 MB bound covers raw samples;
chunk-object overhead, transient concatenation, the shared-memory copy,
validation/resampling buffers, per-clip native conversion, Qt, and model
allocations add to process memory. The worker views shared pages rather than
receiving a separately serialized native-rate array. Capture and shared-memory
copy can coexist briefly, so shared transport still does not eliminate all
audio copies.
It is not a 96 MB total-application memory guarantee. At the default 300-second
limit and 48 kHz, native samples occupy about 57.6 MB.

Resampling happens once in the worker using soxr HQ. Whistle receives contiguous
mono float32 at 16 kHz. Its native limit is 480,000 samples, or 30 seconds. The
application uses at most 448,000 samples, or 28 seconds, for margin.

For each full clip, segmentation searches its last three seconds for the
lowest-energy 200 ms window, sampled at 20 ms intervals. It places the cut at
the window midpoint and prefers the latest tie. A cut cannot occur before
eight seconds into a full clip. Every input sample belongs to exactly one
segment, including a short final tail, with no overlap or dropped samples.
This reduces cuts inside speech; it does not ensure sentence or word boundaries.
The model may still miss a word divided by a cut. Only the application sample
coverage is guaranteed by tests.

Silence detection checks overlapping 100 ms windows with a 50 ms step and a
default RMS threshold of 0.001, approximately -60 dBFS. Short quiet speech does
not disappear into a whole-recording average. This is a conservative amplitude
gate rather than voice activity detection; quiet speech and background noise
need evaluation on real devices. Entirely silent recordings skip inference;
silent clips are skipped while progress still tracks segmentation.

Input overflow preserves the transcript for manual review and suppresses
automatic insertion. If any segment fails or returns invalid output, the whole
recording returns an error; an incomplete combined transcript is not inserted.

## Text delivery and focus boundaries

The original target records the root foreground HWND, focused child HWND, and
process ID. Target capture rejects absent focus, unrelated controls, and active
native menus/move loops. Before delivery, and before/after each bounded input
batch, the adapter verifies that both windows still exist, the root remains
foreground, child focus matches, ownership matches, and process identity has
not changed. It does not deliberately activate or restore another window.

Input uses UTF-16 Unicode packets via `SendInput`, with bounded batches of at
most 128 code units and supplementary-character surrogate pairs kept together.
It waits up to 1.5 seconds for Ctrl/Alt/Shift/Windows modifiers to be released.
It emits text key events, with no Enter, Tab, shortcut, or paste operation.
Normal automatic delivery preserves the clipboard. Explicit Copy intentionally
replaces clipboard text. Cleanup removes control characters before and after
replacements; the native adapter rejects unsafe controls and invalid surrogates
before producing events.

Failure retains the transcript in the app. A partial `SendInput` result is
reported without automatic retry because retry could duplicate a delivered
prefix. Windows can block input into elevated applications. Successful event
queueing is not proof that a particular editor accepted the text.

These checks operate at the Windows native-control level. Browsers and Electron
apps can use the same HWND for multiple visual text fields, browser tabs, or
document contents. Moving between such fields may evade the native focus check.
The app also does not inspect semantic editability or password-field state.
Focus checks and `SendInput` are separate operations, so a remaining race exists
between validation and delivery; there is no atomic Windows transaction here.
Stay in the selected field while a recording processes. Application-specific
UI Automation or browser integration would be a separate hardening phase.

## Configuration, artifacts, and data handling

The app root defaults to the repository directory in development and the
executable directory for a packaged build. A `--root` argument selects a
different portable root.

| Path beneath root | Purpose | Retention |
| --- | --- | --- |
| `models/whistle.cact` | Verified model weights | Persist until removed |
| `models/libneedle.dll` | Extracted architecture-specific native runtime | Persist until removed |
| `models/manifest.json` | Revisions, architecture, artifact hashes | Persist until removed |
| `.cache/` | Setup downloads and development test artifacts | Local cache |
| `data/settings.json` | Shortcut, device, language, dictionary, formatting, timeout, speech model | Persisted when you save (Settings, the first-run guide, Compare models) and when the app keeps a speech model it picked (a GPU model that has run, or a fallback) |
| `data/app.log` and backups | Operational status, durations, character counts, exception classes | Rotating: 256 KB plus two backups |

The settings loader rejects unknown fields and validates resource limits,
supported languages, dictionary contents, and replacement contents. Save writes
and flushes a temporary UTF-8 JSON file, then atomically replaces the previous
file. Changing a shortcut registers the new shortcut before releasing the old
one; a failed registration/save leaves the previous shortcut available.

Normal dictation keeps audio only in process memory and displays the latest
transcript in memory until replaced, cleared, or closed. Application operational
logs exclude transcripts, samples, dictionary phrases, and window titles.
Transcript Copy is an explicit user action. The command-line WAV transcription
mode prints its result to stdout; redirecting it is a separate chosen retention
path. The app does not automatically import existing meeting recordings.

Setup fetches the pinned `cactus-needle==3.1.0` native wheel and Whistle weights
using immutable publisher revisions and expected SHA-256 hashes. Downloads use
partial files and activate only after verification. The DLL is extracted from
its exact expected archive member. The manifest records the installed library
digest, and startup rechecks weights/library bytes against pinned expected
hashes and checks architecture. See
[runtime findings](runtime-findings.md) for artifact identities and sources.

Before Needle import/model creation the runtime sets `NEEDLE3_LIB_PATH` and
explicit local weights, plus `NEEDLE_TELEMETRY=0`, `DO_NOT_TRACK=1`,
`HF_HUB_DISABLE_TELEMETRY=1`, and `HF_HUB_OFFLINE=1`. Runtime operation requires
no transcription service or API key. Setup still needs the network. These
settings are not a firewall sandbox; offline operation should also be tested
with connectivity disabled.

## Delivery phases and release gates

| Phase | Deliverable and rationale | Current state | Exit evidence |
| --- | --- | --- | --- |
| 0: Integration contract | Verify actual Windows wheel, architecture, API, sample limit, and offline overrides | Implemented; Windows AMD64 native doctor verified | Pinned artifacts and `runtime-findings.md`; doctor loads model and recognizes synthetic silence |
| 1: Native adapter | Shortcut registration, stable native target capture, Unicode delivery, single instance | Implemented; fake-native contracts and real hotkey startup verified | Real Notepad/browser/editor insertion trials remain |
| 2: Audio pipeline | Native-rate capture, bounded storage, overflow, resampling, exact segmentation | Implemented; 25 audio tests verified | Synthetic tests plus live microphone/device trials |
| 3: Speech service | Persistent serialized model worker, owned shared audio, request identity, deadlines, crash recovery | Implemented; native recognition and shared-memory cancellation stress verified | Repeated live dictation/native desktop cancellation trials remain |
| 4: Tray product | Settings, passive indicator, preview, transcript recovery, cancel/retry/quit | Implemented; controller tests and source/packaged offscreen smoke verified | Manual desktop interaction remains |
| 5: Target-machine acceptance | Evaluate own voice and actual applications, calibrate latency and memory | Manual/data evaluation outstanding | Completed `ACCEPTANCE.md` matrix and 100–200-clip scorecard |
| 6: Distribution | Repeatable setup/launch/doctor and optional packaged build | Final portable AMD64 executable rebuilt; packaged doctor/offscreen smoke verified | Clean-machine install rehearsal and ARM64 validation remain |
| 7: Recognition adaptation | Fix vocabulary or recurring recognition gaps using evidence | Future; baseline required first | Held-out comparison improves measured errors without regression |

The prototype is ready for controlled local evaluation once setup and doctor
succeed. It is not yet established as compatible with every Windows textbox.
Live microphone capture and native insertion acceptance remain outstanding
until their dedicated trials are recorded.

## Known risks and next decisions

| Risk | Current containment | Next evidence or change |
| --- | --- | --- |
| Recognition errors in accent, noise, names, or numbers | Explicit language, personal dictionary, preview | Baseline dataset and critical-token score |
| Semantic focus changes under one browser/Electron HWND | Native identity checks; retain result on detected changes | Manual same-window tests; evaluate UI Automation/browser integration |
| Partial or rejected keyboard delivery | No automatic retry; full transcript available for review | Native app matrix and integrity-level checks |
| Callback/device loss | Overflow flag, bounded recording, stream cleanup | Disconnect/reconnect and permission-denial trials |
| Native engine crash or hang | Isolated worker, deadlines, retry | Repeated native sessions and resource stress |
| Peak process memory exceeds raw sample budget | 24-million-sample cap, single active request, owned shared-memory audio | Measure process working sets/private commit, transient copies, and mapping release |
| Clip boundary truncates a word | Low-energy boundary selection, no repeated overlap | Boundary-focused speech corpus and human review |
| Quiet phrase passes/fails RMS gate incorrectly | Short-window conservative gate | Microphone/noise calibration; optional dedicated VAD later |
| Shortcut conflict or device index changes | Clear registration failure and device choice | Startup/hot-plug trials; friendly device identity persistence later |
| Package/runtime changes | Pinned version, revisions, integrity checks | Deliberate upgrade with repeat acceptance |

Use decoding keywords and phrase replacements before considering model
training. They have different effects: keywords influence recognition;
replacements change the resulting text deterministically. Speech adaptation
requires a verified Whistle audio/transcript training and export path, which
this project has not established. Needle's text/tool-call fine-tuning workflow
does not provide that path. After collecting a baseline, isolate reproducible
speech errors, reserve speakers/sessions for held-out evaluation, and assess
training feasibility as a separate project. Meeting translation should reuse
tested capture/recognition pieces while adding its own audio transport and
translation architecture.
