"""Minimal local Ollama chat client (no network beyond 127.0.0.1)."""
import json
import time
import urllib.request

OLLAMA = "http://127.0.0.1:11434/api/chat"


def chat(messages, model="qwen3-coder:30b", num_ctx=16384, temperature=0.2, timeout=1800):
    body = json.dumps({
        "model": model, "messages": messages, "stream": False,
        "options": {"num_ctx": num_ctx, "temperature": temperature},
    }).encode("utf-8")
    req = urllib.request.Request(OLLAMA, data=body, headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read().decode("utf-8"))
    ns = 1e9
    stats = {
        "wall_s": round(time.time() - t0, 1),
        "prompt_tokens": out.get("prompt_eval_count", 0),
        "prompt_tok_s": round(out.get("prompt_eval_count", 0) / max(out.get("prompt_eval_duration", 1) / ns, 1e-9), 1),
        "output_tokens": out.get("eval_count", 0),
        "output_tok_s": round(out.get("eval_count", 0) / max(out.get("eval_duration", 1) / ns, 1e-9), 1),
        "load_s": round(out.get("load_duration", 0) / ns, 1),
    }
    return out["message"]["content"], stats
