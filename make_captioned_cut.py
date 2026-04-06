#!/usr/bin/env python3
"""Create a cut video clip with burned captions from transcript hint lines."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

from caption_intro import build_subtitle_segments, normalize_caption_text


SHORT_MOMENTS = Path(r"transcribe\temp_short.txt")
# INPUT_VIDEO = Path(r"downloads\video_720p\video\Kalau Lo Lagi BURNOUT, Coba Dengerin Ini! [xEah8NzNrGQ].mp4")
INPUT_VIDEO = Path(r"C:\Users\MSI-KATANA\Downloads\YTDown.com_YouTube_VIOR-MINTA-RESTU-HABIB-JAFAR-MAU-NIKAH-S_Media_IU3X2Y7P99U_002_720p.mp4")
OUTPUT_VIDEO = Path(r"output/captioned_cut.mp4")

TRANSCRIBE_SCRIPT = Path(r"transcribe.py")
TEMP_WORK_DIR = Path(r"downloads/video_720p/.temp_captioned_cut")
INTRO_FREEZE_SECONDS = 4.0
OVERLAY_ICON = Path(r"icon\podcast.png")
OVERLAY_TEXT = "SUMBER"  # tag text shown next to icon at top of video
OVERLAY_SECOND_TEXT = "PODHUB"  # tag text shown next to icon at top of video
OVERLAY_TOP_MARGIN = 140  # increase/decrease this to move top tag down/up
CROP_X_FACTOR = 0.5  # 0.5=center, smaller moves crop to the left


def parse_first_segment(text: str) -> tuple[str, str, str]:
    # Match: [HH:MM:SS.mmm -> HH:MM:SS.mmm] caption text
    pattern = re.compile(r"^\[(\d{2}:\d{2}:\d{2}\.\d{3})\s*->\s*(\d{2}:\d{2}:\d{2}\.\d{3})\]\s*(.+)$")
    for raw in text.splitlines():
        line = raw.strip()
        match = pattern.match(line)
        if match:
            start, end, caption = match.groups()
            return start, end, caption.strip()
    raise ValueError("No timestamped transcript segment found in transcript file.")


def parse_short_moments(text: str) -> list[tuple[str, str, str]]:
    """Parse start/end times and fallback caption from transcribe/temp_short.txt."""
    time_line_pattern = re.compile(r"^Time:\s*(.+)$")
    timestamp_pattern = re.compile(r"\d{2}:\d{2}:\d{2}\.\d{3}")
    hook_pattern = re.compile(r"^Hook:\s*(.+)$")

    moments: list[tuple[str, str, str]] = []
    current_start: str | None = None
    current_end: str | None = None
    current_caption = ""

    for raw in text.splitlines():
        line = raw.strip()
        time_match = time_line_pattern.match(line)
        if time_match:
            timestamps = timestamp_pattern.findall(time_match.group(1))
            if len(timestamps) < 2:
                continue
            if current_start and current_end:
                moments.append((current_start, current_end, current_caption or "Auto caption"))
            current_start, current_end = timestamps[0], timestamps[1]
            current_caption = ""
            continue

        hook_match = hook_pattern.match(line)
        if hook_match and current_start and not current_caption:
            current_caption = hook_match.group(1).strip()

    if current_start and current_end:
        moments.append((current_start, current_end, current_caption or "Auto caption"))

    return moments


def ffmpeg_ts_to_srt(ts: str) -> str:
    # Convert HH:MM:SS.mmm to HH:MM:SS,mmm
    return ts.replace(".", ",")


def ffmpeg_ts_to_seconds(ts: str) -> float:
    hh, mm, ss_ms = ts.split(":")
    ss, ms = ss_ms.split(".")
    return int(hh) * 3600 + int(mm) * 60 + int(ss) + int(ms) / 1000.0


def seconds_to_ffmpeg_ts(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


def parse_timestamped_segments(text: str) -> list[tuple[str, str, str]]:
    pattern = re.compile(r"^\[(\d{2}:\d{2}:\d{2}\.\d{3})\s*->\s*(\d{2}:\d{2}:\d{2}\.\d{3})\]\s*(.+)$")
    segments: list[tuple[str, str, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        match = pattern.match(line)
        if match:
            start, end, caption = match.groups()
            segments.append((start, end, caption.strip()))
    return segments


def parse_word_timestamp_tokens(text: str) -> list[tuple[str, str, str]]:
    # Parse only the "Word Timestamps" section emitted by transcribe.py.
    section_match = re.search(
        r"--- Word Timestamps ---\s*(.*?)\s*(?:--- Full Text ---|$)",
        text,
        flags=re.DOTALL,
    )
    if not section_match:
        return []

    section = section_match.group(1)
    pattern = re.compile(r"^\[(\d{2}:\d{2}:\d{2}\.\d{3})\s*->\s*(\d{2}:\d{2}:\d{2}\.\d{3})\]\s*(.+)$")
    tokens: list[tuple[str, str, str]] = []
    for raw in section.splitlines():
        line = raw.strip()
        match = pattern.match(line)
        if match:
            start, end, word = match.groups()
            cleaned = word.strip()
            if cleaned:
                tokens.append((start, end, cleaned))
    return tokens


def group_word_tokens(tokens: list[tuple[str, str, str]], words_per_caption: int = 3) -> list[tuple[str, str, str]]:
    grouped: list[tuple[str, str, str]] = []
    for i in range(0, len(tokens), words_per_caption):
        chunk = tokens[i : i + words_per_caption]
        if not chunk:
            continue
        start = chunk[0][0]
        end = chunk[-1][1]
        text = " ".join(part[2] for part in chunk).strip()
        if text:
            grouped.append((start, end, text))
    return grouped


def split_caption_text(text: str, max_words: int = 3) -> list[str]:
    words = text.split()
    if not words:
        return [text.strip()]

    chunks: list[str] = []
    for i in range(0, len(words), max_words):
        chunk = " ".join(words[i : i + max_words]).strip()
        if chunk:
            chunks.append(chunk)
    return chunks


def make_readable_segments(segments: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
    readable: list[tuple[str, str, str]] = []
    for start, end, text in segments:
        split_lines = split_caption_text(text)
        if len(split_lines) == 1 and len(split_lines[0]) <= 62:
            readable.append((start, end, split_lines[0]))
            continue

        start_sec = ffmpeg_ts_to_seconds(start)
        end_sec = ffmpeg_ts_to_seconds(end)
        total = max(0.001, end_sec - start_sec)

        weights = [max(1, len(line.split())) for line in split_lines]
        weight_sum = sum(weights)
        cursor = start_sec

        for idx, line in enumerate(split_lines):
            if idx == len(split_lines) - 1:
                next_cursor = end_sec
            else:
                next_cursor = cursor + total * (weights[idx] / weight_sum)
            readable.append((seconds_to_ffmpeg_ts(cursor), seconds_to_ffmpeg_ts(next_cursor), line))
            cursor = next_cursor

    return readable


def write_srt(segments: list[tuple[str, str, str]], output_path: Path) -> None:
    lines: list[str] = []
    for idx, (start, end, caption) in enumerate(segments, start=1):
        normalized_caption = normalize_caption_text(caption)
        lines.append(str(idx))
        lines.append(f"{ffmpeg_ts_to_srt(start)} --> {ffmpeg_ts_to_srt(end)}")
        lines.append(normalized_caption)
        lines.append("")
    output_path.write_text("\n".join(lines), encoding="utf-8")


def split_intro_and_main_segments(
    segments: list[tuple[str, str, str]], intro_duration: float
) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    """Split segments into intro (duration < intro_duration) and main."""
    intro_segs: list[tuple[str, str, str]] = []
    main_segs: list[tuple[str, str, str]] = []
    
    for start, end, text in segments:
        end_sec = ffmpeg_ts_to_seconds(end)
        if end_sec <= intro_duration:
            intro_segs.append((start, end, text))
        else:
            main_segs.append((start, end, text))
    
    return intro_segs, main_segs


def ffmpeg_filter_escape(path: Path) -> str:
    # Escape path for ffmpeg filter expressions (subtitles=...).
    escaped = path.as_posix()
    escaped = escaped.replace("\\", r"\\")
    escaped = escaped.replace("'", r"\'")
    escaped = escaped.replace(",", r"\,")
    return escaped


def main() -> None:
    # Parse command-line arguments
    parser = argparse.ArgumentParser(
        description="Create a cut video clip with burned captions"
    )
    parser.add_argument(
        "--mode",
        choices=["vertical", "duo", "tv", "stream"],
        default="duo",
        help="Output mode: 'vertical' for tight shorts (1080x1920, 9:16), 'duo' for 2-person shorts (1080x1920, blur bg), 'tv' for old TV (640x480, 4:3), 'stream' for streamer cam top and gameplay bottom (1080x1920)"
    )
    parser.add_argument(
        "--input-video",
        default=None,
        help="Input video path (absolute or relative to wv2 folder).",
    )
    parser.add_argument(
        "--overlay-second-text",
        default=None,
        help="Optional second overlay text shown under OVERLAY_TEXT.",
    )
    args = parser.parse_args()
    mode = args.mode
    input_video = Path(args.input_video) if args.input_video else INPUT_VIDEO
    overlay_second_text = (
        args.overlay_second_text
        if args.overlay_second_text is not None
        else OVERLAY_SECOND_TEXT
    )

    if not SHORT_MOMENTS.exists():
        raise FileNotFoundError(f"Short moments file not found: {SHORT_MOMENTS}")
    if not input_video.exists():
        raise FileNotFoundError(f"Input video not found: {input_video}")
    if not TRANSCRIBE_SCRIPT.exists():
        raise FileNotFoundError(f"Transcribe script not found: {TRANSCRIBE_SCRIPT}")

    moments = parse_short_moments(SHORT_MOMENTS.read_text(encoding="utf-8"))
    if not moments:
        raise ValueError(f"No valid Time entries found in: {SHORT_MOMENTS}")

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    TEMP_WORK_DIR.mkdir(parents=True, exist_ok=True)
    clip_jobs: list[dict[str, object]] = []

    for idx, (start, end, caption) in enumerate(moments, start=1):
        clip_key = f"clip_{idx:02d}"
        output_video = OUTPUT_VIDEO.parent / f"{OUTPUT_VIDEO.stem}_{idx:02d}{OUTPUT_VIDEO.suffix}"
        clip_jobs.append(
            {
                "idx": idx,
                "start": start,
                "end": end,
                "caption": caption,
                "output_video": output_video,
                "temp_cut": TEMP_WORK_DIR / f"{clip_key}.mp4",
                "temp_cut_transcript": TEMP_WORK_DIR / f"{clip_key}.transcript.txt",
                "temp_srt_intro": TEMP_WORK_DIR / f"{clip_key}.intro.srt",
                "temp_srt_main": TEMP_WORK_DIR / f"{clip_key}.main.srt",
                "temp_intro_audio": TEMP_WORK_DIR / f"{clip_key}.intro_tts.mp3",
            }
        )

    # Pass 1: cut all requested ranges first so subtitle processing can work independently per clip.
    for job in clip_jobs:
        idx = job["idx"]
        start = job["start"]
        end = job["end"]
        temp_cut: Path = job["temp_cut"]
        start_sec = ffmpeg_ts_to_seconds(str(start))
        end_sec = ffmpeg_ts_to_seconds(str(end))
        duration_sec = end_sec - start_sec

        if duration_sec <= 0:
            print(f"[{idx}/{len(moments)}] Skipping invalid range {start} -> {end}")
            continue

        duration_ts = seconds_to_ffmpeg_ts(duration_sec)

        print(f"[{idx}/{len(moments)}] Cutting {start} -> {end}")
        cut_command = [
            ffmpeg_exe,
            "-y",
            "-hide_banner",
            "-loglevel",
            "warning",
            "-ss",
            str(start),
            "-i",
            str(input_video),
            "-t",
            duration_ts,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(temp_cut),
        ]
        subprocess.run(cut_command, check=True)

    # Pass 2: transcribe, build subtitles, and render each already-cut clip.
    last_transcript_path: Path | None = None
    for job in clip_jobs:
        idx = job["idx"]
        start = job["start"]
        end = job["end"]
        caption = job["caption"]
        output_video: Path = job["output_video"]
        temp_cut: Path = job["temp_cut"]
        temp_cut_transcript: Path = job["temp_cut_transcript"]
        temp_srt_intro: Path = job["temp_srt_intro"]
        temp_srt_main: Path = job["temp_srt_main"]
        temp_intro_audio: Path = job["temp_intro_audio"]
        temp_intro_audio_wav: Path = temp_intro_audio.with_suffix(".wav")

        print(f"[{idx}/{len(moments)}] Captioning {start} -> {end}")

        # 2) Re-transcribe the cut clip for finer caption segmentation using high precision.
        transcribe_command = [
            sys.executable,
            str(TRANSCRIBE_SCRIPT),
            str(temp_cut),
            str(temp_cut_transcript),
            "--high"
        ]
        subprocess.run(transcribe_command, check=True)

        transcript_text = temp_cut_transcript.read_text(encoding="utf-8")
        word_tokens = parse_word_timestamp_tokens(transcript_text)
        if word_tokens:
            detailed_segments = group_word_tokens(word_tokens, words_per_caption=3)
        else:
            detailed_segments = parse_timestamped_segments(transcript_text)

        if not detailed_segments:
            # Fallback: if transcription returns no segments, keep one caption block.
            detailed_segments = [("00:00:00.000", "00:00:20.000", caption)]

        # Legacy fallback branch still uses readability splitter if word timestamps are unavailable.
        if not word_tokens:
            detailed_segments = make_readable_segments(detailed_segments)

        subtitle_segments = build_subtitle_segments(
            transcript_text=transcript_text,
            fallback_caption=caption,
            detailed_segments=detailed_segments,
            intro_freeze_seconds=INTRO_FREEZE_SECONDS,
            to_seconds=ffmpeg_ts_to_seconds,
            to_timestamp=seconds_to_ffmpeg_ts,
            generate_audio=True,
            audio_output_path=temp_intro_audio,
        )

        # Split intro and main segments for different styling
        intro_segments, main_segments = split_intro_and_main_segments(
            subtitle_segments, INTRO_FREEZE_SECONDS
        )

        # Write separate SRT files for intro and main captions
        if intro_segments:
            write_srt(intro_segments, temp_srt_intro)
        if main_segments:
            write_srt(main_segments, temp_srt_main)

        # 3) Add a short frozen intro, delay audio to match, then burn captions.
        # Adjust subtitle styles based on mode
        if mode == "vertical":
            # Vertical mode: larger fonts for 1080x1920 tight shorts
            subtitle_style_intro = "FontName=Comic Sans MS,FontSize=12,Bold=1,Italic=1,Spacing=1.5,BorderStyle=1,Outline=0,Shadow=1,MarginV=120,Alignment=2,PrimaryColour=&H0000FFFF,BackColour=&H000050C8"
            subtitle_style_main = "FontName=Comic Sans MS,FontSize=14,Bold=1,Italic=1,Spacing=2,BorderStyle=1,Outline=0.5,Shadow=1,MarginV=120,MarginL=24,MarginR=24,Alignment=2,PrimaryColour=&H0000B4C8,OutlineColour=&H00000000,BackColour=&H00000000"
        elif mode == "duo":
            # Duo mode: blur background fill (1080x1920 output, landscape video centered)
            subtitle_style_intro = "FontName=Comic Sans MS,FontSize=12,Bold=1,Italic=1,Spacing=1.5,BorderStyle=1,Outline=0,Shadow=1,MarginV=120,Alignment=2,PrimaryColour=&H0000FFFF,BackColour=&H00000000"
            subtitle_style_main = "FontName=Comic Sans MS,FontSize=14,Bold=1,Italic=1,Spacing=2,BorderStyle=1,Outline=0.5,Shadow=1,MarginV=70,MarginL=24,MarginR=24,Alignment=2,PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,BackColour=&H00000000"
        elif mode == "stream":
            # Stream mode: streamer on top, game on bottom (1080x1920)
            subtitle_style_intro = "FontName=Comic Sans MS,FontSize=12,Bold=1,Italic=1,Spacing=1.5,BorderStyle=1,Outline=0,Shadow=1,MarginV=160,Alignment=2,PrimaryColour=&H0000FFFF,BackColour=&H000050C8"
            subtitle_style_main = "FontName=Comic Sans MS,FontSize=14,Bold=1,Italic=1,Spacing=2,BorderStyle=1,Outline=0.5,Shadow=1,MarginV=160,MarginL=24,MarginR=24,Alignment=2,PrimaryColour=&H0000B4C8,OutlineColour=&H00000000,BackColour=&H00000000"
        else:  # mode == "tv"
            # TV mode: smaller fonts for 640x480
            subtitle_style_intro = "FontName=Comic Sans MS,FontSize=6,Bold=1,Italic=1,Spacing=0.8,BorderStyle=1,Outline=0,Shadow=1,MarginV=50,Alignment=2,PrimaryColour=&H0000FFFF,BackColour=&H000050C8"
            subtitle_style_main = "FontName=Comic Sans MS,FontSize=7,Bold=1,Italic=1,Spacing=1,BorderStyle=1,Outline=0.25,Shadow=1,MarginV=50,MarginL=16,MarginR=16,Alignment=2,PrimaryColour=&H0000B4C8,OutlineColour=&H00000000,BackColour=&H00000000"

        # Build video filter based on mode
        if mode == "vertical":
            # Vertical mode now uses a blurred background fill instead of black bars.
            video_filter = None
        elif mode in ("duo", "stream"):
            # Duo/Stream mode: background fill — handled via filter_complex
            video_filter = None
        else:  # mode == "tv"
            # TV mode: 4:3 aspect ratio, 640x480 (old TV resolution)
            video_filter = (
                f"crop='min(iw,ih*4/3)':'min(ih,iw*3/4)':(iw-ow)/2:(ih-oh)/2,"
                "scale=640:480:flags=lanczos,setsar=1,"
                f"tpad=start_duration={INTRO_FREEZE_SECONDS}:start_mode=clone"
            )

        # Build subtitle chain (appended inline for non-duo modes, used separately for duo)
        subtitle_chain = ""
        if intro_segments:
            intro_path = ffmpeg_filter_escape(temp_srt_intro)
            subtitle_chain += f",subtitles='{intro_path}':force_style='{subtitle_style_intro}'"
        if main_segments:
            main_path = ffmpeg_filter_escape(temp_srt_main)
            subtitle_chain += f",subtitles='{main_path}':force_style='{subtitle_style_main}'"

        if mode == "tv":
            video_filter += subtitle_chain

        audio_delay_ms = int(round(INTRO_FREEZE_SECONDS * 1000))

        # Build input list dynamically
        command = [ffmpeg_exe, "-y", "-i", str(temp_cut)]
        next_idx = 1

        icon_idx = None
        if OVERLAY_ICON.exists():
            command += ["-loop", "1", "-i", str(OVERLAY_ICON)]
            icon_idx = next_idx
            next_idx += 1

        tts_idx = None
        intro_audio_input: Path | None = None
        if temp_intro_audio.exists():
            intro_audio_input = temp_intro_audio
        elif temp_intro_audio_wav.exists():
            intro_audio_input = temp_intro_audio_wav

        if intro_audio_input is not None:
            command += ["-i", str(intro_audio_input)]
            tts_idx = next_idx
            next_idx += 1

        # Build filter_complex
        fc = []
        escaped_text_top = (
            OVERLAY_TEXT.replace("\\", "\\\\")
            .replace("'", "\\'")
            .replace(":", "\\:")
        )
        escaped_text_bottom = (
            overlay_second_text.replace("\\", "\\\\")
            .replace("'", "\\'")
            .replace(":", "\\:")
        )
        if mode == "duo":
            # Blur background fill: tpad first so bg and fg freeze together,
            # then split into blurred portrait background and centered foreground.
            vsub_label = "[_vsub]" if icon_idx is not None else "[vout]"
            fc.append(f"[0:v]tpad=start_duration={INTRO_FREEZE_SECONDS}:start_mode=clone[_padded]")
            fc.append("[_padded]split[_bg_src][_fg_src]")
            fc.append("[_bg_src]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:5[_bg]")
            # fc.append("[_fg_src]scale=-2:1248:flags=lanczos,setsar=1[_fg_scaled]")
            fc.append("[_fg_src]scale=-2:920:flags=lanczos,setsar=1[_fg_scaled]")
            fc.append(f"[_bg][_fg_scaled]overlay=(W-w)/2:(H-h)/2{subtitle_chain}{vsub_label}")
        elif mode == "stream":
            # Stream mode: Top/Bottom blurred padding.
            vsub_label = "[_vsub]" if icon_idx is not None else "[vout]"
            fc.append(f"[0:v]tpad=start_duration={INTRO_FREEZE_SECONDS}:start_mode=clone[_padded]")
            fc.append("[_padded]split=3[_bg_src][_cam_src][_game_src]")
            # Blurred background for the padding
            fc.append("[_bg_src]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:5[_bg]")
            # Cam: crop bottom left (usually where cam is), scale to 1080x600 for top half
            fc.append("[_cam_src]crop=iw/5:ih/4:0:ih-ih/4,scale=1080:600:force_original_aspect_ratio=increase,crop=1080:600[_cam]")
            # Game: scale to fill 1080x1060 box for bottom half
            fc.append("[_game_src]scale=1080:1060:force_original_aspect_ratio=increase,crop=1080:1060[_game]")
            # Overlay cam at y=260 (below icon), then game at y=860
            fc.append("[_bg][_cam]overlay=(W-w)/2:260[_bg_cam]")
            fc.append(f"[_bg_cam][_game]overlay=(W-w)/2:860{subtitle_chain}{vsub_label}")
        elif mode == "vertical":
            # Build a blurred background from the same clip, then overlay the sharp foreground.

            vsub_label = "[_vsub]" if icon_idx is not None else "[vout]"
            fc.append(
                f"[0:v]crop='min(iw,ih*4/5)':'min(ih,iw*5/4)':(iw-ow)*{CROP_X_FACTOR}:(ih-oh)/2,"
                f"tpad=start_duration={INTRO_FREEZE_SECONDS}:start_mode=clone[_padded]"
            )
            fc.append("[_padded]split[_bg_src][_fg_src]")
            fc.append("[_bg_src]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:5[_bg]")
            fc.append("[_fg_src]scale=1080:-2:flags=lanczos,setsar=1[_fg_scaled]")
            fc.append(f"[_bg][_fg_scaled]overlay=(W-w)/2:(H-h)/2{subtitle_chain}{vsub_label}")
        elif icon_idx is not None:
            fc.append(f"[0:v]{video_filter}[_vsub]")
        else:
            fc.append(f"[0:v]{video_filter}[vout]")
        if icon_idx is not None:
            # Scale the icon to a reasonable size and label it as _icon.
            fc.append(f"[{icon_idx}:v]scale=120:120[_icon]")
            text_y1 = OVERLAY_TOP_MARGIN + 2
            text_y2 = OVERLAY_TOP_MARGIN + 64
            
            # Center the whole group (Icon + Stacked Text)
            # Icon (130px) + Gap (30px) + Text (est. 340px) = ~500px total width
            # Offset left from center by ~250px
            icon_x = "(W/2)-250"
            text_x = "(W/2)-90"
            
            overlay_chain = (
                f"[_vsub][_icon]overlay={icon_x}:{OVERLAY_TOP_MARGIN},"
                f"drawtext=text='{escaped_text_top}':fontsize=56:fontcolor=white"
                f":x={text_x}:y={text_y1}:borderw=3:bordercolor=black"
            )
            if overlay_second_text.strip():
                overlay_chain += (
                    f",drawtext=text='{escaped_text_bottom}':fontsize=56:fontcolor=white"
                    f":x={text_x}:y={text_y2}:borderw=3:bordercolor=black"
                )
            overlay_chain += "[vout]"
            fc.append(overlay_chain)

        if tts_idx is not None:
            fc.append(f"[0:a]adelay={audio_delay_ms}:all=1[_base]")
            fc.append(f"[{tts_idx}:a]volume=1.6[_tts]")
            fc.append("[_base][_tts]amix=inputs=2:duration=first:dropout_transition=2[aout]")
        else:
            fc.append(f"[0:a]adelay={audio_delay_ms}:all=1[aout]")

        command += [
            "-filter_complex", ";".join(fc),
            "-map", "[vout]",
            "-map", "[aout]",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "20",
            "-c:a", "aac",
            "-b:a", "192k",
            "-shortest",
            str(output_video),
        ]

        subprocess.run(command, check=True)
        print(f"Created: {output_video}")

        last_transcript_path = temp_cut_transcript

        try:
            temp_srt_intro.unlink(missing_ok=True)
            temp_srt_main.unlink(missing_ok=True)
            temp_intro_audio.unlink(missing_ok=True)
            temp_intro_audio_wav.unlink(missing_ok=True)
            temp_cut.unlink(missing_ok=True)
        except Exception:
            pass

    try:
        TEMP_WORK_DIR.rmdir()
    except Exception:
        pass

    if last_transcript_path is not None:
        print(f"Detailed transcript (last clip): {last_transcript_path}")


if __name__ == "__main__":
    main()
