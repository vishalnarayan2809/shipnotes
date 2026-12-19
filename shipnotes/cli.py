"""Local runner: python -m shipnotes.cli "what shipped in owner/name last 7 days" """
from __future__ import annotations

import asyncio
import sys
import time

from .service import answer


def main() -> None:
    text = " ".join(sys.argv[1:]) or "fastapi/fastapi"
    t = time.monotonic()
    out = asyncio.run(answer(text))
    print(out)
    print(f"\n[wall clock: {time.monotonic() - t:.2f}s]", file=sys.stderr)


if __name__ == "__main__":
    main()
