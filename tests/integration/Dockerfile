# Integration image for the disk / file-response / regex-route fixes.
# Needs a privileged container: DiskSpaceManager mounts loopback images, which
# requires CAP_SYS_ADMIN.
FROM python:3.11-slim

# util-linux supplies findmnt; e2fsprogs supplies mkfs.ext4; mount is needed to
# attach the loopback images.
RUN apt-get update && apt-get install -y --no-install-recommends \
        util-linux e2fsprogs mount curl \
    && rm -rf /var/lib/apt/lists/*

# starlette<1.0 because the library still passes on_startup to Starlette(),
# which 1.0 removed. Pinned here deliberately, not by accident.
RUN pip install --no-cache-dir "starlette<1.0" uvicorn filelock httpx

COPY pyhypercycle_aim /app/pyhypercycle_aim
COPY tests/integration/drive.py /app/drive.py
COPY tests/integration/serve_aim.py /app/serve_aim.py

WORKDIR /app
ENV PYTHONPATH=/app
ENV PORT=4000
EXPOSE 4000

CMD ["python", "/app/drive.py"]
