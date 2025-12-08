import os
import matplotlib.pyplot as plt
import numpy as np
import re

# ================= CONFIGURATION =================
DATA_DIR = "processed_data"
TECHNIQUES = ['CARE', 'LFU', 'LRU', 'SRRIP']  
IMG_OUTPUT_DIR = "results_graphs"
os.makedirs(IMG_OUTPUT_DIR, exist_ok=True)

SPEC_BENCHMARKS = [
    "bzip2", "cactusADM", "calculix", "gcc", "hmmer", "lbm", 
    "libquantum", "mcf", "namd", "sjeng", "soplex", "xalan"
]

PARSEC_BENCHMARKS = [
    "blackscholes", "bodytrack", "canneal", "fluidanimate", 
    "streamcluster", "swaptions", "x264"
]

# ================= DATA LOADING =================
def load_data(benchmarks_list):
    ipc_data = {tech: [] for tech in TECHNIQUES}
    mpki_data = {tech: [] for tech in TECHNIQUES}
    valid_benchmarks = []

    for bench in benchmarks_list:
        baseline_path = os.path.join(DATA_DIR, 'CARE', f"{bench}.txt")
        if not os.path.exists(baseline_path):
             care_dir = os.path.join(DATA_DIR, 'CARE')
             if os.path.exists(care_dir):
                 candidates = [f for f in os.listdir(care_dir) if bench in f]
                 if candidates:
                     baseline_path = os.path.join(care_dir, candidates[0])
                     bench = candidates[0].replace('.txt', '')

        temp_ipc = {}
        temp_mpki = {}
        
        for tech in TECHNIQUES:
            file_path = os.path.join(DATA_DIR, tech, f"{bench}.txt")
            if not os.path.exists(file_path):
                 tech_dir = os.path.join(DATA_DIR, tech)
                 if os.path.exists(tech_dir):
                     candidates = [f for f in os.listdir(tech_dir) if bench in f]
                     if candidates:
                         file_path = os.path.join(tech_dir, candidates[0])

            if os.path.exists(file_path):
                with open(file_path, 'r') as f:
                    content = f.read()
                    ipc_match = re.search(r'IPC:\s+([0-9.]+)', content)
                    mpki_match = re.search(r'MPKI:\s+([0-9.]+)', content)
                    
                    if ipc_match: temp_ipc[tech] = float(ipc_match.group(1))
                    else: temp_ipc[tech] = 0.0
                        
                    if mpki_match: temp_mpki[tech] = float(mpki_match.group(1))
                    else: temp_mpki[tech] = 0.0
            else:
                temp_ipc[tech] = 0.0
                temp_mpki[tech] = 0.0
        
        valid_benchmarks.append(bench)
        for tech in TECHNIQUES:
            ipc_data[tech].append(temp_ipc[tech])
            mpki_data[tech].append(temp_mpki[tech])
            
    return valid_benchmarks, ipc_data, mpki_data

# ================= PLOTTING FUNCTION =================
def plot_bar_chart(title, benchmarks, data, ylabel, filename):
    if not benchmarks:
        print(f"⚠️ No data found for {filename}, skipping.")
        return

    x = np.arange(len(benchmarks)) 
    width = 0.2
    
    # Increase figure width slightly to give room for the legend on the right
    fig, ax = plt.subplots(figsize=(18, 10)) 
    
    colors = {'CARE': '#1f4e79', 'LFU': '#ed7d31', 'LRU': '#548235', 'SRRIP': '#00b0f0'}
    
    num_techs = len(TECHNIQUES)
    start_pos = x - (width * (num_techs - 1) / 2)
    
    for i, tech in enumerate(TECHNIQUES):
        vals = data[tech]
        pos = start_pos + (i * width)
        color = colors.get(tech, None)
        ax.bar(pos, vals, width, label=tech, color=color)

    ax.set_ylabel(ylabel, fontsize=12, fontweight='bold')
    ax.set_title(title, fontsize=16, fontweight='bold', pad=25)
    ax.set_xticks([]) 
    ax.grid(axis='y', linestyle='--', alpha=0.5)

    # --- LEGEND ADJUSTMENT ---
    # bbox_to_anchor=(1.01, 1): Places legend just outside the top-right corner
    # loc='upper left': Anchors the top-left corner of the legend box to that point
    ax.legend(title="Policy", bbox_to_anchor=(1.005, 1), loc='upper left', borderaxespad=0.)

    # --- DATA TABLE ---
    cell_text = []
    for tech in TECHNIQUES:
        row_data = [f"{val:.6f}" for val in data[tech]]
        cell_text.append(row_data)

    the_table = plt.table(cellText=cell_text,
                          rowLabels=TECHNIQUES,
                          colLabels=benchmarks,
                          loc='bottom',
                          cellLoc='center')
    
    the_table.auto_set_font_size(False)
    the_table.set_fontsize(9)
    the_table.scale(1, 1.5) 

    # --- LAYOUT ADJUSTMENT ---
    # increased 'right' margin to 0.85 to make space for the external legend
    plt.subplots_adjust(left=0.08, bottom=0.25, right=0.90, top=0.92)

    save_path = os.path.join(IMG_OUTPUT_DIR, filename)
    plt.savefig(save_path, dpi=300)
    print(f"✅ Generated graph: {save_path}")
    plt.close()

# ================= MAIN =================
def main():
    print("--------------------------------------------------")
    print(f"Reading data from: ./{DATA_DIR}")
    print(f"Saving graphs to:  ./{IMG_OUTPUT_DIR}")
    print("--------------------------------------------------")

    spec_benches, spec_ipc, spec_mpki = load_data(SPEC_BENCHMARKS)
    plot_bar_chart("SPEC BENCHMARKS vs IPC", spec_benches, spec_ipc, "IPC", "SPEC_IPC_Comparison.png")
    plot_bar_chart("SPEC BENCHMARKS vs MPKI", spec_benches, spec_mpki, "MPKI", "SPEC_MPKI_Comparison.png")

    parsec_benches, parsec_ipc, parsec_mpki = load_data(PARSEC_BENCHMARKS)
    plot_bar_chart("PARSEC BENCHMARKS vs IPC", parsec_benches, parsec_ipc, "IPC", "PARSEC_IPC_Comparison.png")
    plot_bar_chart("PARSEC BENCHMARKS vs MPKI", parsec_benches, parsec_mpki, "MPKI", "PARSEC_MPKI_Comparison.png")

if __name__ == "__main__":
    main()
