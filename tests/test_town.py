"""OpenSim: town life. Residents' cards, free time, meetings, the ledger and the board (town.py).
No gateway, no model: bodies record what they are sent. Run as test_opensim.py says."""
import datetime
import importlib.util
import pathlib
import types

import pytest

from plugins.opensim import fleet, life, mind, town

HERE = pathlib.Path(__file__).parent.parent
ROWS = {"ada": {"first": "Ada", "last": "Townie", "grid": "g", "configured": True, "about": "Curious and bookish.",
                "job": "keeps the library", "job_place": "Library", "job_hours": "9-17", "wants": "a reading garden"},
        "bram": {"first": "Bram", "last": "Townie", "grid": "g", "configured": True, "job": "tends the café bar", "wants": "a power plant"},
        "cleo": {"first": "Cleo", "last": "Townie", "grid": "g", "configured": True}}
NOON = datetime.datetime(2026, 12, 25, 12, 0)
JOY = " You are sick of nothing but work and talk: something for the joy of it comes before more of the same."


class State:
    """The plugin's state as core keeps it: ONE lock that a thread cannot take twice. The first stand-in here
    had no lock, and 141 tests passed over a change that read the state from inside itself; the real one
    hung on it and froze the town. This one refuses at once what the real one would hang on."""

    def __init__(self):
        import threading
        self.data = {"accounts": {k: dict(v) for k, v in ROWS.items()}}
        self.lock = threading.Lock()

    TWICE = "the state's lock was taken twice by one thread: the real one hangs here for good"

    def get(self, key, default=None):
        assert self.lock.acquire(blocking=False), self.TWICE
        try:
            return self.data.get(key, default)
        finally:
            self.lock.release()

    def update_with_lock(self, key, fn, default=None):
        assert self.lock.acquire(blocking=False), self.TWICE
        try:
            self.data[key] = fn(self.data.get(key, default))
        finally:
            self.lock.release()


class Body:
    def __init__(self, scope):
        self.scope, self.agent_id, self.state, self.sent, self.replies = scope, scope + "-id", "in", [], {}

    def running(self):
        return True

    def call(self, path, body=None, get=False, timeout=30):
        if path in ("say", "im") and isinstance(body, dict) and str(body.get("text") or "").endswith(mind.SIGN):
            body = {**body, "text": body["text"][:-len(mind.SIGN)]}      # the mark every line of hers ends in: `marked` counts them
            self.marked = getattr(self, "marked", 0) + 1
        self.sent.append((path, body))
        reply = self.replies.get(path, (200, {"ok": True}))
        return reply() if callable(reply) else reply     # a reply that changes from call to call


@pytest.fixture(autouse=True)
def the_town(tmp_path, monkeypatch):
    """Three residents in-world, life on, nothing real within reach, no threads."""
    state = State()
    monkeypatch.setattr(fleet.gateway, "home", lambda: tmp_path)
    monkeypatch.setattr(fleet, "_logs", lambda: tmp_path)
    monkeypatch.setattr(fleet, "_loader", types.SimpleNamespace(get_plugin_state=lambda name: state))
    monkeypatch.setattr(mind, "_state", lambda: state)
    box = {"town_life": True, "passive_minutes": 15, "active_minutes": 15, "wage": 5, "places": [{"name": "Library", "x": 50, "y": 50, "z": 26, "about": "books"},
                                                     {"name": "Harbor Café", "x": 200, "y": 60, "z": 26, "offers": "eat, drink dance"}]}
    monkeypatch.setattr(life, "_told", {})
    monkeypatch.setattr(mind, "_settings", lambda: box)
    monkeypatch.setattr(mind, "_ears", {})
    monkeypatch.setattr(mind, "_lines", {})
    monkeypatch.setattr(mind, "_hops", 0)
    monkeypatch.setattr(mind, "owner_name", lambda: "Kim Owner")
    monkeypatch.setattr(mind, "owner_id", lambda grid: "owner-id")
    monkeypatch.setattr(town, "_meetings", [])
    monkeypatch.setattr(town, "_outings", [])
    monkeypatch.setattr(town, "_abouts", {})
    monkeypatch.setattr(town, "_greeted", {})
    monkeypatch.setattr(town, "_met", {})
    monkeypatch.setattr(town, "_watched", False)
    monkeypatch.setattr(town, "SPREAD", 0)                 # where she stands at a place: on its spot, in these tests
    for scope, row in ROWS.items():
        e = mind.Ear(Body(scope), fleet.full_name(row), "opensim-" + scope, True, "g")
        e.position = [50, 50, 26]
        mind._ears[scope] = e
    return box


def _sees(scope, **others):
    """What her gateway says is near: name=distance."""
    mind._ears[scope].body.replies["state"] = (200, {"region": "Town", "position": mind._ears[scope].position, "avatars": [
        {"name": fleet.full_name(ROWS[o]) if o in ROWS else o.replace("_", " "), "id": o + "-id", "distance": d} for o, d in others.items()]})


def _alone():
    for scope in ROWS:
        _sees(scope)


def _cue(scope):
    return [line for line, _ in mind._ears[scope].said]


def _due(*scopes):
    for scope in scopes:
        mind._ears[scope].life_at = 1.0


def test_free_time_comes_to_an_avatar_nobody_is_with(the_town):
    _alone()
    town.look()
    assert not any(e.wake_said for e in mind._ears.values())       # her first look only sets the clock
    _due("ada")
    town.look()
    ada = mind._ears["ada"]
    assert ada.wake_said and [w for _, w in ada.said] == ["own"]
    line = _cue("ada")[0]
    assert line.startswith("(Free time, ") and "You are at Library" in line and "Nobody is near you." in line
    assert "Places you can go: Harbor Café (eat, drink dance)." in line and "(pass)" in line and ada.life_at > 1.0


def test_no_free_time_while_she_is_with_someone_or_busy_or_when_it_is_off(the_town):
    _alone()
    ada, bram, cleo = (mind._ears[s] for s in ("ada", "bram", "cleo"))
    town.person_spoke(ada)                                  # a person spoke near her a moment ago
    bram.busy = True                                        # a turn of his is running
    mind.follow(cleo, "owner-id", "Kim Owner", True)       # she is tagging along with her user
    _due("ada", "bram", "cleo")
    town.look()
    assert not any(e.wake_said for e in (ada, bram, cleo))
    mind.follow(cleo, "bram-id", "Bram Townie", False)      # walking along with another resident is free time
    _due("cleo")
    town.look()
    assert cleo.wake_said and "You are walking along with Bram Townie" in _cue("cleo")[-1]
    cleo.job()
    ada.last_person, bram.busy, cleo.tag = 0.0, False, None
    the_town["town_life"] = False
    town.look()
    assert not any(e.wake_said for e in (ada, bram, cleo)) and town.minutes() == 0


def test_a_shift_pays_only_when_she_is_there_and_it_is_her_hours(the_town):
    ada = mind._ears["ada"]
    assert town.on_shift("ada", ada, NOON) == (True, True)
    assert town.on_shift("ada", ada, NOON.replace(hour=20)) == (False, False)
    ada.position = [200, 60, 26]                            # at the café during library hours
    assert town.on_shift("ada", ada, NOON) == (True, False)
    assert "Your shift is on and you are not at Library." in town.cue(ada, {}, 0, NOON)
    assert town.on_shift("bram", mind._ears["bram"], NOON) == (True, True)      # no hours, no place: always on
    assert town.on_shift("cleo", mind._ears["cleo"], NOON) == (False, False)    # no job
    the_town["places"][0]["x"] = 50
    ada.position = [50, 50, 26]
    line = town.cue(ada, {}, 5, NOON)
    assert "You are on shift." in line and "You earned 5 coins" in line and "reading garden" not in line


