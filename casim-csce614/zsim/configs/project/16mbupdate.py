import os

# The list of folders containing the config files
target_folders = ['CARE', 'LFU', 'LRU', 'SRRIP']

def update_config_files():
    base_dir = os.getcwd()
    files_updated = 0
    
    for folder in target_folders:
        folder_path = os.path.join(base_dir, folder)
        
        if not os.path.exists(folder_path):
            print(f"Warning: Folder '{folder}' not found. Skipping.")
            continue
            
        for filename in os.listdir(folder_path):
            file_path = os.path.join(folder_path, filename)
            
            if os.path.isfile(file_path):
                try:
                    with open(file_path, 'r') as f:
                        content = f.read()
                    
                    original_content = content
                    
                    # --- SCENARIO 1: 8MB -> 16MB (Swap comments) ---
                    if 'size = 8388608;' in content and '//size = 16777216;' in content:
                        content = content.replace('size = 8388608;', '//size = 8388608;')
                        content = content.replace('//size = 16777216;', 'size = 16777216;')
                        
                    # --- SCENARIO 2: 2MB -> 16MB (Change value) ---
                    # If the file has 2MB active...
                    if 'size = 2097152;' in content:
                        # Sub-check: Does it arguably have a commented 16MB line already?
                        if '//size = 16777216;' in content:
                            # If yes, swap them like Scenario 1 to keep style
                            content = content.replace('size = 2097152;', '//size = 2097152;')
                            content = content.replace('//size = 16777216;', 'size = 16777216;')
                        else:
                            # If no, just replace the 2MB value with 16MB directly
                            content = content.replace('size = 2097152;', 'size = 16777216;')

                    # Write back only if changes were made
                    if content != original_content:
                        with open(file_path, 'w') as f:
                            f.write(content)
                        print(f"Updated: {os.path.join(folder, filename)}")
                        files_updated += 1
                        
                except Exception as e:
                    print(f"Error processing {filename}: {e}")

    print(f"\nProcessing complete. Total files updated: {files_updated}")

if __name__ == "__main__":
    update_config_files()
