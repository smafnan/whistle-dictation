"""Speech-model catalog, recognizer adapters, VAD and cue synthesis (no model files needed)."""
from __future__ import annotations

import io
import time
import wave
from types import SimpleNamespace

import numpy as np
import pytest

from whistle import engine, feedback, models, parakeet, runtime, vad, whisper
from whistle.audio import CapturedAudio
from whistle.config import RECOGNIZERS, Settings


class FakeWhisperModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, samples, **options):
        self.calls.append(options)
        info = SimpleNamespace(language=options["language"] or "de")
        return [SimpleNamespace(text=" Hello"), SimpleNamespace(text="  "), SimpleNamespace(text="world. ")], info


def whisper_with(model, translate=False):
    recognizer = object.__new__(whisper.WhisperRecognizer)
    recognizer.model = model
    recognizer.supports_translation = translate
    return recognizer


def test_whisper_passes_language_beam_vad_and_bounded_vocabulary_prompt():
    model = FakeWhisperModel()
    result = whisper_with(model).transcribe(np.zeros(16000, np.float32), language="de",
                                            keywords=[f"Term{index}" for index in range(100)])
    assert result == {"text": "Hello world.", "language": "de"}
    options = model.calls[0]
    assert options["language"] == "de" and options["beam_size"] == 5 and options["vad_filter"]
    assert options["initial_prompt"].startswith("Vocabulary: Term0, Term1")
    assert len(options["initial_prompt"]) == 240
    assert "task" not in options


def test_whisper_without_vocabulary_sends_no_prompt():
    model = FakeWhisperModel()
    whisper_with(model).transcribe(np.zeros(16000, np.float32), language=None, keywords=[])
    assert "initial_prompt" not in model.calls[0]


def test_translation_only_reaches_models_that_support_it():
    capable, plain = FakeWhisperModel(), FakeWhisperModel()
    result = whisper_with(capable, translate=True).transcribe(
        np.zeros(16000, np.float32), language="de", keywords=[], task="translate")
    whisper_with(plain).transcribe(np.zeros(16000, np.float32), language="de", keywords=[], task="translate")
    assert capable.calls[0]["task"] == "translate" and result["language"] == "en"
    assert "task" not in plain.calls[0]


def test_recognition_requests_translation_only_when_enabled_and_supported():
    seen = []
    model = SimpleNamespace(supports_translation=True,
                            transcribe=lambda chunk, **options: seen.append(options) or {"text": "hi"})
    samples = np.full(16000, 0.1, np.float32)
    engine.recognize_detailed(model, samples, Settings())
    engine.recognize_detailed(model, samples, Settings(translate_to_english=True))
    engine.recognize_detailed(SimpleNamespace(transcribe=lambda chunk, **options: seen.append(options) or {"text": ""}),
                              samples, Settings(translate_to_english=True))
    assert [options.get("task") for options in seen] == [None, "translate", None]
    # Translating with the default "English" would mislabel the speech: detect instead.
    assert seen[1]["language"] is None
    engine.recognize_detailed(model, samples, Settings(translate_to_english=True, language="de"))
    assert seen[-1]["language"] == "de"


def test_catalog_pins_every_file_with_full_sha256_and_size():
    assert RECOGNIZERS == set(models.CATALOG)
    assert {"cohere", "cohere_nano", "turbo_gpu", "turbo", "parakeet", "parakeet_en", "whisper_small",
            "whistle"} <= set(models.CATALOG)
    for spec in models.CATALOG.values():
        if spec.engine == "whistle":
            continue
        assert len(spec.revision) == 40 and spec.repository
        assert spec.files and all(len(item.sha256) == 64 and int(item.sha256, 16) >= 0 and item.size > 0
                                  for item in spec.files)
        assert spec.engine in {"gguf", "openvino", "whisper", "onnx"} and (spec.engine != "onnx" or spec.onnx_name)
        # A GGUF model is one file, needs a GPU and takes no vocabulary prompt.
        assert spec.engine != "gguf" or (len(spec.files) == 1 and spec.files[0].name.endswith(".gguf")
                                         and spec.needs_gpu and not spec.hints)
    assert [spec.id for spec in models.CATALOG.values() if spec.translate] == ["whisper_small"]


def install_fake(root, monkeypatch, model_id, corrupt=None):
    spec = models.get(model_id)
    directory = models.model_directory(root, model_id)
    directory.mkdir(parents=True)
    files = []
    for item in spec.files:
        (directory / item.name).write_bytes(item.name.encode())
        digest = "0" * 64 if item.name == corrupt else runtime.sha256(directory / item.name)
        files.append(models.ModelFile(item.name, digest, len(item.name.encode())))
    monkeypatch.setitem(models.CATALOG, model_id, models.ModelSpec(**{**spec.__dict__, "files": tuple(files)}))
    return directory


@pytest.mark.parametrize("model_id", ["turbo", "parakeet", "parakeet_en", "whisper_small"])
def test_verification_reports_missing_then_accepts_pinned_files(tmp_path, monkeypatch, model_id):
    assert not models.installed(tmp_path, model_id)
    with pytest.raises(RuntimeError, match="not installed"):
        models.verify(tmp_path, model_id)
    directory = install_fake(tmp_path, monkeypatch, model_id)
    assert models.installed(tmp_path, model_id)
    assert models.verify(tmp_path, model_id) == directory


def test_verification_names_the_corrupt_file(tmp_path, monkeypatch):
    install_fake(tmp_path, monkeypatch, "parakeet", corrupt="vocab.txt")
    with pytest.raises(RuntimeError, match=r"checksum mismatch \(vocab.txt\)"):
        models.verify(tmp_path, "parakeet")


def test_truncated_download_is_not_reported_as_installed(tmp_path, monkeypatch):
    directory = install_fake(tmp_path, monkeypatch, "whisper_small")
    (directory / "model.bin").write_bytes(b"short")
    assert not models.installed(tmp_path, "whisper_small")


def test_remove_deletes_only_that_models_folder(tmp_path, monkeypatch):
    install_fake(tmp_path, monkeypatch, "parakeet_en")
    keep = install_fake(tmp_path, monkeypatch, "parakeet")
    models.remove(tmp_path, "parakeet_en")
    assert not models.model_directory(tmp_path, "parakeet_en").exists() and keep.is_dir()
    with pytest.raises(RuntimeError, match="cannot be removed"):
        models.remove(tmp_path, "whistle")


def test_download_progress_counts_partial_files(tmp_path, monkeypatch):
    directory = models.model_directory(tmp_path, "parakeet")
    (directory / ".cache" / "download").mkdir(parents=True)
    (directory / ".cache" / "download" / "encoder.incomplete").write_bytes(b"x" * 1000)
    assert models.downloaded_bytes(tmp_path, "parakeet") == 1000


def test_a_partial_download_in_a_long_folder_path_is_counted_and_removed(tmp_path):
    # The hub library names a partial file with about 110 characters; with the app in a folder
    # that has a long path the whole is beyond the 260 characters Windows takes without a prefix.
    root = tmp_path / ("a" * 60) / ("b" * 60)
    download = models.model_directory(root, "parakeet") / ".cache" / "huggingface" / "download"
    partial = download / ("x" * 44 + "." + "0" * 64 + ".incomplete")
    assert len(str(partial)) > 260
    prefixed = models._beyond_260(partial)
    __import__("os").makedirs(models._beyond_260(download))
    with open(prefixed, "wb") as file:
        file.write(b"x" * 1000)
    assert models.downloaded_bytes(root, "parakeet") == 1000
    models.remove(root, "parakeet")
    assert not models.model_directory(root, "parakeet").exists()
    assert models.downloaded_bytes(root, "parakeet") == 0


