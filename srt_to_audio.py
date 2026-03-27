#!/usr/bin/env python3
"""Convert subtitle text from an SRT file into speech audio (WAV) using pyttsx3."""

from __future__ import annotations

import argparse
import asyncio
import re
from pathlib import Path

import pyttsx3

try:
    import edge_tts
except ImportError:
    edge_tts = None

TIME_PATTERN = re.compile(
    r"^\d{2}:\d{2}:\d{2},\d{3}\s+-->\s+\d{2}:\d{2}:\d{2},\d{3}$"
)


def extract_srt_text(srt_path: Path) -> str:
    lines = srt_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    text_lines: list[str] = []

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.isdigit():
            continue
        if TIME_PATTERN.match(line):
            continue
        text_lines.append(line)

    # Keep sentence flow smooth for TTS.
    return " ".join(text_lines).strip()


def pick_voice(engine: pyttsx3.Engine, preferred: str | None) -> None:
    voices = engine.getProperty("voices") or []
    if not voices:
        return

    if preferred:
        for voice in voices:
            blob = f"{getattr(voice, 'name', '')} {getattr(voice, 'id', '')}".lower()
            if preferred.lower() in blob:
                engine.setProperty("voice", voice.id)
                return

    # Best effort: prefer female-sounding voices if available.
    for voice in voices:
        name = getattr(voice, "name", "").lower()
        if "female" in name or "zira" in name or "siti" in name:
            engine.setProperty("voice", voice.id)
            return


def convert_srt_to_audio_pyttsx3(
    input_path: Path,
    output_path: Path,
    rate: int,
    volume: float,
    preferred_voice: str | None,
    play: bool,
) -> None:
    text = extract_srt_text(input_path)
    if not text:
        raise ValueError("No subtitle text found in SRT file.")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    engine = pyttsx3.init()
    pick_voice(engine, preferred_voice)
    engine.setProperty("rate", rate)
    engine.setProperty("volume", max(0.0, min(1.0, volume)))

    engine.save_to_file(text, str(output_path))
    if play:
        engine.say(text)
    engine.runAndWait()


async def convert_srt_to_audio_edge(
    input_path: Path,
    output_path: Path,
    voice: str,
    rate: str,
    volume: str,
) -> None:
    if edge_tts is None:
        raise RuntimeError("edge-tts is not installed in this environment.")

    text = extract_srt_text(input_path)
    if not text:
        raise ValueError("No subtitle text found in SRT file.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, volume=volume)
    await communicate.save(str(output_path))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert an SRT subtitle file to speech audio."
    )
    parser.add_argument("input", help="Input SRT file path")
    parser.add_argument(
        "-o",
        "--output",
        help="Output audio file path (default: .mp3 for edge engine, .wav for pyttsx3)",
    )
    parser.add_argument(
        "--engine",
        choices=["edge", "pyttsx3"],
        default="edge",
        help="TTS engine (default: edge for natural neural voice)",
    )
    parser.add_argument("--rate", type=int, default=150, help="Speech rate (default: 150)")
    parser.add_argument(
        "--volume",
        type=float,
        default=1.0,
        help="Volume 0.0 to 1.0 (default: 1.0)",
    )
    parser.add_argument(
        "--voice",
        help="Voice keyword for pyttsx3 or exact edge voice name (default edge: id-ID-GadisNeural)",
    )
    parser.add_argument(
        "--edge-rate",
        default="+0%",
        help="Edge speech rate, example: '+10%%' or '-10%%' (default: +0%%)",
    )
    parser.add_argument(
        "--edge-volume",
        default="+0%",
        help="Edge volume, example: '+20%%' or '-10%%' (default: +0%%)",
    )
    parser.add_argument(
        "--play",
        action="store_true",
        help="Play audio while also saving file (pyttsx3 only)",
    )

    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    if args.output:
        output_path = Path(args.output)
    else:
        if args.engine == "edge":
            output_path = input_path.with_suffix(".mp3")
        else:
            output_path = input_path.with_suffix(".wav")

    if args.engine == "edge":
        edge_voice = args.voice or "id-ID-GadisNeural"
        asyncio.run(
            convert_srt_to_audio_edge(
                input_path=input_path,
                output_path=output_path,
                voice=edge_voice,
                rate=args.edge_rate,
                volume=args.edge_volume,
            )
        )
    else:
        convert_srt_to_audio_pyttsx3(
            input_path=input_path,
            output_path=output_path,
            rate=args.rate,
            volume=args.volume,
            preferred_voice=args.voice,
            play=args.play,
        )
    print(f"Saved audio to: {output_path}")


if __name__ == "__main__":
    main()
