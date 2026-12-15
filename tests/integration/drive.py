"""Drive DiskSpaceManager against a real kernel, inside a privileged container.

The unit tests cover the logic that was wrong regardless of privileges. This
covers what they cannot: that a disk image is actually created, formatted,
mounted, written to, detected as mounted, sized, and removed.

Exits non-zero on the first failure. Run via tests/integration/run.sh.
"""
import os
import subprocess
import sys
import traceback

CHECKS = []


def check(fn):
    CHECKS.append(fn)
    return fn


def say(ok, label, detail=""):
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    return ok


@check
def importing_the_library_works():
    import pyhypercycle_aim  # noqa: F401
    from pyhypercycle_aim.disks import DiskSpaceManager  # noqa: F401
    return say(True, "import pyhypercycle_aim with /container_mount present")


@check
def add_disk_creates_formats_and_mounts():
    from pyhypercycle_aim.disks import DiskSpaceManager as D
    D.add_disk("1M", 16, "testdisk1")
    img = "/container_mount/virtual_disks/disk_testdisk1.iso"
    ok = os.path.exists(img) and os.path.getsize(img) == 16 * 1024 * 1024
    ok = say(ok, "add_disk creates a 16MiB image", f"{os.path.getsize(img)} bytes")
    fs = subprocess.run(["blkid", "-o", "value", "-s", "TYPE", img],
                        capture_output=True).stdout.decode().strip()
    ok &= say(fs == "ext4", "image is formatted ext4", fs or "no filesystem")
    return ok


@check
def is_mounted_reports_true_for_a_mounted_disk():
    from pyhypercycle_aim.disks import DiskSpaceManager as D
    # This is the call that was pure nonsense before: it called os.split on a
    # bytes literal and never ran the findmnt command it built.
    return say(D.is_mounted("testdisk1") is True, "is_mounted() is True once mounted")


@check
def is_mounted_reports_false_for_an_absent_disk():
    from pyhypercycle_aim.disks import DiskSpaceManager as D
    return say(D.is_mounted("nosuchdisk") is False, "is_mounted() is False for an absent disk")


@check
def the_mount_is_writable_and_persists():
    path = "/container_mount/disk_mounts/testdisk1/hello.txt"
    with open(path, "wb") as f:
        f.write(b"it works")
    with open(path, "rb") as f:
        data = f.read()
    return say(data == b"it works", "file written to and read from the mounted disk")


@check
def list_disks_sizes_the_image():
    from pyhypercycle_aim.disks import DiskSpaceManager as D
    res = D.list_disks()
    ids = sorted(d[0] for d in res["disks"])
    ok = say("testdisk1" in ids, "list_disks() reports the disk", str(ids))
    # Before the fix this called getsize on a bare filename and raised.
    ok &= say(res["total"] == 16 * 1024 * 1024, "list_disks() total is the image size",
              f"{res['total']} bytes")
    return ok


@check
def add_disk_refuses_a_duplicate():
    from pyhypercycle_aim.disks import DiskSpaceManager as D
    from pyhypercycle_aim.exceptions import DiskError
    try:
        D.add_disk("1M", 1, "testdisk1")
    except DiskError:
        return say(True, "add_disk() refuses an existing disk id")
    return say(False, "add_disk() refuses an existing disk id", "no DiskError raised")


@check
def add_disk_honours_max_usage():
    from pyhypercycle_aim.disks import DiskSpaceManager as D
    from pyhypercycle_aim.exceptions import DiskError
    try:
        D.add_disk("1M", 64, "testdisk2", max_usage=1024)
    except DiskError:
        return say(True, "add_disk() refuses to exceed max_usage")
    return say(False, "add_disk() refuses to exceed max_usage", "no DiskError raised")


@check
def remove_disk_unmounts_and_deletes():
    from pyhypercycle_aim.disks import DiskSpaceManager as D
    D.remove_disk("testdisk1")
    # os.remove on the mount point used to raise IsADirectoryError here.
    ok = say(not os.path.exists("/container_mount/virtual_disks/disk_testdisk1.iso"),
             "remove_disk() deletes the image")
    ok &= say(not os.path.exists("/container_mount/disk_mounts/testdisk1"),
              "remove_disk() removes the mount point directory")
    return ok


@check
def update_disks_remounts_on_restart():
    from pyhypercycle_aim.disks import DiskSpaceManager as D
    D.add_disk("1M", 8, "testdisk3")
    D._unmount_disk("testdisk3")
    ok = say(D.is_mounted("testdisk3") is False, "disk is unmounted before update_disks()")
    D.update_disks()
    ok &= say(D.is_mounted("testdisk3") is True, "update_disks() re-mounts an existing image")
    D.remove_disk("testdisk3")
    return ok


def main():
    print("DiskSpaceManager integration checks (privileged container)\n")
    failures = 0
    for fn in CHECKS:
        try:
            if not fn():
                failures += 1
        except Exception:
            print(f"  [FAIL] {fn.__name__} raised:")
            traceback.print_exc()
            failures += 1
    print()
    if failures:
        print(f"{failures} check(s) failed")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
