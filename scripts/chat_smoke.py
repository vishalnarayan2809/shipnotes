"""Local chat-protocol smoke test: a fake ASI:One user agent talks to Shipnotes in-process (Bureau).
The job itself is stubbed, so this checks only the messaging: ack + reply + end-session.
Usage: AGENT_SEED=anything AGENT_MAILBOX=false python scripts/chat_smoke.py
"""
import asyncio
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("AGENT_MAILBOX", "false")

import agent as shipnotes_agent  # noqa: E402
from uagents import Agent, Bureau, Context, Protocol  # noqa: E402
from uagents_core.contrib.protocols.chat import (  # noqa: E402
    ChatAcknowledgement, ChatMessage, EndSessionContent, TextContent, chat_protocol_spec)


async def fake_answer(text: str) -> str:
    await asyncio.sleep(0.2)
    return f"STUB REPLY for: {text}"

shipnotes_agent.answer = fake_answer  # the handler looks this name up at call time

user = Agent(name="fake-asi-user", seed="shipnotes-smoke-user")
proto = Protocol(spec=chat_protocol_spec)
got = {"ack": False, "reply": None, "end": False, "t0": 0.0}


@user.on_event("startup")
async def send(ctx: Context):
    got["t0"] = time.monotonic()
    await ctx.send(shipnotes_agent.agent.address,
                   ChatMessage(content=[TextContent(text="What shipped in fastapi/fastapi in the last 7 days?")]))


@proto.on_message(ChatAcknowledgement)
async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    got["ack"] = True


@proto.on_message(ChatMessage)
async def on_msg(ctx: Context, sender: str, msg: ChatMessage):
    got["reply"] = msg.text()
    got["end"] = any(isinstance(c, EndSessionContent) for c in msg.content)
    await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=msg.msg_id))
    print(f"\nRESULT ack={got['ack']} end_session={got['end']} "
          f"latency={time.monotonic() - got['t0']:.2f}s reply={got['reply']!r}", flush=True)
    os._exit(0 if got["ack"] and got["end"] and "STUB REPLY" in got["reply"] else 1)


user.include(proto)
bureau = Bureau(port=8765)
bureau.add(shipnotes_agent.agent)
bureau.add(user)

if __name__ == "__main__":
    bureau.run()
