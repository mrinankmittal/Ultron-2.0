import io
import wave

import numpy as np

from ultron.voice.audio_io import AudioPlayer, Segmenter, resample, rms

RATE = 16000
FRAME = int(RATE * 0.03)  # 30 ms


def tone(ms: int, amplitude: float = 0.3, freq: float = 220.0) -> np.ndarray:
    t = np.arange(int(RATE * ms / 1000)) / RATE
    return (np.sin(2 * np.pi * freq * t) * amplitude).astype(np.float32)


def silence(ms: int, noise: float = 0.001) -> np.ndarray:
    rng = np.random.default_rng(0)
    return (rng.standard_normal(int(RATE * ms / 1000)) * noise).astype(np.float32)


def frames(signal: np.ndarray):
    for start in range(0, len(signal) - FRAME + 1, FRAME):
        yield signal[start : start + FRAME]


def feed(segmenter: Segmenter, signal: np.ndarray) -> list[np.ndarray]:
    out = []
    for frame in frames(signal):
        result = segmenter.push(frame)
        if result is not None:
            out.append(result)
    return out


def test_resample_changes_length_and_keeps_dtype() -> None:
    src = tone(1000)
    down = resample(src, RATE, 8000)
    assert down.dtype == np.float32
    assert abs(len(down) - 8000) <= 1
    assert resample(src, RATE, RATE) is src or np.array_equal(resample(src, RATE, RATE), src)


def test_rms_of_silence_is_near_zero_and_tone_is_positive() -> None:
    assert rms(np.zeros(100, np.float32)) == 0.0
    assert rms(tone(100)) > 0.2


def test_segmenter_calibrates_then_detects_one_utterance() -> None:
    seg = Segmenter(sample_rate=RATE, silence_ms=600, min_speech_ms=300, max_utterance_s=15)
    signal = np.concatenate([silence(900), tone(800), silence(900)])
    utterances = feed(seg, signal)
    assert not seg.calibrating
    assert len(utterances) == 1
    # the utterance contains the speech plus the trailing silence that ended it
    assert 0.8 <= len(utterances[0]) / RATE <= 1.6
    assert not seg.in_speech


def test_segmenter_fixed_threshold_rejects_short_blips() -> None:
    seg = Segmenter(sample_rate=RATE, threshold=0.05, silence_ms=500, min_speech_ms=300)
    utterances = feed(seg, np.concatenate([tone(120), silence(800)]))
    assert utterances == []


def test_segmenter_cuts_at_max_utterance() -> None:
    seg = Segmenter(
        sample_rate=RATE, threshold=0.05, silence_ms=500, min_speech_ms=300, max_utterance_s=2
    )
    utterances = feed(seg, tone(5000))
    assert len(utterances) >= 2
    assert all(len(u) / RATE <= 2.1 for u in utterances)


def test_segmenter_copies_frames_from_a_reused_buffer() -> None:
    """PortAudio hands the callback a view into a buffer it overwrites afterwards."""
    seg = Segmenter(sample_rate=RATE, threshold=0.05, silence_ms=300, min_speech_ms=100)
    scratch = np.zeros(FRAME, np.float32)  # the one buffer the "driver" keeps reusing
    speech = tone(300)
    for frame in frames(speech):
        scratch[:] = frame
        assert seg.push(scratch) is None
    utterance = None
    for _ in range(20):
        scratch[:] = 0.0  # driver overwrites the buffer with silence
        utterance = seg.push(scratch)
        if utterance is not None:
            break
    assert utterance is not None
    assert rms(utterance[: len(speech)]) > 0.2, "stored frames were views, not copies"


def test_segmenter_level_tracks_loudness() -> None:
    seg = Segmenter(sample_rate=RATE, threshold=0.05)
    seg.push(silence(30))
    quiet = seg.level
    seg.push(tone(30))
    assert seg.level > quiet


def test_envelope_is_normalised() -> None:
    signal = np.concatenate([silence(200, 0.0), tone(300, 0.5), tone(300, 0.1)])
    env = AudioPlayer.envelope(signal, RATE, frame_ms=50)
    assert len(env) == 16
    assert max(env) == 1.0
    assert env[0] == 0.0
    assert env[-1] < env[8]


def test_decode_wav_bytes() -> None:
    pcm = (tone(500) * 32767).astype(np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    samples, rate = AudioPlayer.decode(buffer.getvalue())
    assert rate == AudioPlayer.PLAYBACK_RATE
    assert abs(len(samples) / rate - 0.5) < 0.01  # same duration after resampling
    assert samples.dtype == np.float32
    assert 0.18 < rms(samples) < 0.25  # 0.3 amplitude sine -> ~0.21 RMS
