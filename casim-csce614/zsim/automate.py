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

# NEW: multiple replacement policies
POLICIES = ["CARE", "LRU", "LFU", "SRRIP"]

RUNSCRIPT = "./projectrunscript"
LOG_DIR = "./logs"
CHECK_INTERVAL = 5
EXTRA_PATTERNS = []

# ------------------------------
# UTILITIES
# ------------------------------

def list_processes():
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
    start = time.time()
    while True:
        proc_list = list_processes()

        active_pids = {
            p for p, pp, pg, cmd, s in proc_list
            if pg == pgid and 'Z' not in s
        }

        if not active_pids:
            return True

        if timeout and (time.time() - start) > timeout:
            return False

        if len(active_pids) > 0:
            sample_cmds = []
            for p in list(active_pids)[:3]:
                for info in proc_list:
                    if info[0] == p:
                        sample_cmds.append(f"[{p}] {info[3][:40]}...")
                        break

            print(f"   waiting: {len(active_pids)} active PIDs in PGID {pgid}. "
                  f"Examples: {', '.join(sample_cmds)}")

        time.sleep(CHECK_INTERVAL)


def run_benchmark(suite, benchmark, policy):
    log_file = os.path.join(LOG_DIR, f"{suite}_{benchmark}_{policy}.log")
    print(f"\n🚀 Starting {suite} {benchmark} [{policy}] -> log: {log_file}")

    with open(log_file, "w", encoding="utf-8") as log:
        try:
            proc = subprocess.Popen(
                [RUNSCRIPT, suite, benchmark, policy],
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True
            )
        except FileNotFoundError:
            print(f"❌ Error: Runscript '{RUNSCRIPT}' not found.")
            return

        try:
            pgid = os.getpgid(proc.pid)
        except ProcessLookupError:
            print("   ⚠ Process exited immediately.")
            return

        print(f"   launched pid={proc.pid} in pgid={pgid}")

        ok = wait_until_quiescent(proc.pid, pgid)

        try:
            proc.wait(timeout=1)
        except Exception:
            pass

        if ok:
            print(f"✅ Completed {suite} {benchmark} [{policy}]")
        else:
            print(f"⚠ Timeout waiting for {suite} {benchmark} [{policy}]")


def main():
    os.makedirs(LOG_DIR, exist_ok=True)
    print(f"🏁 Running benchmarks for policies: {POLICIES}")

    for suite, benchmarks in BENCHMARKS.items():
        for benchmark in benchmarks:
            for policy in POLICIES:
                run_benchmark(suite, benchmark, policy)

    print("🎯 All benchmarks for all policies finished.")


if __name__ == "__main__":
    main()
