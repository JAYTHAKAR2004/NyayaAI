import torch
import os
import subprocess

print("=== Python Environment ===")
print(f"Python: {torch.__version__}")

print("\n=== PyTorch Info ===")
print(f"PyTorch version: {torch.__version__}")
print(f"CUDA available: {torch.cuda.is_available()}")
print(f"CUDA version (torch): {torch.version.cuda}")
print(f"Device count: {torch.cuda.device_count()}")

if torch.cuda.is_available():
    print(f"Device name: {torch.cuda.get_device_name(0)}")
    print(f"Device capability: {torch.cuda.get_device_capability(0)}")
    print(f"Memory allocated: {torch.cuda.memory_allocated(0) / 1024**3:.2f} GB")
    print(f"Memory reserved: {torch.cuda.memory_reserved(0) / 1024**3:.2f} GB")
else:
    print("Device name: N/A")

print("\n=== CUDA Environment Variables ===")
cuda_vars = ['CUDA_HOME', 'CUDA_PATH', 'CUDA_VISIBLE_DEVICES', 'LD_LIBRARY_PATH', 'PATH']
for var in cuda_vars:
    print(f"{var}: {os.environ.get(var, 'NOT SET')}")

print("\n=== nvidia-smi ===")
try:
    result = subprocess.run(['nvidia-smi'], capture_output=True, text=True)
    print(result.stdout)
except Exception as e:
    print(f"Error running nvidia-smi: {e}")

print("\n=== CUDA Toolkit Check ===")
try:
    result = subprocess.run(['nvcc', '--version'], capture_output=True, text=True)
    print(result.stdout)
except Exception as e:
    print(f"nvcc not found: {e}")

print("\n=== cuDNN Check ===")
try:
    result = subprocess.run(['cat', '/usr/include/cudnn_version.h'], capture_output=True, text=True)
    for line in result.stdout.split('\n'):
        if 'CUDNN_MAJOR' in line or 'CUDNN_MINOR' in line or 'CUDNN_PATCHLEVEL' in line:
            print(line.strip())
except Exception as e:
    print(f"cuDNN header not found: {e}")

print("\n=== Pip Packages (torch, transformers, etc.) ===")
try:
    result = subprocess.run(['pip', 'list'], capture_output=True, text=True)
    for line in result.stdout.split('\n'):
        if any(pkg in line.lower() for pkg in ['torch', 'transformers', 'accelerate', 'bitsandbytes', 'cuda', 'cudnn']):
            print(line)
except Exception as e:
    print(f"Error: {e}")