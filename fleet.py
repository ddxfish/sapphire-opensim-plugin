"""The keeper of the avatars. One gateway process is one avatar's body (gateway.py has the program).
An avatar is in-world while a Triggers > Realtime rule on `opensim_presence` names it and it has a chat to
live in: the keeper's loop makes what runs match that, every few seconds and whenever it is poked. Level
triggered, so a process that fell over, a rule switched off and a restart of Sapphire are all repaired by
the next look.

Cannot live anywhere = out of the world. A rule outside its hours, a rule changed by an API key and not yet
saved from the browser, a chat that is gone, renamed or private: each takes her out (and leaves no process
running) until it is put right. The page says which.

The gateway's own rules this follows: one login at a time, never
together; /shutdown before any kill, or the grid keeps a stale session; the key rides on every request and
never leaves this module."""
import importlib
import logging
import os
import re
import shutil
import socket
import threading
import time

from core import acting
from core.paths import PROJECT_ROOT
from core.process_manager import ProcessManager

gateway = importlib.import_module("plugins.opensim.gateway")
Problem = gateway.Problem
logger = logging.getLogger(__name__)

NAME = "opensim"
SOURCE = "opensim_presence"
HOST = "127.0.0.1"                         # where a gateway listens and is spoken to: one name for both
LOOK = 5                                   # seconds between the keeper's looks
START_WAIT = 40                            # seconds a fresh process has to answer (a first run is scanned by antivirus)
RETRY = {"presence": 10, "no connection": 30, "busy": 5, "reconnecting": 10}   # by the gateway's reason
RETRY_OTHER = 60
RETRY_MAX = 600                            # a login refused again and again is asked for less and less often
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")               # an avatar's id here: also its folder's name
RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])$")  # not a folder Windows will make
PART_RE = re.compile(r"^[^\s/\\]{1,31}$")                        # a first or a last name, as a grid knows it

_loader = None
_thread = None
_gen = 0                                   # which keeper is the live one: an older one that wakes up late stops
_poke = threading.Event()
_bodies = {}                               # avatar id -> Body. The live keeper's thread alone adds and removes.
_turn = 0                                  # whose turn the look's one login is: the slot goes round


def _stale(gen):
    return gen != _gen


# --- the avatars the person added -------------------------------------------------

def accounts():
    """{id: {first, last, grid, configured, rev}} as the plugin's state holds it. Never a password."""
    if _loader is None:
        return {}
    got = _loader.get_plugin_state(NAME).get("accounts", {})
    return {k: v for k, v in got.items() if isinstance(v, dict)} if isinstance(got, dict) else {}


def full_name(acct):
    return f"{acct.get('first') or ''} {acct.get('last') or ''}".strip()


def _password(scope):
    from core import plugin_settings
    return plugin_settings.account_secret(NAME, scope, "password")


# --- one body ---------------------------------------------------------------------

