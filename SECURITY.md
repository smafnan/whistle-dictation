# Security policy

## Supported versions

Security fixes target the latest 0.x release. Earlier development builds should
be updated before reporting a problem that has already been corrected.

## Reporting a vulnerability

Report a vulnerability to the maintainers in private: use the private or
confidential reporting of the site that hosts this repository where it is
available. Do not put credentials, private speech recordings, or sensitive
transcripts into a public issue. If private reporting is unavailable, open an issue
requesting a private reporting channel without including exploit details.

Include the affected version, reproduction steps using synthetic data, impact,
and a proposed mitigation if available. Response times are not guaranteed for
this independently maintained project.

## Current boundaries

- The app runs as the current Windows user and does not require elevation.
- Setup and the in-app **Download** button fetch pinned public model files from
  Hugging Face; every file is checked against a recorded SHA256 before the model
  is loaded. Dictation itself makes no network request.
- One download starts without a click: on the first start of a copy that has no
  settings yet, the app fetches Cohere Transcribe 2 (2.35 GB) when the graphics
  driver reports enough memory for it and the disk has room. It is shown with a
  Stop button in the first-run guide, in the tray menu and on the Models tab, and
  it is not started on a PC that is not sure to run the model, in a copy that
  already has settings, after the user stopped it or chose a model, after three
  failed starts, or by `--smoke-test`. What became of it is kept in
  `data/model-download.json`. The app does not detect metered connections.
- Downloads use plain HTTPS without an account: a Hugging Face token stored on the
  computer is not sent, and the hub library's Xet transport, which keeps a cache in
  the user's profile folder, is switched off. Hugging Face sees the IP address, the
  file asked for and the versions of the download library and of Python (the
  request header reads `unknown/None; hf_hub/1.6.0; python/3.12.10`).
- Recordings of recent dictations are held in memory only. Settings, optional
  history text (`data/history.json`, off by default), usage counts without any text
  (`data/stats.json`) and metadata-only logs remain in the app directory.
- A single dictation key is read with a low-level keyboard hook (`WH_KEYBOARD_LL`).
  The callback compares each event with the one configured key and passes everything
  else on untouched; it keeps no record of other keys and ignores simulated input,
  so the app's own typing can never start a dictation. A key combination uses
  `RegisterHotKey` and no hook.
- Hands-free dictation keeps the microphone open until you end it or the silence
  limit is reached, never presses Enter, and inserts each sentence only into the
  window and control that had the keyboard when that sentence ended.
- OpenVINO depends on a telemetry package. The app blocks its import before OpenVINO
  loads, and the portable build excludes it.
- The Cohere models run in transcribe.cpp, which makes no network requests; apart
  from its own libraries and the graphics driver it opens only the local model
  file, after its SHA256 check. The app switches off the native library's log
  output. The graphics driver may keep a cache of compiled GPU programs; where it
  keeps it was not checked. The tray app asks which GPUs exist in a short-lived separate process, so
  no graphics driver loads into it.
- Optional AI clean-up (off by default) sends transcript text, never audio, to the
  configured OpenAI-compatible server. The default is a local Ollama address, which
  bypasses system proxies. API keys are read from a named environment variable and
  never written to settings or logs. Treat any online server as receiving your text.
- The optional rewrite command runs a program you configure, as your user, with the
  transcript on standard input. Only configure programs you trust.
- Command-line control uses a local named pipe restricted to the current Windows
  user and accepts four fixed words (`toggle`, `toggle-ai`, `cancel`, `show`). A
  fifth word, `version`, is answered with the app's version number and does nothing
  else; a second launch uses it to tell whether the running copy is an older one.
- *Start with Windows* (off by default) writes one value under the current user's
  `Run` key. *Show Whistle in the Start menu* (off by default) writes one
  shortcut file, `Whistle.lnk`, in the current user's Start menu
  `Programs` folder. Both point at this copy of the app and are removed when the
  option is turned off. They are the only two things the app's own code stores
  outside its own folder. At start the app renames such an entry if version 0.6.0
  or older left it under the name Whistle Dictation for this same copy, and removes
  one whose program no longer exists; it does not touch entries of other copies. A model download keeps its files and its bookkeeping in
  the model's folder under `models/`; one download was watched for this, and it
  wrote nothing to the shared Hugging Face cache of the user account.
- The optional paste methods mark dictations to be excluded from Windows
  clipboard history and cloud sync, and restore the previous clipboard. The
  copy-only method and **Copy transcript** leave the text on the clipboard on
  purpose.
- Workers are isolated in processes for crash and cancellation handling. This is
  not a security sandbox for untrusted native code.
- Focus checks use native Windows handles and process identity. They cannot
  distinguish every browser/Electron field sharing a handle or make text delivery
  atomic.
- The portable executable is currently unsigned.

Compatibility limitations and manual checks are documented in
[ACCEPTANCE.md](docs/ACCEPTANCE.md).
