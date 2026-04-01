#!/usr/bin/env python3
"""Process output clips with captions from temp_short.txt moments."""

import re
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

from caption_intro import build_subtitle_segments, normalize_caption_text


def parse_moments_from_file(filepath: Path) -> list[dict]:
    """Parse all moments from temp_short.txt."""
    content = filepath.read_text(encoding="utf-8")
    
    moments = []
    # Split by "MOMENT N" headers
    moment_pattern = re.compile(r"MOMENT (\d+)\s*\n.*?Time: ([\d:\.]+) → ([\d:\.]+).*?\nHook: ([^\n]+)\nText: ([^\n]+)")
    
    for match in moment_pattern.finditer(content):
        moment_num = int(match.group(1))
        start = match.group(2)
        end = match.group(3)
        hook = match.group(4)
        text = match.group(5)
        
        moments.append({
            "number": moment_num,
            "start": start,
            "end": end,
            "hook": hook,
            "text": text,
        })
    
    return moments


def ffmpeg_ts_to_seconds(ts: str) -> float:
    """Convert HH:MM:SS.mmm to seconds."""
    hh, mm, ss_ms = ts.split(":")
    ss, ms = ss_ms.split(".")
    return int(hh) * 3600 + int(mm) * 60 + int(ss) + int(ms) / 1000.0


