import os
import json

def verify_framework_setup(base_dir):
    required_files = [
        "README.md",
        "setup.sh",
        "start-harness.command",
        "skills/orchestrator/SKILL.md",
        "skills/software-engineer/SKILL.md",
        "skills/test-engineer/SKILL.md",
        "skills/doc-architect/SKILL.md",
        "utils/system_profiler.py",
        "utils/model_matrix.json",
        "utils/manager.py"
    ]
    
    results = []
    for f in required_files:
        path = os.path.join(base_dir, f)
        exists = os.path.exists(path)
        results.append({"file": f, "status": "PASS" if exists else "FAIL"})
    
    return results

if __name__ == "__main__":
    import sys
    repo_dir = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
    print(f"Verifying framework in: {repo_dir}")
    report = verify_framework_setup(repo_dir)
    print(json.dumps(report, indent=2))
    
    if any(r["status"] == "FAIL" for r in report):
        sys.exit(1)
    else:
        print("Framework setup verification: PASS")
        sys.exit(0)
