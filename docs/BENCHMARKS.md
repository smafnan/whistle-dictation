# Speed and accuracy

Measured on 15 and 16 December 2026 with version 0.5.0. The Cohere models, Handy's
engine, the short-dictation and silence checks and the repeats named below are from
16 December, the rest from 15 December. The engine tables can be repeated with
[`scripts/benchmark_engines.py`](../scripts/benchmark_engines.py) and, for Handy's
engine, [`scripts/benchmark_transcribe_cpp.py`](../scripts/benchmark_transcribe_cpp.py).

## What was measured

- **Computer:** a laptop with an Intel Core Ultra 7 258V, 32 GB of memory and the
  built-in Intel Arc 140V GPU, on mains power.
- **Recordings:** 40 English clips from LibriSpeech (276 seconds, 6.9 seconds each
  on average, 784 reference words) and 40 German clips from Multilingual LibriSpeech
  (595 seconds, 14.9 seconds each, 1,062 reference words). These are public
  audiobook recordings by other speakers.
- **Engines:** every model in the app, the way the app runs it. Also Handy's engine,
  transcribe.cpp 0.6.0, on the GPU through Vulkan and on the CPU, with the model
  files from Handy's catalog.
- **Errors** are the share of words that differ from the reference text (word error
  rate), scored on the raw recognizer output before any clean-up.
- **Time** is how long one clip took after the model was loaded and warmed up.

## Every engine in the app, same recordings

Recognition the way the app does it: the voice filter first, then the model, with
the language given. The 3-second column times English clips cut to 3 seconds.

| Engine | English errors | German errors | English, median | German, median | 3-second clip | Load |
| --- | --- | --- | --- | --- | --- | --- |
| Cohere Transcribe 2 on the GPU | 1.7 % | 3.9 % | 0.25 s | 0.49 s | 0.17 s | 5.8 s |
| Cohere Transcribe 2 Nano on the GPU | 2.0 % | 7.6 % | 0.12 s | 0.23 s | 0.08 s | 1.6 s |
| Whisper large-v3-turbo on the Intel GPU | 3.1 % | 8.3 % | 0.25 s | 0.42 s | 0.21 s | 3.9 s |
| Parakeet TDT 0.6B v3 (CPU) | 2.6 % | 16.5 % | 0.77 s | 1.26 s | 0.48 s | 3.0 s |
| Parakeet TDT 0.6B v2, English only (CPU) | 2.0 % | not offered | 0.78 s | not offered | 0.47 s | 3.4 s |
| Whisper small (CPU) | 4.0 % | 17.1 % | 1.57 s | 2.19 s | 1.54 s | 1.6 s |
| Cactus Whistle, the 17 MB model (CPU) | 4.5 % | 30.0 % | 0.32 s | 1.54 s | 0.10 s | 0.1 s |
| Whisper large-v3-turbo (CPU) | 2.9 % | 8.9 % | 5.69 s | 5.84 s | 5.57 s | 4.4 s |

With English and German both ticked, Whisper on the Intel GPU picks the language
itself. It was right for all 80 clips, with 3.2 % English and 8.4 % German errors
and the same speed.

In the app, the speech worker was ready 2.0 s after start with Nano, 6.2 s with
Cohere Transcribe 2 and 5.0 s with Whisper on the Intel GPU. The very first
transcribe.cpp run on a computer took about 7.5 s once, while the GPU programs were
prepared; later first runs took 0.1 to 0.3 s. The app makes that first run while it
loads the model. Since 0.6.0 it makes a second one there, on 28 seconds of silence,
the longest piece a dictation is cut into: without it the first real dictation
after loading Cohere Transcribe 2 took 1.5 to 1.9 s for an 8-second recording in 3
of 4 fresh starts, with it about 0.3 s in 4 of 4. Loading takes about 0.6 s longer
for it; Nano was fast both ways.

## The wait you feel

From the moment the recording is handed to the app's own speech worker until the
finished text comes back, with English and German ticked (20 clips of each). Each
cell gives the median and, in brackets, the time 95 % of the dictations stayed
within.

