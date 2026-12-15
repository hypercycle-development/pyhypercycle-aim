"""A real AIM serving files off a mounted disk through a regex route.

Exercises the three fixes together as an AIM author would meet them: a disk is
allocated, a file is written to it, and it is served back through a `re:`
endpoint using FileResponseCORS. Run via tests/integration/run.sh.
"""
import os

from pyhypercycle_aim import JSONResponseCORS, SimpleServer, aim_uri
from pyhypercycle_aim.disks import DiskSpaceManager
from pyhypercycle_aim.util import FileResponseCORS

PORT = int(os.environ.get("PORT", "4000"))
DISK = "cdndemo"
MOUNT = f"/container_mount/disk_mounts/{DISK}"


class DemoCDN(SimpleServer):
    manifest = {
        "name": "regex-disk-demo",
        "short_name": "demo",
        "version": "0.1.0",
        "license": "Open",
        "author": "integration test",
    }

    def on_startup(self):
        if not os.path.exists(f"/container_mount/virtual_disks/disk_{DISK}.iso"):
            DiskSpaceManager.add_disk("1M", 8, DISK)
        with open(f"{MOUNT}/index.html", "wb") as f:
            f.write(b"<h1>served from a mounted disk</h1>")
        os.makedirs(f"{MOUNT}/nested", exist_ok=True)
        with open(f"{MOUNT}/nested/data.bin", "wb") as f:
            f.write(bytes(range(256)))

    @aim_uri(uri="/status", methods=["GET"],
             endpoint_manifest={"documentation": "Disk status", "is_public": True})
    async def status(self, request):
        costs = [{"currency": "ProcessingUnits", "min": 0, "max": 0, "estimated_cost": 0}]
        if request.headers.get("cost_only"):
            return JSONResponseCORS({"costs": costs})
        costs[0]["used"] = 0
        return JSONResponseCORS({
            "mounted": DiskSpaceManager.is_mounted(DISK),
            "disks": DiskSpaceManager.list_disks(),
        }, costs=costs)

    @aim_uri(uri="re:/data/(?P<path>.*)", methods=["GET"],
             endpoint_manifest={"documentation": "Download a file", "is_public": True})
    async def download(self, request):
        rel = request.path_params.get("path", "")
        costs = [{"currency": "BandwidthUnits", "min": 0, "max": 10 ** 9,
                  "estimated_cost": 0}]
        if request.headers.get("cost_only"):
            return JSONResponseCORS({"costs": costs})

        # Reject traversal before touching the filesystem.
        target = os.path.realpath(os.path.join(MOUNT, rel))
        if not target.startswith(os.path.realpath(MOUNT) + os.sep):
            return JSONResponseCORS({"error": "invalid path"}, status_code=400)
        if not os.path.isfile(target):
            return JSONResponseCORS({"error": "not found"}, status_code=404)

        with open(target, "rb") as f:
            body = f.read()
        costs[0]["used"] = len(body)
        return FileResponseCORS(body, os.path.basename(target), costs=costs)


def main():
    DemoCDN().run(uvicorn_kwargs={"port": PORT, "host": "0.0.0.0"})


if __name__ == "__main__":
    main()
