import io
import wave

from groq import APIError

from app.integrations.groq import audio_client


class TranscriptionError(RuntimeError):
    """The provider could not transcribe the recording."""


MAX_AUDIO_BYTES = 5 * 1024 * 1024
MAX_AUDIO_SECONDS = 150
MAX_TRANSCRIPT_LENGTH = 64_000


class InvalidRecording(ValueError):
    pass


class InvalidTranscript(ValueError):
    pass


def _wav_duration(content: bytes) -> float:
    if len(content) < 12 or int.from_bytes(content[4:8], "little") != len(content) - 8:
        raise InvalidRecording("Invalid WAV container")
    try:
        with wave.open(io.BytesIO(content)) as recording:
            frames = recording.getnframes()
            if not frames or not 1 <= recording.getnchannels() <= 2 or not 8000 <= recording.getframerate() <= 96000:
                raise InvalidRecording("Unsupported or empty WAV recording")
            duration = frames / recording.getframerate()
            if duration <= MAX_AUDIO_SECONDS:
                size = frames * recording.getnchannels() * recording.getsampwidth()
                if size > len(content) or len(recording.readframes(frames)) != size:
                    raise InvalidRecording("Incomplete WAV recording")
            return duration
    except (wave.Error, EOFError, ValueError) as error:
        raise InvalidRecording("Invalid or unsupported PCM WAV recording") from error


def _ogg_duration(content: bytes) -> float:
    offset = sequence = granule = preskip = 0
    stream = None
    codec_rate = 0
    eos = False
    while offset < len(content):
        header = content[offset:offset + 27]
        if (len(header) != 27 or header[:5] != b"OggS\0" or eos or header[5] & ~7
                or int.from_bytes(header[18:22], "little") != sequence):
            raise InvalidRecording("Invalid Ogg page")
        head_end = offset + 27 + header[26]
        if head_end > len(content):
            raise InvalidRecording("Incomplete Ogg segment table")
        lengths = content[offset + 27:head_end]
        end = head_end + sum(lengths)
        if end > len(content):
            raise InvalidRecording("Incomplete Ogg page")
        if sequence == 0:
            packet = content[head_end:end]
            if header[5] != 2 or not lengths or lengths[0] == 255:
                raise InvalidRecording("Missing Ogg audio header")
            if packet.startswith(b"OpusHead") and lengths[0] >= 19 and packet[9] in (1, 2):
                codec_rate, preskip = 48000, int.from_bytes(packet[10:12], "little")
            elif packet.startswith(b"\x01vorbis") and lengths[0] >= 30 and packet[11] in (1, 2):
                codec_rate = int.from_bytes(packet[12:16], "little")
            if not 8000 <= codec_rate <= 96000:
                raise InvalidRecording("Upload an Ogg Opus or Vorbis recording")
            stream = header[14:18]
        elif header[14:18] != stream or header[5] & 2:
            raise InvalidRecording("Upload a single Ogg audio stream")
        current = int.from_bytes(header[6:14], "little", signed=True)
        if current != -1:
            if current < granule:
                raise InvalidRecording("Invalid Ogg audio duration")
            granule = current
        eos = bool(header[5] & 4)
        offset, sequence = end, sequence + 1
    if not eos or sequence < 2 or granule <= preskip:
        raise InvalidRecording("Incomplete or empty Ogg recording")
    return (granule - preskip) / codec_rate


def validate_recording(content: bytes, declared: str) -> str:
    if not content:
        raise InvalidRecording("Recording is empty")
    declared = declared.split(";", 1)[0].strip().lower()
    if (declared in {"audio/wav", "audio/x-wav", "audio/wave", "application/octet-stream"}
            and content[:4] == b"RIFF" and content[8:12] == b"WAVE"):
        mime, duration = "audio/wav", _wav_duration(content)
    elif (declared in {"audio/ogg", "application/ogg", "application/octet-stream"}
          and content.startswith(b"OggS")):
        mime, duration = "audio/ogg", _ogg_duration(content)
    else:
        raise InvalidRecording("Upload a WAV or Ogg recording")
    if duration > MAX_AUDIO_SECONDS:
        raise InvalidRecording(f"Maximum recording duration is {MAX_AUDIO_SECONDS} seconds")
    return mime


def validate_transcript(value: str) -> str:
    transcript = value.strip() if isinstance(value, str) else ""
    if not transcript or "\x00" in transcript:
        raise InvalidTranscript("No valid speech was detected. Try recording again.")
    if len(transcript) > MAX_TRANSCRIPT_LENGTH:
        raise InvalidTranscript("Transcript is too long. Try a shorter recording.")
    return transcript


async def transcribe(content: bytes, mime_type: str) -> str:
    extension = mime_type.removeprefix("audio/")
    try:
        async with audio_client() as client:
            result = await client.audio.transcriptions.create(
                file=(f"recording.{extension}", content, mime_type),
                model="whisper-large-v3",
            )
    except APIError as error:
        raise TranscriptionError("Groq transcription failed") from error
    return result.text
