import json
import subprocess
import os

def get_best_profile(profiler_path, matrix_path):
    try:
        # 1. Get system info
        result = subprocess.check_output(["python3", profiler_path], capture_output=True, text=True)
        system_info = json.loads(result.strip())

        # 2. Load matrix
        with open(matrix_path, 'r') as f:
            matrix = json.load(f)

        # 3. Find best profile
        # Sort profiles by requirement (descending) to find the highest that fits
        # Actually, let's just iterate and find the best one.
        
        best_profile = None
        
        # We want to find the 'largest' profile that the system can handle.
        # So we sort profiles by min_ram_gb descending.
        sorted_profiles = sorted(matrix['profiles'].items(), key=lambda x: x[1]['min_ram_gb'], reverse=True)

        for name, requirements in sorted_profiles:
            if (system_info['total_ram_gb'] >= requirements['min_ram_gb'] and 
                system_info['vram_gb'] >= requirements['min_vram_gb']):
                best_profile = {"name": name, "description": requirements['description']}
                break
        
        # Fallback to the smallest if none fit (or if system is very low end)
        if not best_profile:
            smallest_name = min(matrix['profiles'].keys(), key=lambda x: matrix['profiles'][x]['min_ram_gb'])
            best_profile = {"name": smallest_name, "description": matrix['profiles'][smallest_name]['description']}

        return best_profile

    except Exception as e:
        return {"error": str(e), "fallback": "small_efficient"}

if __name__ == "__main__":
    # For testing
    import sys
    p = sys.argv[1] if len(sys.argv) > 1 else "utils/system_profiler.py"
    m = sys.argv[2] if len(sys.argv) > 2 else "utils/model_matrix.json"
    print(json.dumps(get_best_profile(p, m)))
