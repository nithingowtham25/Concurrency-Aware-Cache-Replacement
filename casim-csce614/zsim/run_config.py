#!/usr/bin/env python3
import subprocess
import time
import os

# ------------------------------
# CONFIG
# ------------------------------
BENCHMARKS = {
    "SPEC": [
        "bzip2", "gcc", "mcf", "hmmer", 
        "sjeng", "libquantum", "xalancbmk", "cactusADM", 
        "namd", "soplex",  "calculix", "lbm",
    ],
    "PARSEC": [
        "blackscholes", "bodytrack", "canneal",
        "fluidanimate", "streamcluster",
        "swaptions", "x264",
    ]
}

REPL_POLICY = "SRRIP"
RUNSCRIPT = "./hw4runscript"
LOG_DIR = "./logs"
CHECK_INTERVAL = 30   # seconds between checks; lower = more responsive
EXTRA_PATTERNS = []

# ------------------------------
# UTILITIES
# ------------------------------
def list_processes():
    """
    Returns list of tuples (pid:int, ppid:int, cmd:str, state:str) for all processes.
    'state' is the process state (R,S,Z,...)
    """
    ps = subprocess.run(
        ["ps", "-eo", "pid,ppid,stat,cmd"],
        stdout=subprocess.PIPE,
        universal_newlines=True,
        check=True
    )
    lines = ps.stdout.strip().splitlines()
    procs = []
    for line in lines[1:]:
        parts = line.strip().split(None, 3)
        if len(parts) < 4:
            continue
        pid, ppid, stat, cmd = parts
        try:
            procs.append((int(pid), int(ppid), cmd, stat))
        except ValueError:
            continue
    return procs

def descendants_of(pid, proc_list):
    """Return set of all descendant PIDs of given PID."""
    ppid_map = {}
    for p, pp, _, _ in proc_list:
        ppid_map.setdefault(pp, []).append(p)

    descendants = set()
    stack = [pid]
    while stack:
        cur = stack.pop()
        children = ppid_map.get(cur, [])
        for c in children:
            if c not in descendants:
                descendants.add(c)
                stack.append(c)
    return descendants

def procs_matching_patterns(proc_list, patterns):
    """Return set of PIDs whose command contains any of the patterns."""
    matching = set()
    for pid, _, cmd, stat in proc_list:
        if 'Z' in stat:  # ignore zombie processes
            continue
        for pat in patterns:
            if pat and pat in cmd:
                matching.add(pid)
                break
    return matching

# ------------------------------
# RUNNER
# ------------------------------
os.makedirs(LOG_DIR, exist_ok=True)

def wait_until_quiescent(parent_pid, suite, benchmark, extra_patterns=None, timeout=None):
    if extra_patterns is None:
        extra_patterns = []
    patterns = [RUNSCRIPT, suite, benchmark] + extra_patterns

    start = time.time()
    while True:
        proc_list = list_processes()

        # Descendants
        desc = descendants_of(parent_pid, proc_list)

        # Matching processes
        matching = procs_matching_patterns(proc_list, patterns)

        # Combine, ignore zombies
        active_pids = {p for p in desc | matching if not any('Z' in s for pid_, _, _, s in proc_list if pid_ == p)}

        # Check parent separately
        parent_exists = any(p == parent_pid and 'Z' not in s for p, _, _, s in proc_list)
        if parent_exists:
            active_pids.add(parent_pid)

        if not active_pids:
            return True

        if timeout and (time.time() - start) > timeout:
            return False

        print(f"   waiting: {len(active_pids)} active PIDs (parent {parent_pid} present: {parent_exists}). "
              f"Checking again in {CHECK_INTERVAL}s...")
        time.sleep(CHECK_INTERVAL)

def run_benchmark(suite, benchmark):
    log_file = os.path.join(LOG_DIR, f"{suite}_{benchmark}_{REPL_POLICY}.log")
    print(f"\n🚀 Starting {suite} {benchmark} [{REPL_POLICY}]  -> log: {log_file}")

    with open(log_file, "w", encoding="utf-8") as log:
        proc = subprocess.Popen([RUNSCRIPT, suite, benchmark, REPL_POLICY],
                                stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        parent_pid = proc.pid
        print(f"   launched parent pid={parent_pid}")

        ok = wait_until_quiescent(parent_pid, suite, benchmark, EXTRA_PATTERNS)

        try:
            proc.wait(timeout=1)
        except Exception:
            pass

        if ok:
            print(f"✅ Completed {suite} {benchmark} [{REPL_POLICY}]")
        else:
            print(f"⚠️ Timeout waiting for {suite} {benchmark} [{REPL_POLICY}] (some processes still present)")

def main():
    print(f"🏁 Running benchmarks sequentially with policy [{REPL_POLICY}]")
    for suite, benchmarks in BENCHMARKS.items():
        for benchmark in benchmarks:
            run_benchmark(suite, benchmark)
    print("🎯 All scheduled benchmarks finished (or attempted).")

if __name__ == "__main__":
    main()
