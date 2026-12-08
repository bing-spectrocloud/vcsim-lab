# vcsim-lab — vcsim plus the lab in one container.
#
# Base is python:3.12-slim (NOT vmware/vcsim — that image is too minimal
# to add Python to). The vcsim and govc binaries are downloaded from the
# govmomi releases the same way tools/start-vcsim-binary.sh and
# tools/save-model.sh do.
#
# The build also builds every environment's lab once and saves it to
# model/<env> (tools/build-models.sh): the container then starts each
# vcsim with -load instead of rebuilding the lab on every boot, and the
# saved model reports the env.yaml vcsim.version (vcsim itself always
# reports 6.5.0).
#
# Build:  docker build -t vcsim-lab .
# Run:    docker run -p 8000:8000 vcsim-lab
#         (inventory API http://localhost:8000/api, docs at /docs;
#         the SDK endpoint http://localhost:8000/sdk is reverse-proxied
#         to the internal vcsim — the container serves plain HTTP,
#         Render terminates TLS at its edge and forwards HTTP, so
#         vcsim must not serve HTTPS here)
# The entrypoint starts one vcsim per environment (internal ports from
# environments/*/env.yaml), builds each lab, then serves the inventory
# API on $PORT in the foreground. Render sets $PORT; locally it
# defaults to 8000. VCSIM_ENVS (comma-separated) limits which
# environments start; the default is all of them.
FROM python:3.12-slim

ARG VCSIM_VERSION=v0.56.2

# curl (to fetch vcsim) + CA certs (to verify the download over HTTPS).
# Removed apt lists keep the image lean.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && ARCH="$(uname -m)" \
    && case "$ARCH" in x86_64) ARCH="x86_64" ;; aarch64|arm64) ARCH="arm64" ;; esac \
    && curl -fsSL -o /tmp/vcsim.tar.gz \
         "https://github.com/vmware/govmomi/releases/download/${VCSIM_VERSION}/vcsim_Linux_${ARCH}.tar.gz" \
    && tar -C /usr/local/bin -xzf /tmp/vcsim.tar.gz vcsim \
    && curl -fsSL -o /tmp/govc.tar.gz \
         "https://github.com/vmware/govmomi/releases/download/${VCSIM_VERSION}/govc_Linux_${ARCH}.tar.gz" \
    && tar -C /usr/local/bin -xzf /tmp/govc.tar.gz govc \
    && rm /tmp/vcsim.tar.gz /tmp/govc.tar.gz \
    && chmod +x /usr/local/bin/vcsim /usr/local/bin/govc \
    && test -x /usr/local/bin/vcsim \
    && test -x /usr/local/bin/govc

WORKDIR /app

# Dependencies first so they cache across code-only rebuilds.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# The entrypoint runs vcsim + the lab (see docker-entrypoint.sh).
RUN chmod +x /app/docker-entrypoint.sh

# Build every environment's lab and save it to model/<env>, from
# env.yaml + vms.yaml (.dockerignore keeps any local model/ out of the
# build context, so the models always match this commit's config).
RUN bash tools/build-models.sh

# Documentary only: Render ignores EXPOSE and injects $PORT, which the
# entrypoint honours (default 8000 when $PORT is unset). The API
# listens on $PORT; each environment's vcsim is internal
# (127.0.0.1:<env port>, default 8989, dev 8990).
ENV PORT=8000
EXPOSE 8000

ENTRYPOINT ["/app/docker-entrypoint.sh"]
