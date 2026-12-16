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

# Bake the slow, repetitive part of the install into the image: a ComfyUI checkout (the pod copies it instead of
# cloning) and every pip package it and the node packs need. The pod then only confirms "already installed".
# torch & friends are pinned to what the base image ships so nothing here can replace them.
RUN git clone -q --depth 50 https://github.com/comfyanonymous/ComfyUI.git /opt/comfy-seed \
 && pip freeze | grep -iE '^(torch|torchvision|torchaudio|triton|xformers)==' > /tmp/torch-pins.txt \
 && pip install --no-cache-dir -c /tmp/torch-pins.txt -r /opt/comfy-seed/requirements.txt \
 && python3 /opt/synara-studio/tools/prebake.py /opt/synara-studio /tmp/torch-pins.txt \
 && rm -rf /root/.cache /tmp/torch-pins.txt

WORKDIR /opt/synara-studio
EXPOSE 8080 8188
CMD ["/opt/synara-studio/start.sh"]