def test_download_fetches_only_pinned_files_at_the_pinned_revision(tmp_path, monkeypatch):
    calls = []
    hub = SimpleNamespace(snapshot_download=lambda **options: calls.append(options),
                          constants=SimpleNamespace(HF_HUB_DISABLE_XET=False))
    monkeypatch.setitem(__import__("sys").modules, "huggingface_hub", hub)
    monkeypatch.setattr(models, "verify", lambda root, model_id: None)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.delenv("HF_HUB_DISABLE_XET", raising=False)
    models.download(tmp_path, "whisper_small")
    spec = models.get("whisper_small")
    assert calls[0]["repo_id"] == spec.repository and calls[0]["revision"] == spec.revision
    assert calls[0]["allow_patterns"] == [item.name for item in spec.files]
    assert __import__("os").environ["HF_HUB_OFFLINE"] == "1"
    # Plain HTTPS, which goes on from a partial file, and never the user's own hub account.
    assert hub.constants.HF_HUB_DISABLE_XET is True and __import__("os").environ["HF_HUB_DISABLE_XET"] == "1"
    assert calls[0]["token"] is False


def test_a_download_with_wrong_bytes_is_removed_so_the_next_one_fetches_it_again(tmp_path, monkeypatch):
    directory = install_fake(tmp_path, monkeypatch, "parakeet", corrupt="vocab.txt")
    noted = directory / ".cache" / "huggingface" / "download" / "vocab.txt.metadata"
    noted.parent.mkdir(parents=True)
    noted.write_text("etag", encoding="utf-8")
    hub = SimpleNamespace(snapshot_download=lambda **options: None,
                          constants=SimpleNamespace(HF_HUB_DISABLE_XET=False))
    monkeypatch.setitem(__import__("sys").modules, "huggingface_hub", hub)
    with pytest.raises(RuntimeError, match=r"checksum mismatch \(vocab.txt\)"):
        models.download(tmp_path, "parakeet")
    assert not (directory / "vocab.txt").exists() and not noted.exists()
    kept = [item.name for item in models.get("parakeet").files if (directory / item.name).is_file()]
    assert len(kept) == len(models.get("parakeet").files) - 1  # the good files stay


def parakeet_with(model):
    recognizer = object.__new__(parakeet.ParakeetRecognizer)
    recognizer.model = model
    return recognizer


def test_parakeet_decodes_only_voiced_audio_and_ignores_hints(monkeypatch):
    voiced = np.ones(8000, np.float32)
    monkeypatch.setattr(vad, "speech_only", lambda samples: voiced)
    calls = []
    model = SimpleNamespace(recognize=lambda samples, sample_rate: calls.append((samples, sample_rate)) or " Hi. ")
    result = parakeet_with(model).transcribe(np.zeros(16000, np.float32), language="de", keywords=["X"])
    assert result == {"text": "Hi."}
    assert calls[0][0] is voiced and calls[0][1] == 16000


def test_parakeet_skips_decoder_when_no_speech_is_detected(monkeypatch):
    monkeypatch.setattr(vad, "speech_only", lambda samples: None)
    model = SimpleNamespace(recognize=lambda *args, **kwargs: pytest.fail("decoder must not run"))
    assert parakeet_with(model).transcribe(np.zeros(16000, np.float32), language=None, keywords=[]) == {"text": ""}


def test_speech_only_returns_none_for_silence():
    pytest.importorskip("faster_whisper")
    assert vad.speech_only(np.zeros(32000, np.float32)) is None


def test_speech_only_joins_spans_with_short_gaps(monkeypatch):
    silero = pytest.importorskip("faster_whisper.vad")
    monkeypatch.setattr(silero, "get_speech_timestamps",
                        lambda samples, options, sampling_rate: [{"start": 0, "end": 10}, {"start": 20, "end": 30}])
    samples = np.arange(40, dtype=np.float32)
    joined = vad.speech_only(samples)
    gap = int(vad.SPAN_GAP_SECONDS * 16000)
    assert len(joined) == 20 + gap
    assert np.array_equal(joined[:10], samples[:10]) and np.array_equal(joined[-10:], samples[20:30])
    assert not joined[10:10 + gap].any()


@pytest.mark.parametrize("model_id,engine_name", [("turbo", "whisper"), ("whisper_small", "whisper"),
                                                  ("parakeet", "onnx"), ("parakeet_en", "onnx")])
def test_load_verifies_then_builds_the_right_recognizer(tmp_path, monkeypatch, model_id, engine_name):
    built = []
    monkeypatch.setattr(models, "verify", lambda root, selected: tmp_path / selected)
    monkeypatch.setattr(whisper, "WhisperRecognizer",
                        lambda directory, translate: built.append(("whisper", directory.name, translate)))
    monkeypatch.setattr(parakeet, "ParakeetRecognizer",
                        lambda directory, name: built.append(("onnx", directory.name, name)))
    engine.load_recognizer(tmp_path, model_id)
    spec = models.get(model_id)
    expected = spec.translate if engine_name == "whisper" else spec.onnx_name
    assert built == [(engine_name, model_id, expected)]


def test_load_recognizer_rejects_unknown_names(tmp_path):
    with pytest.raises(RuntimeError, match="Unknown speech model"):
        engine.load_recognizer(tmp_path, "remote")


def test_recognize_samples_returns_raw_text_without_formatting():
    model = SimpleNamespace(transcribe=lambda chunk, **options: {"text": " um a lift "})
    settings = Settings(keywords=["Lyft"], terminal_punctuation=True)
    text, chunks = engine.recognize_samples(model, np.full(16000, 0.1, np.float32), settings)
    assert (text, chunks) == ("um a lift", 1)
    formatted = engine.transcribe_recording(model, CapturedAudio(np.full(16000, 0.1, np.float32), 16000), settings)
    assert formatted["text"] == "A Lyft."


def test_cue_wav_is_short_valid_audio():
    for name in feedback.CUES:
        with wave.open(io.BytesIO(feedback.cue_wav(name)), "rb") as cue:
            assert (cue.getnchannels(), cue.getsampwidth(), cue.getframerate()) == (1, 2, feedback.SAMPLE_RATE)
            assert cue.getnframes() == 2 * int(feedback.NOTE_SECONDS * feedback.SAMPLE_RATE)
    assert feedback.cue_wav("start") != feedback.cue_wav("stop")


def test_cue_file_is_written_once_and_rewritten_if_changed(tmp_path):
    path = feedback.cue_path(tmp_path, "start")
    first = path.stat().st_mtime_ns
    time.sleep(0.01)
    assert feedback.cue_path(tmp_path, "start") == path and path.stat().st_mtime_ns == first
    path.write_bytes(b"tampered")
    assert feedback.cue_path(tmp_path, "start").read_bytes() == feedback.cue_wav("start")


def test_cue_playback_failure_never_raises(tmp_path, monkeypatch):
    winsound = pytest.importorskip("winsound")
    monkeypatch.setattr(winsound, "PlaySound", lambda *args: (_ for _ in ()).throw(RuntimeError("no device")))
    feedback.play_cue(tmp_path, "stop")


def real_model_root(directory_name):
    root = runtime.app_directory()
    if not (root / "models" / directory_name).is_dir():
        pytest.skip(f"Downloaded models/{directory_name} is required")
    return root


