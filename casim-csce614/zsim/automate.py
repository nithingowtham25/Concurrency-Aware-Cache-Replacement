#!/usr/bin/env python3
import subprocess
import time
import os
import sys

# ------------------------------
# CONFIG
# ------------------------------
BENCHMARKS = {
    "SPEC": [
        "bzip2", "gcc", "mcf", "hmmer", "sjeng",
        "libquantum", "xalan",
        "cactusADM", "namd", "soplex", "calculix", "lbm",
    ],
    "PARSEC": [
        "blackscholes", "bodytrack", "canneal",
        "fluidanimate", "streamcluster",
        "swaptions", "x264",
    ]
}

REPL_POLICY = "CARE"
RUNSCRIPT = "./projectrunscript"
LOG_DIR = "./logs"
CHECK_INTERVAL = 5   # seconds between checks
EXTRA_PATTERNS = []

# ------------------------------
# UTILITIES
# ------------------------------
def list_processes():
    """
    Returns list of tuples (pid:int, ppid:int, pgid:int, cmd:str, state:str).
    'state' is the process state (R,S,Z,...)
    """
    # Added 'pgrp' to the ps command to track Process Group IDs
    try:
        ps = subprocess.run(
            ["ps", "-eo", "pid,ppid,pgrp,stat,cmd"],
            stdout=subprocess.PIPE,
            universal_newlines=True,
            check=True
        )
    except subprocess.CalledProcessError as e:
        print(f"Error running ps: {e}")
        return []

    lines = ps.stdout.strip().splitlines()
    procs = []
    for line in lines[1:]:
        # Split into 4 specific parts + remainder for cmd
        parts = line.strip().split(None, 4)
        if len(parts) < 5:
            continue
        pid, ppid, pgrp, stat, cmd = parts
        try:
            procs.append((int(pid), int(ppid), int(pgrp), cmd, stat))
        except ValueError:
            continue
    return procs

def wait_until_quiescent(parent_pid, pgid, timeout=None):
    """
    Waits until no processes remain in the target Process Group (PGID).
    This avoids matching unrelated system processes (like /usr/bin/gcc).
    """
    start = time.time()
    while True:
        proc_list = list_processes()

        # Filter active PIDs strictly by Process Group ID
        # We ignore Zombie ('Z') processes as they are already dead
        active_pids = {
            p for p, pp, pg, cmd, s in proc_list
            if pg == pgid and 'Z' not in s
        }

        if not active_pids:
            return True

        if timeout and (time.time() - start) > timeout:
            return False

        # Improved logging: Show exactly what commands are keeping us waiting
        if len(active_pids) > 0:
            sample_cmds = []
            # Show the first 3 commands to help debug
            for p in list(active_pids)[:3]:
                for info in proc_list:
                    if info[0] == p:
                        # Show PID and first 40 chars of command
                        sample_cmds.append(f"[{p}] {info[3][:40]}...") 
                        break
            
            print(f"   waiting: {len(active_pids)} active PIDs in PGID {pgid}. "
                  f"Examples: {', '.join(sample_cmds)}")
        
        time.sleep(CHECK_INTERVAL)

def run_benchmark(suite, benchmark):
    log_file = os.path.join(LOG_DIR, f"{suite}{benchmark}{REPL_POLICY}.log")
    print(f"\n🚀 Starting {suite} {benchmark} [{REPL_POLICY}]  -> log: {log_file}")

    with open(log_file, "w", encoding="utf-8") as log:
        # start_new_session=True creates a new process group
        # This ensures all children (benchmark, wrappers) share the same PGID
        try:
            proc = subprocess.Popen(
                [RUNSCRIPT, suite, benchmark, REPL_POLICY],
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True  
            )
        except FileNotFoundError:
            print(f"❌ Error: Runscript '{RUNSCRIPT}' not found.")
            return

        # Capture the Process Group ID (same as PID of the new process leader)
        try:
            pgid = os.getpgid(proc.pid)
        except ProcessLookupError:
            print(f"   ⚠ Process exited immediately.")
            return

        print(f"   launched parent pid={proc.pid} in pgid={pgid}")

        # Pass PGID to the waiter instead of relying on string matching
        ok = wait_until_quiescent(proc.pid, pgid)

        try:
            proc.wait(timeout=1)
        except Exception:
            pass

        if ok:
            print(f"✅ Completed {suite} {benchmark} [{REPL_POLICY}]")
        else:
            print(f"⚠ Timeout waiting for {suite} {benchmark} [{REPL_POLICY}]")

def main():
    os.makedirs(LOG_DIR, exist_ok=True)
    print(f"🏁 Running benchmarks sequentially with policy [{REPL_POLICY}]")
    
    for suite, benchmarks in BENCHMARKS.items():
        for benchmark in benchmarks:
            run_benchmark(suite, benchmark)
            
    print("🎯 All scheduled benchmarks finished (or attempted).")

if __name__ == "__main__":
    main()
