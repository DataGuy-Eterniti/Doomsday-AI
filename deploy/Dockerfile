# DOOMSDAY AI read-only curated backend. PREPARED ONLY: not built, not deployed. Deploy only after approval.
# Build from the repo root:  docker build -f deploy/Dockerfile -t doomsdayai-demo .
# The three curated databases are copied from deploy/state/ (git-ignored; stage them by hand, see deploy/README.md).
FROM python:3.12-slim

RUN useradd -m -u 1000 app
WORKDIR /home/app/doomsdayai
COPY --chown=app requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY --chown=app src ./src
COPY --chown=app deploy/state ./data/state

USER app
ENV PYTHONUNBUFFERED=1 ALLOW_PAID_INFERENCE=false
# serve-public refuses to start unless DOOMSDAY_PUBLIC_DEPLOY_APPROVED=yes is set as a host variable by a person.
# Live runs (--live) are deliberately not enabled here: free hosts have ephemeral disks, so the budget ledger
# would reset on every restart. See deploy/README.md.
EXPOSE 7860
CMD ["python", "-m", "src.cli", "serve-public", "--host", "0.0.0.0", "--port", "7860"]