@pytest.mark.integration
def test_real_parakeet_worker_transcribes_generated_speech():
    root = real_model_root("parakeet-tdt-0.6b-v3")
    path = root / ".cache" / "speech-smoke.wav"
    if not path.is_file():
        pytest.skip("Generated speech smoke fixture is required")
    with wave.open(str(path), "rb") as source:
        audio = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(np.float32)
        recording = CapturedAudio(audio / 32768.0, source.getframerate())
    service = engine.EngineService(root)
    service.recognizer = "parakeet"
    try:
        service.start()
        deadline = time.monotonic() + 60
        message = None
        submitted = False
        while time.monotonic() < deadline and message is None:
            for event in service.poll():
                if event["kind"] == "error":
                    pytest.fail(event["message"])
                if event["kind"] == "ready" and not submitted:
                    service.submit("parakeet-speech", recording, Settings(recognizer="parakeet"))
                    submitted = True
                if event["kind"] == "result":
                    message = event
            time.sleep(0.02)
        assert message is not None, "Parakeet worker did not answer in time"
        assert "dictation" in message["text"].casefold()
    finally:
        service.close()


def test_filtered_recognizer_skips_non_speech_and_passes_voiced_audio(monkeypatch):
    calls = []
    inner = SimpleNamespace(transcribe=lambda samples, **options: calls.append((samples, options)) or {"text": "ok"})
    filtered = vad.FilteredRecognizer(inner)
    monkeypatch.setattr(vad, "speech_only", lambda samples: None)
    assert filtered.transcribe(np.zeros(16000, np.float32), language="en", keywords=[]) == {"text": ""}
    assert calls == []
    voiced = np.ones(10, np.float32)
    monkeypatch.setattr(vad, "speech_only", lambda samples: voiced)
    assert filtered.transcribe(np.zeros(16000, np.float32), language="de", keywords=["X"]) == {"text": "ok"}
    assert calls[0][0] is voiced and calls[0][1] == {"language": "de", "keywords": ["X"]}


@pytest.mark.parametrize("theme", ["chime", "pop", "soft"])
def test_every_theme_synthesizes_distinct_start_and_stop_cues(theme):
    start, stop = feedback.cue_wav("start", theme), feedback.cue_wav("stop", theme)
    assert start != stop
    with wave.open(io.BytesIO(start), "rb") as cue:
        assert cue.getframerate() == feedback.SAMPLE_RATE and 0 < cue.getnframes() < feedback.SAMPLE_RATE


def peak(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes), "rb") as cue:
        return int(np.abs(np.frombuffer(cue.readframes(cue.getnframes()), "<i2").astype(np.int32)).max())


def test_volume_scales_cues_and_zero_volume_plays_nothing(tmp_path, monkeypatch):
    assert peak(feedback.cue_wav("start", "chime", 30)) * 2 == pytest.approx(peak(feedback.cue_wav("start", "chime", 60)), abs=2)
    assert peak(feedback.cue_wav("start", "chime", 0)) == 0
    played = []
    monkeypatch.setattr(feedback.sys, "platform", "win32")
    monkeypatch.setitem(__import__("sys").modules, "winsound",
                        SimpleNamespace(PlaySound=lambda *args: played.append(args),
                                        SND_FILENAME=1, SND_ASYNC=2, SND_NODEFAULT=4))
    feedback.play_cue(tmp_path, "start", "chime", 0)
    assert played == []
    feedback.play_cue(tmp_path, "start", "chime", 50)
    assert len(played) == 1


