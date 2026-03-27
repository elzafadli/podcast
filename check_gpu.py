#!/usr/bin/env python3
"""
GPU and CUDA Configuration Check
Verify that faster-whisper can use your NVIDIA GPU
"""

import sys

def check_cuda():
    """Check CUDA availability and configuration"""
    print("=" * 60)
    print("CUDA & GPU Configuration Check")
    print("=" * 60)
    print()
    
    try:
        import torch
        print(f"✅ PyTorch installed: {torch.__version__}")
        print(f"   CUDA available: {torch.cuda.is_available()}")
        print(f"   CUDA version: {torch.version.cuda}")
        
        if torch.cuda.is_available():
            print(f"   GPU count: {torch.cuda.device_count()}")
            for i in range(torch.cuda.device_count()):
                print(f"   GPU {i}: {torch.cuda.get_device_name(i)}")
                props = torch.cuda.get_device_properties(i)
                print(f"      Memory: {props.total_memory / 1e9:.1f} GB")
        else:
            print("   ⚠️  CUDA not available! Check:")
            print("      1. NVIDIA drivers installed")
            print("      2. PyTorch installed with CUDA support")
            return False
    except ImportError:
        print("❌ PyTorch not installed")
        return False
    
    print()
    print("-" * 60)
    
    try:
        import faster_whisper
        print(f"✅ faster-whisper installed")
        
        from faster_whisper import WhisperModel
        print(f"✅ WhisperModel available")
        
        # Try to load tiny model to verify everything works
        print()
        print("Loading tiny model (test)...")
        model = WhisperModel(
            "tiny",
            device="cuda" if torch.cuda.is_available() else "cpu",
            compute_type="float16" if torch.cuda.is_available() else "default"
        )
        print("✅ Model loaded successfully!")
        return True
        
    except ImportError as e:
        print(f"❌ faster-whisper not installed: {e}")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def check_system():
    """Check system information"""
    print()
    print("-" * 60)
    print("System Information")
    print("-" * 60)
    
    try:
        import platform
        print(f"OS: {platform.system()} {platform.release()}")
        print(f"Python: {sys.version}")
        
        try:
            import numpy
            print(f"NumPy: {numpy.__version__}")
        except:
            pass
            
    except Exception as e:
        print(f"Error checking system: {e}")

if __name__ == "__main__":
    success = check_cuda()
    check_system()
    
    print()
    print("=" * 60)
    if success:
        print("✅ Everything looks good! Ready to use faster-whisper")
    else:
        print("❌ Setup issues detected. See above for details.")
    print("=" * 60)
    
    sys.exit(0 if success else 1)
