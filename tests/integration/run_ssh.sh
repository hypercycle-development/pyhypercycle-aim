#!/bin/sh
# Build and run the SSHPortManager checks. Needs a privileged container: init
# installs openssh-server and starts sshd. Run from the repository root:
#
#     sh tests/integration/run_ssh.sh
set -e
IMAGE=pyhypercycle-ssh-itest
NAME=pyhypercycle-ssh-itest-run
cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup

BUILD=/tmp/ssh-itest-build
rm -rf "$BUILD"; mkdir -p "$BUILD"
cp -r pyhypercycle_aim "$BUILD/pyhypercycle_aim"
cp tests/integration/drive_ssh.py "$BUILD/drive_ssh.py"
cat > "$BUILD/Dockerfile" <<'DOCKER'
FROM python:3.11-slim
# procps for pgrep; the rest init installs itself, which is part of the test.
RUN apt-get update && apt-get install -y --no-install-recommends procps \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "starlette<1.0" uvicorn filelock
COPY pyhypercycle_aim /app/pyhypercycle_aim
COPY drive_ssh.py /app/drive_ssh.py
WORKDIR /app
ENV PYTHONPATH=/app
DOCKER

echo "== building =="
docker build -q -t "$IMAGE" "$BUILD" >/dev/null
echo "built $IMAGE"
echo
docker run --rm --privileged --name "$NAME" "$IMAGE" python3 /app/drive_ssh.py
