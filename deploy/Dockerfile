# One container for the whole website: the screen and the web server under one link.
# Build from the project folder:  docker build -f deploy/Dockerfile -t agentic-crew .
#
# Settings to give the hosting service as hidden secrets, never in this file:
#   GOOGLE_API_KEY            for Live AI
#   SCM_ACCOUNTS_DB           optional: /mnt/accounts/accounts.db on a mounted file share
#   SCM_SESSION_SECRET        a long random value that signs sign-in cookies
# And as normal settings:
#   SCM_MAX_LIVE_RUNS_PER_DAY e.g. 5, to protect the free AI quota
#   SCM_COOKIE_SECURE=1       because the hosted site uses https

# Stage 1: build the screen into plain files
FROM node:24-slim AS screen
WORKDIR /screen
COPY webapp/control-room/package.json webapp/control-room/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY webapp/control-room/ ./
RUN npm run build

# Stage 2: the Python web server, which also serves the screen's files
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt "fastapi>=0.110" "uvicorn[standard]>=0.29"
COPY . .
COPY --from=screen /screen/dist webapp/control-room/dist

# Run as an ordinary user, not as the all-powerful root user
RUN useradd --create-home crew && mkdir -p data && chown -R crew /app
USER crew

ENV PORT=7860
EXPOSE 7860
# The sample factory is rebuilt at every start, so each restart begins with the same story.
CMD ["sh", "-c", "python -m scm.seed && exec python -m uvicorn webapp.control_api.main:app --host 0.0.0.0 --port ${PORT}"]
