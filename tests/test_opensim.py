"""OpenSim step 1: the program fetcher, the avatars' keeper and the page's routes. No gateway runs, no grid,
no store: bodies are fakes, the state and the secret store are stand-ins, the program folder is tmp_path.

The root conftest's guard refuses any walk through user/, so run these with the plugin as pytest's root:
  PYTHONPATH=. python -m pytest -p no:cacheprovider --noconftest --rootdir=user/plugins/opensim user/plugins/opensim/tests
(Windows: `set PYTHONPATH=.` in cmd, `$env:PYTHONPATH="."` in PowerShell, then the same command.)"""
import hashlib
import importlib.util
import io
import pathlib
import tarfile

import pytest

from plugins.opensim import fleet, gateway, mind


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Nothing here may reach the install: the program folder and the logs folder are tmp_path's."""
    (tmp_path / "logs").mkdir()
    monkeypatch.setattr(gateway, "home", lambda: tmp_path)
    monkeypatch.setattr(fleet, "_logs", lambda: tmp_path / "logs")
    monkeypatch.setattr(gateway, "RELEASES", "")           # no test reaches the network: a download is a stand-in or nothing
    return tmp_path


# --- the program ---------------------------------------------------------------------

def _tar(members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


GOOD = [("sapphire-gateway/sapphire-gateway", b"program"), ("sapphire-gateway/linden/trees.xml", b"<x/>")]


def _pin(monkeypatch, home, data, sha=None):
    (home / "gw.tar.gz").write_bytes(data)
    monkeypatch.setattr(gateway, "archive", lambda: ("gw.tar.gz", sha or hashlib.sha256(data).hexdigest()))
    monkeypatch.setattr(gateway, "program", lambda: gateway._folder() / "sapphire-gateway" / "sapphire-gateway")


def test_fetch_unpacks_an_archive_that_is_here(home, monkeypatch):
    _pin(monkeypatch, home, _tar(GOOD))
    assert not gateway.ready()
    (home / "gateway-0.0.1" / "sapphire-gateway").mkdir(parents=True)      # an earlier version's folder
    (home / "avatars" / "one").mkdir(parents=True)
    gateway.fetch()
    assert gateway.ready() and gateway.program().read_bytes() == b"program"
    assert not (home / f"gateway-{gateway.VERSION}.new").exists()
    assert not (home / "gateway-0.0.1").exists() and (home / "avatars" / "one").is_dir()
    assert not (home / "gw.tar.gz").exists()               # unpacked: the next version's archive carries the same name


def test_fetch_refuses_a_file_with_another_sha(home, monkeypatch):
    _pin(monkeypatch, home, _tar(GOOD), sha="0" * 64)
    with pytest.raises(gateway.Problem, match="SHA256"):
        gateway.fetch()
    assert not gateway.ready() and not gateway._folder().exists()
    assert (home / "gw.tar.gz.refused").exists() and not (home / "gw.tar.gz").exists()


def test_an_archive_left_from_another_version_is_set_aside_and_the_right_one_fetched(home, monkeypatch):
    """The plugin was updated and the last gateway's archive, of the same name, is still in the folder: one press."""
    good = _tar(GOOD)
    _pin(monkeypatch, home, b"the last version's archive", sha=hashlib.sha256(good).hexdigest())
    fetched = []
    monkeypatch.setattr(gateway, "RELEASES", "https://releases.example/gateway-9/")
    monkeypatch.setattr(gateway, "_download", lambda name, to, tick: (fetched.append(name), to.write_bytes(good)))
    gateway.fetch()
    assert gateway.ready() and fetched == ["gw.tar.gz"] and (home / "gw.tar.gz.refused").read_bytes() == b"the last version's archive"
    assert not (home / "gw.tar.gz").exists()
    # what was downloaded and is still not the pinned file is refused, and not fetched a second time
    import shutil
    shutil.rmtree(gateway._folder())
    monkeypatch.setattr(gateway, "_download", lambda name, to, tick: (fetched.append(name), to.write_bytes(b"something else")))
    with pytest.raises(gateway.Problem, match="SHA256"):
        gateway.fetch()
    assert fetched == ["gw.tar.gz"] * 2 and not gateway.ready()


def test_fetch_never_writes_outside_its_folder(home, monkeypatch):
    _pin(monkeypatch, home, _tar(GOOD + [("../escaped", b"x")]))
    with pytest.raises(gateway.Problem, match="unpacked"):
        gateway.fetch()
    assert not (home / "escaped").exists() and not (home.parent / "escaped").exists()
    assert not gateway._folder().exists()


def _zip(members):
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in members:
            z.writestr(name, data)
    return buf.getvalue()


def test_fetch_on_windows_unpacks_the_zip_and_finds_the_exe(home, monkeypatch):
    """The only path a Windows install runs. Nothing covered it."""
    data = _zip([("sapphire-gateway/sapphire-gateway.exe", b"MZ"), ("sapphire-gateway/linden/trees.xml", b"<x/>"),
                 ("../escaped", b"x")])
    (home / "gw.zip").write_bytes(data)
    monkeypatch.setattr(gateway.sys, "platform", "win32")
    monkeypatch.setattr(gateway, "archive", lambda: ("gw.zip", hashlib.sha256(data).hexdigest()))
    assert gateway.program().name == "sapphire-gateway.exe"
    gateway.fetch()
    assert gateway.ready() and gateway.program().read_bytes() == b"MZ"
    assert not (home / "escaped").exists() and not (home.parent / "escaped").exists()
    assert gateway.ARCHIVES["win32"][0].endswith(".zip") and gateway.ARCHIVES["linux"][0].endswith(".tar.gz")


def test_fetch_gets_past_what_an_earlier_try_left_and_a_folder_held_for_a_moment(home, monkeypatch):
    """Windows: a scanner holds the fresh folder for a moment, and a failed unpack leaves its folder behind."""
    _pin(monkeypatch, home, _tar(GOOD))
    left = home / f"gateway-{gateway.VERSION}.new"
    (left / "half").mkdir(parents=True)
    (left / "half" / "file").write_text("x")
    monkeypatch.setattr(gateway.time, "sleep", lambda s: None)
    real, tries = pathlib.Path.replace, []

    def held(self, target):
        tries.append(self.name)
        if self.name.endswith(".new") and len(tries) < 3:
            raise PermissionError("in use")
        return real(self, target)

    monkeypatch.setattr(pathlib.Path, "replace", held)
    gateway.fetch()
    assert gateway.ready() and len(tries) == 3 and not left.exists()


def test_a_folder_that_stays_held_is_said_in_words(home, monkeypatch):
    _pin(monkeypatch, home, _tar(GOOD))
    monkeypatch.setattr(gateway.time, "sleep", lambda s: None)
    monkeypatch.setattr(pathlib.Path, "replace", lambda self, target: (_ for _ in ()).throw(PermissionError("in use")))
    with pytest.raises(gateway.Problem, match="could not be unpacked"):
        gateway.fetch()
    assert not gateway.ready()


def test_fetch_without_archive_or_address_says_where_to_put_it(home, monkeypatch):
    monkeypatch.setattr(gateway, "archive", lambda: ("gw.tar.gz", "0" * 64))
    monkeypatch.setattr(gateway, "RELEASES", "")
    with pytest.raises(gateway.Problem, match="gw.tar.gz"):
        gateway.fetch()


# --- the keeper ----------------------------------------------------------------------

class State:
    def __init__(self, rows=None):
        self.data = {"accounts": rows or {}}

    def get(self, key, default=None):
        return self.data.get(key, default)

    def update_with_lock(self, key, fn, default=None):
        self.data[key] = fn(self.data.get(key, default))
        return self.data[key]


class Loader:
    def __init__(self, rows=None, armed=()):
        self.state, self.armed = State(rows), set(armed)

    def get_plugin_state(self, name):
        return self.state

    def active_daemon_accounts(self, source):
        assert source == fleet.SOURCE
        return set(self.armed)

    def get_enabled_daemon_task(self, source, account=None, payload=None):
        return {"id": "t-" + account, "trigger_config": {"account": account}} if account in self.armed else None


class FakeBody(fleet.Body):
    made = []
    answers = {}                       # scope -> list of (code, reply) for /login, last one repeats

    def __init__(self, scope, rev=None):
        super().__init__(scope, rev)
        self.up = self.online = self.deaf = False
        self.logins, self.stops, self.told, self.says = [], 0, [], {}
        FakeBody.made.append(self)

    def running(self):
        return self.up

    def start(self, live=lambda: True):
        self.up = True

    def stop(self):
        self.up = self.online = False
        self.stops += 1
        self.state = "down"

    def call(self, path, body=None, get=False, timeout=30):
        if self.deaf:
            raise OSError("no answer")
        if path == "status":
            return 200, {"online": self.online, "state": {"region": "Harbor"}, **self.says}
        if path in ("voice_mute", "admin/config"):
            self.told.append((path, body))
            return 200, {"ok": True}
        assert path == "login"
        assert "password" in body
        self.logins.append(dict(body))
        queue = FakeBody.answers.get(self.scope) or [(200, {"ok": True, "region": "Harbor"})]
        code, reply = queue.pop(0) if len(queue) > 1 else queue[0]
        self.online = code == 200
        return code, reply


ROWS = {"one": {"first": "Sapphire", "last": "One", "grid": "http://127.0.0.1:8002/", "configured": True},
        "two": {"first": "Sapphire", "last": "Two", "grid": "http://127.0.0.1:8002/", "configured": True}}


@pytest.fixture
def keeper(monkeypatch):
    loader = Loader({k: dict(v) for k, v in ROWS.items()}, armed=("one", "two"))
    FakeBody.made, FakeBody.answers = [], {}
    refused = []
    monkeypatch.setattr(fleet, "_loader", loader)
    monkeypatch.setattr(fleet, "_bodies", {})
    monkeypatch.setattr(fleet, "_turn", 0)
    monkeypatch.setattr(fleet, "Body", FakeBody)
    monkeypatch.setattr(fleet, "_password", lambda scope: "pw-" + scope)
    monkeypatch.setattr(fleet, "_say_refused", lambda who, scope: refused.append(scope))
    attended = []
    monkeypatch.setattr(mind, "home", lambda scope, task: "opensim-" + scope)
    monkeypatch.setattr(mind, "attend", lambda body, who, chat, grid="": attended.append((body.scope, who, chat)))
    monkeypatch.setattr(mind, "leave", lambda scope: None)
    monkeypatch.setattr(mind, "tidy", lambda lived_in: loader.state.data.__setitem__("tidied", sorted(lived_in)))
    loader.attended = attended
    monkeypatch.setattr(gateway, "ready", lambda: True)
    loader.refused = refused
    return loader


def _body(scope):
    return fleet._bodies[scope]


def test_one_login_a_look(keeper):
    fleet.look()
    assert [len(_body(s).logins) for s in ("one", "two")] == [1, 0]
    assert _body("one").state == "in" and _body("two").state == "out" and _body("two").up
    fleet.look()
    assert [len(_body(s).logins) for s in ("one", "two")] == [1, 1]
    assert _body("one").logins[0] == {"grid": "http://127.0.0.1:8002/", "first": "Sapphire", "last": "One", "password": "pw-one"}
    fleet.look()
    assert [len(_body(s).logins) for s in ("one", "two")] == [1, 1]          # both in: nothing more


def test_her_gateways_do_not_listen_to_another_installs_ai_either(keeper, monkeypatch):
    FakeBody.answers = {"one": [(200, {"ok": True, "id": "one-id"})], "two": [(200, {"ok": True, "id": "two-id"})]}
    monkeypatch.setattr(mind, "_settings", lambda: {"live_voice": True})
    monkeypatch.setattr(mind, "_machines", {(mind._grid_key("http://127.0.0.1:8002/"), "bot-id"): "Robin Bot",
                                            (mind._grid_key("http://elsewhere.example:8002/"), "far-id"): "Far Bot"})
    fleet.look(), fleet.look(), fleet.look()
    assert _body("one").told[-1] == ("voice_mute", {"ids": ["bot-id", "two-id"]})      # on her own grid only


def test_on_live_voice_her_avatars_do_not_listen_to_each_other(keeper, monkeypatch):
    """Each gateway is given the others' avatar ids once, and again when who is in-world changes."""
    FakeBody.answers = {"one": [(200, {"ok": True, "id": "one-id"})], "two": [(200, {"ok": True, "id": "two-id"})]}
    monkeypatch.setattr(mind, "_settings", lambda: {"live_voice": True})
    fleet.look()
    assert _body("one").told == [("voice_mute", {"ids": []})]                      # alone so far
    fleet.look(), fleet.look()
    assert _body("one").told[-1] == ("voice_mute", {"ids": ["two-id"]}) and _body("two").told == [("voice_mute", {"ids": ["one-id"]})]
    assert _body("one").muted == ["two-id"] and len(_body("one").told) == 2        # said when it changes, not at every look
    row = {r["scope"]: r for r in fleet.public()}["one"]
    assert row["voice"] is False
    _body("one").says = {"voice": {"available": True, "connected": True, "error": None}, "settings": {"voice": True}}
    fleet.look()
    assert {r["scope"]: r for r in fleet.public()}["one"]["voice"] is True and len(_body("one").told) == 2
    monkeypatch.setattr(mind, "_settings", lambda: {"live_voice": False})          # the page's switch is her gateway's
    fleet.look()
    assert _body("one").told[-1] == ("admin/config", {"voice": False})
    _body("one").says = {"voice": {"available": True, "connected": False, "error": "the voice server refused her"}}
    fleet.look()
    assert "not on live voice: the voice server refused her" in {r["scope"]: r for r in fleet.public()}["one"]["detail"]


def test_she_is_listened_for_from_before_her_login(keeper, monkeypatch):
    """What the grid sends at login (offers made while she was away) is heard only by an ear that is there already."""
    keeper.armed = {"one"}
    order = []
    monkeypatch.setattr(mind, "attend", lambda body, who, chat, grid="": order.append(("attend", who, chat, grid)))
    monkeypatch.setattr(FakeBody, "login", lambda self, acct, password: order.append(("login",)))
    fleet.look()
    assert order == [("attend", "Sapphire One", "opensim-one", "http://127.0.0.1:8002/"), ("login",)]
    assert _body("one").chat == "opensim-one"


def test_no_chat_to_live_in_means_no_login(keeper, monkeypatch):
    keeper.armed = {"one"}
    monkeypatch.setattr(mind, "home", lambda scope, task: (_ for _ in ()).throw(fleet.Problem("that chat is private")))
    fleet.look()
    b = _body("one")
    assert b.state == "problem" and b.detail == "that chat is private" and b.logins == [] and keeper.attended == []
    assert not b.up                                        # and no process waiting for a chat that may never come


def test_a_chat_she_can_no_longer_live_in_takes_her_out_of_the_world(keeper, monkeypatch):
    """'A problem' was only a word on the page: she stayed logged in, hearing and answering."""
    keeper.armed = {"one"}
    fleet.look()
    b = _body("one")
    assert b.state == "in" and b.chat == "opensim-one"
    monkeypatch.setattr(mind, "home", lambda scope, task: (_ for _ in ()).throw(fleet.Problem("that chat went private")))
    fleet.look()
    assert b.stops == 1 and not b.up and b.state == "problem" and b.chat == "" and b.detail == "that chat went private"
    assert keeper.state.data.get("tidied") is None         # nothing was carried, so nothing to tidy


def test_a_rule_that_is_not_answered_takes_her_out_too(keeper, monkeypatch):
    keeper.armed = {"one"}
    fleet.look()
    monkeypatch.setattr(keeper, "get_enabled_daemon_task", lambda source, account=None, payload=None: None)
    fleet.look()                                           # outside its hours, or changed by an API key: still counted as armed
    b = _body("one")
    assert b.stops == 1 and b.state == "problem" and "out of the world" in b.detail


def test_a_keeper_that_was_shut_down_starts_nothing(keeper):
    """A keeper stuck in a slow login woke after shutdown and started gateways nobody owned."""
    fleet.look(gen=fleet._gen - 1)
    assert fleet._bodies == {} and FakeBody.made == []
    keeper.armed = {"one"}
    fleet.look()
    b = _body("one")
    assert fleet._tend(b, ROWS["one"], True, live=lambda: False) is False and len(b.logins) == 1


def test_a_gateway_that_stops_answering_is_started_again(keeper):
    keeper.armed = {"one"}
    fleet.look()
    b = _body("one")
    b.deaf = True
    for n in (1, 2):
        fleet.look()
        assert b.stops == 0 and b.silent == n and b.detail == "The gateway is not answering."
    fleet.look()
    assert b.stops == 1 and "started again" in b.detail


def test_a_gateway_that_keeps_falling_over_is_started_less_and_less_often(keeper, tmp_path):
    import types
    keeper.armed = {"one"}
    fleet.look()
    b = _body("one")
    log = tmp_path / "gw.log"
    log.write_text("line one\nUnhandled exception: boom\n", encoding="utf-8")
    waits = []
    for _ in range(3):
        b.up, b.pm = False, types.SimpleNamespace(is_running=lambda: False, log_file=log)
        before = fleet.time.monotonic()
        fleet.look()
        waits.append(round(b.wait_until - before))
        assert not b.up and b.pm is None and "boom" in b.detail
    assert waits == [10, 20, 40]


def test_a_login_the_grid_keeps_refusing_is_asked_for_less_often(keeper):
    keeper.armed = {"one"}
    FakeBody.answers["one"] = [(403, {"error": "already logged in", "reason": "presence"})]
    waits = []
    for _ in range(3):
        fleet.look()
        b = _body("one")
        waits.append(round(b.wait_until - fleet.time.monotonic()))
        b.wait_until = 0
    assert waits == [10, 20, 40] and len(b.logins) == 3


def test_one_avatar_the_grid_is_busy_with_does_not_keep_the_others_out(keeper):
    FakeBody.answers["one"] = [(409, {"error": "busy", "reason": "busy"})]
    fleet.look()
    _body("one").wait_until = 0                            # 'busy' may be asked again at once: it held the slot for ever
    fleet.look()
    assert _body("two").state == "in"


def test_a_login_that_gets_no_answer_is_one_try_and_is_waited_out(keeper, monkeypatch):
    b = FakeBody("solo")
    monkeypatch.setattr(b, "call", lambda *a, **k: (_ for _ in ()).throw(OSError("timed out")))
    fleet.Body.login(b, ROWS["one"], "pw")
    assert b.state == "out" and "no answer in time" in b.detail and b.wait_until > fleet.time.monotonic() + 20


def test_a_key_written_after_it_was_read_is_read_again(tmp_path, monkeypatch):
    """A slow first run wrote gateway.env after the wait: every call was a 401 shown as 'the grid said no'."""
    from core import net
    import types
    b = fleet.Body("one")
    b.dir = tmp_path
    b.base, b.key = "http://127.0.0.1:1/", ""
    (tmp_path / "gateway.env").write_text("KEY=late\n", encoding="utf-8")
    seen = []

    def request(method, url, json=None, headers=None, timeout=None):
        seen.append(headers["Authorization"])
        ok = headers["Authorization"] == "Bearer late"
        return types.SimpleNamespace(status_code=200 if ok else 401, json=lambda: {"online": False}, text="")

    monkeypatch.setattr(net, "request", request)
    assert b.call("status", get=True) == (200, {"online": False}) and seen == ["Bearer ", "Bearer late"]


def test_a_held_session_is_waited_out(keeper):
    keeper.armed = {"one"}
    FakeBody.answers["one"] = [(403, {"error": "already logged in", "reason": "presence"}), (200, {"region": "Harbor"})]
    fleet.look()
    b = _body("one")
    assert b.state == "out" and "last session" in b.detail and len(b.logins) == 1
    fleet.look()
    assert len(b.logins) == 1                                                # still inside the wait
    b.wait_until = 0
    fleet.look()
    assert len(b.logins) == 2 and b.state == "in" and b.detail == ""


def test_a_refused_password_is_never_tried_again_until_saved(keeper):
    keeper.armed = {"one"}
    FakeBody.answers["one"] = [(403, {"error": "no", "reason": "key"})]
    fleet.look()
    b = _body("one")
    assert b.state == "refused" and b.held and keeper.refused == ["one"]
    for _ in range(3):
        fleet.look()
    assert len(b.logins) == 1 and keeper.refused == ["one"]
    FakeBody.answers["one"] = [(200, {"region": "Harbor"})]
    keeper.state.data["accounts"]["one"]["rev"] = 2        # saved again (routes/api.py stamps every save)
    fleet.saved("one")
    fleet.look()
    assert b.stops == 1 and _body("one") is not b                            # a fresh body, with what was saved
    assert _body("one").state == "in"


def test_no_stored_password_holds_without_asking_the_grid(keeper, monkeypatch):
    keeper.armed = {"one"}
    monkeypatch.setattr(fleet, "_password", lambda scope: "")
    fleet.look()
    assert _body("one").state == "refused" and _body("one").logins == [] and "password" in _body("one").detail
    assert not _body("one").held                           # asked for again in a minute: the store may only have been slow
    fleet.look()
    assert _body("one").logins == []


def test_a_rule_switched_off_takes_her_out(keeper):
    fleet.look(); fleet.look()
    one = _body("one")
    keeper.armed = {"two"}
    fleet.look()
    assert "one" not in fleet._bodies and one.stops == 1 and _body("two").stops == 0


def test_a_removed_avatar_goes_with_her_folder_and_her_log(keeper, home, monkeypatch):
    logs = home / "logs"
    for name in ("opensim-one.log", "opensim-one.log.prev", "opensim-two.log", "sapphire.log", "opensim-Not An Id.log"):
        (logs / name).write_text("x")
    fleet.look()
    one = _body("one")
    one.dir.mkdir(parents=True)
    (one.dir / "gateway.env").write_text("KEY=x")
    del keeper.state.data["accounts"]["one"]
    keeper.state.data["removed"] = ["one"]                 # what the page's delete writes down
    keeper.state.data["keeps"] = {"one": [{"id": 1, "text": "likes pizza"}], "two": [{"id": 2, "text": "hers"}]}
    keeper.state.data["outfits"] = {"one": "sailor in red", "two": "evening in black"}
    fleet.look()
    assert one.stops == 1 and not one.dir.exists() and keeper.state.data["removed"] == []
    assert list(keeper.state.data["keeps"]) == ["two"] and keeper.state.data["outfits"] == {"two": "evening in black"}     # what she kept of people goes with her
    assert sorted(f.name for f in logs.iterdir()) == ["opensim-Not An Id.log", "opensim-two.log", "sapphire.log"]


def test_a_state_that_cannot_be_read_deletes_nothing(keeper, home):
    """The sweep took 'no avatars in the state' as 'every avatar was removed' and deleted every folder."""
    logs = home / "logs"
    (logs / "opensim-one.log").write_text("x")
    folder = home / "avatars" / "one"
    folder.mkdir(parents=True)
    keeper.state.data["accounts"] = {}
    fleet.look()
    assert folder.exists() and (logs / "opensim-one.log").exists()


def test_an_avatar_added_again_under_the_same_id_keeps_her_folder(keeper, home):
    folder = home / "avatars" / "one"
    folder.mkdir(parents=True)
    keeper.state.data["removed"] = ["one"]                 # deleted, and added again before the keeper looked
    fleet.look()
    assert folder.exists() and keeper.state.data["removed"] == []


def test_her_tools_come_off_only_after_the_avatars_were_tended(keeper):
    """The first look after a start took her tools off a picked chat and put them back seconds later."""
    keeper.armed = {"one"}
    keeper.state.data["carried"] = ["krems-chat"]
    fleet.look()
    assert keeper.state.data["tidied"] == ["opensim-one"]  # asked with where she lives now, not with nothing


def test_no_program_starts_nothing_and_says_so(keeper, monkeypatch):
    monkeypatch.setattr(gateway, "ready", lambda: False)
    fleet.look()
    assert fleet._bodies == {} and FakeBody.made == []
    assert all("not here yet" in row["detail"] for row in fleet.public())


def test_a_start_that_fails_is_said_and_waited(keeper, monkeypatch):
    keeper.armed = {"one"}
    monkeypatch.setattr(FakeBody, "start", lambda self, live=None: (_ for _ in ()).throw(fleet.Problem("port taken")))
    fleet.look()
    b = _body("one")
    assert b.state == "problem" and b.detail == "port taken" and b.wait_until > 0 and b.logins == []


def test_the_page_never_gets_a_secret(keeper):
    fleet.look(); fleet.look()
    _body("one").key = "KEYKEYKEYKEYKEYKEY"
    text = repr(fleet.public())
    assert "KEYKEY" not in text and "pw-" not in text
    row = fleet.public()[0]
    assert row["value"] == "one" and row["label"] == "Sapphire One" and row["armed"] and row["state"] == "in"


def test_these_tests_cannot_reach_the_real_logs(home):
    from core import paths
    assert fleet._logs() == home / "logs" and fleet._logs() != paths.user("logs")


def test_key_file_is_read(tmp_path):
    f = tmp_path / "gateway.env"
    f.write_text("ALLOW_GIVE=false\nKEY=abc123\nRECEIVE_FROM=all\n")
    assert fleet._read_key(f) == "abc123" and fleet._read_key(tmp_path / "none") == ""


# --- the page's routes -----------------------------------------------------------------

@pytest.fixture
def api(keeper, monkeypatch):
    from core import plugin_settings
    kept = {}
    monkeypatch.setattr(plugin_settings, "keep_account_secret", lambda p, a, f, v: kept.__setitem__((p, a, f), v) or True)
    monkeypatch.setattr(plugin_settings, "drop_account", lambda p, a: kept.pop((p, a, "password"), None) or True)
    file = pathlib.Path(__file__).parent.parent / "routes" / "api.py"
    spec = importlib.util.spec_from_file_location("_opensim_routes_under_test", file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.kept = kept
    return mod


NEW = {"scope": "juno", "first": "Juno", "last": "Harbor", "grid": "http://127.0.0.1:8002/", "password": "s3cret"}


def test_save_keeps_the_password_out_of_state(api, keeper):
    assert api.save_account(body=dict(NEW)) == {"ok": True}
    assert api.kept[("opensim", "juno", "password")] == "s3cret"
    row = keeper.state.data["accounts"]["juno"]
    assert {k: v for k, v in row.items() if k != "rev" and v != ""} == {"first": "Juno", "last": "Harbor", "grid": NEW["grid"], "configured": True,
                                                                        "all_tools": False}      # off unless the owner ticks it
    assert api.save_account(body=dict(NEW)) == {"ok": True} and keeper.state.data["accounts"]["juno"]["rev"] != row["rev"]
    assert "s3cret" not in repr(keeper.state.data) and "s3cret" not in repr(api.list_accounts())


def test_save_refuses_what_is_missing(api, keeper):
    for change in ({"scope": "Bad Id"}, {"scope": "con"}, {"scope": "lpt1"}, {"first": ""}, {"last": "two words"},
                   {"grid": ""}, {"password": ""}):
        reply, code = api.save_account(body={**NEW, **change})
        assert code == 400 and not reply["ok"], change
    assert "juno" not in keeper.state.data["accounts"] and api.kept == {}


def test_an_empty_password_keeps_the_stored_one(api, keeper):
    api.save_account(body=dict(NEW))
    assert api.save_account(body={**NEW, "password": "", "last": "Watch"}) == {"ok": True}
    assert api.kept[("opensim", "juno", "password")] == "s3cret"
    assert keeper.state.data["accounts"]["juno"]["last"] == "Watch"


def test_a_stored_password_is_never_sent_to_another_grid(api, keeper):
    api.save_account(body=dict(NEW))
    reply, code = api.save_account(body={**NEW, "password": "", "grid": "http://grid.example:8002/"})
    assert code == 400 and "password again" in reply["error"]
    assert keeper.state.data["accounts"]["juno"]["grid"] == NEW["grid"]
    assert api.save_account(body={**NEW, "password": "", "grid": NEW["grid"].rstrip("/")}) == {"ok": True}      # the same grid
    assert api.save_account(body={**NEW, "password": "new", "grid": "http://grid.example:8002/"}) == {"ok": True}


def test_a_password_that_cannot_be_stored_saves_nothing(api, keeper, monkeypatch):
    from core import plugin_settings
    monkeypatch.setattr(plugin_settings, "keep_account_secret", lambda *a: False)
    reply, code = api.save_account(body=dict(NEW))
    assert code == 500 and "juno" not in keeper.state.data["accounts"]


def test_delete_removes_row_and_secret(api, keeper):
    api.save_account(body=dict(NEW))
    assert api.delete_account(scope="juno") == {"ok": True}
    assert "juno" not in keeper.state.data["accounts"] and api.kept == {}
    assert keeper.state.data["removed"] == ["juno"]        # the keeper's sweep takes her folder and her log
    assert api.delete_account(scope="juno")[1] == 404
    api.save_account(body=dict(NEW))
    assert keeper.state.data["removed"] == []              # added again: nothing of hers is swept


def test_the_page_is_told_who_is_known_as_the_owner(api, keeper, monkeypatch):
    monkeypatch.setattr(mind, "owner_name", lambda: "Kim Owner")
    keeper.state.data["owner_ids"] = {"http://127.0.0.1:8002": {"id": "k1", "name": "Kim Owner"}}
    assert api.list_accounts()["owner"] == [{"grid": "http://127.0.0.1:8002", "name": "Kim Owner", "id": "k1", "sure": False}]
    assert api.confirm_owner({"grid": "http://127.0.0.1:8002/", "id": "someone-else"}) == {"ok": True}       # not the one the page showed: nothing
    assert api.list_accounts()["owner"][0]["sure"] is False and api.confirm_owner({"grid": "http://127.0.0.1:8002/"})[1] == 400
    assert api.confirm_owner({"grid": "http://127.0.0.1:8002/", "id": "k1"}) == {"ok": True}
    assert api.list_accounts()["owner"] == [{"grid": "http://127.0.0.1:8002", "name": "Kim Owner", "id": "k1", "sure": True}]
    assert api.forget_owner() == {"ok": True} and api.list_accounts()["owner"] == []
