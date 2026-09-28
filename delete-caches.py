import os
from pathlib import Path
from google import genai

clnt = genai.Client(
    vertexai=True,
    api_key=os.environ.get("GOOGLE_CLOUD_API_KEY"),
)

baseDir = Path("chat-completions")

cacheIds = list(baseDir.rglob(".cache.cfg"))

if not cacheIds:
    print("No .cache.cfg files found")
else:
    print(f"Found {len(cacheIds)} cache file(s). Cleaning up...\n")
    
    for idFile in cacheIds:
        cache_name = idFile.read_text(encoding="utf-8").strip()
        print(f"Processing {idFile} (Cache ID: {cache_name})...")
        
        try:
            clnt.caches.delete(name=cache_name)
            print(f"  -> [SERVER] Successfully deleted '{cache_name}'.")
        except Exception as e:
            print(f"  -> [SERVER] Could not delete (might be expired/already deleted): {e}") 
            
        try:
            idFile.unlink()
            print(f"  -> [LOCAL] Deleted file {idFile.name}.\n")
        except Exception as e:
            print(f"  -> [LOCAL] Could not delete local file: {e}\n")

    print("")
    print("Cleanup complete!")