"""The gateway program: where it lives, and getting it there. One program is one avatar's body in OpenSim;
it is not in the plugin's repo (40 MB, and not open source: freeware, with its own LICENSE in its archive), so
it comes from the plugin's releases, or from an archive the person put in user/models/opensim/ by hand. Either way it is unpacked only when its SHA256 is the one
pinned here: this file is signed with the plugin, so the signature covers the program too."""
import hashlib
import platform
import shutil
import time
import sys
import tarfile
import zipfile

from core import paths

VERSION = "0.6.0"
# The plugin repo's release for THIS gateway version, ending in "/". By tag, never "latest": the archive is
# unpacked only when it is the very file pinned below, so a newer gateway under "latest" would be refused.
RELEASES = f"https://github.com/ddxfish/sapphire-opensim-plugin/releases/download/gateway-{VERSION}/"
ARCHIVES = {
    "linux": ("sapphire-gateway-linux-x64.tar.gz", "6f5aa8304e7ebe409705a80558e7cb79084f6e62f4bc81d1918e6910205869f8"),
    "win32": ("sapphire-gateway-win-x64.zip", "5b07a7c7231ad078e14ac95973e9367fab09c84d0045244d4e03f4b4312f4d05"),
}
CAP = 200 * 1024 * 1024          # no archive of ours is near this


class Problem(Exception):
    """A reason fit to show as it is."""


def home():
    return paths.user("models", "opensim")       # user/models is never in a backup: everything here can be fetched again


def _folder():
    return home() / f"gateway-{VERSION}"


def program():
    return _folder() / "sapphire-gateway" / ("sapphire-gateway.exe" if sys.platform == "win32" else "sapphire-gateway")


def ready():
    return program().is_file() and (program().parent / "linden").is_dir()


def archive():
    """(file name, sha256) for this computer. Raises Problem where no gateway is built."""
    if sys.platform not in ARCHIVES or platform.machine().lower() not in ("x86_64", "amd64"):
        raise Problem(f"There is no gateway program for this computer ({sys.platform}, {platform.machine()}). "
                      "It is built for Linux and Windows on x86-64.")
    return ARCHIVES[sys.platform]


def status():
    """What the page shows about the program."""
    try:
        name, _ = archive()
    except Problem as e:
        return {"ready": False, "version": VERSION, "problem": str(e)}
    return {"ready": ready(), "version": VERSION, "archive": name,
            "have_archive": (home() / name).is_file(), "can_download": bool(RELEASES)}


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _download(name, to, tick):
    from core import net
    part = to.with_name(to.name + ".part")
    try:
        with net.get(RELEASES + name, stream=True, timeout=30, allow_redirects=True) as r:
            if r.status_code != 200:
                raise Problem(f"The download answered HTTP {r.status_code}.")
            total, done = int(r.headers.get("content-length") or 0), 0
            if total > CAP:
                raise Problem("The download is far larger than the gateway is. Nothing was kept.")
            with open(part, "wb") as f:
                for block in r.iter_content(1 << 16):
                    done += len(block)
                    if done > CAP:
                        raise Problem("The download is far larger than the gateway is. Nothing was kept.")
                    f.write(block)
                    tick(done, total or None)
        part.replace(to)
    finally:
        part.unlink(missing_ok=True)


def _unpack(file, to):
    """Into an empty folder `to`. Nothing may land outside it."""
    if file.name.endswith(".zip"):
        with zipfile.ZipFile(file) as z:
            z.extractall(to)                             # zipfile drops drive letters, leading slashes and ".." itself
    else:
        with tarfile.open(file) as t:
            t.extractall(to, filter="data")              # refuses links and paths that leave `to`


def _clear(folder):
    """A folder gone, whole. Raises when something in it is held open (Windows: a scanner, a running gateway)."""
    from core.fs_utils import rmtree_robust
    for _ in range(5):
        if not folder.exists():
            return
        rmtree_robust(folder)
        if folder.exists():
            time.sleep(0.4)
    if folder.exists():
        raise OSError(f"{folder.name} is in use and could not be cleared away")


def _into_place(new, folder):
    """A rename of a folder just written: on Windows a scanner may hold a file in it for a moment."""
    for left in range(9, -1, -1):
        try:
            new.replace(folder)
            return
        except OSError:
            if not left:
                raise
            time.sleep(0.4)


def fetch(tick=lambda done, total: None):
    """Make the program ready. Uses the archive already in the folder, else downloads it. Raises Problem."""
    if ready():
        return
    name, want = archive()
    home().mkdir(parents=True, exist_ok=True)
    file, stale = home() / name, False
    for last in (False, True):
        fresh = not file.is_file()
        if fresh:
            if not RELEASES:
                raise Problem(f"There is no download address yet. Put {name} in {home()} and press this again.")
            try:
                _download(name, file, tick)
            except Problem:
                raise
            except Exception as e:
                raise Problem((f"The {name} that was here is not gateway {VERSION}'s (it was set aside as .refused), and the right one "
                               if stale else "The gateway ") + f"could not be downloaded ({type(e).__name__}: {' '.join(str(e).split())[:120]}).")
        if _sha256(file) == want:
            break
        file.replace(file.with_name(file.name + ".refused"))        # kept to look at, never unpacked, never tried again
        if fresh or last or not RELEASES:
            raise Problem(f"{name} is not the file this plugin was made for (its SHA256 does not match), so it was not "
                          "unpacked. It was set aside as .refused.")
        stale = True
        # An archive that was here already and is not this version's (the plugin was updated, and the last
        # gateway's archive carries the same name): the right one is fetched in this same press.
    new = home() / f"gateway-{VERSION}.new"
    try:
        _clear(new)
        new.mkdir()
        _unpack(file, new)
        _clear(_folder())
        _into_place(new, _folder())
    except Exception as e:
        shutil.rmtree(new, ignore_errors=True)
        raise Problem(f"{name} could not be unpacked ({type(e).__name__}: {e}).")
    if not ready():
        raise Problem(f"{name} was unpacked, but the program is not where it should be ({program()}).")
    if sys.platform != "win32":
        program().chmod(0o755)
    file.unlink(missing_ok=True)                           # unpacked: the next version's archive will carry this very name
    for older in home().glob("gateway-*"):                 # an earlier version's unpacked folder does not stay for ever
        if older.is_dir() and older != _folder():
            shutil.rmtree(older, ignore_errors=True)       # in use by an avatar still running it: the next fetch