def test_residents_see_each_other_by_their_cards(the_town):
    ada = mind._ears["ada"]
    view = {"avatars": [{"name": "Bram Townie", "id": "bram-id", "distance": 3}, {"name": "Ann (your user)", "id": "a2", "distance": 9},
                        {"name": "Far One", "id": "f", "distance": 80}]}
    line = town.cue(ada, view, 0, NOON)
    assert ("Near you: Bram Townie (3 m: tends the café bar; you barely know each other; at work now), "
            "Ann your user (9 m: a visitor; you barely know each other).") in line
    assert town.persona("ada") == ("In OpenSim you are Ada Townie, a resident of the town. Curious and bookish. Your job: keeps the library. "
                                   "Something you would like the town to have one day: a reading garden.")
    assert town.persona("cleo") == ""


def test_two_free_residents_who_come_near_get_a_moment_to_talk(the_town):
    _sees("ada", bram=4, cleo=40)
    _sees("bram", ada=4, cleo=44)
    _sees("cleo", ada=40, bram=44)
    town.look()
    ada, bram, cleo = (mind._ears[s] for s in ("ada", "bram", "cleo"))
    assert ada.wake_said and not bram.wake_said and not cleo.wake_said
    assert "You and Bram Townie (tends the café bar; you barely know each other) are near each other at Library" in _cue("ada")[0]
    m = town.meeting_of(ada)
    assert m is not None and m is town.meeting_of(bram) and town.meeting_of(cleo) is None
    ada.job()
    # the lines go round: each wakes the next member who heard it, until the budget is spent
    turns = []
    speaker, listener = ada, bram
    for _ in range(town.MEET_LINES + 3):
        woke = town.said(speaker, [listener])
        if not woke:
            break
        turns.append(woke[0].scope)
        speaker, listener = listener, speaker
    assert turns == ["bram", "ada"] * ((town.MEET_LINES - 1) // 2) + ["bram"] * ((town.MEET_LINES - 1) % 2)
    assert town.meeting_of(ada) is None and town.said(ada, [bram]) is None       # over: the two-hop rule is back
    town.look()
    assert not ada.wake_said and not bram.wake_said         # the same two do not meet again for a long while


def test_a_meeting_that_only_repeats_itself_is_over(the_town):
    """Bram and Dex spent six of a meeting's eight lines handing each other's sentences back."""
    _sees("ada", bram=4)
    _sees("bram", ada=4)
    _sees("cleo")
    town.look()
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    assert town.said(ada, [bram], "Thirty-four funded. Six more and the turbines go up on the ridge.") == [bram]
    assert town.said(bram, [ada], "Six more and the turbines go up. Eat something and get home early, we build tomorrow.") == [ada]
    assert town.said(ada, [bram], "I'll finish my shift, eat something, and get home early.") == [bram]     # half of it is new
    assert town.said(bram, [ada], "Six more and the turbines go up. Eat something and get home early.") == []
    assert town.meeting_of(ada) is None


def test_meeting_makes_friends_and_no_more_than_friends(the_town):
    """Sunday noon of the run: four pairs stood at "very dear" from nothing but standing near each other."""
    _sees("ada", bram=3)
    _sees("bram", ada=3)
    _sees("cleo")
    life.warm("ada", "bram", 4)
    town.look()
    assert town.meeting_of(mind._ears["ada"]) is not None and life.bond("ada", "bram")["score"] == 5
    with town._lock:
        town._meetings.clear()
    town._met.clear()
    mind._ears["ada"].job(), mind._ears["ada"].job()       # her turn of the first meeting is taken, and nothing waits
    town.look()
    assert town.meeting_of(mind._ears["ada"]) is not None and life.bond("ada", "bram")["score"] == 5


def test_a_sisters_line_inside_a_meeting_wakes_the_next_and_a_person_ends_it(the_town, monkeypatch):
    monkeypatch.setattr(mind.acting, "house_timer", lambda *a, **k: types.SimpleNamespace(start=lambda: None))
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    town._meetings.append(town.Meeting([ada, bram]))

    def chat(text, frm, fid, hearers):
        ev = {"type": "chat", "from": frm, "from_id": fid, "text": text, "chat_type": "Normal", "position": [50, 50, 26]}
        for s in hearers:
            mind.heard(mind._ears[s], dict(ev))
        mind._decide((fid, text))

    chat("Evening. Slow night at the bar?", "Ada Townie", "ada-id", ["bram"])
    assert bram.wake_said and mind._hops == 0               # no name in it, and still he answers: they are in a meeting
    bram.job()
    chat("hello you two", "Kim Owner", "owner-id", ["ada", "bram"])
    assert town.meeting_of(ada) is None and ada.last_person > 0 and bram.last_person > 0


def test_the_ledger_and_the_board(the_town):
    tools = _load("tools/town_tools.py")
    ada = mind._ears["ada"]
    run = lambda name, **a: tools.execute(name, {"avatar": "ada", **a}, None)
    assert run("town_pay", to="Bram Townie", amount=3) == ("You have 0 coins: not enough.", False)
    town.earn("ada", 12)
    assert run("town_pay", to="bram", amount=3) == ("Paid 3 coins to Bram Townie. You have 9 left.", True)
    assert run("town_pay", to="Nobody Here", amount=1)[1] is False and run("town_pay", to="Ada Townie", amount=1)[1] is False
    assert run("town_pay", to="Bram Townie", amount=-5)[1] is False and town.coins("ada") == 9 and town.coins("bram") == 3
    said, ok = run("town_event", title="Dance night", place="Harbor Café", when="in 2 hours", about="bring a friend")
    assert ok and '"Dance night" at Harbor Café' in said and run("town_event", title="x", when="soonish")[1] is False
    assert run("town_note", text="Promised Bram a drink.") == ("Noted.", True)
    board, ok = run("town_board")
    assert ok and "You have 9 coins." in board and "Places: Library (books); Harbor Café (eat, drink dance)." in board
    assert '"Dance night" at Harbor Café' in board and "- Bram Townie (you barely know each other): tends the café bar\n" in board
    assert "- Ada Townie (you): keeps the library" in board and "Promised Bram a drink." in board
    assert "Dance night" in town.cue(ada, {}, 0) and "Promised Bram a drink." in town.cue(ada, {}, 0)


def test_nothing_reads_the_towns_state_from_inside_a_change_of_it(the_town):
    """The freeze of 2026-12-25: each of these would hang the real state's lock for good."""
    the_town["day_minutes"] = 120                          # a short day: the clock itself reads and writes the state
    life.now()
    for inside in (lambda t: town.coins("ada"), lambda t: life.now(), lambda t: life.feel("ada"), lambda t: town.earn("ada", 1)):
        with pytest.raises(RuntimeError, match="inside a change"):
            town._change(inside)
    at = life.now() + datetime.timedelta(hours=1)
    town.add_event("ada", "Planning", "Library", at)       # the call that froze the town
    town.add_event("bram", "planning", "Library", at)      # the same event posted again is not there twice
    assert [r["title"] for r in town.events()] == ["Planning"]


def test_when_is_read_as_a_person_would_say_it():
    assert town.when("20:00", NOON) == NOON.replace(hour=20)
    assert town.when("9:30", NOON) == NOON.replace(day=26, hour=9, minute=30)       # passed today: tomorrow
    assert town.when("tomorrow 13:00", NOON) == NOON.replace(day=26, hour=13)
    assert town.when("in 40 minutes", NOON) == NOON + datetime.timedelta(minutes=40)
    assert town.when("8 pm", NOON) == NOON.replace(hour=20)
    with pytest.raises(town.Problem):
        town.when("whenever", NOON)
    old = [{"title": "gone", "at": (datetime.datetime.now() - datetime.timedelta(hours=3)).isoformat(), "by": "x", "place": ""}]
    assert town._fresh(old) == []


def test_she_goes_to_a_place_by_its_name(the_town):
    tools = _load("tools/opensim_tools.py")
    ada = mind._ears["ada"]
    said, ok = tools.execute("opensim_go", {"avatar": "ada", "to": "Library"}, None)
    assert ok and said.startswith("Walking to Library") and ada.body.sent[-1] == ("walk_to", {"position": [50.0, 50.0, 26.0]})
    ada.body.replies["teleport"] = (200, {"ok": True, "region": "Town"})
    mind.heard(ada, {"type": "walk_done", "result": "blocked", "position": [60, 60, 26]})        # a wall nobody told her about
    assert ada.body.sent[-1] == ("teleport", {"position": [50.0, 50.0, 26.5]}) and ada.heading is None
    assert "took the short way: you are at Library now" in _cue("ada")[-1]
    ada.chain = 0                                                                                 # (another day)
    mind.heard(ada, {"type": "walk_done", "result": "blocked"})                                   # a walk to no place: she is only told
    assert _cue("ada")[-1] == "(Your walk ended: blocked.)"
    for e in mind._ears.values():
        e.job()
    ada.body.replies["teleport"] = (200, {"ok": True, "region": "Town"})
    said, ok = tools.execute("opensim_go", {"avatar": "ada", "to": "café"}, None)      # 150 m away: no path finding, a hop
    assert ok and said == "You are at Harbor Café now." and ada.body.sent[-1] == ("teleport", {"position": [200.0, 60.0, 26.5]})
    # The Mayor asked for the Square twice in a minute. The first walk's end ("stopped": the newer walk took its
    # place) wiped the second walk's heading, its blocked end had nowhere to hop, and he missed his office hours.
    ada.position = [190, 60, 26]
    for _ in range(2):
        tools.execute("opensim_go", {"avatar": "ada", "to": "café"}, None)
    mind.heard(ada, {"type": "walk_done", "result": "stopped"})
    assert ada.heading == ("Harbor Café", [200.0, 60.0, 26.0])
    mind.heard(ada, {"type": "walk_done", "result": "blocked"})
    assert ada.body.sent[-1] == ("teleport", {"position": [200.0, 60.0, 26.5]}) and ada.heading is None
    tools.execute("opensim_go", {"avatar": "ada", "to": "café"}, None)
    tools.execute("opensim_stop", {"avatar": "ada"}, None)
    assert ada.heading is None                             # her own stop: the walk is over, and nothing hops later


def test_saving_her_card_does_not_log_her_out(the_town, monkeypatch):
    from core import plugin_settings
    monkeypatch.setattr(plugin_settings, "keep_account_secret", lambda *a: True)
    api = _load("routes/api.py")
    state = fleet._loader.get_plugin_state("opensim")
    state.data["accounts"]["ada"]["rev"] = 7
    body = {"scope": "ada", "first": "Ada", "last": "Townie", "grid": "g", "password": "", "wants": "a  bigger   library", "job": "librarian"}
    assert api.save_account(body=dict(body)) == {"ok": True}
    row = state.data["accounts"]["ada"]
    assert row["rev"] == 7 and row["wants"] == "a bigger library" and row["job"] == "librarian" and row["about"] == "Curious and bookish."
    assert api.save_account(body={**body, "password": "new"}) == {"ok": True} and state.data["accounts"]["ada"]["rev"] != 7


# --- the clock, needs, doing, bonds, the chronicle (life.py) -----------------------------------

def test_a_town_day_can_be_shorter_than_a_real_one(the_town):
    real = datetime.datetime(2026, 12, 25, 12, 0, 0)
    assert life.now(real) == real                          # 1440 by default: the computer's own time
    the_town["day_minutes"] = 120                          # a day in two hours: twelve times as fast
    start = life.now(real)
    assert start == real
    assert life.now(real + datetime.timedelta(minutes=10)) == real + datetime.timedelta(hours=2)
    the_town["day_minutes"] = 60                           # changed while running: time goes on from where it was
    at = real + datetime.timedelta(minutes=10)
    assert life.now(at) == real + datetime.timedelta(hours=2)
    assert life.now(at + datetime.timedelta(minutes=5)) == real + datetime.timedelta(hours=4)
    assert life.night(real.replace(hour=2)) and not life.night(real.replace(hour=14))


def test_she_gets_tired_and_hungry_by_the_hour_and_is_told_in_words(the_town):
    t0 = datetime.datetime(2026, 12, 25, 8, 0)
    assert life.feeling("ada", t0) == ""                   # a new resident starts well
    row = life.feel("ada", t0 + datetime.timedelta(hours=10))
    assert row["food"] == 25 and row["energy"] == 30 and row["fun"] == 0        # fun goes fastest: it comes from doing things
    assert life.feeling("ada", t0 + datetime.timedelta(hours=10)) == "You feel tired, hungry and restless and bored." + JOY
    assert life.feeling("ada", t0 + datetime.timedelta(hours=14)) == "You feel worn out, very hungry, restless and bored and a little lonely." + JOY
    assert "You are faint with hunger: eat before anything else." in life.feeling("ada", t0 + datetime.timedelta(hours=15))
    line = town.cue(mind._ears["ada"], {}, 0, t0 + datetime.timedelta(hours=14))
    assert "You feel worn out" in line and "Here you can (town_do): sleep." in line      # no home on her card: she may sleep where she is


def test_doing_things_where_they_are_offered_costs_and_mends(the_town):
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    t0 = datetime.datetime(2026, 12, 25, 8, 0)
    life.feel("ada", t0)
    with pytest.raises(life.Problem, match="You cannot eat here at Library. You can at: Harbor Café"):
        life.do(ada, "eat")
    ada.position = [200, 60, 26]
    with pytest.raises(life.Problem, match="costs 3 coins and you have 0"):
        life.do(ada, "eat")
    town.earn("ada", 10)
    life.mend("ada", {"food": -60})
    assert life.do(ada, "eat") == "You eat. That is better. You have 7 coins left." and town.coins("bram") == 0      # nobody keeps the café
    fleet._loader.get_plugin_state("opensim").data["accounts"]["bram"]["job_place"] = "Harbor Café"
    bram.position = [201, 61, 26]
    assert life.do(ada, "drink").startswith("You have a drink.") and town.coins("bram") == 2 and town.coins("ada") == 5
    assert life.bond("ada", "bram")["score"] == 0          # the keeper is paid: a sale, not a kindness
    life.mend("bram", {"food": -70})
    assert life.do(bram, "eat") == "You eat. That is better." and town.coins("bram") == 2      # his own bar: he does not pay himself
    assert "dance" in " ".join(life.can(ada)) and life.do(ada, "dance") == "You dance." and ("anim", {"name": "dance", "loop": True}) in ada.body.sent
    assert any("bought something to drink at Harbor Café, paid Bram Townie" in l for l in life.chronicle())


def test_sleep_is_for_home_and_she_wakes_rested_or_when_spoken_to(the_town):
    ada = mind._ears["ada"]
    rows = fleet._loader.get_plugin_state("opensim").data["accounts"]
    rows["ada"]["home"] = "Harbor Café"
    t0 = life.now()
    life.feel("ada", t0)
    life.mend("ada", {"energy": -70})
    with pytest.raises(life.Problem, match="You cannot sleep here at Library. You can at: Harbor Café"):
        life.do(ada, "sleep")
    rows["bram"]["home"] = "Library"                       # she stands in Bram's home: a neighbour's bed is not hers
    assert "sleep" not in " ".join(life.can(ada))
    life._change(lambda t: t.setdefault("bonds", {}).__setitem__("ada|bram", {"score": 6, "state": "dating"}))
    assert "sleep" in " ".join(life.can(ada))              # unless they are together
    life._change(lambda t: t["bonds"].pop("ada|bram"))
    rows["bram"]["home"] = ""
    ada.position = [200, 60, 26]
    noon = datetime.datetime(2026, 12, 25, 12, 0)
    life._change(lambda t: t["needs"]["ada"].update(energy=90, at=noon.isoformat()))
    import unittest.mock as mock
    with mock.patch.object(life, "now", lambda real=None: noon):
        with pytest.raises(life.Problem, match="not tired enough to sleep in the middle of the day"):
            life.do(ada, "sleep")                          # "sleep early" at three in the afternoon, awake a minute later
    with mock.patch.object(life, "now", lambda real=None: noon):
        life._change(lambda t: t["needs"]["ada"].update(energy=20, at=noon.isoformat()))
        assert life.do(ada, "sleep") == "You lie down and sleep. You will wake when you are rested." and life.asleep("ada")
        assert [p for p, _ in ada.body.sent[-2:]] == ["sit_ground", "anim"]
        _alone()
        _due("ada")
        town.look()
        assert not ada.wake_said and life.asleep("ada")    # no free time for a sleeper
        life._change(lambda t: t["needs"]["ada"].__setitem__("energy", 75))
        town.look()
        assert not life.asleep("ada") and ada.wake_said and _cue("ada")[-1].startswith("(You wake up. It is ")
    life._set_asleep("ada", True)
    town.person_spoke(ada)
    assert not life.asleep("ada") and any("woke up (someone spoke to her)" in l for l in life.chronicle())


def test_a_sleeper_sleeps_through_the_night(the_town):
    """The second night: a rested mayor was woken at one, saw the hour, lay down and was woken three minutes
    later, eight times. In bed at night she sleeps on to six, or to the hour before her shift."""
    import unittest.mock as mock
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    rows = fleet._loader.get_plugin_state("opensim").data["accounts"]
    rows["bram"].update(job_hours="6-14")                  # a baker: up at five
    _alone()
    at = datetime.datetime(2026, 12, 26, 21, 30)
    clock = lambda real=None: at
    with mock.patch.object(life, "now", clock):
        for scope in ("ada", "bram"):
            life.feel(scope)
            life._change(lambda t, scope=scope: t["needs"][scope].update(energy=95))
            assert life.do(mind._ears[scope], "sleep").endswith("in the morning.")       # rested, and it is bedtime: she may
        for hour in (22, 1, 4):
            at = datetime.datetime(2026, 12, 26 + (hour < 12), hour, 0)
            town.look()
            assert life.asleep("ada") and life.asleep("bram"), hour
        at = datetime.datetime(2026, 12, 27, 5, 0)
        town.look()
        assert life.asleep("ada") and not life.asleep("bram")                            # his shift is at six
        # the Mayor lay down at 18:20, woke rested at 20:57 and was up till two: from seven a nap runs on
        assert not life.rested("ada", datetime.datetime(2026, 12, 27, 19, 30)) and life.rested("ada", datetime.datetime(2026, 12, 27, 18, 30))
        at = datetime.datetime(2026, 12, 27, 6, 0)
        town.look()
        assert not life.asleep("ada")
    assert sum("Ada Townie woke up" in l for l in life.chronicle()) == 1


def test_wishes_are_retired_and_what_was_built_stays_a_place(the_town):
    """The shift (Krem, 2026-12-25): "It should no longer curate emergence, but really more like experiences."
    The wish, fund and build tools are gone; what was put toward a wish goes back to whose wish it was; and the
    twenty things the residents built stay on the list of places."""
    tools = _load("tools/town_tools.py")
    for gone in ("town_fund", "town_wish", "town_build"):
        assert tools.execute(gone, {"avatar": "ada"}, None) == (f"Unknown function: {gone}", False)
        assert gone not in town.TOWN_TOOLS and gone not in tools.AVAILABLE_FUNCTIONS
    life._change(lambda t: t.update(funds={"ada": 23, "bram": 0}, wishes={"ada": {"text": "a bandstand"}}, coins={"ada": 2}))
    town._settle()
    assert town.coins("ada") == 25 and "funds" not in life._data() and "wishes" not in life._data()
    town._settle()
    assert town.coins("ada") == 25 and town.card("ada")["wants"] == "a reading garden"      # her card is the owner's again
    # Dex built his market hall at the Market and it became a second place four metres off: standing "at The
    # Market Hall" he was not the keeper of his own stall. What is built where a place stands belongs to it.
    the_town["places"][0]["offers"] = "rest"
    life._change(lambda t: t.setdefault("built", []).extend([
        {"name": "The Stage", "position": [50, 50, 26], "offers": "dance", "by": "cleo", "wish": "a stage"},
        {"name": "The Plant", "position": [120, 80, 26], "about": "a power plant", "offers": "rest play", "by": "bram", "wish": "a power plant"}]))
    bram, cleo = mind._ears["bram"], mind._ears["cleo"]
    bram.position = [120.04, 80, 26]
    assert town.where(cleo) == "Library" and town.place("the stage")["name"] == "Library" and town.place("Library")["has"] == ["The Stage"]
    assert "You are at Library, where The Stage stands." in town.cue(cleo, {}, 0) and life.can(cleo)[:2] == ["rest", "dance"]
    assert "Library + The Stage (rest dance: books)" in town.cue(bram, {}, 0)       # what it offers, and what it is
    assert town.place("The Plant") == {"name": "The Plant", "position": [120.0, 80.0, 26.0], "about": "a power plant", "offers": "rest play"}
    assert town.where(bram) == "The Plant" and [p["name"] for p in town.places()] == ["Library", "Harbor Café", "The Plant"]


def test_a_tab_when_she_has_no_coins_and_someone_is_serving(the_town):
    """Bram, the first afternoon: "Eat on the town's tab, settle it when you're paid." The mayor had given his last
    coin to the festival and went hungry. Now a keeper on shift serves on credit, and paying them settles it."""
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    ada.position = [200, 60, 26]
    with pytest.raises(life.Problem, match="Nobody is serving here now"):
        life.do(ada, "eat")                                # no coins and nobody keeps the café
    fleet._loader.get_plugin_state("opensim").data["accounts"]["bram"]["job_place"] = "Harbor Café"
    bram.position = [201, 61, 26]
    said = life.do(ada, "eat")
    assert "went on your tab with Bram Townie: you owe them 3 now" in said and life.owes("ada", "bram") == 3 and town.coins("bram") == 0
    assert "you owe Bram Townie 3 coins" in town.cue(ada, {}, 0) and "Ada Townie owes you 3 coins" in town.cue(bram, {}, 0)
    life._change(lambda t: t["needs"]["ada"].update(food=5))
    view = {"avatars": [{"name": "Ada Townie", "id": "ada-id", "distance": 2}]}
    assert "looks very hungry" in town.cue(bram, view, 0)  # what the others can see
    tools = _load("tools/town_tools.py")
    assert tools.execute("town_forgive", {"avatar": "ada", "who": "Bram Townie"}, None) == ("Bram Townie owes you nothing.", False)
    said, ok = tools.execute("town_forgive", {"avatar": "bram", "who": "Ada Townie", "amount": 1, "for": "an afternoon kneading"}, None)
    assert ok and said == "Struck off 1 coins. Ada Townie owes you 2 now." and life.bond("ada", "bram")["score"] == 1
    assert any("Bram Townie struck 1 coins off what Ada Townie owes: an afternoon kneading" in l for l in life.chronicle())
    life.tab("ada", "bram", 1)
    town.earn("ada", 5)
    town.pay("ada", "bram", 2)
    assert life.owes("ada", "bram") == 1
    town.pay("ada", "bram", 3)
    assert life.owes("ada", "bram") == 0 and town.coins("bram") == 5 and life.tabs("ada") == ([], [])


def test_a_hand_lent_at_someones_work(the_town):
    """The Mayor owed the baker and offered an afternoon's kneading for it. On Monday morning he stood at the
    bench ("Apron's on, Dex: I'm kneading") and the only tool he found was rest, which the Market does not offer.
    A hand is lent to a resident at work beside her; what it is worth is theirs to say."""
    tools = _load("tools/town_tools.py")
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    fleet._loader.get_plugin_state("opensim").data["accounts"]["bram"]["job_place"] = "Harbor Café"
    ada.position, bram.position = [200, 60, 26], [120, 80, 26]
    run = lambda: tools.execute("town_help", {"avatar": "ada", "who": "Bram Townie"}, None)
    _alone()
    assert run() == ("Bram Townie is not beside you and awake. A hand is lent side by side.", False)
    _sees("ada", bram=3)
    assert run() == ("Bram Townie is not at work now. A hand is lent while they are on shift, where they work.", False)
    bram.position = [201, 61, 26]
    assert "at work now" in town.cue(ada, {"avatars": [{"name": "Bram Townie", "id": "bram-id", "distance": 3}]}, 0)
    life.tab("ada", "bram", 3)
    before = life.feel("ada")["energy"]
    said, ok = run()
    assert ok and said == ("You lend Bram Townie a hand with their work. It is work: you are a little more tired, and glad of the "
                           "company. You owe them 3 coins: what your help is worth is theirs to say.")
    assert life.feel("ada")["energy"] == before - 8 and life.bond("ada", "bram")["score"] == 1
    assert _cue("bram")[-1] == ("(Ada Townie lent you a hand with your work. What that is worth is yours to say: town_pay pays them, "
                                "town_treat feeds them, town_forgive strikes off some of the 3 coins they owe you.)")
    assert bram.wake.is_set() and any("Ada Townie lent Bram Townie a hand at work at Harbor Café" in l for l in life.chronicle())
    assert run() == ("You already lent Bram Townie a hand this hour.", True)
    assert "Ada Townie owes you 3 coins (town_forgive strikes off what you choose)." in town.cue(bram, {}, 0)


def test_a_baker_can_give_away_yesterdays_loaf(the_town):
    """Dex, woken at four by a hungry mayor: "give him one of yesterday's, no charge, tab or no tab"."""
    tools = _load("tools/town_tools.py")
    rows = fleet._loader.get_plugin_state("opensim").data["accounts"]
    rows["bram"]["job_place"] = "Harbor Café"              # Bram keeps the café, which sells food and drink
    life.feel("ada")
    life._change(lambda t: t["needs"]["ada"].update(food=0))
    said, ok = tools.execute("town_treat", {"avatar": "bram", "who": "Ada Townie", "what": "eat"}, None)
    assert ok and "from your own stock, no charge" in said and life.feel("ada")["food"] == 55 and town.coins("bram") == 0
    assert life.bond("ada", "bram")["score"] == 2 and any("Bram Townie gave Ada Townie something to eat, no charge" in l for l in life.chronicle())
    said, ok = tools.execute("town_treat", {"avatar": "ada", "who": "Bram Townie", "what": "drink"}, None)
    assert not ok and "nothing to drink here" in said      # she keeps no bar and stands in the library
    mind._ears["ada"].position = [200, 60, 26]
    assert "costs 2 coins" in tools.execute("town_treat", {"avatar": "ada", "who": "Cleo Townie", "what": "drink"}, None)[0]
    town.earn("ada", 5)
    said, ok = tools.execute("town_treat", {"avatar": "ada", "who": "Cleo Townie", "what": "drink"}, None)
    assert ok and "(2 coins)" in said and town.coins("ada") == 3


def test_bonds_warm_with_time_and_lead_where_two_take_them(the_town):
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    assert life.near_words("ada", "bram") == "you barely know each other"
    with pytest.raises(life.Problem, match="not close enough"):
        life.relate(ada, "Bram Townie", "ask_out")
    assert "warmer" in life.relate(ada, "Bram Townie", "warmer") and "already said" in life.relate(ada, "bram", "warmer")
    life.warm("ada", "bram", 4)
    assert life.near_words("ada", "bram") == "a good friend"
    assert life.relate(ada, "Bram Townie", "ask_out").startswith("You asked Bram Townie out.")
    assert "they asked you out (town_bond accept or decline)" in life.near_words("bram", "ada")
    with pytest.raises(life.Problem, match="has not asked you"):
        life.relate(ada, "Bram Townie", "accept")
    assert "going out now" in life.relate(bram, "Ada Townie", "accept") and life.together("ada") == [("Bram Townie", "dating")]
    life.warm("ada", "bram", -2)                           # going out, and not yet that close
    with pytest.raises(life.Problem, match="not close enough"):
        life.relate(bram, "Ada Townie", "propose")
    life.warm("ada", "bram", 4)
    life.relate(bram, "Ada Townie", "propose")
    said = life.relate(ada, "Bram Townie", "accept")
    assert "married" in said and life.together("bram") == [("Ada Townie", "married")]
    wedding = [r for r in town.events() if "wedding of Ada Townie and Bram Townie" in r["title"]]
    assert wedding and wedding[0]["place"] == "Harbor Café"                  # on the board by itself, where there is dancing
    assert "You are married to Bram Townie." in town.cue(ada, {}, 0)
    life.warm("ada", "cleo", 9)
    life._change(lambda t: t["bonds"]["ada|cleo"].update(state="dating"))
    with pytest.raises(life.Problem, match="You are married to Bram Townie."):
        life.relate(ada, "Cleo Townie", "propose")
    with pytest.raises(life.Problem, match="Ada Townie is married to Bram Townie."):
        life.relate(mind._ears["cleo"], "Ada Townie", "propose")
    assert "parted" in life.relate(ada, "Bram Townie", "part") and life.together("ada") == [("Cleo Townie", "dating")]
    assert any("MARRIED" in l for l in life.chronicle()) and any("parted" in l for l in life.chronicle())


def test_an_event_calls_every_free_resident_once(the_town):
    _alone()
    town.add_event("cleo", "Dance night", "Harbor Café", life.now() + datetime.timedelta(minutes=10), "bring a friend")
    town.look()
    ears = list(mind._ears.values())
    assert all(e.wake_said and "It is time: \"Dance night\" at Harbor Café" in _cue(e.scope)[-1] for e in ears)
    for e in ears:
        e.job()
    town.look()
    assert not any(e.wake_said for e in ears)              # told once
    assert any('Called to "Dance night"' in l for l in life.chronicle())


def test_an_event_with_people_at_its_place_becomes_a_scene(the_town):
    """The planning meeting and the festival the residents called for themselves: one meeting for all who came."""
    ada, bram, cleo = (mind._ears[s] for s in ("ada", "bram", "cleo"))
    cleo.position = [200, 60, 26]                          # she is at the café, not at the library where it is held
    _alone()
    town._met[frozenset(("ada", "bram"))] = __import__("time").monotonic()      # they met a minute ago: an event still gathers them
    town.add_event("bram", "Planning", "Library", life.now() - datetime.timedelta(minutes=2), "bring drawings")
    for e in (ada, bram, cleo):
        e.life_at = __import__("time").monotonic() + 999   # no free-time turn is due
    town.look()
    m = town.meeting_of(ada)
    assert m is not None and set(m.members) == {ada, bram} and m.left == 8 and town.meeting_of(cleo) is None
    assert bram.wake_said and '"Planning" is starting here at Library: bring drawings. Here with you: Ada Townie.' in _cue("bram")[-1]
    assert any('"Planning" began at Library with' in l for l in life.chronicle())
    with town._lock:
        town._meetings.clear()
    town.look()
    assert town.meeting_of(ada) is None                    # once per event


def test_the_town_tools_reach_needs_and_bonds(the_town):
    tools = _load("tools/town_tools.py")
    assert tools.execute("town_do", {"avatar": "ada", "what": "fly"}, None)[1] is False
    assert tools.execute("town_bond", {"avatar": "ada", "who": "Bram Townie", "do": "warmer"}, None)[1] is True
    assert set(tools.AVAILABLE_FUNCTIONS) == town.TOWN_TOOLS


def _load(rel):
    spec = importlib.util.spec_from_file_location("_opensim_town_" + pathlib.Path(rel).stem, HERE / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_town_goes_faster_while_someone_is_there_to_see_it(the_town):
    """Krem, watching: "15m ticks are too slow... if the user is in the game the bots go to active_tickrate,
    while otherwise it's passive_tickrate". 0 minutes is one thing after another."""
    the_town.update(passive_minutes=15, active_minutes=0)
    _alone()
    town.look()
    assert town.minutes() == 15 and not town.watched()
    ada = mind._ears["ada"]
    ada.life_at = 1e12                                     # deep in a long passive wait
    _sees("ada", A_Visitor=30)
    town.look()
    assert town.watched() and town.minutes() == town.ACTIVE_LEAST / 60 and ada.life_at < 1e12      # she moves up
    _sees("ada", bram=30)                                  # only her own kind again
    town.look()
    assert not town.watched() and town.minutes() == 15
    the_town["passive_minutes"] = 0
    assert town.minutes() == town.ACTIVE_LEAST / 60
    the_town["town_life"] = False
    assert town.minutes() == 0


def test_the_wage_is_by_the_towns_hour_not_by_the_turn(the_town):
    """A faster tick must not pay more: five coins an hour on shift, however many turns that hour holds."""
    import unittest.mock as mock
    _alone()
    at, ada = NOON, mind._ears["ada"]
    with mock.patch.object(life, "now", lambda real=None: at):
        town.look()
        for minute in (10, 20, 30):                        # three turns in half an hour
            at = NOON + datetime.timedelta(minutes=minute)
            _due("ada")
            town.look()
            ada.job(), ada.job()
        assert town.coins("ada") == 2
        at = NOON + datetime.timedelta(minutes=60)
        _due("ada")
        town.look()
        assert town.coins("ada") == 5 and "You earned 3 coins" in _cue("ada")[-1]


def test_what_she_does_has_a_body_where_the_world_has_the_furniture(the_town):
    """Krem, watching the first day in the new world: "I see people sleeping in the hot air balloon and out in
    the town square". She lies on the bed of her house, sits down to eat, steps onto the dance floor."""
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    town.earn("ada", 10)
    ada.position = [200, 60, 26]
    ada.body.replies["scene"] = (200, {"state": {"avatars": [{"name": "Bram Townie", "position": [201, 60, 26]}]}, "objects": [
        {"name": "café chair 1", "id": "c1", "position": [201, 60, 26]},          # Bram is on this one
        {"name": "café chair 2", "id": "c2", "position": [203, 60, 26]},
        {"name": "café dance spot 1", "id": "d1", "position": [205, 62, 26]},
        {"name": "house 05 bed", "id": "b5", "position": [202, 58, 26]}]})
    life.do(ada, "eat")
    assert ("sit", {"id": "c2"}) in ada.body.sent and ada.seat == "café chair 2"
    life.do(ada, "dance")
    assert ada.body.sent[-2:] == [("walk_to", {"position": [205, 62, 26]}), ("anim", {"name": "dance", "loop": True})]
    life._change(lambda t: t["needs"]["ada"].update(energy=5))
    fleet._loader.get_plugin_state("opensim").data["accounts"]["ada"]["home"] = "Harbor Café"
    the_town["places"][1]["offers"] = "eat drink dance sleep"
    life.do(ada, "sleep")
    assert ada.body.sent[-2:] == [("sit", {"id": "b5"}), ("anim", {"name": "sleep", "loop": True})]      # the bed, not the ground
    bram.body.replies["scene"] = (200, {"objects": []})
    bram.position = [200, 60, 26]
    life._change(lambda t: t.setdefault("needs", {}).setdefault("bram", {}).update(energy=5))
    life.feel("bram")
    life.do(bram, "sleep")                                 # no home of his own, no bed in reach: the floor, as before
    assert ("sit_ground", {}) in bram.body.sent


def test_a_ride_is_known_for_what_it_is(the_town, monkeypatch):
    """The balloon lifts off twenty seconds after she sits in the basket and flies round the island. A free-time
    turn in the air must not walk her out of it."""
    ada = mind._ears["ada"]
    ada.seat = "hot air balloon"
    _alone()
    ada.body.replies["state"] = (200, {"region": "Town", "position": [50, 50, 26], "sitting": True, "avatars": []})
    town.look()
    assert not ada.riding
    before = life.feel("ada")["fun"]
    ada.body.replies["state"] = (200, {"region": "Town", "position": [70, 60, 58], "sitting": True, "avatars": []})
    town.look()
    assert ada.riding and life.feel("ada")["fun"] > before - 1 and any("Ada Townie is riding the hot air balloon" in l for l in life.chronicle())
    line = town.cue(ada, {}, 0)
    assert "You are on a ride (the hot air balloon), seated, in the region" in line and "Stay seated and enjoy it" in line and "Here you can" not in line
    town.look()
    assert ada.riding                                      # it hangs still a moment: she is still on it
    monkeypatch.setattr(town, "RIDE_OVER", 0)
    town.look()
    assert not ada.riding                                  # it has stood still long enough: the ride is over
    # The first evening anyone got into the tour boat, his next turn came as it pushed off, found him "at
    # Harbor", and he walked to a friend on the quay from open water. She is on the ride from getting in.
    the_town["places"][0]["offers"] = "rest ride"
    ada.body.replies["scene"] = (200, {"objects": [{"name": "tour boat", "id": "tb", "position": [51, 50, 26]}]})
    ada.body.replies["state"] = (200, {"region": "Town", "position": [51, 50, 26], "sitting": True, "avatars": []})
    ada.position = [51, 50, 26]
    life.do(ada, "ride")
    assert ada.riding and "You are on a ride (the tour boat), seated" in town.cue(ada, {}, 0)
    town.look(), town.look()
    assert ada.riding and not any("riding the tour boat" in l for l in life.chronicle())       # counting down at the quay
    ada.body.replies["state"] = (200, {"region": "Town", "position": [53, 48, 26], "sitting": True, "avatars": []})
    town.look()
    assert ada.riding and any("Ada Townie is riding the tour boat" in l for l in life.chronicle())     # two metres out: it has left
    ada.body.replies["state"] = (200, {"region": "Town", "position": [53, 48, 26], "sitting": False, "avatars": []})
    town.look()
    assert not ada.riding                                  # she got out
    tools = _load("tools/opensim_tools.py")
    ada.body.replies["sit"] = (200, {"ok": True, "on": "hot air balloon"})
    tools.execute("opensim_sit", {"avatar": "ada", "on": "hot air balloon"}, None)
    assert ada.riding                                      # sat in it by herself: the same


def test_those_who_go_to_a_place_do_not_stand_in_one_another(the_town, monkeypatch):
    monkeypatch.setattr(town, "SPREAD", 4)
    row = town.place("Library")
    spots = {tuple(town.stand(row)) for _ in range(20)}
    assert len(spots) > 15 and all(1.3 <= town._apart(s, row["position"]) <= 4.1 for s in spots)
    assert all(town._apart(town.stand({**row, "offers": "sleep rest"}), row["position"]) <= 1.7 for _ in range(20))      # inside her house


def test_a_town_asleep_goes_by_faster_while_someone_watches(the_town):
    """A person in-world at three in the morning was watching five sleepers for the best part of an hour."""
    the_town["day_minutes"] = 120
    life.now()                                             # the short day starts its clock
    for scope in ROWS:
        life.feel(scope)
        life._change(lambda t, scope=scope: t["needs"][scope].update(energy=5))
        life._set_asleep(scope, True)
    _alone()
    before = life.now()
    town.look()
    assert (life.now() - before).total_seconds() < 60      # nobody there to be bored: the night keeps its pace
    _sees("ada", A_Visitor=30)
    town.look()
    assert 11 * 60 <= (life.now() - before).total_seconds() < 14 * 60
    life._set_asleep("bram", False)
    at = life.now()
    town.look()
    assert (life.now() - at).total_seconds() < 60          # one is up: the town keeps its own time again


def test_a_ride_is_something_to_do_and_standing_around_is_noticed(the_town):
    """At the fast rate the whole town stood on the Square for an hour and a half saying the meeting was at ten.
    Fun comes from doing; a place with a ride offers it; standing still is told to her as what it is."""
    import unittest.mock as mock
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    the_town["places"][0]["offers"] = "rest ride"
    ada.body.replies["scene"] = (200, {"state": {"avatars": [{"name": "Bram Townie", "position": [52, 50, 26]}]}, "objects": [
        {"name": "balloon bell", "id": "bb", "position": [51, 50, 26]}, {"name": "balloon field", "id": "bf", "position": [52, 50, 25]},
        {"name": "hot air balloon", "id": "hb", "position": [52, 50, 26]}]})
    assert "Here you can (town_do): rest, ride" in town.cue(ada, {}, 0, NOON)
    said = life.do(ada, "ride")
    assert said.startswith("You climb into the hot air balloon. It sets off by itself in a moment") and ada.body.sent[-1] == ("sit", {"id": "hb"})
    assert ada.seat == "hot air balloon" and any("Ada Townie got into the hot air balloon at Library" in l for l in life.chronicle())
    ada.body.replies["scene"] = (200, {"objects": []})
    with pytest.raises(life.Problem, match="out on a trip"):
        life.do(ada, "ride")
    before = life.feel("bram")["fun"]
    town._meetings.append(town.Meeting([ada, bram]))
    town.said(ada, [bram], "A fine morning for a flight over the island.")
    assert life.feel("bram")["fun"] <= before               # talk is company, not fun
    assert "You spoke a moment ago, so no more talk now. Do something with your tools, or (pass).)" in town.cue(ada, {}, 0, NOON)
    assert "Speak aloud only when someone is near" in town.cue(bram, {}, 0, NOON)
    assert "standing around" not in town.cue(bram, {}, 0, NOON + datetime.timedelta(hours=1))
    assert "You have been standing around here for a good while without doing anything." in town.cue(bram, {}, 0, NOON + datetime.timedelta(hours=2))
    with mock.patch.object(life, "now", lambda real=None: NOON + datetime.timedelta(hours=2)):
        life.do(bram, "rest")
    assert "standing around" not in town.cue(bram, {}, 0, NOON + datetime.timedelta(hours=3))


def test_what_she_said_lately_is_not_said_again_in_other_words(the_town):
    ada = mind._ears["ada"]
    first = "Eight coins short of forty, Dex: I'm at zero until my shift earns more, so I'll keep the record and feed the lighthouse line when I can."
    assert mind.fresh(ada, first) == first
    again = "The record says eight short, Bram: I'm at zero until my shift earns more, so I'll keep the line and feed the lighthouse when I can."
    assert mind.fresh(ada, again + " The balloon is back on the field, shall we go up?") == "The balloon is back on the field, shall we go up?"
    assert mind.fresh(ada, "Yes. Good morning!") == "Yes. Good morning!" == mind.fresh(ada, "Yes. Good morning!")     # short things may be said twice


def test_a_bored_resident_is_told_where_there_is_something_to_do(the_town):
    ada = mind._ears["ada"]
    the_town["places"][0]["offers"] = "rest ride"
    life.feel("ada")
    assert "Talk does not mend that" not in town.cue(ada, {}, 0)
    life._change(lambda t: t["needs"]["ada"].update(fun=20))
    assert "You feel bored. Talk does not mend that. Something to do does: Library, Harbor Café." in town.cue(ada, {}, 0)
    ada.body.replies["state"] = (200, {"region": "Town", "position": [50, 50, 26], "sitting": False, "avatars": []})
    _sees("bram"), _sees("cleo")
    town.look()
    ada.body.replies["state"] = (200, {"region": "Town", "position": [58, 50, 26], "sitting": True, "avatars": []})
    town.look()
    assert not ada.riding                                  # she walked over to a chair and sat down: no ride


def test_word_gets_round_when_someone_goes_out_with_two(the_town):
    """By the fourth day the baker was going out with three residents, and none of the three had been told."""
    tools = _load("tools/town_tools.py")
    bond = lambda who, other, do: tools.execute("town_bond", {"avatar": who, "who": other, "do": do}, None)
    for pair in (("ada", "bram"), ("bram", "cleo"), ("ada", "cleo")):
        life.warm(*pair, 9)
    assert "town_bond ask_out asks them to be yours" in life.near_words("ada", "bram")
    bond("ada", "Bram Townie", "ask_out"), bond("bram", "Ada Townie", "accept")
    assert life.near_words("cleo", "bram") == "very dear to you"           # he is spoken for: no nudge to ask
    ada = mind._ears["ada"]
    score = life.bond("ada", "bram")["score"]
    bond("bram", "Cleo Townie", "ask_out")
    assert _cue("ada")[-1] == "(Word reaches you: Bram Townie, whom you are going out with, asked out Cleo Townie.)" and ada.wake.is_set()
    assert life.bond("ada", "bram")["score"] == score - 2
    bond("cleo", "Bram Townie", "accept")
    assert _cue("ada")[-1] == "(Word reaches you: Bram Townie, whom you are going out with, is going out now with Cleo Townie.)"
    assert "You are going out with Bram Townie (who is going out with Cleo Townie as well)." in town.cue(ada, {}, 0)
    assert any("Word reached Ada Townie: Bram Townie asked out Cleo Townie" in l for l in life.chronicle())


def test_a_rest_is_not_a_nights_sleep_and_home_is_her_house(the_town):
    """At the fast rate the Mayor rested eleven times in an evening, stood at 100 at midnight and danced on the
    Square till morning; and "teleport home" asked the grid, which has no home for him, and timed out."""
    tools = _load("tools/opensim_tools.py")
    ada = mind._ears["ada"]
    the_town["places"][0]["offers"] = "rest"
    life.feel("ada")
    life._change(lambda t: t["needs"]["ada"].update(energy=50))
    life.do(ada, "rest"), life.do(ada, "rest")
    assert life.feel("ada")["energy"] <= life.REST_TO
    ada.body.replies["scene"] = (200, {"state": {"sitting": True, "avatars": []}, "objects": [
        {"name": "plaza bench 1", "id": "p1", "position": [50, 51, 26]}, {"name": "plaza bench 2", "id": "p2", "position": [50, 50, 26]}]})
    ada.seat = "plaza bench 1"
    ada.body.sent.clear()
    life.do(ada, "rest")
    assert not [c for c in ada.body.sent if c[0] == "sit"]         # seated already: she does not hop to the nearer bench
    _alone()
    ada.body.replies["state"] = (200, {"region": "Town", "position": [50, 51, 26], "sitting": True, "avatars": []})
    town.look()
    ada.seat = "plaza bench 2"
    ada.body.replies["state"] = (200, {"region": "Town", "position": [56, 51, 26], "sitting": True, "avatars": []})
    town.look()
    assert not ada.riding                                  # another seat six metres on is a change of seat, not a ride
    fleet._loader.get_plugin_state("opensim").data["accounts"]["ada"]["home"] = "Harbor Café"
    ada.body.replies["teleport"] = (200, {"ok": True, "region": "Town"})
    assert tools.execute("opensim_teleport", {"avatar": "ada", "home": True}, None) == ("You are home, at Harbor Café.", True)
    assert ada.body.sent[-1] == ("teleport", {"position": [200.0, 60.0, 26.5]})


def test_she_is_told_where_she_has_never_been(the_town):
    """Two days after the town got a balloon, a car and a boat, nobody had gone to look."""
    ada = mind._ears["ada"]
    assert "You have never been to: Harbor Café." in town.cue(ada, {}, 0)       # she stands at the Library: that one she knows
    ada.position = [200, 60, 26]
    assert "never been" not in town.cue(ada, {}, 0) and "never been" not in town.cue(ada, {}, 0)
    assert fleet._loader.get_plugin_state("opensim").data["town"]["been"]["ada"] == ["Library", "Harbor Café"]


def test_going_out_means_going_somewhere_together(the_town):
    """Three couples, a balloon and a car for two, a rose garden with tables for two: in two days nobody had
    taken anybody anywhere. Doing something with her beside you is a date, and the line says when there was none."""
    tools = _load("tools/town_tools.py")
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    life.warm("ada", "bram", 4)
    tools.execute("town_bond", {"avatar": "ada", "who": "Bram Townie", "do": "ask_out"}, None)
    tools.execute("town_bond", {"avatar": "bram", "who": "Ada Townie", "do": "accept"}, None)
    line = town.cue(ada, {}, 0)
    assert "You are going out with Bram Townie. You two have never been out together." in line and "a ride for two: town_date takes them there." in line
    town.earn("ada", 10)
    ada.position = bram.position = [200, 60, 26]
    _alone()
    assert "out with" not in life.do(ada, "drink")          # he is not there
    _sees("ada", bram=3)
    score = life.bond("ada", "bram")["score"]
    assert life.do(ada, "drink").endswith("You are out with Bram Townie: this is what going out is.")
    assert life.bond("ada", "bram")["score"] == score + 1 and life.out_last("bram", "ada") == life.now().date().isoformat()
    life.do(ada, "drink")
    assert life.bond("ada", "bram")["score"] == score + 1  # the same thing again is nothing new
    life.do(ada, "dance"), life.do(ada, "eat"), life.do(ada, "dance")
    assert life.bond("ada", "bram")["score"] == score + 3  # three things in a town day, and no more
    assert any("Ada Townie and Bram Townie are out together at Harbor Café (drink)" in l for l in life.chronicle())
    assert "never been out" not in town.cue(ada, {}, 0) and "Being out together is" not in town.cue(ada, {}, 0)
    assert "You two were last out together 2 days ago." in town.cue(bram, {}, 0, life.now() + datetime.timedelta(days=2))



def test_a_hold_that_ends_is_not_charged_for_the_time_it_held(the_town, monkeypatch):
    """The needs clock is written only now and then. A hold that was released (a date over, the town no longer
    paused) was charged for the whole time it had held: six town hours of hunger at the end of a half hour's date."""
    clock = [NOON]
    monkeypatch.setattr(life, "now", lambda real=None: clock[0])
    life.feel("ada")
    life._change(lambda t: t["needs"]["ada"].update(food=70.0, fun=70.0, energy=70.0, company=70.0))
    clock[0] += datetime.timedelta(minutes=2)                # (not long enough for a write of its own)
    life.hold("ada", True, ease=False)
    clock[0] += datetime.timedelta(hours=9)                  # a night with nobody in town
    assert life.feel("ada")["food"] > 69
    life.hold("ada", False)
    clock[0] += datetime.timedelta(minutes=3)
    row = life.feel("ada")
    assert row["food"] > 69 and row["energy"] > 69           # only the minutes since, not the nine hours
    clock[0] += datetime.timedelta(hours=2)
    assert 55 < life.feel("ada")["food"] < 62                # and from here the hours wear on her again
    # asleep and awake change the rate from the moment they change
    life._set_asleep("ada", True)
    clock[0] += datetime.timedelta(hours=1)
    assert life.feel("ada")["energy"] > 70
    life._set_asleep("ada", False)
    # the clock set back (a fast town day switched to the computer's own time): her needs do not stand still for days
    clock[0] -= datetime.timedelta(days=3)
    life.feel("ada")
    clock[0] += datetime.timedelta(hours=2)
    assert life.feel("ada")["food"] < life._data()["needs"]["ada"]["food"] + 0.01 and life.feel("ada")["food"] < 55
