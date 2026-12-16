import subprocess
import os
import errno
import warnings
from filelock import FileLock
from pyhypercycle_aim.exceptions import DiskError

try:
    os.makedirs("/container_mount/virtual_disks", exist_ok=True)
    os.makedirs("/container_mount/disk_mounts", exist_ok=True)
except OSError as e:
    if e.errno != errno.EROFS:
        raise # not in container or read-only - skip

class DiskSpaceManager:
    @classmethod
    def update_disks(cls):
        for fn in os.listdir("/container_mount/virtual_disks"):
            if fn.endswith(".iso") and fn.startswith("disk_"):
                disk_id = fn.partition("disk_")[2].rpartition(".iso")[0]
                if not cls.is_mounted(disk_id):
                    cls._mount_disk(disk_id)

    @classmethod
    def is_mounted(cls, disk_id):
        if not disk_id.isalnum():
            raise DiskError(f"Invalid disk_id {disk_id}: must be alpha-numeric.")

        mp = f"/container_mount/disk_mounts/{disk_id}"
        # Each disk has its own mount point, so "is anything mounted here" is the
        # question that matters, and ismount answers it without shelling out.
        #
        # Comparing the mount source against the disk image does not work: these
        # are loopback mounts, so findmnt reports /dev/loopN, and mapping that
        # back to the backing file needs losetup. The original code tried the
        # comparison and could never have matched.
        return os.path.ismount(mp)

    @classmethod
    def add_disk(cls, block_size, count, disk_id, max_usage=None):
        if not disk_id.isalnum():
            raise DiskError(f"Invalid disk_id {disk_id}: must be alpha-numeric.")

        os.makedirs(f"/container_mount/disk_mounts/{disk_id}", exist_ok=True)
              
        vd = f"/container_mount/virtual_disks/disk_{disk_id}.iso"
        lock = FileLock(f"{vd}.lock", timeout=60*20)#20 minute timeout
        with lock:
            if os.path.exists(vd):
                raise DiskError(f"Disk {disk_id} already exists.")
            if type(count) != int or count < 0:
                raise DiskError(f"'count' must be a positive integer.")

            size = 0
            if block_size == "1K":
                size = count*1024
            elif block_size == "1M":
                size = count*(1024*1024)
            else:
                raise DiskError(f"Invalid block size {block_size}, must be either '1K' or '1M'.")

            total_used = cls.list_disks()['total']
            if max_usage is None or total_used+size <= max_usage:
                cmd = f"dd if=/dev/zero of={vd} bs={block_size} count={count}"
                subprocess.check_output(cmd, shell=True)

                cmd = f"mkfs.ext4 {vd}"
                subprocess.check_output(cmd, shell=True)
                cls._mount_disk(disk_id)
            else:
                raise DiskError("Not enough space remaining.")
     
    @classmethod
    def _mount_disk(cls, disk_id):
        if not disk_id.isalnum():
            raise DiskError(f"Invalid disk_id {disk_id}: must be alpha-numeric.")
   
        cmd = f"mount /container_mount/virtual_disks/disk_{disk_id}.iso /container_mount/disk_mounts/{disk_id}"
        subprocess.check_output(cmd, shell=True)

    @classmethod
    def _unmount_disk(cls, disk_id):
        if not disk_id.isalnum():
            raise DiskError(f"Invalid disk_id {disk_id}: must be alpha-numeric.")
   
        cmd = f"umount /container_mount/disk_mounts/{disk_id}"
        subprocess.check_output(cmd, shell=True)

    @classmethod
    def remove_disk(cls, disk_id):
        if not disk_id.isalnum():
            raise DiskError(f"Invalid disk_id {disk_id}: must be alpha-numeric.")
   
        cls._unmount_disk(disk_id)
        # The mount point is a directory, so it needs rmdir rather than remove.
        os.rmdir(f"/container_mount/disk_mounts/{disk_id}")
        os.remove(f"/container_mount/virtual_disks/disk_{disk_id}.iso")

    @classmethod
    def list_disks(cls):
        ll = []
        total = 0
        for fn in os.listdir("/container_mount/virtual_disks/"):
            # Skip the FileLock files add_disk leaves beside each image.
            if not (fn.startswith("disk_") and fn.endswith(".iso")):
                continue
            vd = f"/container_mount/virtual_disks/{fn}"
            size = os.path.getsize(vd)
            total += size
            ll.append((fn.partition("_")[2].rpartition(".iso")[0], size))
        return {"total": total, "disks": ll}


def remount_existing_disks():
    """Re-mount any disk images left by a previous run of this AIM.

    Called at import, because an AIM's handlers expect its disks to be there.
    Mounting needs CAP_SYS_ADMIN, which an ordinary AIM container does not have,
    so a failure here is expected rather than exceptional: warn and carry on.
    Importing pyhypercycle_aim must not fail just because a disk image exists --
    which it did, because this ran unguarded and `is_mounted` always raised.

    A warning rather than an error has a consequence worth knowing: if the disk
    cannot be mounted, the mount point is still an ordinary directory, so an AIM
    that writes to it will succeed and store the data on the container's own
    volume instead of inside the disk image, outside any size accounting.
    """
    if not os.path.exists("/container_mount/virtual_disks"):
        return
    try:
        DiskSpaceManager.update_disks()
    except Exception as e:
        warnings.warn(
            f"Could not re-mount existing virtual disks: {e!r}. "
            "Disk-backed endpoints will not work until this is resolved; "
            "the container usually needs CAP_SYS_ADMIN or PRIVILEGED. "
            "Writes to the mount point will land on the container volume, "
            "not in the disk image.",
            RuntimeWarning,
        )


remount_existing_disks()
