"""Shipnotes uAgent: speaks the Agent Chat Protocol so ASI:One users can talk to it.

Run:  python agent.py
On first start it prints an "Agent inspector" link; open it to connect a mailbox on Agentverse.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    StartSessionContent,
    TextContent,
    chat_protocol_spec,
)

from shipnotes.service import HELP, answer

logging.basicConfig(level=logging.INFO)

seed = os.environ.get("AGENT_SEED")
if not seed:
    raise SystemExit("Set AGENT_SEED (a long random phrase). It fixes the agent's address, so keep it private.")

agent = Agent(
    name="shipnotes",
    seed=seed,
    port=int(os.environ.get("AGENT_PORT", "8000")),
    mailbox=os.environ.get("AGENT_MAILBOX", "true").lower() != "false",
    readme_path=str(Path(__file__).with_name("AGENT_README.md")),
    description="Release notes (New / Improved / Fixed) and a risky-changes list for any public GitHub repo.",
    publish_agent_details=True,
    handle_messages_concurrently=True,
    enable_agent_inspector=os.environ.get("AGENT_INSPECTOR", "true").lower() != "false",
)

chat = Protocol(spec=chat_protocol_spec)


def reply(text: str) -> ChatMessage:
    return ChatMessage(
        timestamp=datetime.now(timezone.utc),
        msg_id=uuid4(),
        content=[TextContent(type="text", text=text), EndSessionContent(type="end-session")],
    )


@chat.on_message(ChatMessage)
async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(
        timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id))

    text = msg.text().strip()
    if not text:
        if any(isinstance(c, StartSessionContent) for c in msg.content):
            return  # session opened with no question yet
        await ctx.send(sender, reply(HELP))
        return

    ctx.logger.info("job from %s: %r", sender[:16], text[:120])
    await ctx.send(sender, reply(await answer(text)))


@chat.on_message(ChatAcknowledgement)
async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    pass


agent.include(chat, publish_manifest=True)

if __name__ == "__main__":
    print(f"Shipnotes agent address: {agent.address}")
    agent.run()
