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
ARG HERMES_IMAGE=docker.io/nousresearch/hermes-agent:v0.23.5@sha256:0000000000000000000000000000000000000000000000000000000000000000
FROM ${HERMES_IMAGE}

ARG PLUGIN_DIR=/opt/hermes/plugins/platforms/onebot
COPY --chmod=0644 __init__.py adapter.py formatting.py outbound.py segments.py standalone.py tools.py plugin.yaml LICENSE ${PLUGIN_DIR}/
COPY --chmod=0644 skills/onebot/SKILL.md ${PLUGIN_DIR}/skills/onebot/SKILL.md

LABEL org.opencontainers.image.source="https://github.com/mouse9527/hermes-onebot-adapter" \
      org.opencontainers.image.description="Hermes Agent v0.23.5 + hermes-onebot-adapter (private fork of rays1d/hermes-onebot-adapter, MIT)"
