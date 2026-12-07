# Security policy

## Supported versions

Security fixes target the latest 0.x release. Earlier development builds should
be updated before reporting a problem that has already been corrected.

## Reporting a vulnerability

Use [GitHub private vulnerability reporting](https://github.com/smafnan/whistle-dictation/security/advisories/new)
when enabled. Do not put credentials, private speech recordings, or sensitive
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
- Recordings of recent dictations are held in memory only. Settings, optional
  history text (`data/history.json`, off by default) and metadata-only logs remain
  in the app directory.
- Optional AI clean-up (off by default) sends transcript text, never audio, to the
  configured OpenAI-compatible server. The default is a local Ollama address, which
  bypasses system proxies. API keys are read from a named environment variable and
  never written to settings or logs. Treat any online server as receiving your text.
- The optional rewrite command runs a program you configure, as your user, with the
  transcript on standard input. Only configure programs you trust.
- Command-line control uses a local named pipe restricted to the current Windows
  user and accepts four fixed words (`toggle`, `toggle-ai`, `cancel`, `show`).
- *Start with Windows* (off by default) writes one value under the current user's
  `Run` key. The optional paste method marks dictations to be excluded from Windows
  clipboard history and cloud sync, and restores the previous clipboard.
- Workers are isolated in processes for crash and cancellation handling. This is
  not a security sandbox for untrusted native code.
- Focus checks use native Windows handles and process identity. They cannot
  distinguish every browser/Electron field sharing a handle or make text delivery
  atomic.
- The portable executable is currently unsigned.

Compatibility limitations and manual checks are documented in
[ACCEPTANCE.md](docs/ACCEPTANCE.md).
