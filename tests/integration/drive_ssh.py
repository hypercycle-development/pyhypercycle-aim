"""Drive SSHPortManager inside a privileged container.

The interesting check is that a key issued to one user lands in THAT user's
authorized_keys. Every key used to be written to the hardcoded `access` account
whatever username was asked for, so a shell-enabled `manager` key ended up in the
restricted account.

Needs root, apt and a real filesystem, so it runs in a container. Exits non-zero
on the first failure. Run via tests/integration/run_ssh.sh.
"""
import os
import pwd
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


def keys_of(username):
    path = f"/home/{username}/.ssh/authorized_keys"
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [l.strip() for l in f if l.strip()]


@check
def init_runs_at_all():
    from pyhypercycle_aim.ssh_port_manager import SSHPortManager, INIT_MARKER_FILE
    # This used to raise AttributeError: INIT_MARKER_FILE is a module constant,
    # and init read it off the class.
    SSHPortManager.init(ssh_port=4001)
    return say(os.path.exists(INIT_MARKER_FILE),
               "init() runs and records its marker")


@check
def init_is_idempotent():
    from pyhypercycle_aim.ssh_port_manager import SSHPortManager, SSHD_CONFIG
    before = open(SSHD_CONFIG).read().count("AllowTcpForwarding")
    SSHPortManager.init(ssh_port=4001)
    after = open(SSHD_CONFIG).read().count("AllowTcpForwarding")
    # The old code never wrote the marker, so a second call would have appended
    # the whole config block again.
    return say(before == after,
               "a second init() does not re-append sshd config",
               f"{before} -> {after}")


@check
def sshd_is_running():
    out = subprocess.run(["pgrep", "-x", "sshd"], capture_output=True)
    return say(out.returncode == 0,
               "sshd is running (started without systemd)")


@check
def a_key_issued_to_access_lands_in_access():
    from pyhypercycle_aim.ssh_port_manager import SSHPortManager as S
    pem = S.allow_access(ports=[4000], shell=False, username="access")
    ok = say(pem.startswith("-----BEGIN"), "allow_access returns a private key")
    ok &= say(len(keys_of("access")) == 1, "the key is in access's authorized_keys",
              f"{len(keys_of('access'))} key(s)")
    ok &= say("no-pty" in keys_of("access")[0],
              "a shell-less key carries the restricting options")
    return ok


@check
def a_key_issued_to_manager_lands_in_manager():
    from pyhypercycle_aim.ssh_port_manager import SSHPortManager as S
    before_access = len(keys_of("access"))
    pem = S.allow_access(ports=None, shell=True, username="manager")
    ok = say(pem.startswith("-----BEGIN"), "allow_access returns a private key for manager")
    # The bug: this key used to be appended to access's file instead.
    ok &= say(len(keys_of("manager")) == 1,
              "the manager key is in manager's authorized_keys",
              f"{len(keys_of('manager'))} key(s)")
    ok &= say(len(keys_of("access")) == before_access,
              "access's authorized_keys is untouched",
              f"{before_access} -> {len(keys_of('access'))}")
    ok &= say("no-pty" not in keys_of("manager")[0],
              "a shell-enabled key carries no pty restriction")
    return ok


@check
def authorized_keys_is_owned_by_its_user():
    ok = True
    for username in ("access", "manager"):
        path = f"/home/{username}/.ssh/authorized_keys"
        want = pwd.getpwnam(username).pw_uid
        got = os.stat(path).st_uid
        # These used to be chowned to the caller, which is root; sshd refuses a
        # key file the account cannot read.
        ok &= say(got == want, f"{username}'s authorized_keys is owned by {username}",
                  f"uid {got}, wanted {want}")
    return ok


@check
def list_users_returns_the_users():
    from pyhypercycle_aim.ssh_port_manager import SSHPortManager as S
    res = S.list_users(["access", "manager"])
    # list_users overwrote its own argument with {}, so the filter matched
    # nothing and it always returned {}.
    ok = say(set(res) == {"access", "manager"}, "list_users() with a filter returns both",
             str(sorted(res)))
    ok &= say(all(len(v) == 1 for v in res.values()),
              "each listed user has their key")
    unfiltered = S.list_users()
    ok &= say({"access", "manager"} <= set(unfiltered),
              "list_users() with no filter includes both", str(sorted(unfiltered)))
    ok &= say(S.list_users(["access"]) and set(S.list_users(["access"])) == {"access"},
              "the filter actually restricts")
    return ok


@check
def remove_key_removes_from_the_right_user():
    from pyhypercycle_aim.ssh_port_manager import SSHPortManager as S
    manager_key = keys_of("manager")[0].split()[-2]  # the base64 blob
    before_access = len(keys_of("access"))
    S.remove_key(manager_key, username="manager")
    ok = say(len(keys_of("manager")) == 0, "the manager key is gone")
    ok &= say(len(keys_of("access")) == before_access,
              "access's keys are untouched by removing manager's")
    return ok


@check
def a_non_alphanumeric_username_is_refused():
    from pyhypercycle_aim.ssh_port_manager import SSHPortManager as S
    from pyhypercycle_aim.exceptions import SSHPortManagerError
    try:
        S.ensure_ssh_dir("../root")
    except SSHPortManagerError:
        # This used to raise TypeError, because it called SSHPortManager(...)
        # rather than SSHPortManagerError(...).
        return say(True, "ensure_ssh_dir refuses a traversing username properly")
    except Exception as e:
        return say(False, "ensure_ssh_dir refuses a traversing username properly",
                   f"raised {type(e).__name__} instead")
    return say(False, "ensure_ssh_dir refuses a traversing username properly",
               "nothing raised")


def main():
    print("SSHPortManager integration checks (privileged container)\n")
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
