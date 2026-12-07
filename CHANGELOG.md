# Changelog

Changes to Whistle Dictation are recorded here. Versions follow semantic versioning;
the 0.x series is an early release while desktop compatibility is evaluated.

## [0.4.0] — Unreleased

Closes the remaining gaps with the open-source Handy dictation app, reimplemented
for this app, with privacy-affecting features off by default.

### Added

- Model catalog with in-app downloads (Settings → Models): Whisper large-v3-turbo,
  Parakeet TDT 0.6B v3, Parakeet TDT 0.6B v2 (English), Whisper small, Whistle.
  Every file is pinned to an upstream revision and SHA256; downloads run in a
  separate, cancellable process; unused models can be removed.
- Translate speech into English text with Whisper small.
- **Check my voice**: read five sentences, compare every downloaded model's word
  errors and speed on your own voice, and adopt the one you choose. Recordings stay
  in memory; each model runs in its own temporary worker.
- History of recent dictations (default 5, up to 50) with raw and final text,
  copy, delete, and re-transcription with another model in a separate worker.
  Audio stays in memory; saving history text to disk is opt-in.
- Escape cancels recording, transcription and AI clean-up; it is registered only
  while a dictation is active.
- Overlay with a live level meter, top/bottom/hidden placement, and warnings for
  very quiet or clipping input.
- Optional paste insertion with full clipboard restore, a sequence check that never
  overwrites a newer copy, and exclusion from Windows clipboard history and sync.
- Optional Enter or Ctrl+Enter after a complete insertion.
- Optional AI clean-up (off, on a second shortcut, or always) through any
  OpenAI-compatible endpoint, defaulting to local Ollama; API keys only from a named
  environment variable; falls back to the plain transcript on failure or timeout.
- Optional rewrite command that receives the text on standard input.
- Idle model unloading (off by default); dictation may start while a model loads or
  sleeps and is transcribed once it is ready.
- Optional always-open microphone with 0.3 s pre-roll, speaker muting while
  recording, and start with Windows.
- Command-line control of the running app: `--toggle`, `--toggle-ai`, `--cancel`;
  a second plain launch shows the window.
- Sound themes (chime, pop, soft, custom WAV) with volume; extra filler words.

### Changed

- Whistle now runs behind Silero voice-activity detection like the other models,
  so non-speech (such as a sound cue) no longer produces invented text.
- Filler removal uses the language a model detected when it reports one.
- An engine failure keeps the recording in history for re-transcription instead of
  discarding it.
