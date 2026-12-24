# Dictation accuracy upgrade

Status: the settings default is still Whisper large-v3-turbo (`turbo`), but on first
start, with no settings file yet, the app takes the first installed model this
computer can run from a fixed order that starts with Cohere Transcribe 2 and Cohere
Transcribe 2 Nano. Setup installs Nano where a GPU with a Vulkan driver is found, so
a fresh install on an Intel Arc laptop starts with Nano; where the full Cohere
Transcribe 2 is installed, it starts with that. Measurements on recorded clips are
in [BENCHMARKS.md](BENCHMARKS.md). No model is yet verified on the user's live
audio, and Wispr Flow parity has not been established. The sections below are the
history of this work.

## Problem and current behavior

The user reports wrong words during real dictation. Version 0.1.0 used the base
Whistle model, language selection, keyword biasing, and deterministic replacements.
Its cleanup capitalizes the first character and fixes punctuation spacing; it
does not understand spoken revisions, resolve ambiguous names from surrounding
text, or perform AI editing. Synthetic-speech results cannot establish accuracy
on the user's voice, microphone, vocabulary, or application workflow.

Whistle is a compact 16.9 MB, seven-language recognizer. Its publisher describes
keyword biasing and clip-level transcription, but those features do not establish
equivalence to a full dictation product. See the
[Whistle documentation](https://www.cactuscompute.com/blog/whistle).

Wispr Flow documents context-assisted proper-noun recognition and formatting,
plus interpretation of clear spoken corrections. See
[context awareness](https://docs.wisprflow.ai/articles/4678293671-feature-context-awareness)
and [Smart Formatting and Backtrack](https://docs.wisprflow.ai/articles/5373093536-How-do-I-use-Smart-Formatting-%26-Backtrack).
These are separate capabilities from recognizing the audio accurately.

## Resolve the reported failures first

Collect a few examples with what was spoken and what appeared. Distinguish:

| Failure | Investigation |
| --- | --- |
| Wrong names, technical words, or numbers | Compare raw recognition; verify language and focused vocabulary |
| Missing beginning or ending | Check capture timing, selected microphone, and Bluetooth behavior |
| Errors near long-recording boundaries | Compare short and long clips of the same material |
| Filler words or spoken corrections left verbatim | Evaluate a separate editing stage |
| Words invented during silence | Evaluate silence/noise clips and speech detection |
| Correct transcript but wrong inserted text | Investigate native delivery separately from recognition |

Do not read unrelated meeting recordings as an evaluation dataset or silently
save dictations. Use recordings and corrected text that the user specifically
chooses for this purpose. Keep them in ignored local storage, not in the repository.

## Installed recognition backend

The tested machine has 32 GB RAM, an Intel Core Ultra 7 258V CPU, and Intel Arc
graphics. At this stage the app defaulted to Whisper Turbo on CPU with INT8;
inference speed has since been measured on recorded clips, but personal-voice
accuracy still needs measurement. CUDA is not assumed for the Intel GPU.

The default uses faster-whisper CPU INT8 and a checksum-verified, revision-pinned
CTranslate2 checkpoint. Whistle remains selectable in Settings. Compare accuracy,
load time, and stop-to-insertion latency before claiming that Turbo is better for
this speaker.

### Comparing recognizers on chosen recordings

`scripts/compare_recognizers.py` loads each recognizer once, warms it up, and
scores its raw output (before near-miss correction, filler removal and formatting)
against your references. It opens no microphone and makes no network request; its
report contains IDs, timings and error counts, not transcript text.

```powershell
$env:PYTHONPATH = Join-Path $PWD 'src'
.\.venv\Scripts\python.exe scripts\compare_recognizers.py .cache\voice\manifest.json `
  --recognizers parakeet turbo --output .cache\voice\report.json
```

The manifest is a JSON list of `{"id", "audio", "reference"}` entries, where
`audio` is a mono 16-bit PCM WAV path relative to the manifest. On seven generated
English clips (98.7 s, three Windows voices) the development machine measured:

| Recognizer | Total time | Word error rate | Notes |
| --- | --- | --- | --- |
| Parakeet TDT 0.6B v3 | 8.4 s | 4.2% | Errors were digit formatting ("$420"); one missing space before "$" is fixed by cleanup |
| Whisper Turbo, beam 5 | 41.0 s | 3.3% | About 5 s per clip regardless of length; also digit formatting |
| Whisper Turbo, beam 1 | 44.2 s | 4.2% | Not faster; beam 5 kept |
| Whistle | 6.7 s | 4.7% | Real word errors ("to morrow", "HISERA") |

Synthetic voices say nothing about Pakistani or Indian English. Record the
held-out set described below and run the same comparison before changing the
default recognizer.

For cloud recognition, first resolve the user's preference about sending speech
to a provider and API charges. Implement provider selection explicitly; do not
transmit recordings, dictionary entries, or surrounding application text before
that processing mode is chosen. No cloud request has been added by this work.

## Implementation sequence

1. Establish a real-voice baseline with the existing recognizer. Use the same
   recordings and exact references for every candidate. Include normal dictation,
   names, technical vocabulary, numbers, corrections, noise, and silence. Keep
   calibration examples separate from held-out evaluation examples.
2. Add a recognizer interface within the existing isolated worker. Preserve
   bounded audio storage, cancellation, request identity, focus checks, and clean
   recovery. Load heavy models outside the Qt thread. Support explicit installation
   and selection without downloading models during ordinary dictation.
3. Measure candidate recognition before adding AI cleanup. Report raw and final
   results separately so fluent rewriting cannot hide recognition regressions.
4. Add optional editing with a clear contract: preserve meaning, names, numbers,
   units, negations, and language; remove only clear fillers and self-corrections.
   Keep the raw transcript available in memory and fall back to it on editing
   failure. Cancellation and focus validation must cover the editing stage too.
5. Add microphone feedback for clipped, very quiet, or overflowed audio. Do not
   claim that volume adjustment or noise removal can recover words already lost.
6. Add user-controlled terminology and, separately, optional application context.
   Screen/text extraction needs its own visible setting and sensitive-field
   exclusions. Do not silently collect broader context to imitate another app.
7. Build and validate the next portable version only after selecting a measured
   recognition path. Update dependencies, model provenance, licenses, setup,
   privacy documentation, acceptance evidence, and release notes together.

## Local scoring tool

### Pakistani and Indian English evaluation

Start by evaluating rather than training. Collect a balanced set of short,
consented recordings from multiple speakers in each accent group. Use the same
phrase categories for both groups: everyday commands, connected conversational
speech, names/places, numbers and dates, and the user's work vocabulary. Record
quiet-room/headset and ordinary laptop-microphone conditions separately. Use
different speakers for model selection and final evaluation when possible;
never split chunks from the same speaker across those sets. Avoid asking speakers
to imitate an accent. Preserve the speaker's natural English and code-switching
patterns where relevant.

For each clip, keep a human-checked verbatim reference and a model hypothesis.
Do not fix the model output before scoring it. Use pseudonymous IDs such as
`pk-01-a` and `in-02-b`; keep any identity key separately. Ask speakers' consent
before recording, use only audio they choose for this evaluation, and store the
audio and references locally. The scorer needs only the manually supplied text
pairs; it does not open audio files. Do not add recordings, references, or
per-speaker identity data to Git.

Example `.cache/accent-examples.json`:

```json
[
  {
    "id": "pk-01-headset-01",
    "speaker": "pk-01",
    "accent": "pakistani_english",
    "condition": "headset_quiet",
    "reference": "Please send the invoice on Friday.",
    "hypothesis": "Please send the invite on Friday."
  },
  {
    "id": "in-01-headset-01",
    "speaker": "in-01",
    "accent": "indian_english",
    "condition": "headset_quiet",
    "reference": "Please send the invoice on Friday.",
    "hypothesis": "Please send the invoice on Friday."
  }
]
```

Run the grouped report:

```powershell
$env:PYTHONPATH = Join-Path $PWD 'src'
.\.venv\Scripts\python.exe scripts\score_dictation.py `
  .cache\accent-examples.json --accent-groups `
  --output .cache\accent-metrics.json
```

The output reports WER by accent and condition, overall WER, number of recordings,
and speaker count. It omits transcript content. A few clips per speaker can find
obvious setup problems, but are not enough to support a general accent claim; aim
for multiple speakers and roughly 20–50 varied clips per accent for an initial
useful comparison, then enlarge the held-out set before drawing strong conclusions.
Keep the held-out speakers/clips unchanged as you compare model versions.

WER does not tell you whether a critical proper noun or number is wrong. Review
those separately, and compare both accent groups: a change that helps one group
but harms the other is not an overall improvement. Keep sample rate, microphone,
language setting (`English`), decoding options, and transcript normalization the
same across candidates. Add likely terms to the existing vocabulary first; these
prompts can help terminology but are not accent training.

If errors remain substantial on the held-out set, the next step is a separate
training experiment using accurately transcribed audio that represents multiple
speakers in both groups. Start from a Whisper checkpoint in the Transformers
training format, fine-tune on a training-speaker split, evaluate on unseen
speakers, then convert the candidate to CTranslate2 for this app's
faster-whisper runtime. Training can overfit to a few voices and reduce robustness
for other accents, so keep the current model as a baseline and do not replace it
unless both target-group results and general English checks improve. Training is
not performed by the dictation app and should be treated as a future separate
tooling task.

Create `.cache/dictation-examples.json` with examples the user has chosen:

```json
[
  {
    "id": "sample-01",
    "reference": "Please send the invoice tomorrow.",
    "hypothesis": "Please send the invite tomorrow."
  }
]
```

From the repository root, run:

```powershell
$env:PYTHONPATH = Join-Path $PWD 'src'
.\.venv\Scripts\python.exe scripts\score_dictation.py .cache\dictation-examples.json --output .cache\dictation-metrics.json
```

This tool makes no network requests, opens no microphone, and does not modify
application settings. The optional report contains example IDs and metrics;
reference and hypothesis text are excluded. Use anonymous IDs because IDs do
appear in the report. The input file contains the text supplied by its author.

Scores use NFC, casefolding, and Unicode word tokens with punctuation ignored.
They report substitution, deletion, insertion counts, and word-weighted aggregate
WER. WER can exceed 100%. For a reference with no words it is undefined; invented
words are reported as insertions and silence hallucinations. Numbers are not
equated with their spoken spelling. Word-token normalization does not evaluate
punctuation, code symbols, or formatting, so also review those explicitly.

## Acceptance gate

- Compare against Whistle and, if available, Wispr Flow on identical chosen audio.
- Report held-out word errors, exact names/numbers, meaning-changing mistakes,
  silence hallucinations, and the proportion of dictations requiring manual edits.
- Measure stop-to-insertion latency and peak memory on the target computer.
- Exercise cancellation, provider/model failures, timeouts, and focus changes.
- State what improved and what regressed; publish no parity claim without evidence.

The source settings still default to Turbo, but a first start picks the model as
described in the status at the top; the packaged v0.1.0 release still contains only
Whistle. A new portable release needs an executable built from the current source,
together with its model files.
