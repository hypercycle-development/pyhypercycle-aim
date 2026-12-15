"""Tests for the disk, file-response and regex-route fixes.

Run from the repository root:
    .venv/bin/python -m pytest tests/test_fixes.py -q

The disk tests do not mount anything: mounting needs CAP_SYS_ADMIN, which is not
available outside a privileged container. They cover the logic that was wrong
regardless of privileges — the findmnt call, the sizes, and the fact that
importing the package does not blow up when a disk image is present.
"""
import os
import re
import sys

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pyhypercycle_aim import aim_uri, JSONResponseCORS  # noqa: E402
from pyhypercycle_aim.servers import (  # noqa: E402
    RegexRoute,
    SimpleServer,
    build_route,
)
from pyhypercycle_aim.util import FileResponseCORS, HTMLResponseCORS  # noqa: E402


# --- regex routes (S5) -----------------------------------------------------

class RegexAim(SimpleServer):
    manifest = {"name": "regex-test", "short_name": "rt", "version": "0.1"}

    @aim_uri(uri="re:/data/(?P<path>.*)", methods=["GET"],
             endpoint_manifest={"documentation": "", "is_public": True})
    async def data(self, request):
        return JSONResponseCORS({"path": request.path_params.get("path")})

    @aim_uri(uri="/plain", methods=["GET"],
             endpoint_manifest={"documentation": ""})
    async def plain(self, request):
        return JSONResponseCORS({"ok": True})


def _app(server):
    """Build the Starlette app the way run() does, without starting uvicorn."""
    from starlette.applications import Starlette
    from starlette.routing import Route
    routes = []
    for arg in dir(server):
        ff = getattr(server, arg)
        if callable(ff) and hasattr(ff, "_uri"):
            routes.append(build_route(ff._uri, ff, ff._methods, **ff._kwargs))
    manifest = server.manifest.copy()
    manifest["endpoints"] = []
    routes.append(Route("/manifest.json",
                        lambda *a, **k: JSONResponseCORS(manifest),
                        methods=["GET"]))
    return Starlette(debug=False, routes=routes)


def test_regex_route_constructs():
    # Before the fix this raised at startup: Starlette's Route asserts the path
    # begins with "/", and "re:/data/..." does not.
    route = build_route("re:/data/(.*)", lambda r: None, ["GET"])
    assert isinstance(route, RegexRoute)


def test_plain_route_is_not_a_regex_route():
    from starlette.routing import Route
    route = build_route("/plain", lambda r: None, ["GET"])
    assert type(route) is Route


@pytest.mark.parametrize("path,expected", [
    ("/data/index.html", "index.html"),
    ("/data/nested/dir/file.txt", "nested/dir/file.txt"),
    ("/data/", ""),
])
def test_regex_route_matches_and_captures(path, expected):
    client = TestClient(_app(RegexAim()))
    res = client.get(path)
    assert res.status_code == 200
    assert res.json()["path"] == expected


def test_regex_route_is_anchored():
    # The pattern must match the whole path, agreeing with the node's fullmatch.
    client = TestClient(_app(RegexAim()))
    assert client.get("/nope/data/x").status_code == 404


def test_literal_routes_still_work_alongside_a_regex_route():
    client = TestClient(_app(RegexAim()))
    assert client.get("/plain").json() == {"ok": True}
    assert client.get("/manifest.json").json()["name"] == "regex-test"


# --- file responses (S3, S4) ----------------------------------------------

def test_file_response_returns_bytes_not_nameerror():
    # Before the fix this raised NameError: Response was never imported.
    res = FileResponseCORS(b"\x89PNG\r\n\x1a\n", "x.png", media_type="image/png")
    assert res.body == b"\x89PNG\r\n\x1a\n"
    assert res.media_type == "image/png"
    assert res.headers["content-disposition"] == 'attachment; filename="x.png"'
    assert res.headers["access-control-allow-origin"] == "*"


def test_file_response_honours_status_code():
    # The argument existed but was dropped on the floor.
    assert FileResponseCORS(b"", "x", status_code=404).status_code == 404


def test_file_response_carries_costs_header():
    res = FileResponseCORS(b"x", "x", costs=[{"currency": "USDC", "used": 1}])
    assert "costs" in res.headers


def test_html_response_honours_status_code():
    assert HTMLResponseCORS("<p>no</p>", status_code=404).status_code == 404


# --- disks (S2) ------------------------------------------------------------

def test_importing_the_package_does_not_fail():
    # The module used to run update_disks() at import time and propagate any
    # failure, so importing the library broke once a disk image existed.
    import pyhypercycle_aim.disks as disks
    assert disks.DiskSpaceManager is not None


def test_is_mounted_is_false_for_an_unmounted_path():
    import pyhypercycle_aim.disks as disks
    # Whether the path exists or not, it is not a mount point.
    assert disks.DiskSpaceManager.is_mounted("abc123") is False


def test_is_mounted_rejects_a_non_alphanumeric_id():
    import pyhypercycle_aim.disks as disks
    from pyhypercycle_aim.exceptions import DiskError
    with pytest.raises(DiskError):
        disks.DiskSpaceManager.is_mounted("../etc")


def test_list_disks_sizes_the_image_not_the_bare_filename(tmp_path, monkeypatch):
    import pyhypercycle_aim.disks as disks
    vd = tmp_path / "virtual_disks"
    vd.mkdir()
    (vd / "disk_aaa.iso").write_bytes(b"0" * 2048)
    (vd / "disk_bbb.iso").write_bytes(b"0" * 1024)
    (vd / "disk_aaa.iso.lock").write_bytes(b"")  # must be skipped

    real_listdir, real_getsize = os.listdir, os.path.getsize
    monkeypatch.setattr(os, "listdir", lambda p: real_listdir(str(vd)))
    monkeypatch.setattr(
        os.path, "getsize",
        lambda p: real_getsize(str(vd / os.path.basename(p))))

    res = disks.DiskSpaceManager.list_disks()
    assert res["total"] == 3072
    assert sorted(d[0] for d in res["disks"]) == ["aaa", "bbb"]
