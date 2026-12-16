import os
import pwd
import subprocess
import tempfile
import base64
from pyhypercycle_aim.exceptions import SSHPortManagerError

SSH_USER_HOME = "/home/access"
SSH_USER = "access"
SSH_AUTH_KEYS = f"{SSH_USER_HOME}/.ssh/authorized_keys"
SSHD_CONFIG = "/etc/ssh/sshd_config"
INIT_MARKER_FILE = "/var/run/sshportmanager_initialized"


def auth_keys_path(username):
    """Where a given user's authorized_keys lives.

    Every key used to be written to SSH_AUTH_KEYS, which is hardcoded to the
    `access` account, whatever username was asked for. A key issued to a
    shell-enabled `manager` therefore landed in the restricted account instead.
    """
    if not username.isalnum():
        raise SSHPortManagerError("Username must be alpha-numeric.")
    return f"/home/{username}/.ssh/authorized_keys"


class SSHPortManager:
    @classmethod
    def allow_access(cls, ports=None, shell=False, username="access"):
        if not username.isalnum():
            raise SSHPortManagerError("Username must be alpha-numeric.")       
 
        cls.ensure_user(username)
        cls.ensure_ssh_dir(username)

        # Create keypair
        key = subprocess.check_output(["ssh-keygen", "-t", "rsa", "-b", "2048", "-N", "", "-f", "/tmp/tempkey"]).decode()
        private_key = open("/tmp/tempkey", "r").read()
        public_key = open("/tmp/tempkey.pub", "r").read()
        os.remove("/tmp/tempkey")
        os.remove("/tmp/tempkey.pub")

        options = []

        if not shell:
            options.append("no-pty,no-agent-forwarding,no-X11-forwarding")

        if ports:
            for port in ports:
                port = int(port)
                options.append(f"permitopen=\"localhost:{port}\"")

        option_str = ""
        if options:
            option_str = ",".join(options) + " "

        # Append to the authorized_keys of the user the key was issued to.
        with open(auth_keys_path(username), "a") as f:
            f.write(f"{option_str}{public_key}")

        return private_key

    @classmethod
    def remove_key(cls, pubkey, username=SSH_USER):
        """Remove a public key from a user's authorized_keys."""
        keys_file = auth_keys_path(username)
        if not os.path.exists(keys_file):
            return
        with open(keys_file, "r") as f:
            lines = f.readlines()
        with open(keys_file, "w") as f:
            for line in lines:
                if pubkey.strip() not in line.strip():
                    f.write(line)

    @classmethod
    def ensure_user(cls, username):
        """Ensure the SSH user exists."""
        if not username.isalnum():
            raise SSHPortManagerError("Username must be alpha-numeric.")       
        try:
            subprocess.run(["id", username], check=True, stdout=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            subprocess.run(["useradd", "-m", "-s", "/bin/bash", username], check=True)

    @classmethod
    def ensure_ssh_dir(cls, username):
        """Ensure the .ssh directory and authorized_keys exist."""
        if not username.isalnum():
            raise SSHPortManagerError("Username must be alpha-numeric.")
        ssh_dir = f"/home/{username}/.ssh"
        authorized_keys = f"{ssh_dir}/authorized_keys"

        os.makedirs(ssh_dir, mode=0o700, exist_ok=True)
        open(authorized_keys, "a").close()  # Touch file
        os.chmod(authorized_keys, 0o600)
        # Owned by the user whose keys these are, not by whoever is running.
        # sshd refuses a key file the account cannot read, and these calls used
        # to chown to the caller, which is root.
        entry = pwd.getpwnam(username)
        os.chown(ssh_dir, entry.pw_uid, entry.pw_gid)
        os.chown(authorized_keys, entry.pw_uid, entry.pw_gid)

    @classmethod
    def list_users(cls, users=None):
        """List users with their public keys.

        `users` optionally restricts the result. It used to be overwritten by the
        empty result dict on the first line, so the filter matched nothing and
        the method always returned {}.
        """
        requested = users
        users = {}
        home_base = "/home"

        for username in os.listdir(home_base):
            if requested is not None and username not in requested:
                continue
            ssh_dir = os.path.join(home_base, username, ".ssh")
            auth_keys = os.path.join(ssh_dir, "authorized_keys")

            if os.path.exists(auth_keys):
                with open(auth_keys, "r") as f:
                    keys = [line.strip() for line in f if line.strip()]
                    if keys:
                        users[username] = keys
        return users


    @classmethod
    def init(cls, ssh_port=4001):
        # INIT_MARKER_FILE is a module constant, not a class attribute, so the
        # old cls.INIT_MARKER_FILE raised AttributeError and init could never
        # run at all. The test was also inverted -- it reported "already
        # initialized" when the marker was ABSENT -- and the marker was never
        # written, so a corrected test would have re-run setup on every start.
        if os.path.exists(INIT_MARKER_FILE):
            print("SSHPortManager already initialized, skipping.")
            return
        ssh_port=int(ssh_port)

        """Prepare SSHD settings."""
        cls.ensure_user(SSH_USER)
        cls.ensure_ssh_dir(SSH_USER)

        # Install openssh-server if missing
        subprocess.run("apt-get update && apt-get install -y openssh-server",
                       shell=True, check=True)

        # Ensure sshd_config allows needed features
        with open(SSHD_CONFIG, "a") as f:
            f.write(f"\nPort {ssh_port}\n")        
            f.write("\nPermitRootLogin no\n")
            f.write("PasswordAuthentication no\n")
            f.write("AllowTcpForwarding yes\n")
            f.write("PermitTTY yes\n")
            f.write("Subsystem sftp /usr/lib/openssh/sftp-server\n")
        
        os.makedirs("/var/run/sshd", exist_ok=True)
        # A container has no systemd, so `systemctl restart sshd` fails. Start
        # the daemon directly; sshd backgrounds itself unless given -D.
        subprocess.run(["/usr/sbin/sshd"], check=True)

        # Record that setup is done, so a restart does not append the same
        # directives to sshd_config again. This write existed but used
        # cls.INIT_MARKER_FILE, which raises, so the marker was never created.
        with open(INIT_MARKER_FILE, "w") as f:
            f.write(str(ssh_port))