def seconds_to_ffmpeg_ts(seconds: float) -> str:
    """Convert seconds to HH:MM:SS.mmm."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


def ffmpeg_ts_to_srt(ts: str) -> str:
    """Convert HH:MM:SS.mmm to HH:MM:SS,mmm for SRT."""
    return ts.replace(".", ",")


def write_srt(segments: list[tuple[str, str, str]], output_path: Path) -> None:
    """Write segments to SRT file."""
    lines = []
    for idx, (start, end, caption) in enumerate(segments, start=1):
        normalized_caption = normalize_caption_text(caption)
        lines.append(str(idx))
        lines.append(f"{ffmpeg_ts_to_srt(start)} --> {ffmpeg_ts_to_srt(end)}")
        lines.append(normalized_caption)
        lines.append("")
    output_path.write_text("\n".join(lines), encoding="utf-8")


def process_clip(clip_num: int, hook_text: str, output_dir: Path) -> None:
    """Process a single clip with captions."""
    
    INPUT_CLIP = output_dir / f"clip_{clip_num}.mp4"
    OUTPUT_VIDEO = output_dir / f"clip_{clip_num}_captioned.mp4"
    TEMP_SRT = output_dir / f".temp_caption_{clip_num}.srt"
    OVERLAY_ICON = Path(r"icon\podcast.png")
    OVERLAY_TEXT = "SUMBER"
    OVERLAY_SECOND_TEXT = "RADITYA DIKA"
    OVERLAY_TOP_MARGIN = 140
    INTRO_FREEZE_SECONDS = 4.0
    
    if not INPUT_CLIP.exists():
        print(f"Skipping clip {clip_num}: {INPUT_CLIP} not found")
        return
    
    print(f"Processing clip {clip_num}...")
    
    # Create a simple caption segment for the entire clip
    # Duration from 0 to end of clip
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    
    # Get clip duration
    probe_cmd = [
        ffmpeg_exe, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1:noprint_wrapper=1",
        str(INPUT_CLIP)
    ]
    result = subprocess.run(probe_cmd, capture_output=True, text=True)
    try:
        duration = float(result.stdout.strip())
    except:
        duration = 30.0  # fallback
    
    # Create simple caption covering ~80% of the clip duration after intro
    caption_start = seconds_to_ffmpeg_ts(INTRO_FREEZE_SECONDS)
    caption_end = seconds_to_ffmpeg_ts(duration * 0.95)
    
    # Create SRT with hook text (split into chunks)
    words = hook_text.split()
    chunk_size = 3
    chunks = [" ".join(words[i:i+chunk_size]) for i in range(0, len(words), chunk_size)]
    
    segments = []
    segment_duration = (duration - INTRO_FREEZE_SECONDS) * 0.9 / max(1, len(chunks))
    
    for idx, chunk in enumerate(chunks):
        seg_start = seconds_to_ffmpeg_ts(INTRO_FREEZE_SECONDS + idx * segment_duration)
        seg_end = seconds_to_ffmpeg_ts(INTRO_FREEZE_SECONDS + (idx + 1) * segment_duration)
        segments.append((seg_start, seg_end, chunk))
    
    write_srt(segments, TEMP_SRT)
    
    # Build video filter
    video_filter = (
        "crop='min(iw,ih*9/16)':'min(ih,iw*16/9)':(iw-ow)/2:(ih-oh)/2,"
        "scale=1080:1920:flags=lanczos,setsar=1,"
        f"tpad=start_duration={INTRO_FREEZE_SECONDS}:start_mode=clone"
    )
    
    # Add subtitles
    subtitle_style = "FontName=Comic Sans MS,FontSize=14,Bold=1,Italic=1,Spacing=2,BorderStyle=1,Outline=0.5,Shadow=1,MarginV=120,Alignment=2,PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,BackColour=&H000050C8"
    
    escaped_srt = str(TEMP_SRT).replace("\\", r"\\").replace("'", r"\'").replace(",", r"\,")
    video_filter += f",subtitles='{escaped_srt}':force_style='{subtitle_style}'"
    
    audio_delay_ms = int(round(INTRO_FREEZE_SECONDS * 1000))
    
    # Build command
    command = [ffmpeg_exe, "-y", "-i", str(INPUT_CLIP)]
    
    if OVERLAY_ICON.exists():
        command += ["-loop", "1", "-i", str(OVERLAY_ICON)]
        icon_idx = 1
    else:
        icon_idx = None
    
    fc = []
    
    if icon_idx is not None:
        escaped_text_top = OVERLAY_TEXT.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")
        escaped_text_bottom = OVERLAY_SECOND_TEXT.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")
        
        fc.append(f"[0:v]{video_filter}[_vsub]")
        fc.append(f"[{icon_idx}:v]scale=130:130[_icon]")
        
        # Center the whole group (Icon + Stacked Text)
        # Icon (130px) + Gap (30px) + Text (est. 340px) = ~500px total width
        # Offset left from center by ~250px
        icon_x = "(W/2)-250"
        text_x = "(W/2)-90"
        
        overlay_chain = (
            f"[_vsub][_icon]overlay={icon_x}:{OVERLAY_TOP_MARGIN},"
            f"drawtext=text='{escaped_text_top}':fontsize=56:fontcolor=white"
            f":x={text_x}:y={OVERLAY_TOP_MARGIN + 2}:borderw=3:bordercolor=black"
        )
        if OVERLAY_SECOND_TEXT.strip():
            overlay_chain += (
                f",drawtext=text='{escaped_text_bottom}':fontsize=56:fontcolor=white"
                f":x={text_x}:y={OVERLAY_TOP_MARGIN + 64}:borderw=3:bordercolor=black"
            )
        overlay_chain += "[vout]"
        fc.append(overlay_chain)
    else:
        fc.append(f"[0:v]{video_filter}[vout]")
    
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
        str(OUTPUT_VIDEO),
    ]
    
    subprocess.run(command, check=True)
    
    # Cleanup
    TEMP_SRT.unlink(missing_ok=True)
    
    print(f"Created: {OUTPUT_VIDEO}")


def main():
    TEMP_SHORT = Path(r"transcribe\temp_short.txt")
    OUTPUT_DIR = Path(r"output")
    
    if not TEMP_SHORT.exists():
        print(f"Error: {TEMP_SHORT} not found")
        sys.exit(1)
    
    if not OUTPUT_DIR.exists():
        OUTPUT_DIR.mkdir(parents=True)
    
    moments = parse_moments_from_file(TEMP_SHORT)
    print(f"Found {len(moments)} moments in {TEMP_SHORT}")
    
    for moment in moments:
        try:
            process_clip(moment["number"], moment["hook"], OUTPUT_DIR)
        except Exception as e:
            print(f"Error processing clip {moment['number']}: {e}")
            continue
    
    print("Done!")


if __name__ == "__main__":
    main()
