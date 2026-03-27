#!/usr/bin/env python3
"""
Combined workflow: Transcribe audio/video -> Analyze shorts moments.
Run transcription and automatically analyze for best short-form moments.
"""

import sys
from pathlib import Path
from transcribe import setup_whisper, transcribe
from analyze_shorts import extract_segments, find_best_moments, print_results, TOP_N_MOMENTS


def transcribe_and_analyze(media_file: str, output_transcript: str = None):
    """
    Complete workflow: transcribe media file then analyze for shorts.
    
    Args:
        media_file: Path to audio or video file
        output_transcript: Optional custom transcript output path
    """
    print("\n" + "="*80)
    print("🎬 TRANSCRIBE & ANALYZE SHORTS WORKFLOW")
    print("="*80)
    
    # Step 1: Transcribe
    print("\n[STEP 1/2] 🎤 TRANSCRIBING...")
    print("-" * 80)
    model = setup_whisper()
    # Always save to transcribe folder
    if not output_transcript:
        Path("transcribe").mkdir(exist_ok=True)
        output_transcript = "transcribe/temp_transcript.txt"
    transcript_text = transcribe(model, media_file, output_file=output_transcript)
    
    if not transcript_text:
        print("❌ Transcription failed or no speech detected")
        return
    
    # Get transcript file path
    transcript_file = output_transcript  # output_transcript is now guaranteed to be set
    
    # Step 2: Analyze shorts
    print("\n[STEP 2/2] 🔍 ANALYZING SHORTS...")
    print("-" * 80)
    try:
        segments = extract_segments(transcript_file)
        print(f"✓ Found {len(segments)} segments")
        
        best_moments = find_best_moments(segments, top_n=TOP_N_MOMENTS)
        print_results(best_moments)
        
        # Save results
        output_shorts = "transcribe/temp_short.txt"
        Path(output_shorts).parent.mkdir(exist_ok=True)
        with open(output_shorts, "w", encoding="utf-8") as f:
            f.write(f"TOP {TOP_N_MOMENTS} MOMENTS UNTUK SHORT-FORM VIDEO\n")
            f.write("="*80 + "\n\n")
            for i, moment in enumerate(best_moments, 1):
                f.write(f"MOMENT {i}\n")
                f.write(f"Time: {moment.start_time} → {moment.end_time} ({moment.duration_sec:.1f}s)\n")
                f.write(f"Hook: {moment.highlight}\n")
                f.write(f"Text: {moment.text}\n")
                f.write(f"FFmpeg: ffmpeg -i input.mp4 -ss {moment.start_time} -to {moment.end_time} -c copy clip_{i}.mp4\n")
                f.write("\n" + "-"*80 + "\n\n")
        
        print(f"\n✅ WORKFLOW COMPLETE!")
        print(f"   📝 Transcript: {transcript_file}")
        print(f"   🎬 Shorts analysis: {output_shorts}")
        
    except Exception as e:
        print(f"❌ Analysis error: {e}")
        raise


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("\n📌 Usage:")
        print("   python transcribe_and_analyze.py <media_file> [output_transcript]")
        print("\n   Examples:")
        print("   python transcribe_and_analyze.py audio.mp3")
        print("   python transcribe_and_analyze.py video.mp4")
        print("   python transcribe_and_analyze.py audio.mp3 my_transcript.txt")
        sys.exit(1)
    
    media_file = sys.argv[1]
    output_transcript = sys.argv[2] if len(sys.argv) > 2 else None
    
    transcribe_and_analyze(media_file, output_transcript)
