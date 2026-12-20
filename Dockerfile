# Shipnotes agent container (used for Hugging Face Spaces; works on any Docker host).
FROM python:3.12-slim

# Hugging Face Spaces runs containers as user 1000.
RUN useradd -m -u 1000 app
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=app:app shipnotes ./shipnotes
COPY --chown=app:app agent.py AGENT_README.md ./

USER app
ENV PYTHONUNBUFFERED=1 \
    AGENT_PORT=7860 \
    AGENT_MAILBOX=true \
    AGENT_INSPECTOR=false
EXPOSE 7860

# Secrets (AGENT_SEED, GITHUB_TOKEN, GROQ_API_KEY / NEBIUS_API_KEY) come from the host's secret settings.
CMD ["python", "agent.py"]
