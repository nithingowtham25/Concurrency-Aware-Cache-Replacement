import os

def replace_lru_with_lfu(folder_path):
    for root, _, files in os.walk(folder_path):
        for file in files:
            file_path = os.path.join(root, file)
            
            # Read and replace only if text file
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                
                if 'type = "LFU"' in content:
                    new_content = content.replace('LRU', 'SRRIP')
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write(new_content)
                    print(f"Updated: {file_path}")
            except Exception as e:
                print(f"Skipped {file_path}: {e}")

if __name__ == "__main__":
    folder = input("Enter the folder path: ").strip()
    replace_lru_with_lfu(folder)