| Engine | 3 seconds | 8 seconds | Whole clip (7 to 15 seconds) | Language right |
| --- | --- | --- | --- | --- |
| Cohere Transcribe 2 Nano on the GPU | 0.08 s (0.09 s) | 0.14 s (0.17 s) | 0.19 s (0.31 s) | 40 of 40 at each length |
| Cohere Transcribe 2 on the GPU | 0.19 s (0.22 s) | 0.31 s (0.38 s) | 0.42 s (0.56 s) | 40 of 40 at each length |
| Whisper large-v3-turbo on the Intel GPU | 0.22 s (0.27 s) | 0.28 s (0.34 s) | 0.36 s (0.52 s) | 40 of 40 at each length |
| Parakeet TDT 0.6B v3 (CPU), 15 December | 0.52 s (0.66 s) | 0.92 s (1.09 s) | 1.14 s (1.64 s) | 34, 32 and 40 of 40 |

The Whisper row is the repeat of 16 December, the night the Cohere models were
measured. On 15 December it read the same, except 0.31 s (0.44 s) at 8 seconds.

Whisper reports the language it heard. Parakeet v3 and the Cohere models do not, so
the app decides from the text (see
[Short dictations and silence](#short-dictations-and-silence)).

Typing the text into the other application comes after this and is not included.

## Handy's engine with Handy's model files

Handy's engine, transcribe.cpp 0.6.0, was run on this laptop with the model files
from Handy's catalog (Q8_0 GGUF), through
[`scripts/benchmark_transcribe_cpp.py`](../scripts/benchmark_transcribe_cpp.py).
Same recordings and scoring as above, with the language given, but raw audio: no
voice filter. The GPU rows ran through Vulkan. The 3-second column is English, as
above. The app's two Cohere models use the same files in the same engine.

| Model in Handy's engine | Runs on | English errors | German errors | English, median | German, median | 3-second clip | Times faster than speech, English and German |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Cohere Transcribe 2 | GPU | 1.7 % | 3.9 % | 0.24 s | 0.46 s | 0.17 s | 24.5 and 30.2 |
| Cohere Transcribe 2 Nano | GPU | 2.2 % | 7.7 % | 0.12 s | 0.20 s | 0.08 s | 45.0 and 70.5 |
| Parakeet TDT 0.6B v3 | GPU | 2.7 % | 12.9 % | 0.43 s | 0.80 s | 0.18 s | 15.6 and 17.1 |
| Whisper large-v3-turbo | GPU | 2.6 % | 8.9 % | 1.04 s | 1.13 s | 0.97 s | 6.6 and 12.9 |
| Cohere Transcribe 2 Nano | CPU | 2.2 % | 7.7 % | 2.27 s | 3.82 s | 1.53 s | 2.1 and 3.6 |
| Parakeet TDT 0.6B v3 | CPU | 2.6 % | 12.9 % | 1.66 s | 2.78 s | 1.29 s | 3.8 and 5.4 |

The CPU rows may be slowed. On the night they were measured, the app's own Parakeet
v3 path took 0.91 s and 1.45 s per clip (median, English and German) against 0.77 s
and 1.26 s on 15 December, and a leftover test process may have been using one
processor core. The GPU timings repeated within about 5 %, and Whisper on the Intel
GPU in the app made the same errors as on 15 December at 0.26 s and 0.43 s per
clip.

Left to find the language itself, Nano in Handy's engine made 2.2 % English and
7.5 % German errors.

The Handy app itself was not run: not its recording pipeline, voice filter, settings
or text insertion. Only its engine and its model files were, through the script
above.

## Short dictations and silence

With English and German ticked and no language fixed, each dictation has to be put
down as one or the other. Whisper reports what it heard. The Cohere models do not,
so the app decides from the words of the text. Handy has a separate language
detector model (VoxLingua107 ECAPA), tried here limited to English and German. Each
cell gives how many of 40 English and of 40 German clips were named correctly.

| Speech in the clip | Whisper on the Intel GPU, its own detection | Nano, text decision | Cohere Transcribe 2, text decision | Handy's language detector |
| --- | --- | --- | --- | --- |
| 1.5 seconds | 40 and 35 | 38 and 30 | 38 and 34 | 40 and 30 |
| 3 seconds | 40 and 40 | 39 and 39 | 39 and 39 | 40 and 31 |

At 1.5 seconds the text gave Nano no answer for 7 clips; an undecided dictation is
treated as the first ticked language. At 8 seconds and on whole clips the text
decision was right for 39 English and all 40 German clips with both Cohere models,
while Handy's detector named 35 and 36 of the German ones. The app therefore keeps
its text decision and does not use the detector model. Through the app's own speech
worker, which trims silence first, both Cohere models were right for all 40
dictations (20 of each language) at 3 seconds, 8 seconds and whole clips.

**Silence.** Without a voice filter, both Cohere models write a stock phrase for
pure digital silence when a language is given, for example "I'm not sure." or "Und
dann haben wir hier die Kamera, die wir hier haben." They wrote nothing for hiss, a
click or a beep. The app therefore runs its voice filter (Silero VAD) before the
model and hands it only the parts with speech; a recording without speech gives no
text.

## What the numbers say

- **What the app starts with.** On first start the app picks the first of these
  that is installed and can run on this computer: Cohere Transcribe 2, then Nano
  (both need a GPU with a Vulkan driver), then Whisper on the Intel GPU, then the
  CPU models, Whisper large-v3-turbo first. Setup downloads Nano when it finds a GPU
  with a Vulkan driver and Whisper for the Intel GPU when it finds an Intel GPU; the
  full Cohere Transcribe 2 (2.35 GB) is fetched by the app on its first start where
  the graphics driver reports enough memory for it (since 0.8.1), and is a download
  in **Settings → Models** otherwise. So a fresh install on an Intel Arc laptop
  starts with Nano and moves to Cohere Transcribe 2 when that has arrived, and this
  laptop, where the full model is installed, starts with Cohere Transcribe 2.
- **Nano against the previous default.** Through the speech worker Nano answers in
  about a third to a half of the time Whisper on the Intel GPU needs (0.08 against
  0.22 s at 3 seconds, 0.14 against 0.28 s at 8 seconds, 0.19 against 0.36 s on
  whole clips). It is as accurate: 16 against 24 English and 81 against 88 German
  word errors are inside what chance explains. Clip by clip in German, Nano made
  fewer errors than Whisper on 16 clips, as many on 14 and more on 10.
- **Cohere Transcribe 2 halves the German errors on these clips.** It got 41 of
  1,062 German words wrong where Whisper on the Intel GPU got 88 (3.9 % against
  8.3 %), and 13 of 784 English words against 24, at about the same speed (0.19
  against 0.22 s at 3 seconds, 0.31 against 0.28 s at 8 seconds, 0.42 against
  0.36 s on whole clips). Clip by clip it made fewer German errors than Whisper on
  27 of the 40 clips, as many on 10 and more on 3, and made at most 4 errors on any
  clip. The German clips are narrow material (see the next point).
- **German, Parakeet.** Whisper on the Intel GPU makes half as many mistakes as
  Parakeet v3 in the app (88 against 175 of 1,062 words: 8.3 % against 16.5 %).
  Looked at clip by clip, Parakeet was worse on 25, equal on 11 and better on 4. One
  clip that it mostly left out carries 29 of its errors; without that clip it is
  14.2 % against 8.4 %. The spelling differences named below cost both engines the
  same. Handy's own Parakeet build in transcribe.cpp made 137 German errors
  (12.9 %), so the gap to Whisper is smaller with Handy's build than with the app's
  ONNX build on the CPU. All the German results here rest on narrow material,
  though: old literary German, and half of the 40 clips come from the same novel.
  On Handy's published test with modern sentences (further down) Parakeet v3 and
  Whisper large-v3-turbo are less than one point apart.
- **English.** Cohere Transcribe 2 made the fewest errors, 13 of 784 words. Nano and
  Parakeet v2 got 16 wrong, Parakeet v3 20 and Whisper on the Intel GPU 24; among
  these four, a difference of a few words in 784 is inside what chance explains.
- **The error rates look worse than everyday dictation is likely to be.** The clips
  are nineteenth-century novels. About a third of the English "errors" are the
  reference text's old spelling ("to day", "to morrow", "dust pan") and rare names
  (Bragelonne, Manicamp). The German ones include the name Schultze written as
  Schulze five times, "Phantasie" against "Fantasie" and "dagewesen" against
  "da gewesen".
- **Handy.** Handy's catalog picks Cohere Transcribe 2 Nano for English plus German.
  In Handy's engine on this laptop it made 2.2 % English and 7.7 % German errors (17
  and 82 words) at 0.12 s and 0.20 s per clip (median). The app runs the same model
  files in the same engine and adds its voice filter and its language decision:
  2.0 % and 7.6 % (16 and 81 words), 0.12 s and 0.23 s. With the same model the two
  are level on recognition by construction; nothing measured here shows this app
  faster or more accurate than Handy with the same model. Handy also offers the full
  Cohere Transcribe 2.
- **Wispr Flow** was not run, and its published figures (further down) cannot be set
  against these tables. All that can be said: with the Cohere models the wait for
  the text here, 0.08 to 0.42 s (median) before typing is added, is below the
  700 milliseconds Flow targets, and the app runs offline.

## What two other products publish

These figures were not measured here. They are the makers' own, on their own
recordings and computers, so they cannot be set against the tables above.

**Handy 0.10.3** (7 December 2026) runs every model through its own engine,
transcribe.cpp, with the GPU on 64-bit Windows. Its model catalog gives error rates
on the FLEURS test set and speed on a Ryzen 4750U laptop:

| Model in Handy's catalog | English errors | German errors | Times faster than speech, CPU | With the GPU |
| --- | --- | --- | --- | --- |
| Cohere Transcribe 2 Nano (its pick for English + German) | 4.05 % | 4.40 % | 18.9 | 31.3 |
| Cohere Transcribe 2 (its most accurate pick) | 3.27 % | 3.31 % | 5.1 | 9.4 |
| Parakeet TDT 0.6B v3 | 4.83 % | 5.24 % | 13.7 | 25.1 |
| Whisper large-v3-turbo | 4.38 % | 4.54 % | 1.4 | 3.1 |

Source: [`catalog.json` at tag v0.10.3](https://github.com/cjpais/Handy/blob/v0.10.3/src-tauri/src/catalog/catalog.json)
and [models.handy.computer](https://models.handy.computer/recommendations).

**Wispr Flow** transcribes on its servers and needs an internet connection
([what to expect from Flow](https://docs.wisprflow.ai/articles/4048537120-what-to-expect-from-flow-accuracy-and-known-limitations)).
It states a target, not a measurement, of "under 700 milliseconds, from the moment
a user stops speaking to the moment words appear"
([Canto-1 results](https://wisprflow.ai/canto-1-results)), and a German error rate
of 4.5 % for its newest model and 6.5 % for the one before, on its own users'
dictations ([Canto-2](https://wisprflow.ai/canto-2)). The newest model was released
in the Americas first. Flow recognises one language per dictation.

## What this does not show

- **Wispr Flow was not run.** It needs an account and sends audio to its servers.
- **The Handy app itself was not run.** Only its engine and its model files were;
  its recording pipeline, voice filter, settings and text insertion were not part of
  the test. The Parakeet rows in the app's own tables are the app's ONNX build on
  the CPU, not Handy's.
- **Only one graphics processor was tried.** The app offers the Cohere models on any
  GPU with a Vulkan driver, but only the Intel Arc 140V was tested: not GPUs from
  AMD or NVIDIA, and not GPUs with little memory.
- **The CPU rows of Handy's engine may be slowed** (see above), so they may
  understate its speed on a CPU.
- **Your voice is not in the test set.** **Compare models** in the app records you
  reading a few sentences, in English, German or both, and scores every downloaded
  model on them. That is the number that counts.
