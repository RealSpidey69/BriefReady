from functools import cached_property
from io import BytesIO
from threading import Lock

import numpy as np

SAMPLE_RATE = 16_000
MAX_SAMPLES = 60 * SAMPLE_RATE
CONTAINER_FORMATS = {"webm": "matroska", "ogg": "ogg", "mp4": "mov"}


def _decode(audio: bytes, extension: str) -> np.ndarray:
    import av

    resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
    samples = []
    count = 0
    with av.open(BytesIO(audio), format=CONTAINER_FORMATS[extension]) as container:
        for frame in container.decode(audio=0):
            for converted in resampler.resample(frame):
                values = converted.to_ndarray().reshape(-1)[: MAX_SAMPLES - count]
                samples.append(values)
                count += len(values)
            if count >= MAX_SAMPLES:
                break
    if not samples:
        raise ValueError("No decodable audio")
    return np.concatenate(samples).astype(np.float32, copy=False)


class Transcriber:
    def __init__(self, model: str, max_chars: int):
        self.model = model
        self.max_chars = max_chars
        self.lock = Lock()

    @cached_property
    def engine(self):
        from faster_whisper import WhisperModel

        return WhisperModel(
            self.model, device="cpu", compute_type="int8", local_files_only=True
        )

    def __call__(self, audio: bytes, extension: str) -> str:
        with self.lock:
            samples = _decode(audio, extension)
            segments, _ = self.engine.transcribe(samples, vad_filter=True)
            chunks = []
            remaining = self.max_chars
            for segment in segments:
                remaining -= len(segment.text)
                if remaining < 0:
                    raise ValueError("Transcript exceeds the text limit")
                chunks.append(segment.text)
        return "".join(chunks)
