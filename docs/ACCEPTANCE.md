# Whistle acceptance and evaluation

Baseline: 5 October 2026. This checklist establishes whether the implemented
prototype meets the user's dictation needs on their Windows machine.
Quantitative criteria below are initial engineering targets, not measured
accuracy, compatibility, latency, or memory claims.

## Evidence boundaries

Automated tests exercise synthetic audio and fake microphone/native/model
adapters. They establish application contracts without recording a real
microphone or typing into another application. The audio suite currently has
25 passing tests, including real soxr tone/duration verification. The other
suites cover settings, formatting, session identity, worker behavior, runtime
integrity, native input contracts, and the real offscreen Qt controller using
fake peripherals. Final source validation passed 156 tests plus 19 subtests in
3.80 seconds. Ruff and `pip check` were clean, and the final source offscreen
real Qt/native-hotkey/spawned-worker smoke check succeeded. See
[VALIDATION.md](VALIDATION.md) for the consolidated run record.

`--doctor` verifies artifacts, loads the actual model, transcribes synthetic
silence, and lists input devices. Listing a microphone does not prove capture
works. `--smoke-test` creates the Qt controller, registers a hotkey, loads the
worker, and exits cleanly when ready; it neither captures live audio nor invokes
native insertion. Record the observed outcomes rather than inferring them from
available commands. Since 0.6.0 the doctor loads the model once, inside the speech
worker as the app does, and sends it one second of faint noise instead of digital
silence; the expected result is still empty text. Its reported load time now
includes starting the worker, so it cannot be compared with the load time below.

The local Windows AMD64 doctor has succeeded: actual model load took 65 ms,
one second of synthetic silence returned empty text, input devices enumerated,
and the native `INPUT` structure was 40 bytes. The offscreen real Qt/native
hotkey/spawned Whistle worker/startup/shutdown check also succeeded, using
`Ctrl+Alt+Shift+F24` as an isolated test shortcut.

A generated Windows SAPI English WAV was recognized exactly as: “This is a
test of local voice dictation. Please schedule a meeting for tomorrow morning.”
Its reported first-token time was 797.8 ms and decode throughput 140.5 tokens
per second in that one local CPU run. This checks actual speech inference;
synthetic speech and model counters do not establish the user's voice accuracy,
live microphone behavior, stop-to-editor latency, or a general performance
benchmark. Live microphone recording and native insertion remain unvalidated.

The updated engine suite has 42 passing tests. Transport checks include a real
generated-speech shared-memory result and immediate cancellation with a 32 MB
audio buffer using both ordinary settings and maximum-size settings metadata
above 64 KB. The queue stress probe finished with only `MainThread`, with no
retained feeder thread. These checks establish transport teardown for those
tested cases; native desktop cancellation and microphone trials remain separate.

The longer generated-speech pipeline check used a 51.1114-second, mono 22,050 Hz
WAV. Actual resampling, segmentation, recognition, and formatting produced two
segments in 10.976 seconds, with 25.7 ms model load. Normalized WER was 1.87%
using casefolded Unicode word tokens with punctuation ignored; the observed
error was “tomorrow” rendered as “to morrow.” No omitted/repeated words at the
segment boundary were observed in that sample. Reproduce it with
`scripts/VerifySpeech.ps1`; its aggregate report is
`.cache/speech-validation.json`. This is one synthetic fixture, with pipeline
timing that excludes live capture, transport, and insertion.

The final rebuilt AMD64 portable executable, including the latest shared-memory
transport and settings validation, passed both doctor and offscreen smoke
checks with exit code 0. Its executable SHA-256 is
`3FE7B422955074D72C01F1833C174CE3A0D4EDF9E840E4E4306114808BA946FF`.
These checks establish packaging/startup on this machine rather than live
dictation compatibility. A clean-machine setup trial and ARM64 runtime execution
remain separate acceptance work.

| Evidence item | Result to record | What it establishes |
| --- | --- | --- |
| Automated suite | Command, test totals, failures, platform | Application contracts exercised by tests |
| Doctor | JSON report, architecture, model/runtime versions | Actual native initialization and synthetic-silence inference |
| Offscreen smoke | Exit code and output | Qt/hotkey/worker startup and cleanup |
| Live microphone preview | Device, speech phrase, transcript | Real capture plus native recognition |
| Native text insertion | Application/build, field, typed outcome | Real end-to-end destination compatibility |
| Speech evaluation | Dataset version, settings, WER, critical tokens | Recognition quality for intended voice and environment |
| Performance | Hardware, duration, quantiles, combined memory | Actual responsiveness and capacity |
| Offline trial | Network disabled, successful end-to-end flow | Local operation after setup |

