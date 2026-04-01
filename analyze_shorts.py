#!/usr/bin/env python3
"""
Analyze transcript and find top moments for short-form video content.
Uses caption_intro.py to generate highlight text for each moment.
"""

import re
import json
import os
from pathlib import Path
from typing import NamedTuple
from urllib import error, request

# Import functions from caption_intro
from caption_intro import compact_hook_text, generate_highlight_text

# Configuration
TOP_N_MOMENTS = 10  # Number of top moments to extract
HOOK_MAX_WORDS = 10  # Keep hooks concise but still contextual
MIN_MOMENT_DURATION_SECONDS = 50
MAX_MOMENT_DURATION_SECONDS = 80
TARGET_MOMENT_DURATION_SECONDS = 65
MERGE_GAP_TOLERANCE_SECONDS = 1.5
REFINE_CANDIDATE_LIMIT = 24
# Hook style: 'serius-motivasi' (default) or 'santai-komedi'
# HOOK_STYLE = os.environ.get("HOOK_STYLE", "serius-motivasi").lower()
HOOK_STYLE = "santai-komedi"
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2:2.5")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")
OLLAMA_TIMEOUT_SECONDS = 45


class VideoMoment(NamedTuple):
    """Represents a video moment."""
    start_time: str
    end_time: str
    text: str
    highlight: str
    duration_sec: float


_FALLBACKS = {
    "serius-motivasi": {
        "comedy":  "Lucu itu skill yang dibangun, bukan sekadar bakat.",
        "uang":    "Uang cuma efek samping saat nilai diri naik.",
        "passion": "Ini alasan mengejar passion terasa sepadan.",
        "bangga":  "Bahagia muncul saat proses bikin kita bangga.",
        "bahagia": "Bukan soal hasil, ini sumber bahagia yang sering dilupa.",
        "default": "Bagian ini bisa mengubah cara pandangmu.",
    },
    "santai-komedi": {
        "comedy":  "Tapi beneran deh, ini lucu banget wkwk.",
        "uang":    "Jadi gini cara dapet uang tanpa ngejar uang? 👀",
        "passion": "Gue baru ngerti kenapa dia masih betah ngelakuin ini.",
        "bangga":  "Ternyata bahagia itu sesimpel ini bro.",
        "bahagia": "Lo udah bahagia belum? Ini jawabannya.",
        "default": "Skip bagian ini? Rugi.",
    },
}


def _contextual_fallback_hook(text: str, max_words: int, style: str = "serius-motivasi") -> str:
    """Create a short, contextual fallback hook when AI output is too raw."""
    text_lower = text.lower()
    fb = _FALLBACKS.get(style, _FALLBACKS["serius-motivasi"])

    comedy_terms = ["lucu", "komedi", "humor", "kocak", "ngakak"]
    comedy_hits = sum(len(re.findall(rf"\b{re.escape(term)}\b", text_lower)) for term in comedy_terms)
    if comedy_hits >= 2 or re.search(r"\b(ha){2,}\b|\bwkwk+\b|\bawokwok\b", text_lower):
        return compact_hook_text(fb["comedy"], max_words=max_words)
    if "uang" in text_lower and "nilai" in text_lower:
        return compact_hook_text(fb["uang"], max_words=max_words)
    if any(term in text_lower for term in ["passion", "perjalanan", "magnum opus", "masterpiece"]):
        return compact_hook_text(fb["passion"], max_words=max_words)
    if "bangga" in text_lower and any(term in text_lower for term in ["bahagia", "kebahagiaan", "senang"]):
        return compact_hook_text(fb["bangga"], max_words=max_words)
    if any(term in text_lower for term in ["bahagia", "kebahagiaan", "senang"]):
        return compact_hook_text(fb["bahagia"], max_words=max_words)

    first_sentence = re.split(r"[.!?]", text.strip(), maxsplit=1)[0]
    first_sentence = compact_hook_text(first_sentence, max_words=max_words)
    if first_sentence:
        return first_sentence
    return compact_hook_text(fb["default"], max_words=max_words)


