# CPU-only VPS build (Coolify / Hostinger, no GPU). Differences from the original
# Hugging-Face-Spaces Dockerfile, and why:
#   - torch installs from the CPU wheel index, not cu128 — a multi-GB CUDA runtime
#     buys nothing here: services/local_inference.py already gates local-model
#     inference behind SPACES_ZERO_GPU, which this deployment leaves unset, so that
#     path no-ops and Gemini is the working inference route (see DEPLOYMENT.md).
#   - requirements-cpu.txt drops autoawq/bitsandbytes (CUDA-only quantization libs;
#     confirmed via `grep -r` that nothing in services/*.py or app.py imports either).
#
# 1. Use the stable 3.11 substrate
FROM python:3.11-slim

# 2. Prevent platform-injected 3.13 paths from taking over
ENV PYTHONPATH=/usr/local/lib/python3.11/site-packages \
    PATH=/usr/local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PIP_ROOT_USER_ACTION=ignore

# 3. Install system sensory tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget git ffmpeg libsm6 libxext6 libgl1 unrar-free build-essential rsync curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 4. INSTALL AS ROOT
COPY requirements-cpu.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu && \
    pip install --no-cache-dir -r requirements-cpu.txt

# 5. CREATE THE PLATFORM IDENTITY (UID 1000)
# We name it 'user' to match the platform's rigid expectations.
RUN useradd -m -u 1000 user

# 6. UNLOCK THE BUCKET (Permissions Claim)
# Pre-create the folders while still root so the hardware mount succeeds.
RUN mkdir -p /data/Memories /data/My_AI_Library && \
    chown -R 1000:1000 /data /app && \
    chmod -R 777 /data

# 7. Copy the cognitive repository (.dockerignore keeps My_AI_Library's bundled
#    copyrighted textbooks and any local .git metadata out of the image entirely)
COPY --chown=user . .

# 8. Switch to the authorized identity (UID 1000)
USER user

# 9. Direct Boot (No 'su', no scripts, no deadlocks)
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:7860/ || exit 1
CMD ["python", "app.py"]