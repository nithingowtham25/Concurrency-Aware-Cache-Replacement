import os
import re


TECHNIQUES = ['CARE', 'LRU', 'LFU', 'SRRIP']

# Output directory for processed text files
OUTPUT_DIR = "processed_data"
os.makedirs(OUTPUT_DIR, exist_ok=True)

def parse_zsim_out(file_path):
    """Extract relevant data from zsim.out"""
    cycles = 0
    cCycles = 0
    instrs = 0
    mGETS = 0
    mGETXIM = 0
    mGETXSM = 0

    in_l3_section = False
    parsec_mode = False  # for summing across cores

    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()

            # Detect if it's a PARSEC simlarge benchmark (multiple L3 blocks)
            if "l3-0b" in line:
                parsec_mode = True
                in_l3_section = True
                continue
            elif line.startswith("l3:"):
                in_l3_section = True
                continue
            elif in_l3_section and not line:
                in_l3_section = False

            # Parse cycles, cCycles, instrs (top of file)
            if 'cycles:' in line and 'cCycles' not in line:
                m = re.search(r'cycles:\s+(\d+)', line)
                if m:
                    cycles += int(m.group(1))
            elif 'cCycles:' in line:
                m = re.search(r'cCycles:\s+(\d+)', line)
                if m:
                    cCycles += int(m.group(1))
            elif 'instrs:' in line:
                m = re.search(r'instrs:\s+(\d+)', line)
                if m:
                    instrs += int(m.group(1))

            # Parse L3 cache stats
            if in_l3_section:
                m = re.search(r'mGETS:\s+(\d+)', line)
                if m:
                    mGETS += int(m.group(1))
                m = re.search(r'mGETXIM:\s+(\d+)', line)
                if m:
                    mGETXIM += int(m.group(1))
                m = re.search(r'mGETXSM:\s+(\d+)', line)
                if m:
                    mGETXSM += int(m.group(1))

    total_cycles = cycles + cCycles
    total_misses = mGETS + mGETXIM + mGETXSM

    IPC = (instrs / total_cycles) if total_cycles else 0
    MPKI = ((total_misses / instrs) * 1000) if instrs else 0

    return {
        "cycles": cycles,
        "cCycles": cCycles,
        "total_cycles": total_cycles,
        "instrs": instrs,
        "mGETS": mGETS,
        "mGETXIM": mGETXIM,
        "mGETXSM": mGETXSM,
        "IPC": IPC,
        "MPKI": MPKI
    }

def process_all():
    print(f"Starting processing for techniques: {TECHNIQUES}")
    
    for tech in TECHNIQUES:
        tech_path = os.path.join(os.getcwd(), tech)
        
        # Check if the technique folder actually exists
        if not os.path.isdir(tech_path):
            print(f"⚠️  Skipping {tech}: Folder not found in {os.getcwd()}")
            continue

        # Create subfolder in processed_data for this technique
        out_folder = os.path.join(OUTPUT_DIR, tech)
        os.makedirs(out_folder, exist_ok=True)

        print(f"📂 Processing {tech}...")

        # Loop through benchmarks inside the technique folder
        for bench in os.listdir(tech_path):
            bench_path = os.path.join(tech_path, bench)
            
            # Skip non-directories (e.g. .DS_Store or random files)
            if not os.path.isdir(bench_path):
                continue
                
            zsim_path = os.path.join(bench_path, "zsim.out")

            if not os.path.isfile(zsim_path):
                # print(f"   Note: No zsim.out found in {bench}")
                continue

            # print(f"   -> Found {bench}")
            data = parse_zsim_out(zsim_path)

            # Write results clearly
            out_file = os.path.join(out_folder, f"{bench}.txt")
            with open(out_file, "w") as f:
                f.write(f"Benchmark: {bench}\n")
                f.write(f"Technique: {tech}\n\n")
                for k, v in data.items():
                    f.write(f"{k}: {v}\n")
                    
    print("\n✅ Processing Complete!")

if __name__ == "__main__":
    process_all()