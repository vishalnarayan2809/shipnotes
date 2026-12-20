"""Check your LLM setup (Groq or Nebius): lists models and times one tiny call.
Usage: python scripts/check_llm.py   (needs GROQ_API_KEY or NEBIUS_API_KEY in the environment)
"""
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shipnotes import llm  # noqa: E402


async def main():
    if not llm.configured():
        sys.exit("No LLM key set: put GROQ_API_KEY (or NEBIUS_API_KEY) in .env, then source it.")
    c = llm._client(timeout=20)
    print("provider:", llm.provider_label(), "| base URL:", llm.base_url())
    models = sorted(m.id for m in (await c.models.list()).data)
    print(f"{len(models)} models available, e.g.:")
    for m in models:
        if any(k in m.lower() for k in ("llama", "qwen", "gpt-oss", "deepseek", "mistral", "gemma", "kimi")):
            print("  ", m)
    want = llm.model_name()
    print("model =", want, "(available)" if want in models else "(NOT in list: set LLM_MODEL in .env)")
    t = time.monotonic()
    r = await c.chat.completions.create(model=want, max_tokens=20,
                                        messages=[{"role": "user", "content": 'Reply with {"ok": true}'}],
                                        response_format={"type": "json_object"})
    print(f"test call: {time.monotonic() - t:.2f}s ->", r.choices[0].message.content)


asyncio.run(main())
