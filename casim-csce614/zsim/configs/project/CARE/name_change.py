import os
import re

def update_configs():
    # Get current directory
    cwd = os.getcwd()
    script_name = os.path.basename(__file__)
    modified_count = 0
    
    print(f"Scanning directory: {cwd}...")

    for filename in os.listdir(cwd):
        file_path = os.path.join(cwd, filename)

        # Skip directories and this script file
        if os.path.isdir(file_path) or filename == script_name:
            continue

        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Save original content to check if changes happen later
            original_content = content

            # --- CHANGE 1: Replacement Policy ---
            # Finds 'type = "LFU"' with any spacing and changes to CARE
            content = re.sub(r'type\s*=\s*"LFU"', 'type = "CARE"', content)

            # --- CHANGE 2: Output Directory ---
            # Replaces "/hw4/LFU" with "/pro/CARE"
            content = content.replace("/project/LFU", "/project/CARE")
            
            # Only write to file if something actually changed
            if content != original_content:
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(content)
                
                print(f"[UPDATED] {filename}")
                modified_count += 1

        except UnicodeDecodeError:
            print(f"[SKIP] {filename} (Not a text file)")
        except Exception as e:
            print(f"[ERROR] {filename}: {e}")

    print("-" * 30)
    print(f"Processing complete. Modified {modified_count} files.")

if __name__ == "__main__":
    update_configs()