def test_custom_theme_uses_users_wav_scaled_by_volume_or_falls_back(tmp_path):
    assert feedback.cue_bytes(tmp_path, "start", "custom", 60) == feedback.cue_wav("start", "chime", 60)
    sounds = tmp_path / "data" / "sounds"
    sounds.mkdir(parents=True)
    with wave.open(str(sounds / "custom-start.wav"), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(22050)
        target.writeframes(np.full(2205, 10000, "<i2").tobytes())
    custom = feedback.cue_bytes(tmp_path, "start", "custom", 50)
    assert peak(custom) == 5000
    (sounds / "custom-stop.wav").write_bytes(b"not a wav file")
    assert feedback.cue_bytes(tmp_path, "stop", "custom", 60) == feedback.cue_wav("stop", "chime", 60)


def test_recognize_detailed_reports_first_language_and_raw_text():
    responses = iter([{"text": "eins", "language": "de"}, {"text": "zwei", "language": "en"}])
    model = SimpleNamespace(transcribe=lambda chunk, **options: next(responses))
    samples = np.full(16000 * 40, 0.1, np.float32)
    assert engine.recognize_detailed(model, samples, Settings(language=None)) == {
        "text": "eins zwei", "chunks": 2, "language": "de"}


def test_transcription_result_carries_raw_text_and_detected_language_for_fillers():
    model = SimpleNamespace(transcribe=lambda chunk, **options: {"text": "äh wir gehen", "language": "de"})
    result = engine.transcribe_recording(model, CapturedAudio(np.full(16000, 0.1, np.float32), 16000),
                                         Settings(language=None, spoken_languages=["en", "de"]))
    assert (result["raw_text"], result["language"], result["text"]) == ("äh wir gehen", "de", "Wir gehen")


def clip():
    return CapturedAudio(np.full(16000, 0.1, np.float32), 16000)


def test_bilingual_user_gets_each_dictation_in_its_own_language_without_a_reported_language():
    # Parakeet reports no language: the text decides between the languages the user speaks.
    settings = Settings(language=None, spoken_languages=["en", "de"])
    german = SimpleNamespace(transcribe=lambda chunk, **options: {"text": "ähm ich möchte das Konto wechseln"})
    english = SimpleNamespace(transcribe=lambda chunk, **options: {"text": "um I would like to change the account"})
    assert engine.transcribe_recording(german, clip(), settings)["language"] == "de"
    result = engine.transcribe_recording(english, clip(), settings)
    assert result["language"] == "en" and result["text"] == "I would like to change the account"


def test_detection_outside_the_users_languages_is_overridden_by_the_text():
    settings = Settings(language=None, spoken_languages=["en", "de"])
    model = SimpleNamespace(transcribe=lambda chunk, **options: {"text": "wir gehen nach Hause", "language": "nl"})
    assert engine.transcribe_recording(model, clip(), settings)["language"] == "de"


def test_candidates_reach_only_recognizers_that_accept_them_and_only_in_automatic_mode():
    seen = []
    capable = SimpleNamespace(accepts_candidates=True,
                              transcribe=lambda chunk, **options: seen.append(options) or {"text": "hi"})
    plain = SimpleNamespace(transcribe=lambda chunk, **options: seen.append(options) or {"text": "hi"})
    samples = np.full(16000, 0.1, np.float32)
    engine.recognize_detailed(capable, samples, Settings(language=None, spoken_languages=["en", "de"]))
    engine.recognize_detailed(capable, samples, Settings(language="de", spoken_languages=["en", "de"]))
    engine.recognize_detailed(plain, samples, Settings(language=None, spoken_languages=["en", "de"]))
    assert [options.get("candidates") for options in seen] == [["en", "de"], None, None]


def test_whisper_decodes_again_when_it_detects_a_language_the_user_does_not_speak():
    class Detecting:
        def __init__(self):
            self.languages = []

        def transcribe(self, samples, **options):
            self.languages.append(options["language"])
            detected = options["language"] or "nl"
            info = SimpleNamespace(language=detected, all_language_probs=[("nl", 0.5), ("de", 0.4), ("en", 0.1)])
            return [SimpleNamespace(text="wir gehen" if detected == "de" else "we gaan")], info

    model = Detecting()
    result = whisper_with(model).transcribe(np.zeros(16000, np.float32), language=None, keywords=[],
                                            candidates=["en", "de"])
    assert model.languages == [None, "de"] and result == {"text": "wir gehen", "language": "de"}
    model.languages.clear()
    whisper_with(model).transcribe(np.zeros(16000, np.float32), language=None, keywords=[], candidates=["nl", "de"])
    assert model.languages == [None]  # detection already inside the set: one pass only


class Result:
    def __init__(self, text, language):
        self.text, self.language = text, language

    def __str__(self):
        return self.text


class ScriptedPipeline:
    """Returns what Whisper 'detects' unless a language is forced."""

    def __init__(self, detected):
        self.calls, self.detected = [], detected

    def generate(self, samples, **options):
        self.calls.append(options)
        language = options["language"].strip("<|>") if "language" in options else self.detected
        text = {"de": " Wir gehen nach Hause. ", "en": " We are going home. ", "nl": " Wij gaan naar huis. "}[language]
        return Result(text, language)


def openvino_with(pipeline):
    from whistle import ovwhisper

    recognizer = object.__new__(ovwhisper.OpenVinoWhisperRecognizer)
    recognizer.pipe = pipeline
    return recognizer


def test_gpu_whisper_reports_detected_language_and_sends_a_style_prompt(monkeypatch):
    monkeypatch.setattr(vad, "speech_only", lambda samples: samples)
    pipeline = ScriptedPipeline("de")
    result = openvino_with(pipeline).transcribe(np.ones(16000, np.float32), language=None, keywords=["Kubernetes"],
                                                candidates=["en", "de"])
    assert result == {"text": "Wir gehen nach Hause.", "language": "de"}
    options = pipeline.calls[0]
    assert "language" not in options and options["task"] == "transcribe"
    assert options["initial_prompt"] == "Hello, how are you? Hallo, wie geht es Ihnen? Kubernetes."


def test_gpu_whisper_fixed_language_is_forced(monkeypatch):
    monkeypatch.setattr(vad, "speech_only", lambda samples: samples)
    pipeline = ScriptedPipeline("de")
    result = openvino_with(pipeline).transcribe(np.ones(16000, np.float32), language="en", keywords=[])
    assert result["language"] == "en" and pipeline.calls[0]["language"] == "<|en|>"
    assert pipeline.calls[0]["initial_prompt"] == "Hello, how are you?"


def test_gpu_whisper_redecodes_when_detection_leaves_the_users_languages(monkeypatch):
    monkeypatch.setattr(vad, "speech_only", lambda samples: samples)
    pipeline = ScriptedPipeline("nl")
    result = openvino_with(pipeline).transcribe(np.ones(16000, np.float32), language=None, keywords=[],
                                                candidates=["en", "de"])
    assert len(pipeline.calls) == 2 and pipeline.calls[1]["language"] in ("<|en|>", "<|de|>")
    assert result["language"] in ("en", "de")


def test_gpu_whisper_never_decodes_silence(monkeypatch):
    monkeypatch.setattr(vad, "speech_only", lambda samples: None)
    pipeline = ScriptedPipeline("en")
    assert openvino_with(pipeline).transcribe(np.zeros(16000, np.float32), language=None, keywords=[]) == {"text": ""}
    assert pipeline.calls == []


def test_style_prompt_follows_spoken_languages_and_is_bounded():
    from whistle.language import PROMPT_LIMIT, style_prompt

    assert style_prompt(["de"], []) == "Hallo, wie geht es Ihnen?"
    assert style_prompt([], []) == "Hello, how are you?"
    assert len(style_prompt(["en", "de"], ["Wort" * 30] * 10)) == PROMPT_LIMIT


@pytest.fixture(autouse=True)
def fresh_gpu_answers(monkeypatch):
    """Each test starts without remembered GPU answers (they are cached once per app run)."""
    monkeypatch.setattr(models, "_GPUS", {})
    monkeypatch.setattr(models, "_probe_waited", 0.0)


def gpus_here(monkeypatch, gguf=(), openvino=()):
    """Answer the GPU question without starting a probe process."""
    monkeypatch.setattr(models, "_GPUS", {"gguf": list(gguf), "openvino": list(openvino)})


ARC = ("Intel(R) Arc(TM) 140V GPU (16GB)", 19_293_264_568)


def test_gpu_model_is_recommended_only_when_installed_and_usable(tmp_path, monkeypatch):
    present = {"turbo", "parakeet"}
    monkeypatch.setattr(models, "installed", lambda root, model_id: model_id in present)
    gpus_here(monkeypatch, openvino=[("Intel(R) Arc(TM) 140V GPU", 0)])
    assert models.recommended(tmp_path) == "turbo"
    present.add("turbo_gpu")
    assert models.recommended(tmp_path) == "turbo_gpu" and models.usable("turbo_gpu")
    gpus_here(monkeypatch)
    assert models.recommended(tmp_path) == "turbo" and not models.usable("turbo_gpu")
    assert models.usable("parakeet")


def test_only_a_gpu_with_known_memory_is_sure_to_run_the_large_model(monkeypatch):
    need = int(models.get("cohere").size_bytes * 1.2)
    gpus_here(monkeypatch, gguf=[ARC])
    assert models.usable("cohere") and models.surely_usable("cohere")
    gpus_here(monkeypatch, gguf=[("A driver that does not say", 0)])
    assert models.usable("cohere") and not models.surely_usable("cohere")  # good enough for a click only
    gpus_here(monkeypatch, gguf=[("Just too small", need - 1)])
    assert not models.usable("cohere") and not models.surely_usable("cohere")
    gpus_here(monkeypatch, gguf=[("Just enough", need)])
    assert models.surely_usable("cohere")
    gpus_here(monkeypatch)
    assert not models.surely_usable("cohere") and models.surely_usable("parakeet")
    gpus_here(monkeypatch, openvino=[("Intel(R) Arc(TM) 140V GPU", 0)])
    assert models.surely_usable("turbo_gpu")  # no memory rule for the Intel models


def test_the_state_of_the_automatic_download_has_a_file_of_its_own(tmp_path):
    path = tmp_path / "data" / "model-download.json"
    assert models.download_state(tmp_path) is None and models.download_failures(tmp_path) == 0
    models.set_download_state(tmp_path, "pending")
    assert models.download_state(tmp_path) == "pending" and models.download_failures(tmp_path) == 0
    assert not (tmp_path / "data" / "settings.json").exists()  # the settings stay readable by older versions
    assert not list(path.parent.glob("*.partial"))
    models.set_download_state(tmp_path, "pending", 2)
    assert models.download_failures(tmp_path) == 2
    for state in models.DOWNLOAD_STATES:
        models.set_download_state(tmp_path, state)
        assert models.download_state(tmp_path) == state
    with pytest.raises(ValueError):
        models.set_download_state(tmp_path, "later")
    assert models.download_state(tmp_path) == models.DOWNLOAD_STATES[-1]
    # A file that cannot be read, or one about another model, counts as no state at all.
    for text in ("", "not json", "[]", '{"state": "pending"}', '{"model": "turbo", "state": "pending"}',
                 '{"model": "cohere", "state": "soon"}', '{"model": "cohere", "state": "pending", "failures": "x"}'):
        path.write_text(text, encoding="utf-8")
        assert models.download_failures(tmp_path) == 0
        assert models.download_state(tmp_path) == ("pending" if text.endswith('"x"}') else None)


def test_the_automatic_model_is_the_best_one_and_is_not_in_the_release(tmp_path):
    spec = models.get(models.AUTOMATIC)
    assert models.PREFERENCE[0] == models.AUTOMATIC and spec.needs_gpu and spec.engine == "gguf"
    assert spec.size_bytes > 2_000_000_000  # too large for the release ZIP: that is why it is fetched


def test_gpu_question_is_asked_once_in_a_separate_process(monkeypatch):
    asked, probe = [], models._probe_gpus
    monkeypatch.setattr(models, "_probe_gpus", lambda engine, seconds: asked.append(engine) or [ARC])
    assert models.gpus("gguf") == [ARC] and models.gpus("gguf") == [ARC] and asked == ["gguf"]
    # The real probe: a child process answers through a pipe (an unknown engine has no GPUs).
    assert probe("none") == []


def test_gpu_probes_of_one_run_share_one_time_limit(monkeypatch):
    clock, asked = SimpleNamespace(now=0.0), []

    def probe(engine, seconds):
        asked.append((engine, seconds))
        clock.now += {"gguf": 0.3, "openvino": seconds}[engine]  # the second driver hangs
        return [] if engine == "gguf" else None

    monkeypatch.setattr(models, "_probe_gpus", probe)
    monkeypatch.setattr(models.time, "monotonic", lambda: clock.now)
    assert models.gpus("gguf") == [] and models.gpus("openvino") == []
    assert asked[0] == ("gguf", 20) and asked[1] == ("openvino", pytest.approx(19.7))
    asked.clear()
    assert models.gpus("other") == [] and asked == []  # no time left: not asked at all
    # Only the first driver said that there is no GPU. The other two said nothing.
    assert models.gpus_answered("gguf")
    assert not models.gpus_answered("openvino") and not models.gpus_answered("other")
    assert models.gpus_known()  # no window waits for them any longer


def test_a_gpu_question_without_an_answer_is_not_the_answer_no(monkeypatch):
    assert not models.gpus_answered("gguf")  # not asked yet
    monkeypatch.setattr(models, "_probe_gpus", lambda engine, seconds: None)
    assert models.gpus("gguf") == [] and not models.gpus_answered("gguf")
    assert not models.usable("cohere") and not models.surely_usable("cohere")  # nothing runs on it meanwhile
    assert models.known_usable("cohere") is False and models.usable("parakeet")
    gpus_here(monkeypatch)
    assert models.gpus_answered("gguf") and models.gpus_answered("openvino")  # an answer: there is none
    gpus_here(monkeypatch, gguf=[ARC])
    assert models.gpus_answered("gguf") and models.usable("cohere")


def test_gpu_probe_child_reports_devices_and_always_answers(monkeypatch):
    from whistle import transcribecpp

    sent = []
    pipe = SimpleNamespace(send=sent.append, close=lambda: None)
    monkeypatch.setattr(transcribecpp, "gpu_devices", lambda: [SimpleNamespace(description=ARC[0], memory_total=ARC[1])])
    models._report_gpus("gguf", pipe)
    monkeypatch.setattr(transcribecpp, "gpu_devices", lambda: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        models._report_gpus("gguf", pipe)
    assert sent == [[ARC], []]  # a failing driver still answers, so the app does not wait for the timeout


def probe_children():
    import multiprocessing

    return [child for child in multiprocessing.active_children() if child.name.startswith("whistle-gpu-probe")]


def test_gpu_probe_reads_the_childs_answer_through_the_pipe(monkeypatch):
    import gpu_probe_children

    monkeypatch.setattr(models, "_report_gpus", gpu_probe_children.answer)
    assert models._probe_gpus("gguf") == [("Test card", 123)] and not probe_children()


def test_gpu_probe_stops_a_child_that_hangs(monkeypatch):
    import gpu_probe_children

    monkeypatch.setattr(models, "_report_gpus", gpu_probe_children.hang)
    monkeypatch.setattr(models, "PROBE_SECONDS", 1)
    started = time.monotonic()
    assert models._probe_gpus("gguf") is None
    assert time.monotonic() - started < 4 and not probe_children()


def test_gpu_probe_waits_only_as_long_as_it_is_given(monkeypatch):
    import gpu_probe_children

    monkeypatch.setattr(models, "_report_gpus", gpu_probe_children.hang)
    started = time.monotonic()
    assert models._probe_gpus("gguf", 0.5) is None  # PROBE_SECONDS stays 20
    assert time.monotonic() - started < 4 and not probe_children()


def test_gpu_probe_does_not_wait_for_a_child_that_died_at_start(monkeypatch):
    import gpu_probe_children

    monkeypatch.setattr(models, "_report_gpus", gpu_probe_children.answer)
    monkeypatch.setenv("WHISTLE_TEST_PROBE_DIES_AT_START", str(__import__("os").getpid()))
    started = time.monotonic()
    assert models._probe_gpus("gguf") is None
    assert time.monotonic() - started < models.PROBE_SECONDS / 2 and not probe_children()


def test_gpu_model_loader_passes_the_compile_cache(tmp_path, monkeypatch):
    from whistle import ovwhisper

    built = []
    monkeypatch.setattr(models, "verify", lambda root, selected: tmp_path / selected)
    monkeypatch.setattr(ovwhisper, "OpenVinoWhisperRecognizer", lambda directory, cache: built.append((directory.name, cache)))
    engine.load_recognizer(tmp_path, "turbo_gpu")
    assert built == [("turbo_gpu", tmp_path / "data" / "cache" / "openvino")]


class FakeGgufSession:
    def __init__(self, text="Wir gehen nach Hause. ", language=""):
        self.calls, self.text, self.language = [], text, language

    def run(self, samples, **options):
        self.calls.append((len(samples), options))
        return SimpleNamespace(text=self.text, language=self.language)


def gguf_with(session, languages=("en", "de")):
    from whistle import transcribecpp

    recognizer = object.__new__(transcribecpp.GgufRecognizer)
    recognizer.session, recognizer.languages = session, frozenset(languages)
    recognizer._engine = SimpleNamespace(OutputTruncated=FakeOutputTruncated, OutOfMemory=FakeOutOfMemory)
    return recognizer


def test_gguf_model_gets_the_language_and_reports_none_of_its_own(monkeypatch):
    monkeypatch.setattr(vad, "speech_only", lambda samples: samples)
    session = FakeGgufSession()
    recognizer = gguf_with(session)
    # The dictionary words are not sent: these models take no vocabulary prompt.
    assert recognizer.transcribe(np.ones(16000, np.float32), language="de", keywords=["Kubernetes"]) == {
        "text": "Wir gehen nach Hause."}
    assert recognizer.transcribe(np.ones(8000, np.float32), language=None, keywords=[]) == {"text": "Wir gehen nach Hause."}
    assert session.calls == [(16000, {"language": "de"}), (8000, {"language": None})]


def test_gguf_model_leaves_an_unknown_language_to_its_own_detection(monkeypatch):
    monkeypatch.setattr(vad, "speech_only", lambda samples: samples)
    session = FakeGgufSession(language="de")
    result = gguf_with(session).transcribe(np.ones(16000, np.float32), language="sv", keywords=[])
    assert session.calls[0][1] == {"language": None}
    assert result == {"text": "Wir gehen nach Hause.", "language": "de"}  # passed on when a model does report one


def test_gguf_model_never_decodes_silence(monkeypatch):
    monkeypatch.setattr(vad, "speech_only", lambda samples: None)
    session = FakeGgufSession("I'm not sure.")
    assert gguf_with(session).transcribe(np.zeros(16000, np.float32), language="en", keywords=[]) == {"text": ""}
    assert session.calls == []


class FakeOutOfMemory(Exception):
    pass


class FakeOutputTruncated(Exception):
    partial_result = None


def fake_engine(devices, load_error=None):
    built = SimpleNamespace(models=[], sessions=[], silenced=[])

    class Model:
        def __init__(self, path, device=None):
            if load_error is not None:
                raise load_error
            built.models.append((path, device))
            self.capabilities = SimpleNamespace(languages=("en", "de", "fr"))

        def session(self):
            built.sessions.append(FakeGgufSession(""))
            return built.sessions[-1]

    built.module = SimpleNamespace(Model=Model, backends=lambda: devices, set_log_callback=built.silenced.append,
                                   OutOfMemory=FakeOutOfMemory, OutputTruncated=FakeOutputTruncated)
    return built


def device(description, device_type, memory_total=0):
    return SimpleNamespace(kind="cpu" if device_type == "cpu" else "vulkan", description=description,
                           device_type=device_type, memory_total=memory_total)


def model_file(tmp_path, size):
    path = tmp_path / "model.gguf"
    with open(path, "wb") as handle:
        handle.truncate(size)  # sparse: only its size matters here
    return path


def test_gguf_model_loads_on_the_gpu_and_warms_up(tmp_path, monkeypatch):
    import sys

    from whistle import transcribecpp

    gpu = device("Intel(R) Arc(TM) 140V GPU (16GB)", "igpu", ARC[1])
    built = fake_engine([gpu, device("CPU", "cpu")])
    monkeypatch.setitem(sys.modules, "transcribe_cpp", built.module)
    monkeypatch.setattr(vad, "speech_only", lambda samples: None)
    assert transcribecpp.gpu_name() == "Intel(R) Arc(TM) 140V GPU (16GB)"
    path = model_file(tmp_path, 1000)
    recognizer = transcribecpp.GgufRecognizer(path)
    assert built.models == [(path, gpu)] and recognizer.languages == {"en", "de", "fr"}
    # The slow first run happens while loading, and so does one as long as the longest piece of a dictation.
    assert built.sessions[0].calls == [(16000, {"language": "en"}), (28 * 16000, {"language": None})]
    assert transcribecpp.WARM_SECONDS == 28  # the default longest piece in audio.split_audio


def test_gguf_model_still_loads_when_only_the_long_warm_up_runs_out_of_memory(tmp_path, monkeypatch):
    import sys

    from whistle import transcribecpp

    built = fake_engine([device("Small card", "gpu", 0)])
    monkeypatch.setitem(sys.modules, "transcribe_cpp", built.module)
    monkeypatch.setattr(vad, "speech_only", lambda samples: None)

    def run(self, samples, **options):
        self.calls.append((len(samples), options))
        if len(samples) > 16000:
            raise FakeOutOfMemory("out of memory (status 7)")
        return SimpleNamespace(text="", language="")

    monkeypatch.setattr(FakeGgufSession, "run", run)
    recognizer = transcribecpp.GgufRecognizer(model_file(tmp_path, 1000))
    assert [length for length, _options in recognizer.session.calls] == [16000, 28 * 16000]
    assert built.silenced and set(built.silenced) == {None}  # the native library's log lines are switched off


def test_gguf_model_needs_a_gpu(tmp_path, monkeypatch):
    import sys

    from whistle import transcribecpp

    monkeypatch.setitem(sys.modules, "transcribe_cpp", fake_engine([device("CPU", "cpu")]).module)
    assert transcribecpp.gpu_name() is None and transcribecpp.gpu_devices() == []
    with pytest.raises(RuntimeError, match=r"Vulkan driver.*Choose Parakeet TDT 0\.6B v3 or Whisper "
                                           r"large-v3-turbo under Settings → General → Speech model"):
        transcribecpp.GgufRecognizer(model_file(tmp_path, 1000))
    monkeypatch.setitem(sys.modules, "transcribe_cpp", None)  # engine not installed: importing fails
    assert transcribecpp.gpu_name() is None and transcribecpp.gpu_devices() == []
    gpus_here(monkeypatch)
    assert not models.usable("cohere") and not models.usable("cohere_nano")


def test_gguf_model_prefers_a_graphics_card_with_room_for_it(tmp_path, monkeypatch):
    import sys

    from whistle import transcribecpp

    small_card = device("Small card", "gpu", 2_000_000_000)
    built_in = device("Built-in GPU", "igpu", 16_000_000_000)
    big_card = device("Big card", "gpu", 8_000_000_000)
    odd = device("Accelerator", "accel", 64_000_000_000)
    monkeypatch.setitem(sys.modules, "transcribe_cpp", fake_engine([built_in, odd, small_card, big_card]).module)
    assert [found.description for found in transcribecpp.gpu_devices()] == ["Big card", "Small card", "Built-in GPU"]
    assert transcribecpp.gpu_name(9_000_000_000) == "Built-in GPU"
    assert transcribecpp.gpu_name(20_000_000_000) is None
    # The same rule decides which models Settings and the first start offer.
    gpus_here(monkeypatch, gguf=[("Small card", 2_000_000_000)])
    assert models.usable("cohere_nano") and not models.usable("cohere")
    gpus_here(monkeypatch, gguf=[("Driver that does not say", 0)])
    assert models.usable("cohere")


def test_gguf_model_too_big_for_the_gpu_says_what_to_do(tmp_path, monkeypatch):
    import sys

    from whistle import transcribecpp

    monkeypatch.setitem(sys.modules, "transcribe_cpp", fake_engine([device("Small card", "gpu", 1_000)]).module)
    with pytest.raises(RuntimeError, match="graphics memory.*Choose Small model or a CPU model"):
        transcribecpp.GgufRecognizer(model_file(tmp_path, 10_000), smaller="Small model")
    with pytest.raises(RuntimeError, match=r"Choose a CPU model \(Parakeet TDT 0\.6B v3 or Whisper "
                                           r"large-v3-turbo\) under Settings → General → Speech model"):
        transcribecpp.GgufRecognizer(model_file(tmp_path, 10_000))  # nothing smaller to suggest
    engine_out_of_memory = fake_engine([device("Card", "gpu", 0)], load_error=FakeOutOfMemory("out of memory (status 7)"))
    monkeypatch.setitem(sys.modules, "transcribe_cpp", engine_out_of_memory.module)
    with pytest.raises(RuntimeError, match="Card has too little free graphics memory.*Small model"):
        transcribecpp.GgufRecognizer(model_file(tmp_path, 10_000), smaller="Small model")


def test_gguf_model_out_of_memory_while_writing_says_what_to_do(monkeypatch):
    monkeypatch.setattr(vad, "speech_only", lambda samples: samples)

    class Full:
        def run(self, samples, **options):
            raise FakeOutOfMemory("out of memory (status 7)")

    recognizer = gguf_with(Full())
    recognizer._instead = "a CPU model (Parakeet TDT 0.6B v3 or Whisper large-v3-turbo)"
    with pytest.raises(RuntimeError, match="ran out of free memory while writing this dictation.*CPU model"):
        recognizer.transcribe(np.ones(16000, np.float32), language="en", keywords=[])


def test_gguf_model_keeps_the_text_of_a_run_the_engine_cut_short(monkeypatch):
    monkeypatch.setattr(vad, "speech_only", lambda samples: samples)

    class Cut:
        def __init__(self, partial):
            self.partial = partial

        def run(self, samples, **options):
            error = FakeOutputTruncated("output truncated")
            error.partial_result = self.partial
            raise error

    recognizer = gguf_with(Cut(SimpleNamespace(text=" Wir gehen ", language="")))
    assert recognizer.transcribe(np.ones(16000, np.float32), language="de", keywords=[]) == {"text": "Wir gehen"}
    recognizer.session = Cut(None)
    with pytest.raises(FakeOutputTruncated):  # nothing to keep: the failure is reported as usual
        recognizer.transcribe(np.ones(16000, np.float32), language="de", keywords=[])


def test_most_accurate_then_fastest_gpu_model_is_recommended(tmp_path, monkeypatch):
    present = {"turbo", "parakeet", "turbo_gpu", "cohere_nano"}
    monkeypatch.setattr(models, "installed", lambda root, model_id: model_id in present)
    gpus_here(monkeypatch, gguf=[ARC], openvino=[("Intel(R) Arc(TM) 140V GPU", 0)])
    assert models.recommended(tmp_path) == "cohere_nano"
    present.add("cohere")
    assert models.recommended(tmp_path) == "cohere"
    # After a model that failed to start comes the next one below it, down to the CPU, and never
    # one above it: a model that failed at an earlier start is not tried again.
    assert models.fallback(tmp_path, "cohere") == "cohere_nano"
    assert models.fallback(tmp_path, "cohere_nano") == "turbo_gpu"
    assert models.fallback(tmp_path, "turbo_gpu") == "turbo"
    assert models.fallback(tmp_path, "turbo") == "parakeet"
    assert models.fallback(tmp_path, "parakeet") is None  # nothing installed below it
    gpus_here(monkeypatch, openvino=[("Intel(R) Arc(TM) 140V GPU", 0)])
    assert models.recommended(tmp_path) == "turbo_gpu"
    present.clear()
    assert models.fallback(tmp_path) is None and models.recommended(tmp_path) == "turbo"


def test_a_better_gpu_model_is_offered_only_when_this_computer_can_run_it_and_lacks_it(tmp_path, monkeypatch):
    present = {"cohere_nano", "parakeet"}
    monkeypatch.setattr(models, "installed", lambda root, model_id: model_id in present)
    gpus_here(monkeypatch, gguf=[ARC], openvino=[("Intel(R) Arc(TM) 140V GPU", 0)])
    assert models.best_here() == "cohere"
    assert models.upgrade(tmp_path, "cohere_nano") == "cohere" == models.upgrade(tmp_path, "parakeet")
    present.add("cohere")  # downloaded: a choice in Settings from now on, not a download to offer
    assert models.upgrade(tmp_path, "cohere_nano") is None
    assert models.upgrade(tmp_path, "cohere") is None
    # A graphics processor too small for the large model: the small GPU model is the best one here.
    present.discard("cohere")
    gpus_here(monkeypatch, gguf=[("Small card", 2_000_000_000)])
    assert models.best_here() == "cohere_nano" and not models.usable("cohere")
    assert models.upgrade(tmp_path, "cohere_nano") is None
    present.discard("cohere_nano")
    assert models.upgrade(tmp_path, "parakeet") == "cohere_nano"
    # No graphics processor at all: nothing to offer, and no CPU model is ever pushed.
    gpus_here(monkeypatch)
    assert models.best_here() == "turbo" and models.upgrade(tmp_path, "parakeet") is None


def test_offers_and_tags_never_wait_for_a_graphics_driver(tmp_path, monkeypatch):
    def refuse(engine, seconds):
        raise AssertionError("a window asked the GPU question")

    monkeypatch.setattr(models, "_probe_gpus", refuse)
    assert not models.gpus_known()
    assert models.best_here() is None and models.upgrade(tmp_path, "parakeet") is None
    assert models.known_usable("cohere") is None and models.known_usable("turbo_gpu") is None
    assert models.known_usable("parakeet") is True
    gpus_here(monkeypatch, gguf=[ARC])
    assert models.gpus_known() and models.known_usable("cohere") is True
    assert models.known_usable("turbo_gpu") is False


def test_warming_up_asks_each_engine_once_even_when_a_window_asks_meanwhile(monkeypatch):
    import threading

    asked, release = [], threading.Event()

    def slow(engine, seconds):
        asked.append(engine)
        release.wait(5)
        return [ARC] if engine == "gguf" else []

    monkeypatch.setattr(models, "_probe_gpus", slow)
    warm = threading.Thread(target=models.warm_gpus)
    warm.start()
    answers = []
    window = threading.Thread(target=lambda: answers.append(models.gpus("gguf")))
    window.start()
    release.set()
    warm.join(10)
    window.join(10)
    assert not warm.is_alive() and not window.is_alive()
    assert sorted(asked) == ["gguf", "openvino"] and answers == [[ARC]] and models.gpus_known()


def no_loading_here(monkeypatch):
    """The doctor must load nothing in its own process: only the speech worker has deadlines."""
    def refuse(root, model_id):
        raise AssertionError("the doctor loaded a model in its own process")

    monkeypatch.setattr(engine, "load_recognizer", refuse)


def test_doctor_checks_the_model_the_first_start_will_use(tmp_path, monkeypatch, capsys):
    import json

    from whistle import __main__ as main_module, audio

    present = {"cohere_nano", "turbo_gpu", "turbo"}
    monkeypatch.setattr(models, "installed", lambda root, model_id: model_id in present)
    gpus_here(monkeypatch, gguf=[ARC], openvino=[("Intel(R) Arc(TM) 140V GPU", 0)])
    monkeypatch.setattr(main_module, "verify_runtime", lambda root: {"ok": True})
    monkeypatch.setattr(main_module, "configure_environment", lambda root: None)
    monkeypatch.setattr(audio, "input_devices", lambda: [])
    no_loading_here(monkeypatch)
    tried, heard = [], {"turbo_gpu": ""}

    def worker_check(root, model_id, settings=None):  # in the speech worker, where a driver crash is survivable
        tried.append(model_id)
        if model_id == "cohere_nano":
            return {"error": "Speech engine stopped unexpectedly. Use Retry engine."}
        return {"load_seconds": 1.25, "text": heard[model_id]}

    monkeypatch.setattr(main_module, "worker_check", worker_check)
    assert main_module.doctor(tmp_path) == 0  # no settings file: the first-start choice is checked
    report = json.loads(capsys.readouterr().out)
    assert tried == ["cohere_nano", "turbo_gpu"]
    assert report["recognizer"] == models.get("turbo_gpu").label
    assert report["load_seconds"] == 1.25 and report["silence_result"] == {"text": ""}
    assert report["gpu_model_warnings"] == [
        "Cohere Transcribe 2 Nano · GPU: Speech engine stopped unexpectedly. Use Retry engine."]
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "settings.json").write_text(json.dumps({"recognizer": "cohere_nano"}), encoding="utf-8")
    assert main_module.doctor(tmp_path) == 1  # a model the user chose is never swapped silently
    assert "stopped unexpectedly" in json.loads(capsys.readouterr().out)["error"]
    assert tried[2:] == ["cohere_nano"]  # tried once, in the worker, and nothing else after it
    # A saved pick the app made that has not run yet is checked like a first start.
    (tmp_path / "data" / "settings.json").write_text(
        json.dumps({"recognizer": "cohere_nano", "automatic_model": True}), encoding="utf-8")
    assert main_module.doctor(tmp_path) == 0
    assert json.loads(capsys.readouterr().out)["recognizer"] == models.get("turbo_gpu").label
    assert tried[3:] == ["cohere_nano", "turbo_gpu"]
    # A model that writes words for a second without speech fails the check.
    heard["turbo_gpu"] = "Thank you."
    assert main_module.doctor(tmp_path) == 1
    assert json.loads(capsys.readouterr().out)["silence_result"] == {"text": "Thank you."}


def test_doctor_stops_at_a_cpu_model_that_cannot_load(tmp_path, monkeypatch, capsys):
    import json

    from whistle import __main__ as main_module, audio

    monkeypatch.setattr(models, "installed", lambda root, model_id: model_id in {"cohere_nano", "turbo"})
    gpus_here(monkeypatch, gguf=[ARC])
    monkeypatch.setattr(main_module, "verify_runtime", lambda root: {"ok": True})
    monkeypatch.setattr(main_module, "configure_environment", lambda root: None)
    monkeypatch.setattr(audio, "input_devices", lambda: [])
    no_loading_here(monkeypatch)
    tried = []

    def worker_check(root, model_id, settings=None):
        tried.append(model_id)
        return {"error": f"{model_id} timed out"}

    monkeypatch.setattr(main_module, "worker_check", worker_check)
    assert main_module.doctor(tmp_path) == 1
    report = json.loads(capsys.readouterr().out)
    assert tried == ["cohere_nano", "turbo"]  # the GPU model, then the CPU model: nothing is left after it
    assert report["error"] == "turbo timed out" and len(report["gpu_model_warnings"]) == 1


def test_doctor_report_survives_output_in_a_legacy_code_page(tmp_path, monkeypatch):
    import json

    from whistle import __main__ as main_module, audio

    monkeypatch.setattr(models, "installed", lambda root, model_id: model_id in {"cohere_nano", "turbo"})
    gpus_here(monkeypatch, gguf=[ARC])
    monkeypatch.setattr(main_module, "verify_runtime", lambda root: {"ok": True})
    monkeypatch.setattr(main_module, "configure_environment", lambda root: None)
    monkeypatch.setattr(audio, "input_devices", lambda: [{"index": 0, "name": "Mikrofon 麦克风"}])
    no_loading_here(monkeypatch)
    monkeypatch.setattr(main_module, "worker_check", lambda root, model_id, settings=None: (
        {"error": "Choose it under Settings → General → Speech model."} if model_id == "cohere_nano"
        else {"load_seconds": 0.5, "text": ""}))
    output = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")  # as Setup's output when redirected
    monkeypatch.setattr(main_module.sys, "stdout", output)
    assert main_module.doctor(tmp_path) == 0
    output.seek(0)
    report = json.loads(output.read())
    assert report["gpu_model_warnings"][0].endswith("Settings → General → Speech model.")


class ScriptedService:
    """Stands in for the speech worker: says what the script says, one poll at a time."""

    script: list = []
    seen: list = []

    def __init__(self, root):
        self.recognizer = None
        self.steps = list(self.script)

    def start(self):
        self.seen.append(("start", self.recognizer))

    def poll(self):
        return [self.steps.pop(0)] if self.steps else []

    def submit(self, request_id, captured, settings):
        self.seen.append(("submit", request_id, captured, settings))

    def close(self):
        self.seen.append(("close",))


def test_doctor_worker_check_loads_and_listens_in_the_worker(tmp_path, monkeypatch):
    from whistle import __main__ as main_module
    from whistle.audio import is_silent, to_16khz
    from whistle.config import Settings

    monkeypatch.setattr(engine, "EngineService", ScriptedService)
    monkeypatch.setattr(main_module.time, "sleep", lambda seconds: None)
    ScriptedService.seen = seen = []
    ScriptedService.script = [{"kind": "ready"}, {"kind": "progress", "request_id": "doctor", "current": 1, "total": 1},
                              {"kind": "result", "request_id": "doctor", "text": "", "seconds": 0.1, "chunks": 1}]
    chosen = Settings(language="de")
    check = main_module.worker_check(tmp_path, "parakeet", chosen)
    assert check["text"] == "" and check["load_seconds"] >= 0
    assert [step[0] for step in seen] == ["start", "submit", "close"] and seen[0][1] == "parakeet"
    _, request_id, captured, settings = seen[1]
    assert settings is chosen
    # One second that is quiet but not digital silence: it passes the app's own silence gate and
    # reaches the model's voice filter, as the sound of a quiet room does.
    assert captured.duration == 1.0 and not is_silent(to_16khz(captured))
    assert float(abs(captured.samples).max()) < 0.1
    # The worker's deadlines and crashes arrive as errors, and the worker is closed either way.
    ScriptedService.seen = seen = []
    ScriptedService.script = [{"kind": "ready"}, {"kind": "error", "request_id": "doctor",
                                                  "message": "Speech engine timed out. Use Retry engine to restart it."}]
    assert main_module.worker_check(tmp_path, "parakeet") == {
        "error": "Speech engine timed out. Use Retry engine to restart it."}
    assert seen[-1] == ("close",)


def test_doctor_worker_check_reports_why_a_model_did_not_start(tmp_path, monkeypatch):
    from whistle import __main__ as main_module

    # A real speech worker: the model is not installed in this empty folder.
    assert "not installed" in main_module.worker_check(tmp_path, "cohere_nano")["error"]

    def cannot_start(service):
        raise RuntimeError("spawn failed")

    def cannot_close(service):
        raise ValueError("still running")

    monkeypatch.setattr(engine.EngineService, "start", cannot_start)
    monkeypatch.setattr(engine.EngineService, "close", cannot_close)
    assert main_module.worker_check(tmp_path, "cohere_nano") == {"error": "spawn failed"}  # a warning, not a crash


def test_intel_gpu_model_without_an_intel_gpu_names_the_cpu_models(tmp_path, monkeypatch):
    from whistle import ovwhisper

    core = SimpleNamespace(available_devices=["CPU"])
    monkeypatch.setattr(ovwhisper, "_openvino", lambda: (SimpleNamespace(Core=lambda: core), None))
    with pytest.raises(RuntimeError, match=r"Intel GPU.*Choose Parakeet TDT 0\.6B v3 or Whisper "
                                           r"large-v3-turbo under Settings → General → Speech model"):
        ovwhisper.OpenVinoWhisperRecognizer(tmp_path, tmp_path / "cache")


def test_gguf_model_loader_opens_the_pinned_file(tmp_path, monkeypatch):
    from whistle import transcribecpp

    built = []
    monkeypatch.setattr(models, "verify", lambda root, selected: tmp_path / selected)
    monkeypatch.setattr(transcribecpp, "GgufRecognizer", lambda path, smaller=None: built.append((path, smaller)))
    engine.load_recognizer(tmp_path, "cohere_nano")
    engine.load_recognizer(tmp_path, "cohere")
    assert built == [(tmp_path / "cohere_nano" / "cohere-transcribe-2.0-nano-Q8_0.gguf", None),
                     (tmp_path / "cohere" / "cohere-transcribe-2.0-Q8_0.gguf", models.get("cohere_nano").label)]
