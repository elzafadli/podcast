#!/usr/bin/env python3
"""
Analyze transcript and find top moments for short-form video content.
Uses caption_intro.py to generate highlight text for each moment.
"""

import re
import json
import os
import sys
import argparse
from pathlib import Path
from typing import NamedTuple
from urllib import error, request
from builtins import print as _builtin_print


def print(*args, **kwargs):
    """Print safely on Windows consoles that cannot encode emoji/Unicode."""
    sep = kwargs.pop("sep", " ")
    end = kwargs.pop("end", "\n")
    file = kwargs.pop("file", sys.stdout)
    flush = kwargs.pop("flush", False)

    text = sep.join(str(arg) for arg in args)
    encoding = getattr(file, "encoding", None) or "utf-8"
    safe_text = text.encode(encoding, errors="replace").decode(
        encoding,
        errors="replace",
    )
    _builtin_print(safe_text, sep="", end=end, file=file, flush=flush, **kwargs)

# Import functions from caption_intro
from caption_intro import compact_hook_text, generate_highlight_text

# Configuration
TOP_N_MOMENTS = 6  # Number of top moments to extract
HOOK_MAX_WORDS = 9  # Keep hooks short and punchy
MIN_MOMENT_DURATION_SECONDS = 45
MAX_MOMENT_DURATION_SECONDS = 60
TARGET_MOMENT_DURATION_SECONDS = 55
MERGE_GAP_TOLERANCE_SECONDS = 1.5
REFINE_CANDIDATE_LIMIT = 24
# Hook style: 'serius-motivasi' (default) or 'santai-komedi'
# HOOK_STYLE = os.environ.get("HOOK_STYLE", "serius-motivasi").lower()
HOOK_STYLE = "santai-komedi"
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2:2.5")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")
OLLAMA_TIMEOUT_SECONDS = 45
COMEDY_FOCUS = os.environ.get("COMEDY_FOCUS", "1") == "1"

ID_STOPWORDS = {
    "yang", "dan", "di", "ke", "dari", "ini", "itu", "ya", "kan", "aja", "juga",
    "udah", "sudah", "nih", "buat", "biar", "gak", "nggak", "ga", "atau", "karena",
    "kalau", "kalo", "jadi", "lagi", "masih", "sama", "banget", "kayak", "dengan",
    "untuk", "lebih", "bisa", "ada", "apa", "sih", "tuh", "gue", "gua", "lo", "lu",
}

COMEDY_TERMS = {
    "lucu", "komedi", "humor", "kocak", "ngakak", "ketawa", "garing", "receh",
    "joke", "jokes", "jokesnya", "becanda", "ngelawak", "lawak", "goblok", "tolol",
    "anjing", "bangsat", "babi", "wkwk", "wkwkwk", "awokwok", "haha", "hahaha",
    "konyol", "absurd", "satir", "sarkas", "roasting", "ngegas", "bacot",
}

COMEDY_PATTERNS = [
    r"\b(ha){2,}\b",
    r"\bwk{2,}\b",
    r"\bwkwk+\b",
    r"\bawokwok\b",
    r"\bketawa\b",
    r"\bngakak\b",
]


class VideoMoment(NamedTuple):
    """Represents a video moment."""
    start_time: str
    end_time: str
    text: str
    highlight: str
    duration_sec: float


def _tokenize_content_words(text: str) -> set[str]:
    words = re.findall(r"[a-zA-Z0-9]+", text.lower())
    return {w for w in words if len(w) > 2 and w not in ID_STOPWORDS}


def _keyword_overlap_ratio(candidate: str, source_text: str) -> float:
    candidate_words = _tokenize_content_words(candidate)
    source_words = _tokenize_content_words(source_text)
    if not candidate_words or not source_words:
        return 0.0
    overlap = candidate_words.intersection(source_words)
    return len(overlap) / max(1, len(candidate_words))


