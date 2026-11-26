from groq import APIError

from app.integrations.groq import audio_client


class TranscriptionError(RuntimeError):
    """The provider could not transcribe the recording."""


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
