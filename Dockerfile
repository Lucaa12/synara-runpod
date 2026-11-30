# Synara Studio: RunPod template image. Small on purpose: ComfyUI, nodes and models install on the volume
# from the Studio UI, so the image rarely changes and pods start fast.
ARG BASE_IMAGE=runpod/pytorch:2.8.0-py3.11-cuda12.8.1-cudnn-devel-ubuntu22.04
FROM ${BASE_IMAGE}

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    STUDIO_WORKSPACE=/workspace

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ffmpeg libgl1 libglib2.0-0 ca-certificates curl procps \
 && rm -rf /var/lib/apt/lists/*

COPY studio /opt/synara-studio/studio
COPY manifests /opt/synara-studio/manifests
COPY tools /opt/synara-studio/tools
COPY start.sh /opt/synara-studio/start.sh
RUN chmod +x /opt/synara-studio/start.sh

WORKDIR /opt/synara-studio
EXPOSE 8080 8188
CMD ["/opt/synara-studio/start.sh"]
