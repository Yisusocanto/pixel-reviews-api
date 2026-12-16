from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SynthesizedAudio:
    wav_bytes: bytes
    duration_seconds: float
    voice_name: str
    model_used: str


@dataclass(frozen=True, slots=True)
class TranslatedGameCopy:
    description_es: str | None = None
    storyline_es: str | None = None
