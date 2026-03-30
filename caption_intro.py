#!/usr/bin/env python3
"""Helpers for generating intro highlight text and merged subtitle segments."""

from __future__ import annotations

import json
import os
import re
import asyncio
from pathlib import Path
from urllib import error, request

import pyttsx3

try:
    import edge_tts
except ImportError:
    edge_tts = None


OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2:2.5")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")
OLLAMA_TIMEOUT_SECONDS = 45
TTS_ENGINE = os.environ.get("TTS_ENGINE", "edge").lower()
TTS_VOICE = os.environ.get("TTS_VOICE", "id-ID-GadisNeural")
TTS_EDGE_RATE = os.environ.get("TTS_EDGE_RATE", "+5%")
TTS_EDGE_VOLUME = os.environ.get("TTS_EDGE_VOLUME", "+0%")


def normalize_caption_text(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", "", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.upper()


def truncate_highlight_text(text: str, max_words: int = 8) -> str:
    normalized = normalize_caption_text(text)
    words = normalized.split()
    if not words:
        return ""
    if max_words <= 0:
        return " ".join(words)
    return " ".join(words[:max_words])


def compact_hook_text(text: str, max_words: int = 8) -> str:
    """Keep hook natural (case/punctuation) while enforcing word limit."""
    cleaned = re.sub(r"\s+", " ", text.replace("\n", " ")).strip()
    cleaned = cleaned.strip("\"'` ")
    if not cleaned:
        return ""
    if max_words > 0:
        words = cleaned.split()
        cleaned = " ".join(words[:max_words])
    return cleaned.strip(" ,;:-")


def extract_full_text(text: str) -> str:
    match = re.search(r"--- Full Text ---\s*(.+?)\s*$", text, flags=re.DOTALL)
    return match.group(1).strip() if match else ""


def generate_highlight_text(
    source_text: str,
    fallback_text: str,
    max_words: int = 8,
    style: str = "serius-motivasi",
) -> str:
    length_rule = (
        f"Maksimal {max_words} kata. "
        if max_words > 0
        else "Buat singkat dan padat, hindari kalimat panjang. "
    )
    if style == "santai-komedi":
        style_rule = (
            "Gaya santai, nongkrong, boleh pakai kata sehari-hari seperti 'gue', 'lo', 'beneran', "
            "'wkwk', atau sedikit humor. Harus tetap kontekstual dan memancing penonton nonton. "
        )
    else:
        style_rule = (
            "Gunakan bahasa Indonesia baku sesuai KBBI, hindari slang. "
            "Terasa kuat, memotivasi, dan memancing rasa penasaran. "
        )
    prompt = (
        "Buat 1 kalimat hook untuk video short/reels berdasarkan transcript berikut. "
        "Balas hanya isi hook tanpa penjelasan atau tanda kutip. "
        f"{length_rule}"
        f"{style_rule}"
        "Harus spesifik pada isi transcript, jangan generik.\n\n"
        f"Transcript:\n{source_text[:1500]}"
    )
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
    }

    try:
        response = request.urlopen(
            request.Request(
                OLLAMA_URL,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            ),
            timeout=OLLAMA_TIMEOUT_SECONDS,
        )
        with response:
            data = json.loads(response.read().decode("utf-8"))
        if data.get("error"):
            raise ValueError(data["error"])

        candidate = compact_hook_text(data.get("response") or "", max_words=max_words)
        if candidate:
            return candidate
    except (OSError, ValueError, json.JSONDecodeError, error.URLError):
        pass

    fallback = compact_hook_text(fallback_text, max_words=max_words)
    return fallback or "SIMAK BAGIAN INI"


def shift_segments(
    segments: list[tuple[str, str, str]],
    offset_seconds: float,
    to_seconds: callable,
    to_timestamp: callable,
) -> list[tuple[str, str, str]]:
    shifted: list[tuple[str, str, str]] = []
    for start, end, text in segments:
        shifted.append(
            (
                to_timestamp(to_seconds(start) + offset_seconds),
                to_timestamp(to_seconds(end) + offset_seconds),
                text,
            )
        )
    return shifted


def generate_speech_audio(
    text: str, output_path: str | Path | None = None, rate: int = 150, play: bool = True
) -> bool:
    """
    Generate speech audio from text using female voice.
    
    Args:
        text: Text to convert to speech
        output_path: Optional path to save audio file (WAV format)
        rate: Speech rate in words per minute (default: 150)
        play: Whether to play audio immediately (default: True)
    
    Returns:
        True if successful, False otherwise
    """
    if output_path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

    async def _edge_save(path: Path) -> None:
        if edge_tts is None:
            raise RuntimeError("edge-tts not installed")
        communicator = edge_tts.Communicate(
            text=text,
            voice=TTS_VOICE,
            rate=TTS_EDGE_RATE,
            volume=TTS_EDGE_VOLUME,
        )
        await communicator.save(str(path))

    try:
        if TTS_ENGINE == "edge":
            target_path = output_path or Path("audio.mp3")
            if target_path.suffix.lower() != ".mp3":
                target_path = target_path.with_suffix(".mp3")
            asyncio.run(_edge_save(target_path))
            print(f"✓ Neural TTS saved to: {target_path} ({TTS_VOICE})")
            return True
    except Exception as edge_error:
        print(f"⚠ Edge TTS failed, fallback ke pyttsx3: {edge_error}")

    try:
        engine = pyttsx3.init()
        voices = engine.getProperty("voices")
        if voices:
            for voice in voices:
                lowered = voice.name.lower()
                if "female" in lowered or "woman" in lowered or "zira" in lowered or "siti" in lowered:
                    engine.setProperty("voice", voice.id)
                    print(f"✓ Using voice: {voice.name}")
                    break

        engine.setProperty("rate", rate)

        if output_path:
            wav_path = output_path.with_suffix(".wav")
            engine.save_to_file(text, str(wav_path))
            print(f"✓ Saving fallback audio to: {wav_path}")

        if play:
            engine.say(text)

        engine.runAndWait()
        print("✓ Audio generation complete")
        return True

    except Exception as e:
        print(f"✗ Error generating speech: {e}")
        return False


def build_subtitle_segments(
    transcript_text: str,
    fallback_caption: str,
    detailed_segments: list[tuple[str, str, str]],
    intro_freeze_seconds: float,
    to_seconds: callable,
    to_timestamp: callable,
    generate_audio: bool = False,
    audio_output_path: str | Path | None = None,
) -> list[tuple[str, str, str]]:
    full_text = extract_full_text(transcript_text)
    highlight_text = generate_highlight_text(full_text or fallback_caption, fallback_caption)
    
    # Generate speech audio if requested
    if generate_audio:
        generate_speech_audio(highlight_text, audio_output_path)
    
    intro_segments = [("00:00:00.000", to_timestamp(intro_freeze_seconds), highlight_text)]
    shifted_segments = shift_segments(detailed_segments, intro_freeze_seconds, to_seconds, to_timestamp)
    return intro_segments + shifted_segments