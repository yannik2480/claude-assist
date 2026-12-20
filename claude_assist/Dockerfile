# Claude Assist: Claude Code (headless) + ha-mcp hinter einer kleinen HTTP-Schnittstelle.
# Eigenes Debian-Image statt HA-Base-Image: ha-mcp braucht Python 3.14,
# Claude Code wird als offizielles glibc-Binary aus der npm-Registry geladen.
FROM python:3.14-slim-trixie

# Claude Code version: from claude-code/package.json (updated by Dependabot).
# --build-arg CLAUDE_CODE_VERSION=… overrides it for a test build.
ARG CLAUDE_CODE_VERSION=""

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl ripgrep \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt \
    && command -v ha-mcp

# Claude Code: festes Binary (Updates kommen über eine neue Add-on-Version).
# After the Python packages, so a Claude Code update keeps their layer cached.
COPY claude-code/package.json /tmp/claude-code.json
RUN version="${CLAUDE_CODE_VERSION:-$(python -c 'import json; print(json.load(open("/tmp/claude-code.json"))["dependencies"]["@anthropic-ai/claude-code"])')}" \
    && case "$(dpkg --print-architecture)" in \
        amd64) pkg="linux-x64" ;; \
        arm64) pkg="linux-arm64" ;; \
        *) echo "Nicht unterstützte Architektur: $(dpkg --print-architecture)" >&2; exit 1 ;; \
    esac \
    && curl -fsSL "https://registry.npmjs.org/@anthropic-ai/claude-code-${pkg}/-/claude-code-${pkg}-${version}.tgz" \
        | tar -xz -C /tmp package/claude \
    && install -m 0755 /tmp/package/claude /usr/local/bin/claude \
    && rm -rf /tmp/package /tmp/claude-code.json \
    && claude --version

ENV PYTHONUNBUFFERED=1 \
    DISABLE_AUTOUPDATER=1 \
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
    HA_MCP_DISABLE_UPDATE_CHECK=1 \
    FASTMCP_CHECK_FOR_UPDATES=off \
    IS_SANDBOX=1

# Version shown in the start message and /health. The Supervisor passes the
# add-on version as BUILD_VERSION; the image workflow passes it as well.
ARG BUILD_VERSION=""
ENV CLAUDE_ASSIST_VERSION=${BUILD_VERSION}

COPY server.py policy.py policy_hook.py gate.py runtime.py /app/

# Standalone use (Docker/Compose): settings and state live in /data,
# the integration connects to port 8099. As an add-on the Supervisor
# mounts /data itself and keeps the port on its internal network.
EXPOSE 8099
VOLUME ["/data"]
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import socket; socket.create_connection(('127.0.0.1', 8099), 3)" || exit 1

# No arguments: run the service. `check`: test the settings and exit.
# Anything else runs as a command, e.g. `claude setup-token`.
ENTRYPOINT ["python", "/app/server.py"]
CMD []
