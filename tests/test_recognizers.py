"""Speech-model catalog, recognizer adapters, VAD and cue synthesis (no model files needed)."""
from __future__ import annotations

import io
import time
import wave
from types import SimpleNamespace

import numpy as np
import pytest

from whistle_dictation import engine, feedback, models, parakeet, runtime, vad, whisper
from whistle_dictation.audio import CapturedAudio
from whistle_dictation.config import RECOGNIZERS, Settings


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
    assert {"turbo", "parakeet", "parakeet_en", "whisper_small", "whistle"} <= set(models.CATALOG)
    for spec in models.CATALOG.values():
        if spec.engine == "whistle":
            continue
        assert len(spec.revision) == 40 and spec.repository
        assert spec.files and all(len(item.sha256) == 64 and int(item.sha256, 16) >= 0 and item.size > 0
                                  for item in spec.files)
        assert spec.engine in {"whisper", "onnx"} and (spec.engine != "onnx" or spec.onnx_name)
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


def test_download_fetches_only_pinned_files_at_the_pinned_revision(tmp_path, monkeypatch):
    calls = []
    hub = SimpleNamespace(snapshot_download=lambda **options: calls.append(options))
    monkeypatch.setitem(__import__("sys").modules, "huggingface_hub", hub)
    monkeypatch.setattr(models, "verify", lambda root, model_id: None)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    models.download(tmp_path, "whisper_small")
    spec = models.get("whisper_small")
    assert calls[0]["repo_id"] == spec.repository and calls[0]["revision"] == spec.revision
    assert calls[0]["allow_patterns"] == [item.name for item in spec.files]
    assert __import__("os").environ["HF_HUB_OFFLINE"] == "1"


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
                                         Settings(language=None))
    assert (result["raw_text"], result["language"], result["text"]) == ("äh wir gehen", "de", "Wir gehen")
