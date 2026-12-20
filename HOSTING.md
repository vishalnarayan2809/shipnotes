# Hosting Shipnotes for free (Hugging Face Spaces)

The agent's address comes from `AGENT_SEED`, so moving hosts keeps the same address and Agentverse mailbox.
**Run only one copy at a time**: stop the laptop copy once the Space is up.

1. Sign in at huggingface.co -> **New Space**.
   - Name: `shipnotes`. SDK: **Docker**, template **Blank**. Hardware: **CPU basic (free)**.
   - Visibility: **Private** is fine; the agent is reached through Agentverse, not the Space URL.
2. Space -> **Settings -> Variables and secrets -> New secret**, one per line of your `.env`:
   `AGENT_SEED`, `GITHUB_TOKEN`, `GROQ_API_KEY` (and `NEBIUS_API_KEY` / `LLM_MODEL` if you use them).
   Use the **same** `AGENT_SEED` as on your laptop.
3. Create a Hugging Face **write** token (Settings -> Access Tokens) for git.
4. On your Mac:
   ```bash
   cd ~/code/shipnotes && git pull
   scripts/push_to_hf_space.sh <your-hf-username>/shipnotes
   ```
   Git asks for a username (your HF username) and password (paste the write token).
5. Space -> **Logs**: wait for `Shipnotes agent address: agent1...`. It must match the laptop address.
6. Stop the laptop copy (Ctrl+C in its terminal), then send one test request from ASI:One.

Notes
- Free Spaces sleep after a long stretch with no visits to the Space page; open the Space page once a day during voting.
- To update: `git pull` on your Mac, then rerun step 4.