- Escape is also registered with the dictation shortcut's modifiers, so it cancels
  while the shortcut is still held (never as Ctrl+Shift+Escape, Task Manager's key).
- Translation with the default English language setting auto-detects the spoken
  language instead of telling Whisper the speech is English.
- AI requests to a local address bypass system proxies.
- `--cancel` and `--toggle` hand off to a running copy without starting the GUI;
  `--cancel` exits when nothing is running.
- `Run.ps1` no longer requires Whisper Turbo, which can now be removed in Settings.
- Settings are organised in tabs; older settings files load with the new defaults.

### Validation

- 371 automated tests and 19 subtests pass; none need models, network, clipboard,
  registry or a microphone (five consecutive runs, no flakes).
- Checked natively on the development machine: model downloads and verification for
  Parakeet v2 and Whisper small; all five models on seven generated clips; the voice
  check comparing all five models in separate workers (54.5 s); AI clean-up against
  local Ollama (self-correction resolved, question not answered; 18 s cold, 2.7 s
  warm); Core Audio mute read and write; command-line hand-off to a running instance;
  hold/tap detection with real key events; the in-app Download button running its
  child process while the app itself is offline; offscreen smoke test; every window
  and Settings tab rendered and reviewed.
- Not verified live: clipboard paste (the build environment denies clipboard
  access), Enter after insertion, Escape with real keys (synthetic input was
  blocked during the final probe), the always-open microphone and pre-roll, sound
  themes on real speakers, start with Windows (tested against a fake registry),
  translation of real non-English speech, and the portable build.

## [0.3.0] — Unreleased

Features adopted from the open-source Handy dictation app, reimplemented for this app.

### Added

- Parakeet TDT 0.6B v3 (ONNX INT8, about 0.67 GB) as a third offline recognizer,
  revision-pinned with SHA256 checks on all five files. Silero voice-activity
  detection trims silence before Parakeet decodes.
- Hold-or-toggle shortcut (new default): hold to talk and let go of any of its keys
  to stop, or tap (under 0.3 s) to keep recording until the next press. Toggle-only and
  hold-to-talk-only modes are available in Settings.
- Near-miss vocabulary correction ported from Handy: one to three words that are
  spelled or sound almost like a dictionary entry are replaced by it. On by default.
- Filler-sound and stutter removal ("uh", "hmm", "um" for English; words repeated
  three or more times). On by default.
- Optional start/stop sound cues, synthesized by the app. Off by default.
- `scripts/compare_recognizers.py` to compare recognizer accuracy and speed on
  recordings you choose, scoring raw recognizer output.
- `--download-parakeet` setup step; `--doctor` and `--transcribe` support every recognizer.
- Log lines for outcomes that were previously silent: no speech, lost microphone
  audio, microphone test result, too-short recording, and engine readiness.

### Changed

- Whisper Turbo remains the default recognizer. The main window shows the active model.
- Cleanup inserts a missing space before a currency amount ("is$420" → "is $420").
- Setup also downloads Parakeet; portable builds bundle it with its CC BY 4.0 notice.

### Fixed

- Near-miss correction does not let a long dictionary entry swallow the word before
  it ("to kubernetes" stays "to Kubernetes"), unlike the upstream algorithm.

### Validation

- 231 automated tests and 19 subtests pass, including a real Parakeet worker run and
  an offscreen Settings dialog round trip. The offscreen app smoke test passes, and
  `--doctor` and `--transcribe` pass with Parakeet selected.
- On seven generated English clips (98.7 s), Parakeet took 8.4 s and Whisper Turbo
  41.0 s after warm-up, with similar word error rates (mostly digit formatting).
  Generated speech is not evidence for the user's voice or accent.
- Through the worker process, Parakeet is ready about 4.9 s after start (Turbo 4.3 s)
  and returns its first 6-second dictation in 0.8 s (Turbo 5.2 s).
- With the start cue mixed before speech, all three recognizers transcribe the
  speech without extra text. A cue-only recording gives no text with Turbo or
  Parakeet but "Thank you." with Whistle. One-word clips survive Parakeet's VAD.
- Hold-to-talk release detection was checked with the real Windows hotkey and
  synthetic key presses: a 0.5 s hold, a 0.05 s tap, and letting go of Ctrl first
  were each reported at the right time.
  A physical keyboard session, live microphone dictation and the portable build
  have not been exercised yet.

## [0.2.0] — 2026-10-07

### Added

- CPU INT8 transcription with a pinned Whisper large-v3-turbo checkpoint, available
  offline after the one-time model download.
- Speech model selection in Settings; the compact Cactus Whistle model remains available.
- Revision and SHA256 checks for the Turbo model download and runtime.
- Local example scoring for substitutions, deletions, insertions, and aggregate WER.

### Changed

- New installations default to Whisper Turbo. The portable Windows bundle grows by
  roughly 1.6 GB to include the checkpoint.
- Personal vocabulary is passed as a short prompt to Whisper and as decoder keywords
  to Whistle; this does not fine-tune either model.

### Validation

- Local Whisper model download and inference remain unverified in the restricted
  build shell; actual voice accuracy and latency also need desktop acceptance.
- Whisper assets are revision-pinned, hash-checked, and loaded from disk offline.

## [0.1.0] — 2026-10-05

First release of local Windows hotkey dictation.

### Added

- Windows tray application with a configurable global toggle shortcut.
- A passive recording indicator and microphone preview.
- CPU speech recognition using the pinned Cactus Whistle model and Windows runtime.
- Unicode text insertion at the original focused native control, with transcript
  recovery when the target changes or delivery fails.
- English, German, French, Spanish, Italian, Dutch, Polish, and language detection.
- Personal dictionary keyword biasing, exact phrase replacements, and optional cleanup.
- Quiet-boundary segmentation into clips of at most 28 seconds for long recordings.
- Bounded recording duration and 96 MB raw-audio budget.
- Isolated speech worker, shared-memory audio transport, cancellation, timeouts,
  retry, and cleanup after worker failures.
- Artifact integrity checks, offline operation after setup, and disabled telemetry.
- Portable Windows AMD64 executable, source setup scripts, test/build tools,
  professional documentation, and GitHub Actions CI.

### Validation

- 156 automated tests and 19 subtests passed on the original Windows AMD64 machine.
- Native runtime, offscreen application startup, and packaged executable checks passed.
- A 51-second generated speech clip decoded in two segments, with 1.87% normalized
  word error rate in that synthetic trial. This is not personal-voice accuracy evidence.
- Immediate cancellation with large audio and settings released shared memory and
  queue feeder threads.

### Known limitations

- Live microphone and application-specific insertion checks remain desktop acceptance work.
- Browser and Electron fields can share native handles, limiting field-change detection.
- Elevated applications can block input; partial insertion is possible and is not retried.
- Output is one line; spoken words are not interpreted as keyboard commands.
- Windows ARM64 artifacts are available upstream but this release was tested on AMD64.
- Meeting translation and speech fine-tuning are outside this release.

[0.1.0]: https://github.com/smafnan/whistle-dictation/releases/tag/v0.1.0
[0.2.0]: https://github.com/smafnan/whistle-dictation/releases/tag/v0.2.0
[0.3.0]: https://github.com/smafnan/whistle-dictation/releases/tag/v0.3.0
[0.4.0]: https://github.com/smafnan/whistle-dictation/releases/tag/v0.4.0
