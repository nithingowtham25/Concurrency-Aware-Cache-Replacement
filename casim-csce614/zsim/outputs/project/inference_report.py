#!/usr/bin/env python3
import os
import re
import csv
import argparse
from statistics import mean

def parse_int(text: str) -> int:
    s = text.strip().replace(",", "")
    try:
        return int(s)
    except:
        s = re.sub(r"[^\d\.\-+eE]", "", s)
        try:
            return int(float(s))
        except:
            return 0

def read_lines(path):
    with open(path, "r", errors="ignore") as f:
        return f.readlines()

def core_families_in_file(lines):
    fams = []
    for ln in lines:
        m = re.match(r"^\s*([A-Za-z0-9_]+)\s*:\s*#\s*Core stats", ln)
        if m:
            fams.append(m.group(1))
    if not fams:
        for ln in lines:
            m = re.match(r"^\s*([A-Za-z0-9_]+)\s*:\s*.*Core stats", ln)
            if m:
                fams.append(m.group(1))
    seen, out = set(), []
    for x in fams:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out

def detect_suite(lines, benchname):
    name = benchname.lower()
    parsec_names = ["blackscholes","bodytrack","canneal","fluidanimate","streamcluster","swaptions","x264"]
    if any(p in name for p in parsec_names) or "_8c_" in name or name.endswith("_8c") or "8c" in name:
        return "PARSEC"
    fams = core_families_in_file(lines) or ["westmere"]
    for fam in fams:
        pat = rf"^\s*{re.escape(fam)}-[1-7]\s*:\s*(?:#\s*Core stats)?\s*$"
        if any(re.match(pat, ln) for ln in lines):
            return "PARSEC"
    return "SPEC"

# ---------------- SPEC ----------------

def parse_spec_zsim(path, debug=False):
    lines = read_lines(path)
    families = core_families_in_file(lines) or ["westmere"]
    fam = families[0]

    in_core0 = False
    cycles = ccycles = instrs = 0
    core_hdr = re.compile(rf"^\s*{re.escape(fam)}-0\s*:\s*(?:#\s*Core stats)?\s*$")
    next_core_hdr = re.compile(rf"^\s*{re.escape(fam)}-\d+\s*:\s*(?:#\s*Core stats)?\s*$")

    for ln in lines:
        if core_hdr.match(ln):
            in_core0 = True
            continue
        if in_core0 and next_core_hdr.match(ln):
            break
        if in_core0:
            m = re.match(r"^\s*(cycles|cCycles|instrs|insns|instructions)\s*[:=]\s*([-\d.eE,]+)", ln, re.IGNORECASE)
            if m:
                k = m.group(1).lower()
                v = parse_int(m.group(2))
                if k == "cycles":
                    cycles = v
                elif k == "ccycles":
                    ccycles = v
                else:
                    instrs = v

    in_l3 = False
    mgets = mgetxim = mgetxsm = 0
    l3_hdr = re.compile(r"^\s*l3-0\s*:\s*(?:#.*)?$", re.IGNORECASE)
    for ln in lines:
        if l3_hdr.match(ln):
            in_l3 = True
            continue
        if in_l3:
            m = re.match(r"^\s*(mGETS|mGETXIM|mGETXSM)\s*[:=]\s*([-\d.eE,]+)", ln, re.IGNORECASE)
            if m:
                fld = m.group(1).lower()
                v = parse_int(m.group(2))
                if fld == "mgets":
                    mgets = v
                elif fld == "mgetxim":
                    mgetxim = v
                elif fld == "mgetxsm":
                    mgetxsm = v

    total_cycles = cycles + ccycles
    total_misses = mgets + mgetxim + mgetxsm
    ipc = instrs / total_cycles if total_cycles > 0 else 0.0
    mpki = (total_misses / instrs * 1000.0) if instrs > 0 else 0.0

    if debug:
        print(f"[SPEC] {path}")
        print(f"  family={fam}")
        print(f"  core0 cycles={cycles} cCycles={ccycles} instrs={instrs}")
        print(f"  L3-0 mGETS={mgets} mGETXIM={mgetxim} mGETXSM={mgetxsm}")
        print(f"  -> total_cycles={total_cycles} IPC={ipc:.6f} total_misses={total_misses} MPKI={mpki:.6f}")

    return {
        "total_cycles": int(total_cycles),
        "IPC": float(ipc),
        "total_misses": int(total_misses),
        "MPKI": float(mpki),
        "total_instructions": int(instrs),
        "cores_averaged": 1,
    }

# ---------------- PARSEC ----------------

