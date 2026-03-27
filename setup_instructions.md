# Faster-Whisper CUDA Setup Guide

## System Info

- NVIDIA Driver: 595.79
- CUDA Version: 13.2
- Model: Medium (faster than base, more accurate than small)

## Prerequisites

- Python 3.9+ (3.11+ recommended)
- CUDA 13.2 (already installed)
- cuDNN (comes with CUDA)

## Installation Steps

### 1. Create Python Virtual Environment

```bash
# Create venv
python -m venv venv

# Activate venv
venv\Scripts\activate  # Windows
# or: source venv/bin/activate  # macOS/Linux
```

### 2. Upgrade pip

```bash
python -m pip install --upgrade pip
```

### 3. Install PyTorch with CUDA 11.8 support

```bash
# For CUDA 13.2, use cu118 wheels (they're compatible and well-tested)
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118
```

### 4. Install Faster-Whisper

```bash
pip install -r requirements.txt
```

Or install individually:

```bash
pip install faster-whisper>=1.0.0 ctranslate2>=4.0.0
```

## Verify Installation

### Check CUDA availability

```bash
python -c "import torch; print(f'CUDA Available: {torch.cuda.is_available()}'); print(f'CUDA Device: {torch.cuda.get_device_name(0) if torch.cuda.is_available() else \"None\"}')"
```

### Test transcription

```bash
# Download a sample audio file first, then:
python transcribe.py path/to/your/audio.mp3
```

## Model Information

| Model  | VRAM Needed | Accuracy | Speed (RTX 4090) |
| ------ | ----------- | -------- | ---------------- |
| tiny   | 1 GB        | Lower    | ~150x            |
| base   | 1 GB        | Medium   | ~73x             |
| small  | 2 GB        | Good     | ~35x             |
| medium | 5 GB        | Better   | ~12x             |
| large  | 10 GB       | Best     | ~6x              |

## Performance Tuning

### For RTX 4090 / RTX 4080 (24+ GB VRAM)

Use `compute_type="float16"` (default in script)

### For RTX 4070 / RTX 3090 Ti (20+ GB VRAM)

Switch to `compute_type="float32"` if running out of memory

### For older cards (< 8 GB)

Use smaller models: `tiny` or `base`

## Common Issues

### Issue: "CUDA out of memory"

- Reduce beam_size in transcribe() from 5 to 3
- Use smaller model (base instead of medium)
- Use `compute_type="float32"`

### Issue: "Module not found" errors

- Ensure venv is activated
- Run `pip install -r requirements.txt` again

### Issue: Slow processing

- Check GPU is being used: `torch.cuda.is_available()` should be True
- Ensure driver is up to date: You have 595.79 ✅

## Usage Examples

### Basic transcription

```python
python transcribe.py audio.mp3
```

### In Python code

```python
from faster_whisper import WhisperModel

model = WhisperModel("medium", device="cuda", compute_type="float16")
segments, info = model.transcribe("audio.mp3", language="en")

for segment in segments:
    print(f"[{segment.start:.2f}s] {segment.text}")
```

### Batch processing

```bash
for file in *.mp3; do
    python transcribe.py "$file" > "${file%.mp3}.txt"
done
```

## Resources

- Faster-Whisper: https://github.com/SYSTRAN/faster-whisper
- PyTorch CUDA: https://pytorch.org/get-started/locally/
- OpenAI Whisper: https://github.com/openai/whisper
