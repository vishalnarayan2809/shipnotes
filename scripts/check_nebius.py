"""Check your Nebius setup: lists available models and times one tiny call with NEBIUS_MODEL.
Usage: python scripts/check_nebius.py   (needs NEBIUS_API_KEY in the environment)
"""
import asyncio
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shipnotes import llm  # noqa: E402


async def main():
    if not llm.configured():
        sys.exit("NEBIUS_API_KEY is not set.")
    c = llm._client(timeout=20)
    print("base URL:", os.environ.get("NEBIUS_BASE_URL", llm.DEFAULT_BASE_URL))
    models = sorted(m.id for m in (await c.models.list()).data)
    print(f"{len(models)} models available, e.g.:")
    for m in models:
        if any(k in m.lower() for k in ("llama", "qwen", "gpt-oss", "deepseek", "mistral", "gemma")):
            print("  ", m)
    want = llm.model_name()
    print("NEBIUS_MODEL =", want, "(available)" if want in models else "(NOT in list: set NEBIUS_MODEL)")
    t = time.monotonic()
    r = await c.chat.completions.create(model=want, max_tokens=20,
                                        messages=[{"role": "user", "content": 'Reply with {"ok": true}'}],
                                        response_format={"type": "json_object"})
    print(f"test call: {time.monotonic() - t:.2f}s ->", r.choices[0].message.content)


asyncio.run(main())
