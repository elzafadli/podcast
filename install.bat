@echo off
REM Faster-Whisper CUDA Setup Script for Windows

echo ============================================
echo Faster-Whisper CUDA Setup (Windows)
echo ============================================
echo.

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found. Please install Python 3.9+
    exit /b 1
)

echo [1/5] Creating virtual environment...
python -m venv venv
if errorlevel 1 (
    echo ERROR: Failed to create venv
    exit /b 1
)

echo [2/5] Activating virtual environment...
call venv\Scripts\activate.bat

echo [3/5] Upgrading pip...
python -m pip install --upgrade pip

echo [4/5] Installing PyTorch with CUDA 12.4 support...
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu124
if errorlevel 1 (
    echo ERROR: Failed to install PyTorch
    pause
    exit /b 1
)

echo [5/5] Installing Faster-Whisper and dependencies...
pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: Failed to install requirements
    exit /b 1
)

echo.
echo ============================================
echo ✅ Installation completed successfully!
echo ============================================
echo.
echo Next steps:
echo 1. Activate environment: venv\Scripts\activate
echo 2. Verify CUDA: python -c "import torch; print(torch.cuda.is_available())"
echo 3. Test transcription: python transcribe.py your_audio.mp3
echo.
pause