def _comedy_signal_score(text: str) -> float:
    """Measure how strongly text indicates a funny/comedic moment."""
    text_lower = text.lower()
    words = re.findall(r"[a-zA-Z0-9]+", text_lower)

    term_hits = sum(1 for term in COMEDY_TERMS if term in text_lower)
    pattern_hits = sum(1 for pattern in COMEDY_PATTERNS if re.search(pattern, text_lower))
    punctuation_boost = 1.0 if "!" in text or "?" in text else 0.0

    # Banter/dialog markers frequently appear in funny podcast clips.
    banter_markers = ["terus", "trus", "pas", "abis", "gue bilang", "dia bilang", "terus dia"]
    banter_hits = sum(1 for marker in banter_markers if marker in text_lower)

    short_dense_bonus = 0.0
    if 20 <= len(words) <= 110 and (term_hits + pattern_hits) >= 2:
        short_dense_bonus = 1.2

    score = (
        min(5.0, term_hits * 1.1)
        + min(3.0, pattern_hits * 1.4)
        + min(1.6, banter_hits * 0.4)
        + punctuation_boost
        + short_dense_bonus
    )
    return min(10.0, score)


def _is_comedy_moment(text: str, threshold: float = 2.5) -> bool:
    return _comedy_signal_score(text) >= threshold


def _contextual_fallback_hook(text: str, max_words: int, style: str = "serius-motivasi") -> str:
    """Create a short, contextual fallback hook extracted directly from the transcript text."""
    # Split text into sentences using punctuation
    sentences = [s.strip() for s in re.split(r'[.!?]+', text) if s.strip()]
    if not sentences:
        return compact_hook_text(text, max_words=max_words)

    selected_sentence = sentences[0]  # default to first sentence

    # Prefer sentences that carry concrete topic terms and enough information.
    topic_terms = {
        "culture", "jaksel", "padel", "ramadhan", "bali", "sanur", "canggu", "ikn",
        "kalimantan", "speakeasy", "story", "react", "gen", "z", "puasa",
    }

    def sentence_score(sentence: str) -> float:
        words = _tokenize_content_words(sentence)
        if not words:
            return 0.0
        score = min(5.0, len(words) * 0.45)
        if "?" in sentence:
            score += 1.2
        score += sum(1.0 for term in topic_terms if term in words)
        return score

    best_sentence = max(sentences, key=sentence_score)
    selected_sentence = best_sentence
    
    if style == "gaming":
        gaming_terms = ["rage", "marah", "emosi", "gila", "mati", "ampun", "bacot", "tolol", "bocil", "stress", "stres", "goblok", "babi", "anjing", "bangsat", "war", "perang", "lawan", "serang", "bantai", "rata", "keroyok", "gank", "clutch", "sendiri", "menang", "epic", "savage", "maniac", "montage", "1v", "solo", "lucu", "kocak", "ngakak", "bug", "glitch", "troll"]
        for sentence in sentences:
            if any(t in sentence.lower() for t in gaming_terms):
                selected_sentence = sentence
                break
    else:
        key_terms = ["lucu", "komedi", "humor", "kocak", "ngakak", "uang", "nilai", "passion", "perjalanan", "magnum opus", "masterpiece", "bangga", "bahagia", "senang"]
        for sentence in sentences:
            if any(t in sentence.lower() for t in key_terms):
                selected_sentence = sentence
                break

    return compact_hook_text(selected_sentence, max_words=max_words)


