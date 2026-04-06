#!/usr/bin/env python3
"""
Faster-Whisper on CPU - Local Transcription Script
Runs transcription locally using CPU inference
"""

from pathlib import Path
import sys
from builtins import print as _builtin_print
from faster_whisper import BatchedInferencePipeline, WhisperModel

FORCED_LANGUAGE = "id"


def print(*args, **kwargs):
    """Print safely on consoles with limited encodings (e.g. cp1252)."""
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


def format_timecode(seconds: float) -> str:
    """Convert seconds to HH:MM:SS.mmm timecode for video editing."""
    total_ms = int(round(seconds * 1000))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"

def setup_whisper(model_size="medium"):
    """Initialize Faster-Whisper model for CPU"""
    print("🚀 Initializing Faster-Whisper on CPU...")
    
    # Set device to CPU
    device = "cuda"
    compute_type = "float16"  # Use float16 for better performance on newer GPUs
    
    try:
        base_model = WhisperModel(
            model_size,
            device=device,
            compute_type=compute_type,
            download_root=str(Path.home() / ".cache" / "faster-whisper")
        )
        # Batched pipeline processes audio in chunks and avoids huge full-file FFT allocations.
        model = BatchedInferencePipeline(model=base_model)
        print(f"✅ Model loaded successfully!")
        print(f"   Device: {device}")
        print(f"   Model: {model_size}")
        print(f"   Compute type: {compute_type}")
        return model
    except Exception as e:
        print(f"❌ Error loading model: {e}")
        raise

def transcribe(model, audio_file: str, output_file: str = None):
    """Transcribe audio file"""
    if not Path(audio_file).exists():
        print(f"❌ File not found: {audio_file}")
        return None
    
    print(f"\n📝 Transcribing: {audio_file}")
    print(f"🌐 Forced language: {FORCED_LANGUAGE}")
    
    try:
        def is_memory_error(err: Exception) -> bool:
            msg = str(err).lower()
            return "arraymemoryerror" in msg or "unable to allocate" in msg or isinstance(err, MemoryError)

        def run_transcription(use_vad: bool):
            return model.transcribe(
                audio_file,
                language=FORCED_LANGUAGE,
                beam_size=3,
                best_of=3,
                temperature=0.0,
                patience=1.0,
                vad_filter=use_vad,
                vad_parameters=dict(min_silence_duration_ms=500),
                word_timestamps=True,
                chunk_length=30,
                batch_size=4
            )

        try:
            segments, info = run_transcription(use_vad=True)
        except Exception as e:
            if not is_memory_error(e):
                raise
            print("⚠️ Memory pressure detected with VAD pass. Retrying in low-memory mode...")
            segments, info = model.transcribe(
                audio_file,
                language=FORCED_LANGUAGE,
                beam_size=1,
                best_of=1,
                temperature=0.0,
                patience=1.0,
                vad_filter=False,
                word_timestamps=True,
                chunk_length=15,
                batch_size=1
            )

        print(f"   Language: {info.language}")
        print(f"   Duration: {info.duration:.2f}s")
        print("\n--- Transcription ---")

        result = []
        transcript_lines = []
        word_timestamp_lines = []

        if output_file is None:
            input_path = Path(audio_file)
            output_file = str(input_path.with_suffix(".transcript.txt"))

        for segment in segments:
            text = segment.text.strip()
            if text:
                result.append(text)
                start_tc = format_timecode(segment.start)
                end_tc = format_timecode(segment.end)
                line = f"[{start_tc} -> {end_tc}] {text}"
                cut_hint = f"ffmpeg -i input.mp4 -ss {start_tc} -to {end_tc} -c copy clip.mp4"
                transcript_lines.append(line)
                transcript_lines.append(f"Cut hint: {cut_hint}")
                print(line)
                print(f"   Cut hint: {cut_hint}")

                # Use model-provided word timestamps for precise caption chunk timing.
                for word in segment.words or []:
                    token = (word.word or "").strip()
                    if not token:
                        continue
                    ws = format_timecode(word.start)
                    we = format_timecode(word.end)
                    word_timestamp_lines.append(f"[{ws} -> {we}] {token}")

        # Some files can be over-filtered by VAD. Retry once without it.
        if not result:
            print("⚠️ No speech segments found with VAD filter. Retrying without VAD...")
            segments, _ = run_transcription(use_vad=False)
            for segment in segments:
                text = segment.text.strip()
                if text:
                    result.append(text)
                    start_tc = format_timecode(segment.start)
                    end_tc = format_timecode(segment.end)
                    line = f"[{start_tc} -> {end_tc}] {text}"
                    cut_hint = f"ffmpeg -i input.mp4 -ss {start_tc} -to {end_tc} -c copy clip.mp4"
                    transcript_lines.append(line)
                    transcript_lines.append(f"Cut hint: {cut_hint}")
                    print(line)
                    print(f"   Cut hint: {cut_hint}")

                    for word in segment.words or []:
                        token = (word.word or "").strip()
                        if not token:
                            continue
                        ws = format_timecode(word.start)
                        we = format_timecode(word.end)
                        word_timestamp_lines.append(f"[{ws} -> {we}] {token}")

        if not result:
            print("⚠️ No transcribable speech detected in this file.")
            return ""

        full_text = " ".join(result)
        with open(output_file, "w", encoding="utf-8") as f:
            f.write("--- Timestamped Transcript ---\n")
            for line in transcript_lines:
                f.write(line + "\n")
            f.write("\n--- Word Timestamps ---\n")
            for line in word_timestamp_lines:
                f.write(line + "\n")
            f.write("\n--- Full Text ---\n")
            f.write(full_text + "\n")

        print(f"\n💾 Saved transcript to: {output_file}")
        return full_text
    
    except Exception as e:
        print(f"❌ Transcription error: {e}")
        raise

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Faster-Whisper Transcription Script")
    parser.add_argument("audio_file", help="Path to the output or input audio file")
    parser.add_argument("output_file", nargs="?", default=None, help="Path to the output transcript text file")
    parser.add_argument("--high", action="store_true", help="Use high precision (large-v3) model")
    
    args = parser.parse_args()
    
    # Load model once
    model = setup_whisper(model_size="large-v3" if args.high else "medium")
    
    # Run transcription
    transcribe(model, args.audio_file, output_file=args.output_file)
