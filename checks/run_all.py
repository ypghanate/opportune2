"""Runs every offline check and prints one line each. Usage: python3 checks/run_all.py   (from anywhere)
These use a fake calendar, fake Claude and fake Tavily and a throwaway database: no real keys, no money, nothing real is touched."""
import os, subprocess, sys, time
os.environ.setdefault("PULSE_CACHE_S", "0")  # the checks look at the pulse straight after changing things

here = os.path.dirname(os.path.abspath(__file__))
# pg_check.py needs a real Postgres (DATABASE_URL) and the *_check5/fetch/sched files are older one-off scripts: run only the main ones
CHECKS = ["api", "billing", "planner", "plan", "search", "extract", "capacity", "reset", "import", "autopilot", "sched"]
bad = 0
for name in CHECKS:
    path = os.path.join(here, f"{name}_check.py")
    if not os.path.exists(path):
        print(f"  --    {name}: file not found"); continue
    t = time.time()
    p = subprocess.run([sys.executable, path], capture_output=True, text=True, timeout=300)
    ok = p.returncode == 0
    bad += not ok
    last = (p.stdout.strip().splitlines() or p.stderr.strip().splitlines() or [""])[-1][:110]
    print(f"  {'PASS' if ok else 'FAIL'}  {name:10} {time.time() - t:4.1f}s  {last}")
    if not ok:
        print("        " + "\n        ".join(p.stderr.strip().splitlines()[-6:]))
print("\nAll passed." if not bad else f"\n{bad} failed.")
sys.exit(1 if bad else 0)
