"""Real faster-whisper round trip. Needs the model files and takes seconds.

Run with:  ULTRON_INTEGRATION=1 python -m pytest tests/integration -s
"""

import os
import wave

import numpy as np
import pytest

from ultron.config import Settings
from ultron.voice.audio_io import resample
from ultron.voice.stt import FasterWhisperSTT
from ultron.voice.tts import SapiTTS

pytestmark = pytest.mark.skipif(
    os.environ.get("ULTRON_INTEGRATION") != "1", reason="set ULTRON_INTEGRATION=1 to run"
)


def test_sapi_speech_is_transcribed(settings: Settings, tmp_path) -> None:
    sentence = "Ultron, open YouTube and play some music please."
    wav_bytes = SapiTTS().synthesize(sentence, timeout=20)
    path = tmp_path / "say.wav"
    path.write_bytes(wav_bytes)
    with wave.open(str(path)) as w:
        rate = w.getframerate()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        if w.getnchannels() == 2:
            pcm = pcm.reshape(-1, 2).mean(axis=1)
    samples = resample(pcm, rate, 16000)

    real = settings.model_copy(
        update={"paths": settings.paths.model_copy(update={"data_dir": _shared_data_dir()})}
    )
    stt = FasterWhisperSTT(real)
    stt.load()
    result = stt.transcribe(samples, 16000)
    print(f"\n{stt.describe()}: {result.text!r} in {result.seconds:.2f}s")
    assert "youtube" in result.text.lower()
    assert "music" in result.text.lower()


def _shared_data_dir():
    from ultron.config import default_data_dir

    return default_data_dir()