A useful reproducible test command from the repository root is:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --basetemp .cache\pytest-acceptance
```

Use a fresh `--basetemp` location for each retained acceptance run. Follow
README instructions for dependency setup and the doctor/smoke launch scripts.

## End-to-end check without a microphone — 22 December 2026

A real end-to-end check was run on 22 December 2026 without a physical
microphone, with the app run from source (not the built program). Recorded speech was played into a VB-Audio virtual cable. The app
recorded the cable's output as its microphone, transcribed it in its speech worker
and showed the text. This is the **Test microphone** path, so nothing was typed.
English and German were both ticked.

| Clip | Length | Words wrong with Cohere Transcribe 2 and with Nano |
| --- | --- | --- |
| English, synthetic voice | 8 s | 0 of 15 with both models |
| English, audiobook | 24.5 s | 0 of 64 with both models |
| German, audiobook | 19 s | 0 of 32 with both models |

The text was there 0.2 to 0.8 s after stopping. Typing into another application
was not checked: Windows did not let the test window take the foreground, so
nothing was typed. Physical key presses, a live microphone, and typing and pasting
into real applications still need the in-app **Quick check** by a person.

## Automated contract matrix

| Area | Cases covered | Test source |
| --- | --- | --- |
| Audio capture | Copied callback buffers; exact time/sample budget; overflow; restart; empty capture; abort/discard; start/stop/callback failure cleanup | `tests/test_audio.py` |
| Segmentation | Silence-aware boundary; short final tail; clips within 28 seconds; exact concatenation back to original samples | `tests/test_audio.py` |
| Resampling and silence | 48-to-16 kHz tone/duration; contiguous float32; empty/all-quiet input; short quiet phrase inside long silence | `tests/test_audio.py` |
| Native destination | Foreground/child/process changes; closed targets; focus change between batches | `tests/test_win32.py` |
| Input encoding | UTF-16, supplementary characters, bounded batches; rejected controls/surrogates; held modifiers; partial send without retry | `tests/test_win32.py` |
| Native lifecycle | Hotkey parsing/conflicts/dispatch/unregister; single-instance handle cleanup; Windows ABI sizes | `tests/test_win32.py` |
| Settings | Defaults, Unicode roundtrip, field validation, malformed input, atomic-save failure preserving prior settings | `tests/test_config_text_session.py` |
| Formatting | Conservative punctuation, whole-phrase replacements, non-cascading replacement, Unicode matching, control removal | `tests/test_config_text_session.py` |
| Session | Valid transitions, cancellation invalidating prior IDs/targets, stale response rejection, closed state | `tests/test_config_text_session.py` |
| Worker service | Single flight; language/keywords/progress; malformed output/errors; deadlines; crash/termination cleanup; startup failure; shared-audio ownership/release | `tests/test_engine.py` |
| Runtime | Verified cached download, integrity failure preserving prior file, corrupt artifact rejection, offline/local environment | `tests/test_engine.py` |
| GGUF engine (fake engine and voice filter) | Catalog pins one `.gguf` file per model with SHA256 and size, marked as needing a GPU and taking no vocabulary prompt; loader opens the pinned file; no GPU device refuses loading and marks the models unusable; a missing engine marks them unusable; first run and log switch-off during loading; silence never decoded; language passed through, a language the model does not list left to the model; preference among the GPU models on first start | `tests/test_recognizers.py` |
| Tray controller | Preview isolation; exactly-once result handling; stale/cancelled result rejection; overflow/manual recovery; settings snapshots; indicator flags; cleanup and retry | `tests/test_app.py` |

These tests do not establish browser DOM identity, actual `SendInput` behavior
under another application's integrity level, microphone driver behavior, or
recognition accuracy on speech.

## Manual application compatibility

Record the application version and actual Windows build. Start with a short
sentence containing plain English, punctuation, a number, and a dictionary
name. Use the same phrase and settings across apps where possible. Repeat each
supported field at least five times before declaring it accepted.

| Application / field | Required trial | Expected result | Status |
| --- | --- | --- | --- |
| Notepad | Empty field, mid-line cursor, selected text | Text enters once at current selection; indicator does not activate | Pending |
| VS Code | Ordinary editor; search input; editor with an active selection | Unicode delivery accepted; selection behaves as normal typing | Pending |
| Edge or Chrome | Plain `input`, `textarea`, contenteditable editor | Text appears once; no submission; native focus remains usable | Pending |
| Browser focus changes | Switch tab or visual field during recording/processing | Observe/document same-HWND limitation; do not claim semantic focus protection | Pending |
| Microsoft Word | Body paragraph, mid-sentence cursor, selected text | Text enters at selection; punctuation/spacing remain acceptable | Pending |
| Electron app | VS Code or another intended Electron app, main editor and secondary field | Assess Unicode support and same-HWND focus limitation | Pending |
| Elevated application | An elevated disposable text editor from a normal app process | Blocked/partial delivery reported; no automatic retry; transcript available | Pending |
| Non-editable target | Focused ordinary application surface without a textbox | Observe result; no semantic editable-field detection is claimed | Pending |

For native controls, changing the foreground window, focused child, process, or
closing the destination must prevent further insertion and retain the
transcript. For browser/Electron visual fields sharing an HWND, this guarantee
does not apply. Remain in the chosen visual field for supported dictation.
Test with disposable text; successful event submission is not an assertion
that every application handles the packets correctly.

For each ordinary insertion trial, record:

1. Existing clipboard text before and after; it should remain unchanged (with
   **Paste it**, it should be restored within a second and the dictation should not
   appear in Win+V history).
2. Whether a modifier was held after stopping; delivery should wait briefly or
   report a timeout with transcript retained.
3. Whether Enter, Tab, paste shortcuts, or form submission occurred; with default
   settings none is emitted. With **After inserting** set, exactly one Enter or
   Ctrl+Enter follows a complete insertion and none follows a failed one.
4. Whether the text appears once, with the expected trailing-space preference.
5. Whether opening the app reveals the same final transcript and status.

## Lifecycle and failure trials

| Scenario | Expected acceptance behavior | Status |
| --- | --- | --- |
| Launch / second launch | One tray instance; a second plain launch shows the running window | Command-line hand-off verified with `--cancel`; plain launch pending |
| `--toggle` from a launcher hotkey | Dictation starts in the focused field and stops on the next `--toggle` | Pending desktop check |
| Escape during recording, transcription and AI clean-up | Dictation cancelled; Escape works normally in other apps afterwards | Registration contracts tested; desktop check pending |
| Paste method in Notepad, a browser and an Electron app | Text pasted once; clipboard restored; not listed in Win+V history | Fake clipboard verified; live check pending (build environment denies clipboard access) |
| Copy something during the 0.6 s after a paste | Your new copy is kept | Fake clipboard verified; live check pending |
| AI clean-up with Ollama stopped | Plain transcript inserted after the timeout, history notes "AI skipped" | Unreachable-server fallback tested; live check pending |
| Keep the microphone open | First word not clipped; microphone icon shows while the app runs | Fake stream verified; live microphone pending |
| Mute speakers while recording | Speakers muted during recording and restored after stop, cancel and quit | Core Audio read/write probed; live check pending |
| Unload after idle, then dictate | Text arrives once the model reloads | Controller contracts tested; live check pending |
| Reserved or already registered shortcut | Registration error is understandable; settings and preview remain usable | Pending desktop check |
| Save a conflicting replacement shortcut | Prior shortcut/settings remain usable | Pending desktop check |
| Close main window | Window hides; tray and shortcut continue working | Pending desktop check |
| Key combination (for example `Ctrl+Alt+Space`): hold 3 s in Notepad, release modifiers first and then Space (and the reverse) | Recording stops on the first key released; no stray spaces or characters typed into Notepad | Pending physical keyboard |
| Key combination in *Press to start, press to stop* mode: tap, speak, tap again | Recording continues after the tap and stops on the second press | Pending physical keyboard |
| Single key (default Right Ctrl): hold 3 s in Notepad, speak, let go | Text is written on release; the key does nothing else while held | Pending physical keyboard |
| Single key: tap once and let go quickly | Nothing is written; the pill explains hold and double-tap | Pending physical keyboard |
| Single key: double-tap, speak three sentences with pauses, tap once | Each sentence is written after its pause; the last tap ends hands-free; Enter is never pressed | Pending physical keyboard and live microphone |
| Hands-free left alone | Listening ends by itself after the idle time in Settings | Pending live microphone |
| Right Ctrl + C while the key is the dictation key | The copy works; no recording is kept | Pending physical keyboard |
| English and German both ticked: dictate one sentence in each | Each is written in the language spoken; the pill shows both languages | Measured with Whisper on the Intel GPU on 80 recorded clips, language right in all 80; live microphone pending |
| Cohere Transcribe 2 Nano or Cohere Transcribe 2, English and German ticked: dictate 3 s, 8 s and longer | Each is written in the language spoken | Measured on 20 English and 20 German recorded clips, from audio handed to the speech worker to text back, typing not included; median for 3 s, 8 s and whole 7- to 15-second clips: Nano 0.08, 0.14 and 0.19 s, Cohere Transcribe 2 0.19, 0.31 and 0.42 s; language right 40 of 40 at each length; live microphone pending |
| Cohere Transcribe 2 Nano or Cohere Transcribe 2, English and German ticked: dictate about 1.5 s | Each is written in the language spoken | Not always on recorded clips cut to 1.5 s (measured outside the speech worker, language decided from the text): English right 38 of 40 with both models, German 30 of 40 (Nano) and 34 of 40 (Cohere Transcribe 2), against 40 and 35 of 40 for Whisper on the Intel GPU; live microphone pending |
| First start with no settings file on a computer with a GPU that has a Vulkan driver | The first installed model the GPU can run is chosen, in the order Cohere Transcribe 2, Cohere Transcribe 2 Nano, Whisper on the Intel GPU; the first dictation does not wait for GPU preparation | Order tested with fakes; speech worker ready after 2.0 s (Nano) and 6.2 s (Cohere Transcribe 2) on the development laptop, measured with 0.5.0 (since 0.6.0 loading Cohere Transcribe 2 takes about 0.6 s longer, because of the warm-up run in the next row); pending desktop check |
| First dictation right after a Cohere model has loaded | The text comes as fast as for later dictations | Measured on the development laptop (Intel Arc 140V) with an 8-second recording: Cohere Transcribe 2 took 1.9 s before 0.6.0 and 0.3 s with the 28-second warm-up run made while loading; Nano 0.2 s both ways |
| First-run guide on a PC whose GPU could run a better model that is not downloaded | The guide shows one line that names the model, with a **Download…** button; the button downloads it in the background, the line shows the progress with **Stop**, and the model is used when it is there; after **Done** the offer is never shown again | Tested with a stand-in for the download process; pending desktop check with a real download |
| First start of a new copy on a PC whose graphics driver reports enough memory for Cohere Transcribe 2 (0.8.1) | Without a click the app downloads the model, shows the progress in the guide, under the status, in the tray menu and on the Models tab, and dictates with the bundled model meanwhile; when the file is verified and no dictation runs it starts using the model; a model that cannot load gives way to the one before | Controller tested with a stand-in for the download process: start, progress, the switch, the wait for a running dictation and an open dialog, a sleeping engine, and the fall back. Run with the real download process on 23 December 2026 on the development laptop, the controller offscreen with a stand-in for the speech engine: the download started by itself, went on after a quit, finished, passed its SHA256, and the controller switched to the model and saved it (the middle of the file came from a verified local copy to save traffic). In a packaged scratch build `--download cohere` fetched the 2.35 GB (stopped once after 30 s, then run to the end) and the doctor loaded the model in 5.7 s. Rendered in the four designs at 820 × 600 and 980 × 720 and looked at. The windowed first start of a packaged copy with the download in one piece is pending desktop check |
| The same start when the graphics driver gives no answer within the 20 seconds (0.8.2) | No download starts and nothing is ruled out: the question is asked again at the next start, on three starts in all; a model that is already in the folder waits for the answer too | Tested with fakes: two starts without an answer and a third with one (the download starts), three starts without one (given up), and the model already in the folder. A driver that is really slow was not at hand |
| The same start on a PC without a suitable GPU, with a GPU that is too small, with a driver that does not report its memory, after a GPU model failed to load, with existing settings, under `--smoke-test` | No download starts | Tested with fakes for each case; the start test of a packaged scratch build wrote no `data/model-download.json` and created no folder for the model |
| **Stop** in the guide, **Stop the download** in the tray menu, **Cancel** on the Models tab | The download ends and the app never starts it again; the guide offers the model by click; **Remove** deletes the partial files | Tested with a stand-in for the download process; pending desktop check |
| Quit while the download runs, start again | The download goes on from the bytes that are there | Controller tested with a stand-in. Measured with the real downloader on the development laptop: stopped at 220 MB, a second run reached 294 MB after 12 seconds. With the hub library's Xet transport, which the app switches off, the file started again from zero |
| No connection, or a full disk, on the first start | One sentence in the status line, no dialog, dictation goes on; the app tries again at the next start and gives up after three | Tested with a stand-in for the download process; pending desktop check without a connection |
| The user chooses a model while the download runs | The download may finish; the chosen model stays in use | Tested with a stand-in, for Settings and for Compare models |
| **Settings → Models** on a PC with and without a suitable GPU | Every downloaded model the PC can run, except the selected one, has **Use this model**, used after **Save**; one card is marked **Best for this PC**; a GPU model the PC cannot run says so and offers no download | Tested with fakes; pending desktop check |
| Tick **Show Whistle in the Start menu**, save, open the Start menu | An entry *Whistle* with the app's icon starts this copy of the app; unticking and saving removes it; **Start with Windows** is not changed by it; in a copy of the app in another folder the box is unticked, and ticking it there points the entry at that copy | Shortcut written, read back and pointed at a second folder in a temporary folder; settings path tested with a fake; pending desktop check |
| Fresh portable copy, first start | Starts on Cohere Transcribe 2 Nano on a PC with a GPU that has a Vulkan driver and fits it, otherwise on Parakeet TDT 0.6B v3 | The 0.6.0 release ZIP unpacked into an empty folder on the development laptop (Intel Arc 140V): `--doctor` picked and loaded Nano in 2.2 s; `--smoke-test` passed, with the speech worker ready 1.9 s after start, and saved Nano as the choice; a recorded English sentence came back with 15 of 15 words right. The windowed first start and a PC without a suitable GPU are pending |
| Every speech model in the built program | Each model loads in the speech worker and writes a recorded sentence | Passed on 22 December 2026 with the 0.6.0 build on the development laptop: with each of the eight models selected in turn, `--doctor` loaded it and named it in its report, and `--transcribe` wrote a recorded English sentence with 0 of 15 words wrong. Parakeet v3, Whistle and Whisper small were also run in the copy unpacked from the release ZIP. Recording with the built program is pending live microphone |
| Download a model in a copy unpacked from the release ZIP | The model downloads, passes its checksums and can be chosen | `--download whisper_small` in the unpacked 0.6.0 ZIP fetched and verified the 0.49 GB model; the **Download** button in Settings, which starts the same command, is pending desktop check |
| Silence, hiss, a click or a beep with a Cohere model | Nothing is written | Silence never decoded (tested with a fake voice filter); without the filter both models wrote a stock phrase for pure digital silence when a language was given, and nothing for hiss, a click or a beep; live microphone pending |
| Setup on a fresh laptop with an Intel Arc GPU | Nano and the Intel GPU Whisper model download and pass their checksums; the app starts with Nano | Pending (the files were fetched with the same pinned addresses and checksums, then placed in `models/`) |
| Cohere models on an AMD or NVIDIA GPU, or on a GPU with little memory | The model loads and dictates, or loading fails with a clear message and a CPU model can be chosen | Pending; only an Intel Arc 140V tested |
| Portable build with a Cohere model selected | `--doctor` and `--smoke-test` pass in the built folder | Passed with the 0.6.0 build on the development laptop, with Cohere Transcribe 2 selected and with Nano: the doctor loaded Cohere Transcribe 2 in the speech worker in 7.6 s (while the ZIP was being packed) and Nano in 2.2 s; in the start test the worker was ready 5.7 s and 1.9 s after start |
| Write-again shortcut (default `Alt+Shift+Z`) in a second textbox | The last dictation is written again | Pending desktop check |
| Overlay position *At the text cursor* in Notepad, a browser and Word | Pill sits near the caret, or at the bottom where the application reports no caret | Pending desktop check |
| Dictate into a Microsoft Store application (for example the new Notepad or Teams) | Text is written into the focused field | Fake window tree tested; pending desktop check |
| Start dictating with no textbox focused, then click one before letting go | Text is written into the field that has the keyboard when it is ready | Controller contract tested; pending desktop check |
| Dictate with no textbox focused at any point | Nothing is typed blindly: the pill says *Not inserted* and names the write-again shortcut; the text is in History | Controller contract tested; pending desktop check |
| Quick check, all four rows | Engine, key, microphone and writing each report a result that matches what happened | Dialog logic tested with fakes; pending desktop check |
| First start with no settings file | The first-run guide appears under a ribbon of sand; ticking German takes effect at once; *Done* shows the statistics | Controller contract tested; pending desktop check |
| Start the app with its window, or open the window for the first time after a hidden start | The sand draws the mark (a W with a full stop), also while the status still says the speech engine is being prepared; it holds it for a moment, then makes room in the middle, where the key appears; movement is smooth, without stutter. Opening the window again shows the key at once | Tested with a hand-driven clock; frames rendered and inspected; pending check on a real screen |
| On a new installation, click **Done** in the first-run guide | The plate grows to its full height at once and the sand draws the mark there, then makes room for the key | Tested with a hand-driven clock; frames rendered and inspected; pending check on a real screen |
| Press the dictation key while the sand is drawing the mark | The mark is let go at once and the key stands on the plate, pressed | Tested with a hand-driven clock; pending desktop check |
| Look at the key on the plate, at the smallest window size and maximised | The key and its words stand in a clearing whose edge the sand draws evenly; no grain lies on the words; the sand rests on one line above the status | Rendered at 820×600 and 1920×1032 and inspected; pending check on a real screen |
| Click **History**, then **Home** | The loop on the string travels to the chosen name and settles; the plate becomes a ribbon above the history and grows back | Tested with a hand-driven clock; pending check on a real screen |
| Hold the key and speak with the window open | The key on screen goes down; the sand shakes with the voice and settles in each pause; the figure travels while the text is written | State and level path tested; pending live microphone |
| Double-tap for hands-free with the window open | The sand and the pill turn ice blue, and gold again when hands-free ends | Tested without animation; pending desktop check |
| Move the pointer over the plate, the buttons, the numbers and the names on the string | Grains move out of the way and run back behind the pointer, also over the key; buttons carry a light under the pointer; the string is plucked under a name and the name grows heavier | Pointer events tested; frames rendered and inspected; pending check on a real screen |
| Turn off *Animation effects* in Windows, restart the app | Every state shows at once; nothing moves by itself; the level ribbon in the pill still follows the voice | Tested (the suite runs this way); pending desktop check |
| Minimise the window or close it to the tray during a dictation | Processor use of the app drops to what dictation needs; the pill still animates | Hidden plate tested to take no frames; pending measurement |
| Maximise the window on a large screen | The plate fills the width; the key stays in its middle and the words below stay in the middle at a readable width; the sand keeps its look and stays smooth | Rendered at 1920×1032; a 980×490 plate with 9000 grains timed at about 5 ms a frame; pending check on a real screen |
| Switch **Appearance** to Light | The plate shows dark sand on a pale ground and every text stays readable; the pill stays dark | Rendered and inspected; pending check on a real screen |
| Click **Design** and choose each of the four in turn (the rows above describe the Sand design) | The window, the pill and the tray icon change at once; the status and the last dictation stay; the choice is still there after a restart | Tested on an open window and a visible pill on Qt's offscreen platform; pending check on a real screen |
| Try to change the design during a dictation | **Design** is greyed out in the window and in the tray menu | Tested |
| In Chrome, Departures and Terminal: hold the key and speak, wait for the text, double-tap for hands-free, stop the engine | Chrome's word changes (*listening*, *writing*, *written.*, *stopped.*) and the floor glows red while the microphone is on; the board's flaps turn and its lamp changes; the sign changes its plate and its words | Every state rendered through the real widgets at 820×600, 980×720 and 1500×900 and inspected; pending live microphone and a real screen |
| In each new design, the smallest window with a long shortcut and a long German dictation | Nothing overlaps; long text ends in an ellipsis; the buttons stay inside the window | Tested (buttons inside the scene, at their size, apart) and rendered; pending a real screen |
| In Chrome on a real screen, open the window, then resize it | The word appears within about a quarter of a second; after a resize it is cast again, sharp, once the window holds still | Background casting tested on the offscreen platform only; pending desktop check |
| Hover, press and Tab through the buttons and the navigation in each new design | Each shows a hover, a pressed and a keyboard-focus state | Drawn from simulated events; pending real pointer and keyboard |
| Start `Whistle.exe` while Whistle Dictation 0.6.0 is running | A message says the earlier version is still running and asks to quit it; nothing else starts | Old and new servers tested with a stand-in for the old one; pending desktop check |
| Start Whistle in a folder whose old version had **Start with Windows** or the Start menu entry on | The entries are renamed to *Whistle* and start this copy; entries of another existing copy are untouched | Tested with a fake registry and real shortcut files; pending desktop check |
| Window on a second screen with other scaling (100 %, 150 %, 200 %) | Grains keep the same size and brightness; the title bar is dark in the dark theme | Rendered at 100 % and 125 %; pending desktop check |
| Sound cues enabled with laptop speakers | Start tone is not transcribed; text matches speech | Pending live microphone |
| Quit while idle, recording, processing | Microphone/hotkey/worker released; no later insertion | Pending desktop check |
| Microphone preview | Result stays in app; no external insertion | Checked on 22 December 2026 with recorded speech played through a virtual audio cable (see above); live microphone pending |
| Microphone permission denied / missing device | Clear recoverable error; no text inserted | Pending live device |
| Disconnect / reconnect microphone | Failure or overflow surfaced; new recording can recover after reselection | Pending live device |
| 30-, 60-, and 300-second speech | Segments stay within model limit; all words checked near boundaries | Pending real speech |
| Time/sample capacity reached | Auto-stop within polling allowance; retained audio processed; capacity notice | Pending live capacity |
| Silent recording and short recording | No injected text; readiness restored | Pending live microphone |
| Input overflow | Transcript retained for review; automatic insertion suppressed | Fake callback verified; device stress pending |
| Cancel recording | Audio discarded; no delayed transcript or insertion | State/audio contracts tested; desktop trial pending |
| Cancel processing | Worker replaced; app reloads; stale result cannot insert | State/service contracts tested; native trial pending |
| Cancel with large submitted audio / maximum settings | Worker terminates; shared audio releases; metadata feeder terminates without retaining audio | 32 MB immediate-cancel/default and >64 KB metadata stress verified |
| Worker crash or inference timeout | Error state, useful status, Retry loads fresh worker | Service contracts tested; native trial pending |
| Target closed or switched native focus | Delivery stopped; transcript recoverable | Fake native adapter verified; desktop trial pending |
| Partially accepted input | Error without retry; inspect possible prefix before manual Copy | Fake adapter verified; native behavior pending |
| Network disabled after setup | Start, record, recognize, insert normally | Pending offline trial |
| Inspect app log after dictation | No transcript, raw audio, dictionary phrases, or window titles | Pending run review |
| Restart Windows without launching app | Starts in the tray only if **Start with Windows** is on | Registry contract tested with a fake; desktop check pending |

A release for daily use requires the intended applications and devices to pass
their matrix rows. An unsupported application can still use preview plus
explicit Copy if that workflow is acceptable; record this as manual use rather
than successful automatic insertion.

## Speech dataset and baseline evaluation

Create 100–200 representative clips with manually checked reference
transcripts. Use the intended microphone, normal speaking voice, likely
background conditions, and real domain vocabulary. Do not automatically
repurpose meeting recordings; choose and label authorized recordings for this
evaluation. Keep the final evaluation clips fixed and out of dictionary
iteration or later training decisions.

| Stratum | Suggested share | What it tests |
| --- | ---: | --- |
| Ordinary clear dictation | 40% | Baseline sentences and common vocabulary |
| Technical/product/personal names | 20% | Keyword biasing and exact replacements |
| Numbers, dates, identifiers | 15% | Critical detail accuracy |
| Quiet speech or room noise | 15% | Gate calibration and noise tolerance |
| Long speech and boundary phrases | 10% | 28-second splitting and final tails |

Cover short 2–5-second phrases, typical 5–15-second dictation, and longer
30–90-second recordings. If German dictation is intended, evaluate German as a
separate stratum with its own references and scores. Report the language,
microphone, room, speaker/session, and duration for each clip. Accuracy on one
speaker/room is not evidence for another.

Evaluate at least two frozen configurations: baseline Whistle with explicit
language, and the same model with the personal dictionary. Treat replacement
rules as a third configuration because they can hide recognition errors or
introduce false corrections. Use raw transcription scores for recognition and
separate final-formatted scores for the actual delivered text.

WER is `(substitutions + deletions + insertions) / reference_word_count`.
Document tokenization, case, punctuation, and number normalization. Report
corpus-weighted WER and per-stratum WER; do not average percentages across clips
without accounting for reference length. Score names, numbers, and identifiers
separately with exact matches before and after replacement. Manually review
insertions during silence and words at segmentation boundaries.

Reserve about 20–30% of clips from separate sessions for final evaluation.
Choose dictionaries and replacements on the remaining development clips.
For future training, reserve speakers/sessions before creating train/dev/test
splits; do not evaluate on the same examples used to adapt the model.

Initial recognition targets for the primary user's clean English dictation:

| Metric | Initial target | Result |
| --- | --- | --- |
| Clean ordinary dictation WER | At most 10% | Not measured |
| Overall representative corpus WER | At most 15%, with noise strata reported separately | Not measured |
| Critical dictionary names/terms | At least 95% exact match on held-out examples | Not measured |
| Numbers/identifiers | Report exact-match score; any recurring important error requires review | Not measured |
| Silent clips | No automatic text insertion | Not measured on recorded silence |
| Vocabulary customization | Improve intended term accuracy without worsening ordinary speech materially | Not measured |

These targets are decision gates, not release claims. If the primary language,
accent, noise, or domain fails them, choose mitigation from observed errors:
microphone placement, explicit language, keyword biasing, narrow replacement
rules, or a different recognizer benchmark. Establish a workable Whistle speech
training/export pipeline before scheduling audio fine-tuning. Text/tool-call
fine-tuning is not speech adaptation.

## Latency, resource, and reliability evaluation

Measure microphone startup, stop-to-first-visible text, stop-to-final text,
processing time per clip, and model readiness separately. The tray application
inserts only after the complete recording is transcribed, so model first-token
latency is not application text latency. The transcript detail display measures
worker resampling/recognition/formatting; it excludes microphone stopping,
shared-memory allocation/copy, metadata transport, and actual editor acceptance.

Record CPU model, RAM, Windows build, architecture, power mode, input sample
rate, package/model revisions, settings, and competing load. Use a warm worker
for ordinary latency and report cold startup separately. Collect at least 30
dictations for useful P50/P95 summaries. Sample combined resident memory of the
Qt process and worker during idle, capture, concatenation, shared-memory copy,
and inference. Shared pages can appear in both process working sets; report
private commit and shared mapping size alongside summed RSS so the same mapping
is not mistaken for two separate physical copies. Verify released mappings
and terminated metadata feeder threads after cancellation, timeout, and Quit.

| Metric | Initial target | Result |
| --- | --- | --- |
| Listening indicator after shortcut | P95 within 200 ms | Not measured |
| Warm stop-to-final text, 2–10 s speech | P95 within 2 s | Not measured |
| Warm stop-to-final text, 30 s speech | P95 within 5 s | Not measured |
| Cold model/application readiness | Within 10 s on intended hardware | Not measured |
| Normal dictation peak combined RSS | Below 500 MB for short clips | Not measured |
| Capacity-limit stress combined RSS | Below 1 GB; raw capture remains at most 96 MB | Not measured |
| Supported ordinary app trials | No missing/duplicated delivery in 50 trials | Not measured |
| Cancel and Quit trials | No later inserted text; no retained microphone stream | Not measured on native desktop |

If a target fails, record the bottleneck and amend the design or the agreed
target based on use needs. Do not substitute the publisher's Apple first-token
benchmark for a Windows measurement. Shared-memory audio transport was adopted
after a large-audio immediate-cancellation stress exposed a retained buffer and
blocked queue feeder in the previous serialized-array transport. Keep one
parent-owned mapping per request, and include release behavior in resource
acceptance. Further memory optimizations require measurements of the remaining
capture, validation, resampling, and native buffers.

## Acceptance record template

```text
Date and evaluator:
Machine / Windows build / CPU / RAM / power mode:
App revision / package / model revision:
Microphone / native sample rate:
Settings snapshot (language, dictionary version, cleanup, limits):
Automated suite:
Doctor:
Offscreen smoke:
Live microphone preview:
Application matrix and versions:
Focus/cancel/overflow/timeout trials:
Offline trial:
Dataset version / clip count / total reference words:
Raw and formatted WER by stratum:
Critical-term and number exact match:
P50/P95 startup and stop-to-text:
Peak combined RSS:
Known unsupported cases:
Daily-use decision and follow-up work:
```

Preserve aggregate metrics and necessary settings/version information. Raw
audio/transcripts for an evaluation corpus have their own chosen retention
policy; normal application logging should continue to exclude their contents.