def _refine_hook(raw_hook: str, source_text: str, max_words: int, style: str = "serius-motivasi") -> str:
    """Keep hooks concise and avoid plain transcript copies."""
    candidate = compact_hook_text(raw_hook, max_words=max_words)
    if not candidate:
        return _contextual_fallback_hook(source_text, max_words, style)

    source_prefix = compact_hook_text(source_text, max_words=max_words)
    if candidate.lower() == source_prefix.lower():
        return _contextual_fallback_hook(source_text, max_words, style)

    # Ensure generated hook still reflects source transcript context.
    overlap_ratio = _keyword_overlap_ratio(candidate, source_text)
    if overlap_ratio < 0.35:
        return _contextual_fallback_hook(source_text, max_words, style)

    source_lower = source_text.lower()
    candidate_lower = candidate.lower()

    if style == "gaming":
        gaming_terms = ["rage", "marah", "anjing", "bangsat", "goblok", "babi", "war", "bantai", "rata", "clutch", "epic"]
        if any(term in source_lower for term in gaming_terms) and not any(term in candidate_lower for term in gaming_terms):
            extracted = _contextual_fallback_hook(source_text, max_words, style)
            if extracted: return extracted
    else:
        key_terms = ["lucu", "komedi", "humor", "kocak", "ngakak", "uang", "nilai", "passion", "perjalanan", "magnum opus", "masterpiece"]
        if any(term in source_lower for term in key_terms) and not any(term in candidate_lower for term in key_terms):
            extracted = _contextual_fallback_hook(source_text, max_words, style)
            if extracted: return extracted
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
    gaming_terms = ["war", "rage", "goblok", "babi", "anjing", "bangsat", "bantai", "rata", "clutch", "sendiri", "epic", "mati", "ampun", "bacot", "tolol", "savage", "maniac"]
    
    text_lower = text.lower()
    score = 0.0
    
    # Count hook keywords
    keyword_count = sum(1 for hook in hooks if hook in text_lower)
    score += keyword_count * 2.0

    gaming_count = sum(1 for term in gaming_terms if term in text_lower)
    score += gaming_count * 1.5
    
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

    # Strong comedy boost for podcast moments that are likely to be funny.
    comedy_signal = _comedy_signal_score(text)
    score += comedy_signal * 0.9
    if COMEDY_FOCUS and comedy_signal < 1.8:
        score -= 1.2
    
    return score


def score_moment(text: str) -> float:
    """
    Score a moment for short-form appeal using Ollama.
    Falls back to heuristic scoring if the model is unavailable.
    """
    prompt = (
        "Kamu menilai seberapa layak sebuah potongan transcript jadi short video podcast. "
        "Beri skor numerik 0 sampai 10 saja (boleh desimal), tanpa kata lain.\n\n"
        "FOKUS UTAMA: moment lucu/komedi/ngakak. "
        "Prioritaskan punchline, banter spontan, roasting, reaksi kocak, dan momen yang bikin penonton ketawa cepat. "
        "Jika tidak ada unsur lucu yang kuat, turunkan skor.\n\n"
        "Kriteria tambahan: hook kuat di awal, emosi, storytelling ringkas, dan relevansi.\n\n"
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
            comedy_bonus = min(3.5, _comedy_signal_score(combined_text) * 0.55)

            candidates.append({
                "start": first_segment["start"],
                "end": segment["end"],
                "text": combined_text,
                "duration": duration,
                "segment_count": segment_count,
                "score": avg_segment_score + duration_bonus + continuity_bonus + comedy_bonus,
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

    prioritized_candidates = refined_candidates
    if COMEDY_FOCUS:
        comedy_first = [m for m in refined_candidates if _is_comedy_moment(m["text"])]
        non_comedy = [m for m in refined_candidates if not _is_comedy_moment(m["text"])]
        prioritized_candidates = comedy_first + non_comedy

    selected_moments = []
    for moment in prioritized_candidates:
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
    parser = argparse.ArgumentParser(
        description="Analyze a transcript and find the top short-form moments."
    )
    parser.add_argument(
        "transcript_file",
        nargs="?",
        default="temp_transcript.txt",
        help="Path to the transcript file to analyze.",
    )
    parser.add_argument(
        "--top-n",
        type=int,
        default=TOP_N_MOMENTS,
        help="Number of top moments to extract.",
    )

    args = parser.parse_args()

    # Default to temp_transcript.txt if it exists, otherwise use the sample file
    transcript_file = args.transcript_file
    if not Path(transcript_file).exists():
        transcript_file = r"downloads\audio\Kalau Lo Lagi BURNOUT, Coba Dengerin Ini! [xEah8NzNrGQ].transcript.txt"

    top_n_moments = args.top_n if args.top_n > 0 else TOP_N_MOMENTS
    
    try:
        if not Path(transcript_file).exists():
            print(f"❌ Error: Transcript file not found: {transcript_file}")
            print(f"\n📌 Please provide a valid transcript file:")
            print(f"   python analyze_shorts.py <transcript_file> [--top-n N]")
            sys.exit(1)
        
        print("📖 Reading transcript...")
        segments = extract_segments(transcript_file)
        print(f"✓ Found {len(segments)} segments")
        
        print("🔍 Analyzing moments...")
        best_moments = find_best_moments(segments, top_n=top_n_moments)
        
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