def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _read_key(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return next((line[4:].strip() for line in f if line.startswith("KEY=")), "")
    except OSError:
        return ""


def _last_line(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = [l.strip() for l in f.read().splitlines() if l.strip() and not l.lstrip().startswith("{")]     # (events are JSON lines)
        return lines[-1][:200] if lines else ""
    except OSError:
        return ""


class Body:
    """One avatar: its process, its address, where it stands with the grid.
    state: down | out (running, logged out) | in | back (dropped, logging back in by itself) | refused | problem."""

    def __init__(self, scope, rev=None):
        self.scope = scope
        self.rev = rev                     # the saved row this body is for: saved again = another body
        self.dir = gateway.home() / "avatars" / scope
        self.pm = None
        self.base = ""
        self.key = ""
        self.agent_id = ""                 # her avatar id on the grid, from the login
        self.chat = ""                     # the chat she lives in (mind.home)
        self.state, self.detail, self.region = "down", "", ""
        self.wait_until = 0.0              # no start and no login before this (time.monotonic)
        self.held = False                  # the grid refused the name or password: nothing more until the avatar is saved again
        self.fails = 0                     # logins in a row that did not get her in
        self.crashes = 0                   # times in a row the process was found gone
        self.silent = 0                    # looks in a row a running process did not answer
        self.voice = {}                    # her gateway's word on live voice: {available, connected, error}
        self.voice_sent, self.voice_sent_at = None, 0.0     # the voice switch as it was last pushed to her gateway
        self.muted = None                  # the avatar ids her gateway was told not to listen to on voice

    def running(self):
        return bool(self.pm and self.pm.is_running())

    def start(self, live=lambda: True):
        """Process up and answering. Raises Problem, and leaves no process behind when it does."""
        self.dir.mkdir(parents=True, exist_ok=True)
        self.base = f"http://{HOST}:{_free_port()}/"
        self.key = ""
        self.voice, self.muted = {}, None  # a new process knows nothing of the last one's mute list
        exe = gateway.program()
        self.pm = ProcessManager(exe, f"opensim-{self.scope}", PROJECT_ROOT, command_args=[
            str(exe), "--listen", self.base, "--data", str(self.dir), "--parent", str(os.getpid())])
        if not self.pm.start():
            self.pm = None
            if not exe.is_file():
                raise Problem("The gateway program is not in its folder any more (an antivirus may have removed "
                              "it). Press Get the gateway on this page.")
            raise Problem("The gateway program could not be started: Sapphire's log says why. An antivirus or an "
                          "application control policy may be blocking it.")
        end = time.monotonic() + START_WAIT
        while time.monotonic() < end and live():
            if not self.pm.is_running():                       # exit code 1 at once: its one line says why
                said, self.pm = _last_line(self.pm.log_file), None
                raise Problem(said or "The gateway stopped as soon as it started.")
            self.key = _read_key(self.dir / "gateway.env")
            if self.key:
                try:
                    if self.call("status", get=True, timeout=3)[0] == 200:
                        if live():
                            return
                        break                                  # the fleet was shut down while this one came up
                except OSError:
                    pass                                       # not listening yet
            time.sleep(0.2)
        self.stop()                                            # never a process left with nobody keeping it
        raise Problem("The gateway started but never answered.")

    def call(self, path, body=None, get=False, timeout=30):
        """(HTTP status, reply dict). Raises OSError when nothing answers."""
        from core import net
        for again in (True, False):
            r = net.request("GET" if get else "POST", self.base + path, json=None if get else (body or {}),
                            headers={"Authorization": f"Bearer {self.key}"}, timeout=timeout)
            if r.status_code == 401 and again:                 # the key file was written after it was read
                key = _read_key(self.dir / "gateway.env")
                if key and key != self.key:
                    self.key = key
                    continue
            break
        try:
            reply = r.json()
        except ValueError:
            reply = None
        return r.status_code, reply if isinstance(reply, dict) else {"error": " ".join((r.text or "").split())[:200]}

    def _later(self, base):
        self.fails += 1
        wait = min(base * 2 ** min(self.fails - 1, 7), RETRY_MAX)
        self.wait_until = time.monotonic() + wait
        return wait

    def login(self, acct, password):
        """One attempt. Sets state, detail and when the next may be made."""
        try:
            code, reply = self.call("login", {"grid": str(acct.get("grid") or ""), "first": str(acct.get("first") or ""),
                                              "last": str(acct.get("last") or ""), "password": password}, timeout=90)
        except OSError:
            wait = self._later(30)
            self.state, self.detail = "out", f"The login got no answer in time. Trying again in {wait} seconds."
            return
        reason = str(reply.get("reason") or "")
        if code == 200 or reason == "logged_in":
            self.state, self.detail, self.region = "in", "", str(reply.get("region") or self.region)
            self.agent_id = str(reply.get("id") or self.agent_id)
            self.fails = self.crashes = 0
            logger.info(f"[OPENSIM] {self.scope} is in-world")
        elif reason == "key":
            self.held, self.state = True, "refused"
            self.detail = "The grid refused this name or password. Save the avatar again to try once more."
            _say_refused(full_name(acct) or self.scope, self.scope)
        else:
            wait = self._later(RETRY.get(reason, RETRY_OTHER))
            self.state = "out"
            said = str(reply.get("error") or reason or code)[:160]
            self.detail = {"presence": "The grid still holds her last session.",
                           "no connection": "The grid cannot be reached.",
                           "busy": "", "reconnecting": "",
                           }.get(reason, ("The gateway would not take the login: " if code in (400, 401, 409)
                                          else "The grid said no: ") + said)
            if self.detail:
                self.detail += f" Trying again in {wait} seconds."

    def stop(self):
        """Out of the world, then gone. /shutdown first: a killed gateway leaves a session the grid holds on to."""
        _mind().leave(self.scope)
        pm, self.pm = self.pm, None
        if pm is not None:
            if pm.is_running() and self.key:
                for path in ("shutdown", "logout"):             # the second only when the first got no answer:
                    try:                                        # on Windows the kill below is hard, with no logout in it
                        self.call(path, timeout=15)             # the gateway's notes: a second or two, allow 15
                        if path == "shutdown":
                            pm.process.wait(timeout=15)
                        break
                    except Exception:
                        continue
            pm.stop()
        self.state, self.detail, self.region = "down", "", ""


def _mind():
    return importlib.import_module("plugins.opensim.mind")      # it imports this module: asked for late


def _say_refused(who, scope):
    try:
        from core.notify import notify
        notify(f"OpenSim: {who} could not log in", level="warning", source=NAME, key=f"opensim-refused-{scope}",
               body="The grid refused the name or password. Check them in Settings > Plugins > OpenSim.")
    except Exception as e:
        logger.debug(f"[OPENSIM] the refusal could not be put in the notification center: {e}")


# --- the keeper -------------------------------------------------------------------

def _stop_all(bodies):
    """Several at once: each may take seconds to leave the grid."""
    threads = [threading.Thread(target=b.stop, name=f"opensim-stop-{b.scope}", daemon=True) for b in bodies]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=50)


def _logs():
    from core import paths
    return paths.user("logs")


def _sweep(accts):
    """What an avatar that was removed left behind goes too: its data folder (a key file and a texture
    cache) and its gateway's log, which holds what other people said around it. Only avatars the page's
    delete wrote down (`removed`): a state that cannot be read names none, and nothing is deleted."""
    state = _loader.get_plugin_state(NAME)
    for scope in [s for s in (state.get("removed", []) or []) if isinstance(s, str) and ID_RE.match(s)]:
        if scope in _bodies:
            continue                                  # still leaving the grid
        if scope not in accts:                        # added again under the same id: nothing of hers goes
            folder = gateway.home() / "avatars" / scope
            shutil.rmtree(folder, ignore_errors=True)
            try:
                for f in _logs().glob(f"opensim-{scope}.log*"):
                    f.unlink(missing_ok=True)
            except OSError:
                continue                              # held open still (Windows): the next look tries again
            if folder.exists():
                continue
            for key in ("keeps", "outfits"):          # what she kept of people, and which clothes were hers
                state.update_with_lock(key, lambda rows: {k: v for k, v in (rows or {}).items() if k != scope} if isinstance(rows, dict) else {}, {})
        state.update_with_lock("removed", lambda r: [x for x in (r or []) if x != scope], [])


def _out(b, why):
    """She has no chat to live in, or no rule that answers: out of the world, and no process until that changes."""
    if b.running() or b.pm is not None:
        b.stop()
    else:
        _mind().leave(b.scope)
    b.chat = ""
    b.state, b.detail = "problem", why


def _tend(b, acct, may_login, live=lambda: True):
    """Make one wanted avatar's body match. True when a login was tried (a look makes one at most)."""
    now = time.monotonic()
    try:
        task = _loader.get_enabled_daemon_task(SOURCE, b.scope)
        if task is None:
            raise Problem("Her rule is not answered right now: it is outside its hours, or it was changed by an "
                          "API key and has to be saved from the browser once. She is out of the world until then.")
        b.chat = _mind().home(b.scope, task)             # before any process: no chat to live in, no avatar in-world
    except Problem as e:
        _out(b, str(e))
        return False
    try:
        if not b.running():
            if b.pm is not None:                         # it was up and is gone
                said, b.pm = _last_line(b.pm.log_file), None
                _mind().leave(b.scope)
                b.crashes += 1
                b.wait_until = now + min(5 * 2 ** b.crashes, 300)
                b.state, b.region = "problem", ""
                b.detail = "The gateway stopped by itself" + (f": {said}" if said else ".") + " It is started again shortly."
            if now < b.wait_until or not live():
                return False
            b.start(live)
            b.state, b.detail, b.silent = "out", "", 0
        _mind().attend(b, full_name(acct), b.chat, str(acct.get("grid") or ""))
        code, st = b.call("status", get=True, timeout=5)
        if code != 200:
            raise OSError(f"status answered {code}")
        b.silent = 0
        if b.state != "problem":
            b.crashes = 0                                # up and answering: the next fall starts its waits from the beginning
        b.voice = st.get("voice") if isinstance(st.get("voice"), dict) else {}
        want = bool(_mind()._settings().get("live_voice", False))
        if isinstance(st.get("settings"), dict) and st["settings"].get("voice") in (True, False) and st["settings"]["voice"] is not want \
                and (b.voice_sent != want or now - b.voice_sent_at > 60):
            b.voice_sent, b.voice_sent_at = want, now
            try:                                         # the page's switch is her gateway's: join voice, or stay out
                b.call("admin/config", {"voice": want}, timeout=20)
            except OSError:
                pass                                     # (slow to take it is not dead: asked again in a minute)
        if st.get("online"):
            b.state, b.detail, b.crashes = "in", "", 0
            b.region = str((st.get("state") or {}).get("region") or b.region)
            return False
        if st.get("reconnecting"):
            b.state, b.detail = "back", "She was dropped and is logging back in by herself."
            return False
        if b.state in ("in", "back"):
            b.state, b.region = "out", ""
        if b.held or now < b.wait_until or not may_login or not live():
            return False
        password = _password(b.scope)
        if not password:
            # Not held for good: the store answers with nothing for a few seconds after a missed read, too.
            b.state, b.wait_until = "refused", now + 60
            b.detail = "This avatar has no password this computer can read. Save the avatar again with its password."
            return False
        b.login(acct, password)
        return True
    except Problem as e:
        b.crashes += 1                                   # (a missing library, a blocked exe: every 30 s for ever was a log a minute)
        b.state, b.detail, b.wait_until = "problem", str(e), now + min(30 * 2 ** min(b.crashes - 1, 5), RETRY_MAX)
    except OSError:
        b.silent += 1
        b.state, b.detail, b.wait_until = "problem", "The gateway is not answering.", now + 10
        if b.silent >= 3 and b.running():                # alive and deaf: nothing mends that but a new process
            logger.warning(f"[OPENSIM] {b.scope}: the gateway stopped answering, starting it again")
            b.stop()
            b.state, b.detail = "problem", "The gateway stopped answering and is being started again."
    return False


def look(gen=None):
    """One look of the keeper."""
    global _turn
    gen = _gen if gen is None else gen
    live = lambda: not _stale(gen)
    accts = accounts()
    armed = _loader.active_daemon_accounts(SOURCE) if _loader else set()
    want = sorted(s for s in accts if s in armed)
    gone = [b for s, b in list(_bodies.items()) if s not in want or b.rev != accts[s].get("rev")]
    for b in gone:
        del _bodies[b.scope]
    if gone:
        _stop_all(gone)
    _sweep(accts)
    if want and not gateway.ready():
        for b in list(_bodies.values()):              # the program is gone (an antivirus took it): nothing starts, but a
            if b.pm is not None and not b.running():  # gateway that died with it is not left on the page as in-world
                b.pm = None
                _mind().leave(b.scope)
                b.state, b.region, b.detail = "problem", "", "The gateway program is not here any more. Press Get the gateway."
        return                                        # public() says the program is missing
    tried = False
    at = _turn % len(want) if want else 0
    _turn += 1
    for scope in want[at:] + want[:at]:               # the one login of a look goes round: no avatar holds the slot
        if not live():
            return
        b = _bodies.get(scope)
        if b is None:
            b = _bodies[scope] = Body(scope, accts[scope].get("rev"))
        with acting.unless_someone(acting.account_owner(NAME, scope), NAME):
            tried = _tend(b, accts[scope], not tried, live) or tried
    if not live():
        return
    _mute()
    try:
        if _loader.get_plugin_state(NAME).get("carried"):
            _mind().tidy({b.chat for b in _bodies.values() if b.chat})
    except Exception:
        logger.exception("[OPENSIM] tidying the chats she left failed")


def _mute():
    """On live voice our avatars do not listen to each other: they have each other's words as text, and a voice
    heard is a turn. Each gateway keeps the whole list while it runs, so it is sent when it changes."""
    ids, accts = {s: b.agent_id for s, b in _bodies.items() if b.agent_id}, accounts()
    for scope, b in list(_bodies.items()):
        want = sorted({i for s, i in ids.items() if s != scope} | set(_mind().machine_ids((accts.get(scope) or {}).get("grid"))))
        if b.state != "in" or b.muted == want:
            continue
        try:
            if 200 <= b.call("voice_mute", {"ids": want}, timeout=5)[0] < 500:
                b.muted = want                        # (a gateway that will not take it is not asked at every look)
        except OSError:
            pass                                      # the next look says so, and tries again


def _run(gen):
    for _ in range(16):                               # let the boot finish: the scheduler names the armed avatars
        if _stale(gen):
            return
        time.sleep(0.5)
    while not _stale(gen):
        try:
            look(gen)
        except Exception:
            logger.exception("[OPENSIM] the keeper's look failed")
        _poke.wait(LOOK)
        _poke.clear()


def start(loader):
    global _loader, _thread, _gen
    _loader = loader
    _gen += 1
    _thread = acting.house(_run, args=(_gen,), name="opensim-keeper")
    _thread.start()
    importlib.import_module("plugins.opensim.town").start()


def shutdown():
    """Every avatar out of the world and every process gone. A keeper still inside a slow login when this
    returns finds itself stale and starts nothing more (Body.start stops what it started)."""
    global _thread, _gen
    _gen += 1
    _poke.set()
    importlib.import_module("plugins.opensim.town").stop()
    t, _thread = _thread, None
    if t is not None and t is not threading.current_thread():
        t.join(timeout=10)
    bodies = list(_bodies.values())
    _bodies.clear()
    _stop_all(bodies)
    try:
        if _loader is not None and _loader.get_plugin_state(NAME).get("carried"):
            _mind().tidy(set())                       # her tools do not stay on a chat while the plugin is off
    except Exception as e:
        logger.debug(f"[OPENSIM] her tools were not taken off the chats at shutdown: {e}")


# --- for the page ------------------------------------------------------------------

def saved(scope):
    """The person saved this avatar: the keeper sees the row's new `rev` and her body starts over with it."""
    _poke.set()


def poke():
    _poke.set()


_fetching = threading.Lock()


def fetch():
    """Get the gateway program on a thread of its own, with a row in the notification center.
    False when one is already running."""
    if not _fetching.acquire(blocking=False):
        return False

    def work():
        try:
            from core.notify import progress
            with progress("Getting the OpenSim gateway", source=NAME, done_title="The OpenSim gateway is ready",
                          failed_title="The OpenSim gateway could not be made ready") as p:
                gateway.fetch(p.bytes)
            _poke.set()
        except Exception as e:
            logger.warning(f"[OPENSIM] the gateway program was not made ready: {e}")
        finally:
            _fetching.release()

    acting.spawn(work, name="opensim-fetch").start()
    return True


def fetching():
    return _fetching.locked()


def public():
    """Every avatar the person added, with how it is. No key, no password.
    `value` and `label` are what the rule editor's Avatar list reads."""
    armed = _loader.active_daemon_accounts(SOURCE) if _loader else set()
    out = []
    for scope, acct in sorted(accounts().items()):
        b = _bodies.get(scope)
        who = full_name(acct)
        row = {"scope": scope, "value": scope, "label": who or scope, "name": who,
               "first": str(acct.get("first") or ""), "last": str(acct.get("last") or ""),
               "grid": str(acct.get("grid") or ""), "configured": bool(acct.get("configured")),
               **{key: str(acct.get(key) or "") for key in ("about", "job", "job_place", "job_hours", "wants", "home")},
               "all_tools": acct.get("all_tools") is True,
               "armed": scope in armed, "state": b.state if b else "down", "chat": b.chat if b else "",
               "detail": b.detail if b else "", "region": b.region if b else "",
               "voice": bool(b and b.state == "in" and b.voice.get("connected"))}
        if b and b.state == "in" and b.voice.get("available") and not b.voice.get("connected") and b.voice.get("error") and not row["detail"]:
            row["detail"] = f"She is not on live voice: {' '.join(str(b.voice['error']).split())[:160]}"
        if scope in armed and b is None and not gateway.ready():
            row["detail"] = "The gateway program is not here yet."
        ear = _mind().ear(scope)
        left = (ear.hush_until - time.monotonic()) if ear is not None else 0
        if left > 0 and not row["detail"]:
            row["detail"] = (f"Quiet for {max(1, round(left / 60))} more min: she had answered others too many times in too "
                             "short a while. A word from you in-world ends it.")
        if ear is not None and ear.failed[0] >= 2 and not row["detail"]:      # in-world and mute: the owner should know why
            row["detail"] = f"Her last {ear.failed[0]} turns failed, so she is not answering: {ear.failed[1]}"
        out.append(row)
    return out