def _refine_hook(raw_hook: str, source_text: str, max_words: int, style: str = "serius-motivasi") -> str:
    """Keep hooks concise and avoid plain transcript copies."""
    candidate = compact_hook_text(raw_hook, max_words=max_words)
    if not candidate:
        return _contextual_fallback_hook(source_text, max_words, style)

    source_prefix = compact_hook_text(source_text, max_words=max_words)
    if candidate.lower() == source_prefix.lower():
        return _contextual_fallback_hook(source_text, max_words, style)

    source_lower = source_text.lower()
    candidate_lower = candidate.lower()
    fb = _FALLBACKS.get(style, _FALLBACKS["serius-motivasi"])

    comedy_terms = ["lucu", "komedi", "humor", "kocak", "ngakak"]
    comedy_hits = sum(len(re.findall(rf"\b{re.escape(term)}\b", source_lower)) for term in comedy_terms)
    if comedy_hits >= 2 and not any(term in candidate_lower for term in comedy_terms):
        return compact_hook_text(fb["comedy"], max_words=max_words)

    if "uang" in source_lower and "nilai" in source_lower and not ("uang" in candidate_lower or "nilai" in candidate_lower):
        return compact_hook_text(fb["uang"], max_words=max_words)

    passion_terms = ["passion", "perjalanan", "magnum opus", "masterpiece"]
    if any(term in source_lower for term in passion_terms) and not any(term in candidate_lower for term in passion_terms):
        return compact_hook_text(fb["passion"], max_words=max_words)

    return candidate


def parse_timestamp(ts: str) -> float:
    """Convert HH:MM:SS.mmm to seconds."""
    parts = ts.replace("[", "").replace("]", "").split(":")
    hours = int(parts[0])
    minutes = int(parts[1])
    secs_ms = parts[2].split(".")
    seconds = int(secs_ms[0])
    millis = int(secs_ms[1]) if len(secs_ms) > 1 else 0
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def extract_segments(transcript_file: str) -> list[tuple[str, str, str]]:
    """Extract timestamped segments from transcript file."""
    with open(transcript_file, "r", encoding="utf-8") as f:
        content = f.read()
    
    # Find section with timestamped transcripts
    match = re.search(r"--- Timestamped Transcript ---\n(.+?)\n--- Word", content, re.DOTALL)
    if not match:
        raise ValueError("Could not find timestamped transcript section")
    
    transcript_section = match.group(1)
    segments = []
    
    # Pattern: [HH:MM:SS.mmm -> HH:MM:SS.mmm] Text
    pattern = r"\[(\d{2}:\d{2}:\d{2}\.\d{3}) -> (\d{2}:\d{2}:\d{2}\.\d{3})\] ([^\n]+)(?=\nCut)"
    matches = re.finditer(pattern, transcript_section)
    
    for match in matches:
        start, end, text = match.groups()
        # Clean up text (remove extra whitespace)
        text = " ".join(text.split())
        segments.append((start, end, text))
    
    return segments


def _heuristic_score_moment(text: str) -> float:
    """
    Score a moment for short-form appeal.
    Look for keywords that indicate hook-worthy content.
    """
    hooks = [
        "gagal lebih baik",
        "kebahagiaan",
        "bangga",
        "senang",
        "bahagia",
        "passion",
        "terapi",
        "value",
        "jago",
        "masterpiece",
        "magnum opus",
        "dorongan",
        "perjalanan",
        "success",
        "gua",
        "gue",
        "lucu",
        "komedi",
        "humor",
        "kocak",
        "ngakak",
        "ketawa",
    ]
    comedy_terms = ["lucu", "komedi", "humor", "kocak", "ngakak", "ketawa", "joke", "jokes", "receh"]
    
    text_lower = text.lower()
    score = 0.0
    
    # Count hook keywords
    keyword_count = sum(1 for hook in hooks if hook in text_lower)
    score += keyword_count * 2.0
    
    # Length scoring (15-30 seconds is ideal for reels)
    length_words = len(text.split())
    if 30 <= length_words <= 80:
        score += 2.0
    elif 20 <= length_words <= 100:
        score += 1.0
    
    # Check for storytelling elements (transitions, examples)
    if "terus" in text_lower or "jadi" in text_lower:
        score += 1.5
    
    # Emotional language
    if "begini" in text_lower or "gitu" in text_lower or "gak" in text_lower:
        score += 1.0

    # Comedy / funny signal boost
    comedy_count = sum(1 for term in comedy_terms if term in text_lower)
    score += min(3.0, comedy_count * 1.5)
    if re.search(r"\b(ha){2,}\b|\bwkwk+\b|\bawokwok\b", text_lower):
        score += 1.5
    
    return score


