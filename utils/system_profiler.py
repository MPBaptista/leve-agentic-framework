import json
import platform
import subprocess
import os

def get_total_ram():
    try:
        if platform.system() == "Darwin":  # macOS
            cmd = "sysctl -n hw.memsize"
            output = subprocess.check_output(cmd, shell=True).decode().strip()
            return int(output) // (1024 * 1024 * 1024)
        elif platform.system() == "Linux":
            with open('/proc/meminfo', 'r') as f:
                for line in f:
                    if "MemTotal" in line:
                        return int(line.split()[1]) // (1024 * 1024)
        return 0
    except Exception as e:
        return 0

def get_vram():
    # This is tricky and platform dependent.
    # For macOS (Apple Silicon), VRAM is unified memory.
    # For Linux (NVIDIA), we use nvidia-smi.
    try:
        if platform.system() == "Darwin":
            # On Apple Silicon, unified memory is used. 
            # We'll return total RAM as an approximation or handle it differently.
            return get_total_ram() 
        elif platform.system() == "Linux":
            cmd = "nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits"
            output = subprocess.check_output(cmd, shell=True).decode().strip()
            # Sum all GPUs
            vram_mb = sum(int(x) for x in output.split('\n'))
            return vram_mb // (1024 * 1024)
        return 0
    except Exception:
        return 0

def get_cpu_arch():
    return platform.machine()

def get_system_info():
    info = {
        "total_ram_gb": get_total_ram(),
        "vram_gb": get_vram(),
        "cpu_arch": get_cpu_arch(),
        "os": platform.system()
    }
    return info

if __name__ == "__main__":
    print(json.dumps(get_system_info()))
