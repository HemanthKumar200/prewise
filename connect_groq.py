import os
import re
import tkinter as tk
from tkinter import ttk

import httpx
from dotenv import dotenv_values, set_key
from app.config import ROOT, Settings
from app.qualification import extract

def verify(key, notify):
    path = ROOT / ".env"
    configured = dotenv_values(path).get("GROQ_MODEL")
    with httpx.Client(timeout=20, trust_env=False) as client:
        response = client.get("https://api.groq.com/openai/v1/models",
                              headers={"Authorization": "Bearer " + key})
        response.raise_for_status()
        available = {m["id"] for m in response.json()["data"] if m.get("active", True)}
        choices = [configured, "openai/gpt-oss-20b", "llama-3.1-8b-instant",
                   "openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
        models = [m for m in dict.fromkeys(choices) if m in available]
        if not models:
            return "No compatible chat model found. Check your Groq project permissions."
        os.environ["GROQ_API_KEY"] = key
        for model in models[:3]:
            notify("Testing " + model + " with a synthetic example...")
            os.environ["GROQ_MODEL"] = model
            responses = []
            def request(*args, **kwargs):
                if responses:
                    raise httpx.RequestError("Single attempt per model")
                responses.append(client.post(*args, **kwargs))
                return responses[0]
            result = extract("I need a website.", Settings(provider="groq"),
                             request=request, sleep=lambda _: None)
            if not result.degraded:
                for name, value in (("GROQ_MODEL", model), ("GROQ_API_KEY", key), ("LLM_PROVIDER", "groq")):
                    set_key(str(path), name, value)
                print("Verified model:", model, flush=True)
                return None
            if responses and responses[0].status_code in (401, 429):
                responses[0].raise_for_status()
        return "No valid qualification response. Check model access or quota and retry."

def main():
    root = tk.Tk()
    root.title("LeadPilot | Groq auto-select")
    root.attributes("-topmost", True)
    box = ttk.Frame(root, padding=20)
    box.pack()
    ttk.Label(box, text="Connect Groq with automatic model selection", font=("Segoe UI", 12, "bold")).pack()
    ttk.Label(box, text="Paste a fresh key. Tests up to 3 models using a synthetic message.\nSaves only a working configuration in leadpilot-ai/.env.").pack(pady=10)
    entry = ttk.Entry(box, show="*", width=65)
    entry.pack()
    status = ttk.Label(box, text="Ready", wraplength=460)
    status.pack(pady=10)
    def notify(text):
        status.configure(text=text)
        root.update_idletasks()
    def submit(event=None):
        key = entry.get().strip()
        if not re.fullmatch(r"gsk_[A-Za-z0-9_-]+", key):
            notify("Enter a Groq key beginning with gsk_.")
            return
        notify("Checking available models...")
        try:
            error = verify(key, notify)
            if error:
                notify(error)
            else:
                root.destroy()
        except httpx.HTTPStatusError as exc:
            notify(f"Groq returned HTTP {exc.response.status_code}. Check the key or quota.")
        except Exception as exc:
            notify("Connection failed: " + type(exc).__name__)
    ttk.Button(box, text="Test and connect", command=submit).pack(side="right")
    ttk.Button(box, text="Cancel", command=root.destroy).pack(side="left")
    root.bind("<Return>", submit)
    root.after(200, entry.focus_force)
    root.mainloop()

if __name__ == "__main__":
    main()