def parse_parsec_zsim(path, debug=False):
    lines = read_lines(path)
    families = core_families_in_file(lines) or ["westmere"]
    fam = families[0]

    core_data = {}   # cid -> {cycles, cCycles, instrs}
    bank_data = {}   # bank -> {mgets, mgetxim, mgetxsm}

    current_core = None
    current_bank = None
    core_hdr_pat = re.compile(rf"^\s*{re.escape(fam)}-(\d+)\s*:\s*(?:#\s*Core stats)?\s*$")
    bank_hdr_pat = re.compile(r"^\s*l3-0b(\d+)\s*:\s*(?:#.*)?$", re.IGNORECASE)

    for ln in lines:
        mc = core_hdr_pat.match(ln)
        if mc:
            current_core = int(mc.group(1))
            core_data.setdefault(current_core, {"cycles": 0, "cCycles": 0, "instrs": 0})
            current_bank = None
            continue

        if current_core is not None:
            m = re.match(r"^\s*(cycles|cCycles|instrs|insns|instructions)\s*[:=]\s*([-\d.eE,]+)", ln, re.IGNORECASE)
            if m:
                k = m.group(1).lower()
                v = parse_int(m.group(2))
                if k == "cycles":
                    core_data[current_core]["cycles"] = v
                elif k == "ccycles":
                    core_data[current_core]["cCycles"] = v
                else:
                    core_data[current_core]["instrs"] = v
                continue

        mb = bank_hdr_pat.match(ln)
        if mb:
            current_bank = int(mb.group(1))
            bank_data.setdefault(current_bank, {"mgets": 0, "mgetxim": 0, "mgetxsm": 0})
            current_core = None
            continue

        if current_bank is not None:
            m = re.match(r"^\s*(mGETS|mGETXIM|mGETXSM)\s*[:=]\s*([-\d.eE,]+)", ln, re.IGNORECASE)
            if m:
                fld = m.group(1).lower()  # store as lowercase
                v = parse_int(m.group(2))
                bank_data[current_bank][fld] = v
                continue

    if debug:
        print(f"[PARSEC] {path}")
        print(f"  family={fam} cores_seen={sorted(core_data.keys())} banks_seen={sorted(bank_data.keys())}")

    if not core_data:
        if debug:
            print(f"  -> No cores parsed.")
        return {
            "total_cycles": 0, "IPC": 0.0,
            "total_misses": 0, "MPKI": 0.0,
            "total_instructions": 0, "cores_averaged": 0
        }

    total_misses_all_banks = sum(d["mgets"] + d["mgetxim"] + d["mgetxsm"] for d in bank_data.values())
    ncores = len(core_data)
    per_core = []

    for cid in sorted(core_data.keys()):
        st = core_data[cid]
        tot_cycles = st["cycles"] + st["cCycles"]
        instrs = st["instrs"]
        ipc = (instrs / tot_cycles) if tot_cycles > 0 else 0.0

        if cid in bank_data:
            b = bank_data[cid]
            misses = b["mgets"] + b["mgetxim"] + b["mgetxsm"]
        else:
            misses = total_misses_all_banks / ncores if ncores > 0 else 0

        mpki = (misses / instrs * 1000.0) if instrs > 0 else 0.0

        per_core.append({
            "cid": cid,
            "total_cycles": tot_cycles,
            "instrs": instrs,
            "IPC": ipc,
            "misses": misses,
            "MPKI": mpki
        })

        if debug:
            print(f"  core{cid}: cycles={tot_cycles} instrs={instrs} IPC={ipc:.6f} "
                  f"L3miss={int(misses)} MPKI={mpki:.6f}")

    avg_cycles = mean(r["total_cycles"] for r in per_core)
    avg_ipc    = mean(r["IPC"] for r in per_core)
    avg_misses = mean(r["misses"] for r in per_core)
    avg_mpki   = mean(r["MPKI"] for r in per_core)
    sum_instrs = sum(r["instrs"] for r in per_core)

    if debug:
        print(f"  -> AVG cycles={avg_cycles:.2f} IPC={avg_ipc:.6f} "
              f"L3miss={avg_misses:.2f} MPKI={avg_mpki:.6f} (cores={ncores})")

    return {
        "total_cycles": int(avg_cycles),
        "IPC": float(avg_ipc),
        "total_misses": int(round(avg_misses)),
        "MPKI": float(avg_mpki),
        "total_instructions": int(sum_instrs),
        "cores_averaged": ncores
    }

def main():
    ap = argparse.ArgumentParser(description="Compute cycles, IPC, per-core L3 misses/MPKI and average them.")
    ap.add_argument("root", help="Directory containing LFU, LRU, SRRIP subfolders (e.g., .)")
    ap.add_argument("-o", "--output", default="results.csv", help="Output CSV path (default: results.csv)")
    ap.add_argument("--debug", action="store_true", help="Print debug info while parsing")
    ap.add_argument("--force-suite", choices=["SPEC","PARSEC"], help="Override suite detection")
    args = ap.parse_args()

    rows = []
    for policy in ["LFU","LRU","SRRIP","CARE"]:
        policy_dir = os.path.join(args.root, policy)
        if not os.path.isdir(policy_dir):
            if args.debug:
                print(f"[WARN] Missing policy dir: {policy_dir}")
            continue

        for bench in sorted(os.listdir(policy_dir)):
            zsim_path = os.path.join(policy_dir, bench, "zsim.out")
            if not os.path.isfile(zsim_path):
                if args.debug:
                    print(f"[SKIP] No zsim.out at {policy}/{bench}")
                continue

            try:
                lines = read_lines(zsim_path)
            except Exception as e:
                if args.debug:
                    print(f"[ERR] Cannot read {zsim_path}: {e}")
                continue

            suite = args.force_suite or detect_suite(lines, bench)

            if suite == "SPEC":
                stats = parse_spec_zsim(zsim_path, debug=args.debug)
            else:
                stats = parse_parsec_zsim(zsim_path, debug=args.debug)

            rows.append({
                "policy": policy,
                "suite": suite,
                "benchmark": bench,
                "total_cycles": stats["total_cycles"],
                "IPC": f"{stats['IPC']:.6f}",
                "avg_L3_misses_per_core": stats["total_misses"],
                "avg_MPKI_per_core": f"{stats['MPKI']:.6f}",
                "total_instructions": stats["total_instructions"],
                "cores_averaged": stats["cores_averaged"],
            })

    if not rows:
        print("[WARN] No rows produced. Check your folder structure and zsim.out files.")
        return

    os.makedirs(os.path.dirname(os.path.abspath(args.output)) or ".", exist_ok=True)
    with open(args.output, "w", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(f"[OK] wrote {len(rows)} rows → {args.output}")

if __name__ == "__main__":
    main()