def score_moment(text: str) -> float:
    """
    Score a moment for short-form appeal using Ollama.
    Falls back to heuristic scoring if the model is unavailable.
    """
    prompt = (
        "Kamu menilai seberapa layak sebuah potongan transcript jadi short video. "
        "Beri skor numerik 0 sampai 10 saja (boleh desimal), tanpa kata lain.\n\n"
        "Kriteria utama: hook kuat, emosi, storytelling, relevansi, mudah dipahami cepat, "
        "dan nilai plus jika ada unsur comedy/lucu.\n\n"
        f"Transcript:\n{text[:1800]}"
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

        raw = (data.get("response") or "").strip().replace(",", ".")
        match = re.search(r"-?\d+(?:\.\d+)?", raw)
        if not match:
            raise ValueError(f"Invalid score response: {raw}")

        score = float(match.group(0))
        return max(0.0, min(10.0, score))
    except (OSError, ValueError, json.JSONDecodeError, error.URLError):
        return _heuristic_score_moment(text)


def _build_candidate_windows(
    segments: list[tuple[str, str, str]],
    min_duration: float,
    max_duration: float,
) -> list[dict]:
    """Build candidate moments by merging consecutive transcript segments."""
    scored_segments = []
    for start, end, text in segments:
        start_sec = parse_timestamp(start)
        end_sec = parse_timestamp(end)
        scored_segments.append({
            "start": start,
            "end": end,
            "start_sec": start_sec,
            "end_sec": end_sec,
            "text": text,
            "base_score": score_moment(text),
        })

    candidates = []
    for start_idx, first_segment in enumerate(scored_segments):
        combined_text_parts = []
        combined_base_score = 0.0
        previous_end_sec = first_segment["start_sec"]

        for end_idx in range(start_idx, len(scored_segments)):
            segment = scored_segments[end_idx]
            if end_idx > start_idx:
                gap = segment["start_sec"] - previous_end_sec
                if gap > MERGE_GAP_TOLERANCE_SECONDS:
                    break

            combined_text_parts.append(segment["text"])
            combined_base_score += segment["base_score"]
            previous_end_sec = segment["end_sec"]

            duration = segment["end_sec"] - first_segment["start_sec"]
            if duration > max_duration:
                break
            if duration < min_duration:
                continue

            segment_count = end_idx - start_idx + 1
            avg_segment_score = combined_base_score / segment_count
            duration_bonus = max(
                0.0,
                1.5 - abs(duration - TARGET_MOMENT_DURATION_SECONDS) / 12,
            )
            continuity_bonus = min(1.5, (segment_count - 1) * 0.35)
            combined_text = " ".join(combined_text_parts)

            candidates.append({
                "start": first_segment["start"],
                "end": segment["end"],
                "text": combined_text,
                "duration": duration,
                "segment_count": segment_count,
                "score": avg_segment_score + duration_bonus + continuity_bonus,
            })

    return candidates


def _moments_overlap(left: dict, right: dict) -> bool:
    """Return True when two candidate moments overlap in time."""
    left_start = parse_timestamp(left["start"])
    left_end = parse_timestamp(left["end"])
    right_start = parse_timestamp(right["start"])
    right_end = parse_timestamp(right["end"])
    return left_start < right_end and right_start < left_end


def find_best_moments(segments: list[tuple[str, str, str]], top_n: int = TOP_N_MOMENTS) -> list[VideoMoment]:
    """Find top N moments by merging consecutive segments into longer clips."""
    moments = _build_candidate_windows(
        segments,
        min_duration=MIN_MOMENT_DURATION_SECONDS,
        max_duration=MAX_MOMENT_DURATION_SECONDS,
    )
    if not moments:
        moments = _build_candidate_windows(segments, min_duration=35, max_duration=MAX_MOMENT_DURATION_SECONDS)
    if not moments:
        moments = _build_candidate_windows(segments, min_duration=15, max_duration=MAX_MOMENT_DURATION_SECONDS)

    moments.sort(key=lambda moment: moment["score"], reverse=True)

    refined_candidates = []
    for moment in moments[:REFINE_CANDIDATE_LIMIT]:
        refined = dict(moment)
        refined["score"] = score_moment(moment["text"])
        refined_candidates.append(refined)

    refined_candidates.sort(
        key=lambda moment: (moment["score"], moment["duration"], moment["segment_count"]),
        reverse=True,
    )

    selected_moments = []
    for moment in refined_candidates:
        if any(_moments_overlap(moment, selected) for selected in selected_moments):
            continue
        selected_moments.append(moment)
        if len(selected_moments) >= top_n:
            break
    
    # Create VideoMoment objects with generated highlights
    best_moments = []
    for i, moment in enumerate(selected_moments):
        try:
            # Try to generate AI highlight text
            raw_hook = generate_highlight_text(
                moment["text"],
                moment["text"],
                max_words=HOOK_MAX_WORDS,
                style=HOOK_STYLE,
            )
            highlight = _refine_hook(raw_hook, moment["text"], HOOK_MAX_WORDS, style=HOOK_STYLE)
        except Exception as e:
            # Fallback to concise natural-case text with the same limit
            print(f"⚠ Highlight generation failed for moment {i+1}: {e}")
            highlight = _contextual_fallback_hook(moment["text"], HOOK_MAX_WORDS, style=HOOK_STYLE)
        
        best_moments.append(VideoMoment(
            start_time=moment["start"],
            end_time=moment["end"],
            text=moment["text"],
            highlight=highlight,
            duration_sec=moment["duration"],
        ))
    
    return best_moments


def print_results(moments: list[VideoMoment]):
    """Format and print results nicely."""
    print("\n" + "="*80)
    print(f"🎬 TOP {len(moments)} MOMENTS UNTUK SHORT-FORM VIDEO")
    print("="*80)
    
    for i, moment in enumerate(moments, 1):
        print(f"\n[{i}] ⏱️  {moment.start_time} → {moment.end_time} ({moment.duration_sec:.1f}s)")
        print(f"   📝 Text:\n   {moment.text[:150]}...")
        print(f"   ✨ Highlight Hook: {moment.highlight}")
        print(f"   🎞️  FFmpeg cut:\n   ffmpeg -i input.mp4 -ss {moment.start_time} -to {moment.end_time} -c copy clip_{i}.mp4")
        print("-" * 80)


if __name__ == "__main__":
    import sys
    
    # Default to temp_transcript.txt if it exists, otherwise use the sample file
    transcript_file = "temp_transcript.txt"
    if not Path(transcript_file).exists():
        transcript_file = r"downloads\audio\Kalau Lo Lagi BURNOUT, Coba Dengerin Ini! [xEah8NzNrGQ].transcript.txt"
    
    if len(sys.argv) > 1:
        transcript_file = sys.argv[1]
    
    try:
        if not Path(transcript_file).exists():
            print(f"❌ Error: Transcript file not found: {transcript_file}")
            print(f"\n📌 Please provide a valid transcript file:")
            print(f"   python analyze_shorts.py <transcript_file>")
            sys.exit(1)
        
        print("📖 Reading transcript...")
        segments = extract_segments(transcript_file)
        print(f"✓ Found {len(segments)} segments")
        
        print("🔍 Analyzing moments...")
        best_moments = find_best_moments(segments, top_n=TOP_N_MOMENTS)
        
        print_results(best_moments)
        
        # Save results to file
        output_file = "transcribe/temp_short.txt"
        Path(output_file).parent.mkdir(exist_ok=True)
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(f"TOP {len(best_moments)} MOMENTS UNTUK SHORT-FORM VIDEO\n")
            f.write("="*80 + "\n\n")
            for i, moment in enumerate(best_moments, 1):
                f.write(f"MOMENT {i}\n")
                f.write(f"Time: {moment.start_time} → {moment.end_time} ({moment.duration_sec:.1f}s)\n")
                f.write(f"Hook: {moment.highlight}\n")
                f.write(f"Text: {moment.text}\n")
                f.write(f"FFmpeg: ffmpeg -i input.mp4 -ss {moment.start_time} -to {moment.end_time} -c copy clip_{i}.mp4\n")
                f.write("\n" + "-"*80 + "\n\n")
        
        print(f"\n💾 Hasil disimpan ke: {output_file}")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        raise
