# Image sandbox untuk SANDBOX_BACKEND=docker.
# Build: docker build -t depai-sandbox:latest sandbox/
FROM node:20-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3 python3-pip python3-venv git curl ca-certificates zip unzip build-essential \
    && rm -rf /var/lib/apt/lists/* \
    && ln -sf /usr/bin/python3 /usr/bin/python
# UID 1000 sudah dimiliki user "node" pada image dasar ini.
USER 1000:1000
WORKDIR /workspace
ENV PIP_BREAK_SYSTEM_PACKAGES=1 HOME=/tmp
CMD ["bash"]
