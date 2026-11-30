# Hermes Agent official image + this OneBot platform plugin baked in (M-362 PoC).
#
# The plugin goes into Hermes' bundled plugin tree (/opt/hermes/plugins/platforms/onebot/), NOT under
# HERMES_HOME=/opt/data: the PoC mounts a volume on /opt/data, which would hide anything the image put
# there. Hermes@v0.23.5 auto-loads bundled `kind: platform` plugins (hermes_cli/plugins_discovery.py
# gate_manifest: bundled + platform -> "defer"), and derives the platform name from the directory
# basename (plugins_loader._platform_name_from_manifest) -> "onebot", matching register_platform(name=).
# No `plugins.enabled` entry and no initContainer copy are needed.
#
# Base is pinned by the multi-arch index digest of the official tag (resolved in CI with
# `docker buildx imagetools inspect`, see .github/workflows/image.yml).
ARG HERMES_IMAGE=docker.io/nousresearch/hermes-agent:v0.23.5@sha256:bc79a80fc9cb97521f4380c5d5b2ad88e2469e50fc1d5027339bbb42cc206854
FROM ${HERMES_IMAGE}

ARG PLUGIN_DIR=/opt/hermes/plugins/platforms/onebot
COPY __init__.py adapter.py formatting.py outbound.py segments.py standalone.py tools.py plugin.yaml LICENSE ${PLUGIN_DIR}/
COPY skills/onebot/SKILL.md ${PLUGIN_DIR}/skills/onebot/SKILL.md
# Root-owned, world-readable, not writable by the runtime user (UID 10000): the agent cannot edit its own bridge.
# (`COPY --chmod=0644` would also apply 0644 to the created directories and make them untraversable.)
RUN chown -R root:root ${PLUGIN_DIR} && chmod -R u=rwX,go=rX ${PLUGIN_DIR}

LABEL org.opencontainers.image.source="https://github.com/mouse9527/hermes-onebot-adapter" \
      org.opencontainers.image.description="Hermes Agent v0.23.5 + hermes-onebot-adapter (private fork of rays1d/hermes-onebot-adapter, MIT)"
