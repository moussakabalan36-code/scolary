"""Natural narration with edge-tts (Microsoft Edge's online voices).

Free and without an API key, but unofficial: replace it with a paid speech
service before selling the app.
"""

import asyncio
import base64
import importlib.util

# Language code -> (female voice, male voice)
VOICES = {
    "ar": ("ar-SA-ZariyahNeural", "ar-SA-HamedNeural"),
    "en": ("en-US-AvaMultilingualNeural", "en-US-AndrewMultilingualNeural"),
    "fr": ("fr-FR-VivienneMultilingualNeural", "fr-FR-RemyMultilingualNeural"),
    "es": ("es-ES-ElviraNeural", "es-ES-AlvaroNeural"),
    "de": ("de-DE-KatjaNeural", "de-DE-ConradNeural"),
    "tr": ("tr-TR-EmelNeural", "tr-TR-AhmetNeural"),
}
TIMEOUT = 60  # Seconds for one scene


def installed() -> bool:
    return importlib.util.find_spec("edge_tts") is not None


async def speak(text: str, voice: str) -> bytes:
    import edge_tts

    sound = bytearray()
    async for piece in edge_tts.Communicate(text, voice).stream():
        if piece["type"] == "audio":
            sound.extend(piece["data"])
    if not sound:
        raise RuntimeError("The voice service returned no sound.")
    return bytes(sound)


async def speak_all(texts: list[str], voice: str) -> list[bytes]:
    gate = asyncio.Semaphore(3)  # A few at a time

    async def one(text: str) -> bytes:
        async with gate:
            return await asyncio.wait_for(speak(text, voice), TIMEOUT)

    return await asyncio.gather(*(one(text) for text in texts))


def add_voice(scenes: list[dict], language: str, male: bool) -> bool:
    """Give every scene an MP3. False means: use the device voice instead."""
    # Unknown languages get the multilingual English voice
    voice = VOICES.get(language, VOICES["en"])[int(male)]
    try:
        sounds = asyncio.run(speak_all([s["narration"] for s in scenes], voice))
    except Exception:  # No internet, or the service changed
        return False
    for scene, sound in zip(scenes, sounds):
        encoded = base64.b64encode(sound).decode("ascii")
        scene["audio"] = f"data:audio/mpeg;base64,{encoded}"
    return True