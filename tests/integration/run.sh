#!/bin/sh
# Build and run the integration checks. Needs Docker and a privileged container,
# so it does not run on a developer laptop without a Linux VM — it is meant for
# has-dev. Run from the repository root:
#
#     sh tests/integration/run.sh
set -e

IMAGE=pyhypercycle-aim-itest
NAME=pyhypercycle-aim-itest-run

cleanup() {
    docker rm -f "$NAME" >/dev/null 2>&1 || true
    docker volume rm "${NAME}-mount" >/dev/null 2>&1 || true
}
trap cleanup EXIT
cleanup

echo "== building =="
docker build -q -f tests/integration/Dockerfile -t "$IMAGE" . >/dev/null
echo "built $IMAGE"
echo

echo "== DiskSpaceManager checks =="
docker volume create "${NAME}-mount" >/dev/null
docker run --rm --privileged \
    -v "${NAME}-mount:/container_mount" \
    --name "$NAME" "$IMAGE" python /app/drive.py
echo

echo "== live AIM: regex route serving a file off a mounted disk =="
docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --privileged \
    -v "${NAME}-mount:/container_mount" \
    -p 14000:4000 --name "$NAME" "$IMAGE" python /app/serve_aim.py >/dev/null

# Wait for the server. "running" is not "ready" — the startup job formats and
# mounts a disk first.
i=0
until curl -sf http://localhost:14000/status >/dev/null 2>&1; do
    i=$((i + 1))
    if [ "$i" -gt 60 ]; then
        echo "  [FAIL] AIM did not become ready; logs follow"
        docker logs "$NAME"
        exit 1
    fi
    sleep 1
done
echo "  AIM ready after ${i}s"

fail=0
expect() {
    label="$1"; want="$2"; got="$3"
    if [ "$want" = "$got" ]; then
        echo "  [PASS] $label"
    else
        echo "  [FAIL] $label — wanted '$want', got '$got'"
        fail=$((fail + 1))
    fi
}

expect "manifest.json is served" \
    "regex-disk-demo" \
    "$(curl -sf http://localhost:14000/manifest.json | python3 -c 'import json,sys; print(json.load(sys.stdin)["name"])')"

expect "the regex endpoint appears in the manifest" \
    "re:/data/(?P<path>.*)" \
    "$(curl -sf http://localhost:14000/manifest.json | python3 -c 'import json,sys; print([e["uri"] for e in json.load(sys.stdin)["endpoints"] if e["uri"].startswith("re:")][0])')"

expect "disk reports as mounted" \
    "True" \
    "$(curl -sf http://localhost:14000/status | python3 -c 'import json,sys; print(json.load(sys.stdin)["mounted"])')"

expect "regex route serves a top-level file" \
    "<h1>served from a mounted disk</h1>" \
    "$(curl -sf http://localhost:14000/data/index.html)"

expect "regex route captures a nested path" \
    "256" \
    "$(curl -sf http://localhost:14000/data/nested/data.bin | wc -c | tr -d ' ')"

expect "binary content survives byte for byte" \
    "$(python3 -c 'import hashlib;print(hashlib.sha256(bytes(range(256))).hexdigest())')" \
    "$(curl -sf http://localhost:14000/data/nested/data.bin | shasum -a 256 | cut -d' ' -f1)"

expect "download sets a content-disposition filename" \
    "attachment; filename=\"index.html\"" \
    "$(curl -sfD- -o /dev/null http://localhost:14000/data/index.html | tr -d '\r' | awk -F': ' '/^content-disposition/{print $2}')"

expect "download reports bandwidth used in the costs header" \
    "$(curl -sf http://localhost:14000/data/index.html | wc -c | tr -d ' ')" \
    "$(curl -sfD- -o /dev/null http://localhost:14000/data/index.html | tr -d '\r' | awk '/^costs:/{sub(/^costs: /, ""); print}' | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["used"])')"

expect "cost_only returns an estimate without serving the file" \
    "0" \
    "$(curl -sf -H 'cost_only: 1' http://localhost:14000/data/index.html | python3 -c 'import json,sys; print(json.load(sys.stdin)["costs"][0]["estimated_cost"])')"

expect "path traversal is refused" \
    "400" \
    "$(curl -s -o /dev/null -w '%{http_code}' --path-as-is http://localhost:14000/data/../../etc/passwd)"

expect "a missing file gives 404 from the AIM, not a crash" \
    "404" \
    "$(curl -s -o /dev/null -w '%{http_code}' http://localhost:14000/data/nope.txt)"

expect "a path outside the regex is not matched" \
    "404" \
    "$(curl -s -o /dev/null -w '%{http_code}' http://localhost:14000/nope/data/index.html)"

echo
if [ "$fail" -gt 0 ]; then
    echo "$fail live check(s) failed"
    docker logs "$NAME" 2>&1 | tail -20
    exit 1
fi
echo "all live checks passed"
