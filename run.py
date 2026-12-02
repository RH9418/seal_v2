# run.py
import os
import uvicorn
from dotenv import load_dotenv

load_dotenv()

if __name__ == "__main__":
    client_id = os.getenv("CLIENT_ID", "shopbop")
    print("\n" + "=" * 75)
    print(f"🛰️  DEMAND ANALYSIS WORKSPACE EXPLORER STARTING (CLIENT: {client_id.upper()})")
    print("👉 Open http://localhost:8000 in your browser!")
    print("=" * 75 + "\n")
    uvicorn.run("engine.sidecar:app", host="127.0.0.1", port=8000, reload=False)
