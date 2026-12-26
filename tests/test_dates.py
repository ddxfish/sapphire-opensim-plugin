"""OpenSim: out together. Dates and outings, where the town gathers, and people who are not ours
(town.py, life.py). The shift of 2026-12-25: a place to hang out with them, not a simulation to watch.
No gateway, no model, no threads: bodies record what they are sent. Run as test_opensim.py says."""
import datetime
import time
import types

import pytest

from plugins.opensim import fleet, keep, life, mind, town, wardrobe
from test_town import NOON, _alone, _cue, _load, _sees, the_town  # noqa: F401  (the_town is the town every test here stands in)

ROBIN = {"name": "Robin V", "id": "Robin_V-id"}
PIER = {"name": "Pier", "x": 100, "y": 100, "z": 26, "offers": "ride", "about": "a boat for two"}


@pytest.fixture(autouse=True)
def evening(the_town, monkeypatch):
    """Seven in the evening, off shift; a way that is led starts no thread (the test walks it); nobody waits."""
    started = []
    monkeypatch.setattr(life, "now", lambda real=None: NOON.replace(hour=19))
    monkeypatch.setattr(town.acting, "house", lambda fn, args=(), name="": types.SimpleNamespace(start=lambda: started.append((fn, args))))
    for e in mind._ears.values():
        e.stop = types.SimpleNamespace(wait=lambda s=None: False, is_set=lambda: False, set=lambda: None)
    return started


def _date(scope, who, place, say=""):
    return _load("tools/town_tools.py").execute("town_date", {"avatar": scope, "with": who, "place": place, "say": say}, None)


def _quiet(e):
    while e.job() is not None:
        pass


def _spoke(e, name="Robin V"):
    """The person said to her a moment ago that they would like to go (mind._decide, through town.talked)."""
    e.talks = {**getattr(e, "talks", {}), town.person(name): (1, time.monotonic())}
    e.go = {**getattr(e, "go", {}), town.person(name): time.monotonic()}


def _view(e, far, moving=False, **more):
    return {"region": "Town", "position": list(e.position), "moving": moving, "avatars": [{**ROBIN, "distance": far, **more}]}


def test_she_takes_a_visitor_out_and_leads_the_way_at_a_walk(the_town, evening, monkeypatch):
    """Krem: "I say hey sapphire, want to go on a date? And SHE suggests a spot as much as I do, and she leads us
    there while we talk." She walks in short legs, stops when they fall behind, and is told when they are there."""
    ada = mind._ears["ada"]
    _alone()
    assert _date("ada", "Robin V", "Harbor Café") == (
        "Robin V is not near you. An outing starts side by side: go to them first, or wait until they are here.", False)
    _sees("ada", Robin_V=3)
    assert _date("ada", "Robin V", "the moon") == ("Say where, by a place's name: Harbor Café.", False)
    assert _date("ada", "", "Harbor Café")[1] is False
    assert _date("ada", "robin", "harbor") == (           # a person is asked first, and answers
        "Robin V has not said anything to you yet. Ask them aloud first, in your own words, and call this once they have said yes.", False)
    _spoke(ada)
    life.feel("ada")
    life._change(lambda t: t["needs"]["ada"].update(food=3, fun=2))
    assert "faint with hunger" in life.feeling("ada")
    said, ok = _date("ada", "robin", "harbor")
    assert ok and said.startswith("You lead the way to Harbor Café at a walk, with Robin V beside you. Talk on the way.")
    assert not [c for c in ada.body.sent if c[0] == "say"]
    assert life.feeling("ada") == ""                         # taken up with them: nothing presses
    o = town.outing_of(ada)
    assert o.stage == "going" and o.visitor and town.outing_of("@Robin V") is o and evening == [(town._lead, (o,))]
    assert life._data()["needs"]["ada"]["held"] is True      # a half hour with a person is not six hours of hunger
    steps = iter([_view(ada, 3), {**_view(ada, 14, True, position=[44, 50, 26]), "position": [56, 50.4, 26]},
                  {**_view(ada, 14), "position": [56, 50.4, 26]}, {**_view(ada, 4), "position": [56, 50.4, 26]},
                  {**_view(ada, 2), "position": [199, 60, 26]}])
    ada.body.replies["state"] = lambda: (200, next(steps))
    monkeypatch.setattr(town, "LEAD_LEAST", -1)
    ada.body.sent.clear()
    town._lead(o)
    assert ada.body.sent[0] == ("route", {"position": [200.0, 60.0, 26.0]})         # asked of her gateway first: it has no map here
    assert [(p, b) for p, b in ada.body.sent if p not in ("state", "route")][:4] == [
        ("walk_to", {"position": [56.0, 50.4, 26]}),         # a short leg: she walks, she does not run
        ("stop", None), ("turn_to", {"position": [44, 50, 26]}),     # they fell behind: she stops and turns to them
        ("walk_to", {"position": [62.0, 50.8, 26]})]         # they are beside her again: on she goes
    told = _cue("ada")
    assert "(On your way to Harbor Café: Robin V has fallen behind, 14 m back, and you are waiting for them. Call them over in a few words.)" in told
    assert told[-1].startswith("(You and Robin V are at Harbor Café now. Here you can (town_do): eat (3 coins), drink (2 coins), dance. "
                               "Do one of them now and ask Robin V to join you. This is your date: talk with them")
    assert ada.wake.is_set() and o.stage == "there" and life.bond("ada", "@Robin V")["score"] == 1
    log = life.chronicle()
    assert any("Ada Townie takes Robin V out to Harbor Café" in l for l in log)
    assert any("Ada Townie and Robin V are out together at Harbor Café (the way there)" in l for l in log)
    # what they do there together is the date, and an empty pocket does not spoil it
    _sees("ada", Robin_V=2)
    assert town.coins("ada") == 0
    assert life.do(ada, "drink") == "You have a drink. You are out with Robin V: this is what going out is."
    life.do(ada, "dance")
    assert life.bond("ada", "@Robin V")["score"] == 3 and ada.dancing
    food = life.feel("ada")["food"]
    monkeypatch.setattr(life, "now", lambda real=None: NOON.replace(hour=23))
    assert life.feel("ada")["food"] == food                  # four town hours later: held


def test_a_date_is_kept_going_and_ends_when_they_part(the_town, evening, monkeypatch):
    """Krem: "it would last about 30 minutes for a date cycle, and the bot would ask if the user want to continue...
    'hey want to keep going and go to the lighthouse or stay here longer?'" """
    the_town["places"].append(dict(PIER))
    ada = mind._ears["ada"]
    ada.position = [200, 60, 26]
    _sees("ada", Robin_V=2)
    _spoke(ada)
    said, ok = _date("ada", "Robin V", "Harbor Café")
    assert ok and said.startswith("You are there already. You and Robin V are at Harbor Café now.") and evening == []
    o, view, now = town.outing_of(ada), _view(ada, 2), time.monotonic()
    town._dates({"ada": view}, now)
    assert _cue("ada") == []                                 # nothing yet: they only just sat down
    monkeypatch.setattr(town, "QUIET_DATE", -1)
    o.turn = -1
    for i in range(3):                                       # a way in each time, never a question to read out
        _quiet(ada)
        town._dates({"ada": view}, now)
        said = _cue("ada")
        assert len(said) == 1 and said[0].startswith(f"(A quiet moment with Robin V at Harbor Café. It is yours to break. {town.CURIOUS[i]}")
        assert said[0].endswith(' One question, a sentence or two, aloud: one that only they could answer, never "how was your day" or "what do you do".)')
        assert ("Or do something here with them (town_do: eat (3 coins), drink (2 coins), dance) and ask them to join in." in said[0]) == (i == 2)
    town.person_spoke(ada)
    _quiet(ada)
    assert o.quiet == 0                                      # they spoke: it is a date again
    monkeypatch.setattr(town, "QUIET_DATE", 10 ** 6)
    assert town.cycle(o) == 30 * 60
    the_town["date_minutes"] = 10
    assert town.cycle(o) == 600
    monkeypatch.setattr(town, "cycle", lambda o: -1)
    town._dates({"ada": view}, now)
    assert _cue("ada") == ["(You and Robin V have been at Harbor Café a good while. Ask them, in your own words, what they would like: "
                           "to go on somewhere else together (Pier (a boat for two) would suit now), or to stay here longer. "
                           "When you two have settled on a place, town_date leads the way there. If it is time to part, say so warmly.)"]
    # on to the next place: the same date, a new way, on their word
    assert _date("ada", "Robin V", "Pier")[1] is False       # she was told to ASK: the way is not open until they answer
    town.talked(ada, "Robin V", "Robin_V-id", True, "sure, the pier")
    said, ok = _date("ada", "Robin V", "Pier", say="Come on then,   the boat is waiting.")
    assert ok and said.startswith("You lead the way to Pier at a walk") and said.endswith(" You said so aloud: do not say it again in your reply.")
    assert ("say", {"text": "Come on then, the boat is waiting."}) in ada.body.sent       # what she says as she sets off rides on the call
    nxt = town.outing_of(ada)
    assert nxt is not o and o.stage == "over" and nxt.been == ["Harbor Café", "Pier"] and life._data()["needs"]["ada"]["held"] is True
    # they part: apart for a while, and it is over
    nxt.stage = "there"
    town._dates({"ada": _view(ada, 80)}, now)
    assert town.outing_of(ada) is nxt
    town._dates({"ada": _view(ada, 80)}, now + town.APART_FOR + 1)
    assert town.outing_of(ada) is None and nxt.stage == "over" and life._data()["needs"]["ada"]["held"] is False
    assert any("Ada Townie and Robin V are no longer out together: you went your own ways" in l for l in life.chronicle())


def test_a_blocked_way_is_the_short_way_and_one_who_never_comes_is_let_be(the_town, evening, monkeypatch):
    ada = mind._ears["ada"]
    _sees("ada", Robin_V=3)
    _spoke(ada)
    _date("ada", "Robin V", "Harbor Café")
    o = town.outing_of(ada)
    _quiet(ada)
    mind.heard(ada, {"type": "walk_done", "result": "blocked", "position": [60, 40, 26]})
    assert o.blocked and _cue("ada") == [] and not ada.wake_said         # her way with them: not a line of its own
    assert town._inward([50, 50, 26]) == [80.0, 52.0, 26] and town._inward([120, 55, 26]) is None      # in toward the middle of town
    calls = []

    def state():                                             # blocked again on the way round: then it is the short way
        calls.append(1)
        if len(calls) == 3:
            o.blocked = True
        return 200, _view(ada, 3)

    ada.body.replies["state"] = state
    ada.body.replies["scene"] = (200, {"state": _view(ada, 3), "objects": []})
    ada.body.sent.clear()
    town._lead(o)
    walks = [b["position"] for p, b in ada.body.sent if p == "walk_to"]
    assert walks[0][1] > 41.2                                # round by the middle first (north-east), not straight on to the café
    assert ("teleport", {"position": [200, 60, 26.5]}) in ada.body.sent
    assert ("teleport_offer", {"id": "Robin_V-id", "message": "This way to Harbor Café"}) in ada.body.sent
    told = _cue("ada")
    assert told[0] == ("(The way to Harbor Café was blocked, so you took the short way: you are there, and Robin V has your invitation to "
                       "teleport to you. They are out of earshot now: opensim_im tells them to take it. Wait for them here.)")
    assert told[-1].startswith("(You and Robin V are at Harbor Café now.") and o.stage == "there"      # and they came
    town._over(o)
    # the visitor stays where they are: she waits, and then lets it be
    ada.position = [50, 50, 26]
    _sees("ada", Robin_V=3)
    _spoke(ada)
    _date("ada", "Robin V", "Harbor Café")
    o = town.outing_of(ada)
    monkeypatch.setattr(town, "LEAD_GIVE_UP", -1)
    ada.body.replies["state"] = (200, _view(ada, 25))
    _quiet(ada)
    town._lead(o)
    assert town.outing_of(ada) is None and _cue("ada")[-1] == "(Your outing is over: Robin V did not come along to Harbor Café.)" and ada.wake.is_set()


def test_two_residents_out_together_and_word_of_it_gets_round(the_town, evening, monkeypatch):
    """One of ours who is taken along follows by herself. Whoever she goes out with hears of it: that is the drama."""
    tools = _load("tools/town_tools.py")
    ada, bram, cleo = (mind._ears[s] for s in ("ada", "bram", "cleo"))
    life.warm("bram", "cleo", 6)
    tools.execute("town_bond", {"avatar": "bram", "who": "Cleo Townie", "do": "ask_out"}, None)
    tools.execute("town_bond", {"avatar": "cleo", "who": "Bram Townie", "do": "accept"}, None)
    _sees("ada", bram=3, cleo=30)
    _quiet(bram), _quiet(cleo)
    said, ok = _date("ada", "Bram Townie", "Harbor Café")
    assert ok and ("follow", {"id": "ada-id", "distance": 2}) in bram.body.sent and bram.tag["id"] == "ada-id"
    assert _cue("bram") == ["(Ada Townie is taking you out to Harbor Café: you walk along with them. opensim_stop is how you stay behind.)"]
    o = town.outing_of(bram)
    assert o is town.outing_of(ada) and not o.visitor and "held" not in life._data().get("needs", {}).get("ada", {})
    assert town.seen("bram") == "tends the café bar; out with Ada Townie"
    assert "You are walking to Harbor Café with Ada Townie: Ada Townie is taking you out and leads the way" in town.cue(bram, {}, 0)
    _sees("cleo", bram=3)
    assert _date("cleo", "Bram Townie", "Harbor Café") == ("Bram Townie is out with Ada Townie right now.", False)
    assert town.moved(ada, "harbor café") is True and town.outing_of(ada) is o      # opensim_go to where she is leading: nothing new
    score = life.bond("bram", "cleo")["score"]
    ada.position = bram.position = [200, 60, 26]
    town._arrive(o)
    assert bram.tag is None and ("stop", None) in bram.body.sent
    assert town.meeting_of(ada) is not None and town.meeting_of(ada) is town.meeting_of(bram)      # there, they talk
    assert _cue("cleo")[-1] == "(Word reaches you: Bram Townie, whom you are going out with, is out at Harbor Café with Ada Townie.)"
    assert life.bond("bram", "cleo")["score"] == score - 1 and life.bond("ada", "bram")["score"] == 1
    assert "You are out with Bram Townie here: you brought them." in town.cue(ada, {}, 0)
    assert "You are out with Ada Townie here: Ada Townie brought you." in town.cue(bram, {}, 0)
    # two of ours: after a good while she asks, and the second time round the evening is over
    monkeypatch.setattr(town, "cycle", lambda o: -1)
    _sees("ada", bram=2)
    view = ada.body.call("state", get=True)[1]
    _quiet(ada)
    town._dates({"ada": view}, time.monotonic())
    assert _cue("ada")[0].startswith("(You and Bram Townie have been at Harbor Café a good while.")
    _quiet(ada)
    town._dates({"ada": view}, time.monotonic())
    assert town.outing_of(ada) is None and _cue("ada") == ["(Your outing is over: it was a good while together.)"]
    # one who is taken along and goes her own way has left
    _sees("ada", bram=3)
    _date("ada", "Bram Townie", "Harbor Café")
    assert town.outing_of(bram) is not None and town.outing_of(bram).stage == "there"        # she stood there already
    _date("ada", "Bram Townie", "Library")
    assert town.outing_of(bram).stage == "going" and town.moved(bram) is False
    assert town.outing_of(bram) is None and town.outing_of(ada) is None and bram.tag is None


def test_a_visitor_counts_like_anyone_and_answers_in_their_own_words(the_town):
    """A person is not one of ours and has no tools: she is the one who writes down what the two of them are,
    and only when they are as close as it takes. A dating sim has to be earned."""
    tools = _load("tools/town_tools.py")
    ada, cleo = mind._ears["ada"], mind._ears["cleo"]
    bond = lambda do, who="Robin V": tools.execute("town_bond", {"avatar": "ada", "who": who, "do": do}, None)
    _sees("ada", Robin_V=3)
    assert bond("warmer", "Nobody Here") == ("Nobody else called 'Nobody Here' lives here or is near you.", False)
    town.talked(ada, "Robin V", "Robin_V-id", True), town.talked(ada, "Robin V", "Robin_V-id", True)
    assert life.bond("ada", "@Robin V")["score"] == 1       # talk warms once a town day
    view = ada.body.call("state", get=True)[1]
    assert "Near you: Robin V (3 m: a visitor; you barely know each other)." in town.cue(ada, view, 0)
    assert bond("warmer") == ("Noted: you feel warmer toward Robin V. Now: you get on.", True)
    assert bond("accept") == ("You and Robin V are not close enough for that yet: you get on. Tell them so in your own way: "
                              "time together comes first (town_date takes them out).", False)
    assert bond("decline")[1] is True and bond("ask_out")[1] is False
    life.warm("ada", "@Robin V", 3)
    assert bond("ask_out") == ("You asked Robin V out. Ask them aloud too: they answer in their own words. When it is a yes, "
                               "town_bond accept makes it so; a no, town_bond decline.", True)
    assert bond("accept") == ("It is a yes. You and Robin V are going out now.", True)
    assert life.together("ada") == [("Robin V", "dating")] and life.partners("ada") == ["@Robin V"]
    assert "You are going out with Robin V. You two have never been out together." in town.cue(ada, view, 0)
    _alone()
    assert town.known(ada, "robin") == "@Robin V" and town.name_of("@Robin V") == "Robin V"      # known while away too
    # a treat is for whoever is beside her
    town.earn("ada", 5)
    ada.position = [200, 60, 26]
    assert tools.execute("town_treat", {"avatar": "ada", "who": "Robin V", "what": "drink"}, None) == ("Robin V is not beside you.", False)
    _sees("ada", Robin_V=2)
    assert tools.execute("town_treat", {"avatar": "ada", "who": "Robin V", "what": "drink"}, None) == ("You gave Robin V something to drink (2 coins).", True)
    assert "@Robin V" not in life._data()["needs"]           # a visitor's hunger is not ours to keep
    # her own user and an avatar with no card: what the two of them are is theirs, not a score of ours
    owner = {"name": "Kim Owner", "id": "owner-id", "distance": 2}
    assert town._visitor(cleo, owner) == "your user" and town._visitor(ada, owner) == "your user; you barely know each other"
    town.talked(cleo, "Kim Owner", "owner-id", True)
    assert life.bond("cleo", "@Kim Owner")["score"] == 0 and life.bond("ada", "@Kim Owner")["score"] == 0


def test_the_town_gathers_somewhere_and_there_is_a_quiet_spot(the_town, monkeypatch):
    """Krem: "party mode or group mode would cause the bots to congregate in one or two spots, maybe one extra
    spot for loners like the town square bench"."""
    the_town["places"] = [{"name": "Square", "x": 100, "y": 100, "z": 26, "offers": "rest"},
                          {"name": "Harbor Café", "x": 200, "y": 60, "z": 26, "offers": "eat drink dance"},
                          {"name": "Arcade", "x": 150, "y": 150, "z": 26, "offers": "play"},
                          {"name": "Garden", "x": 20, "y": 200, "z": 26, "offers": "eat drink rest"}]
    names = lambda at: (town.gathering(at)[0], [p["name"] for p in town.gathering(at)[1]], town.gathering(at)[2]["name"])
    eve = NOON.replace(hour=19)
    assert names(eve) == ("this evening", ["Harbor Café"], "Square")
    assert names(NOON.replace(hour=14)) == ("this afternoon", ["Arcade"], "Square")
    assert names(NOON.replace(hour=2)) == ("", [], "Square")
    morning = NOON.replace(hour=8)
    assert names(morning)[1] != names(morning + datetime.timedelta(days=1))[1]      # breakfast is somewhere else tomorrow
    ada = mind._ears["ada"]
    assert "The town gathers at Harbor Café this evening. Square is where to be by yourself." in town.cue(ada, {}, 0, eve)
    town._abouts.update({"Bram Townie": ("Harbor Café", False), "Robin V": ("Arcade", True), "Cleo Townie": ("", False)})
    assert ("The town gathers at Harbor Café (Bram Townie there now) this evening. Square is where to be by yourself. "
            "Elsewhere: Robin V (a visitor) at Arcade.") in town.cue(ada, {}, 0, eve)
    ada.position = [200, 60, 26]
    line = town.cue(ada, {}, 0, eve)
    assert "The town gathers here this evening." in line and "gathers at" not in line
    assert "gathers" not in town.cue(ada, {}, 0, NOON.replace(hour=2))
    monkeypatch.setattr(town, "SMALL_TOWN", 2)               # a bigger town gathers at two
    assert names(eve)[1] == ["Harbor Café", "Garden"]
    monkeypatch.setattr(life, "now", lambda real=None: eve)
    board, ok = _load("tools/town_tools.py").execute("town_board", {"avatar": "ada"}, None)
    assert ok and "The town gathers at Harbor Café and at Garden this evening. Square is where to be by yourself." in board
    assert "- Bram Townie (you barely know each other): tends the café bar; at Harbor Café now" in board


def test_a_persons_turn_is_told_of_the_town_and_she_is_nudged_to_ask(the_town, evening):
    """Krem: "the bots would have to get a nudge 'ask your user if they want to go to the lighthouse'." """
    the_town["places"].append(dict(PIER))
    ada = mind._ears["ada"]
    view = {"avatars": [{**ROBIN, "distance": 2}]}
    assert town.scene(ada, view, cued=True) == ""            # her free-time line says it all already
    line = town.scene(ada, view)
    assert line.startswith(" It is Friday 19:00 in town. Near you: Robin V (2 m: a visitor; you barely know each other).")
    assert "Places to go together: Harbor Café (eat drink dance), Pier (ride)." in line and "ask them out" not in line
    assert " town_date takes someone out once they have said yes: you settle the place together, and you lead the way there at a walk." in line
    assert line.endswith(" When they ask you to come along: opensim_follow. When they ask to be left alone: town_leave.")
    town.talked(ada, "Robin V", "Robin_V-id", False)         # one of several who answered: not a talk of their own
    assert "ask them out" not in town.scene(ada, view)
    say = lambda text: town.talked(ada, "Robin V", "Robin_V-id", True, text)
    say("I only got into town an hour ago, to be honest")
    line = town.scene(ada, view)
    # they talk, just the two of them: she is with them now, and her turn is about the talk, not about where to go next
    assert "You are keeping Robin V company" in line and "The talk is going, so stay in it: there is no hurry to go anywhere" in line
    assert "Places to go together" not in line and "town_date" not in line and "ask them out" not in line
    say("I used to sail a little, years ago, on a lake up north"), say("my father taught me before he sold the boat")
    assert "ask them out" not in town.scene(ada, view)       # she is in no hurry
    say("and you, have you always lived in this town?")
    line = town.scene(ada, view)
    assert "You have been talking with Robin V a while. If you like their company, ask them out in your own words: " in line
    assert " would suit now, and they may have an idea of their own. town_date takes someone out" in line
    assert "ask them out" not in town.scene(ada, view)       # now and then, not on every turn
    lines = [town.scene(ada, view) for _ in range(4)]
    ways = [next(m for m in town.MOVES if m in line) for line in lines]
    assert len(set(ways)) == 4                               # a different way to go on each turn: not every line ends in a question
    say("could we go somewhere with a view?")                # they bring it up: then she is told what there is, and where
    line = town.scene(ada, view)
    assert "Places to go together: " in line and "town_date leads the way there once you two have settled on one." in line
    say("yes"), say("ok"), say("no, let's stay"), say("hm")   # a word at a time, and a no: the way is not open any more
    line = town.scene(ada, view)
    assert "They are giving you little to go on. Do not question them now: carry it yourself for a moment." in line
    assert "Places to go together" not in line
    _sees("ada", Robin_V=2)
    # whether they said yes is not left to her reading of it
    assert _date("ada", "Robin V", "Pier", say="Come on!") == (
        "Robin V has not said they want to go anywhere, or not lately. Ask them plainly where they would like to go, and call this "
        "when they say yes. If they would rather stay and talk, stay and talk.", False)
    say("I'd rather just sit here and talk a while")
    assert _date("ada", "Robin V", "Pier")[1] is False
    ada.asked_out = {"@Robin V": time.monotonic()}           # she asked them out a moment ago, and they say:
    say("ok so tell me, what is it you do all day?")
    assert _date("ada", "Robin V", "Pier")[1] is False       # not a yes
    say("sure, sounds good")
    assert _date("ada", "Robin V", "Pier")[1] is True
    line = town.scene(ada, view)
    assert "You are leading Robin V to Pier and you are walking already: you need no tool" in line
    assert "Places to go together" not in line and "opensim_follow" not in line
    the_town["town_life"] = False
    assert town.scene(ada, view) == ""


def test_with_a_person_the_talk_is_the_date_and_the_place_is_where_they_sit(the_town, evening, monkeypatch):
    """Krem, after his first evening there by voice: "she just kept saying 'do you want to go to xyz' ... it should be
    more of a one on one conversation"; "I want bots to aim for 30 minutes at each spot"."""
    the_town["places"].append(dict(PIER))
    ada = mind._ears["ada"]
    ada.position = [200, 60, 26]
    _sees("ada", Robin_V=2)
    view = ada.body.call("state", get=True)[1]
    say = lambda text: town.talked(ada, "Robin V", "Robin_V-id", True, text)
    say("yes, let's go to the Harbor Café")
    assert _date("ada", "Robin V", "Harbor Café")[1] is True
    o = town.outing_of(ada)
    assert o.stage == "there" and not o.casual
    say("I like how quiet it is here in the evening")
    line = town.scene(ada, view)
    assert "You are on a date with Robin V at Harbor Café" in line and "You two have only just got here." in line
    assert "The talk is going, so stay in it" in line and "Places to go together" not in line and "town_do" not in line
    assert "Other places are for when they ask to go on, or when you are told it is time: do not bring one up now." in line
    # she does not lead them on by her own idea a moment after they sat down
    assert _date("ada", "Robin V", "Pier", say="Come on, the boat!") == (       # their yes to the café is spent: the next place takes a new word
        "Robin V has not said they want to go anywhere, or not lately. Ask them plainly where they would like to go, and call this "
        "when they say yes. If they would rather stay and talk, stay and talk.", False)
    assert town.outing_of(ada) is o and not [b for p, b in ada.body.sent if p == "say"]
    # the half hour is up, but they are in the middle of talking: the question waits for a lull
    now = time.monotonic()
    o.asked = now - town.cycle(o) - 60
    _quiet(ada)
    town._dates({"ada": _view(ada, 2)}, now)
    assert _cue("ada") == [] and town.mood(o) == "warm"
    o.said = [(now - 140, 9), (now - 100, 9)]                # a lull
    town._dates({"ada": _view(ada, 2)}, now)
    assert len(_cue("ada")) == 1 and "have been at Harbor Café a good while" in _cue("ada")[0]
    assert "Places to go together" not in town.scene(ada, view) and _date("ada", "Robin V", "Pier")[1] is False     # asked, not yet answered
    say("sure")
    assert "Places to go together: Pier (ride)" in town.scene(ada, view)
    # and when THEY want to go, she takes them
    o.there = time.monotonic()
    say("that boat at the pier looks fun")
    assert _date("ada", "Robin V", "Pier")[1] is True
    led = town.outing_of(ada)
    assert led is not o and led.stage == "going" and town.leading(ada) is led
    # on the way she is leading: going elsewhere by herself, or following whom she leads, is not what she does
    tools = _load("tools/opensim_tools.py")
    assert tools.execute("opensim_go", {"avatar": "ada", "to": "Library"}, None) == (
        "You are leading Robin V to Pier and you are walking there already. To take them somewhere else instead: town_date "
        "with that place. To call it off: opensim_stop.", False)
    assert tools.execute("opensim_follow", {"avatar": "ada", "who": "Robin V"}, None) == (
        "You are leading Robin V to Pier: they walk with you, and you wait by yourself when they fall behind. Keep going. "
        "To call it off: opensim_stop.", False)
    assert _date("ada", "Robin V", "Pier") == (
        "You are on your way to Pier with Robin V already: keep walking and talking. You are told when you are there.", False)
    assert town.outing_of(ada) is led and ada.tag is None
    assert tools.execute("opensim_stop", {"avatar": "ada"}, None)[1] is True and town.outing_of(ada) is None


def test_a_talk_belongs_to_whoever_said_hello_until_they_call_another_by_name(the_town, evening):
    """Two of them in earshot of a visitor answered every line he said, one after the other."""
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    assert town.company("Robin V") == []                     # nobody's: everyone in earshot answers the first line
    town.talked(ada, "Robin V", "Robin_V-id", False, "evening, you two"), town.talked(bram, "Robin V", "Robin_V-id", False, "evening, you two")
    assert town.company("Robin V") == [ada] and town.outing_of(ada) is None      # the first to answer (the nearest) has the talk
    town.talked(ada, "Robin V", "Robin_V-id", True, "so how long have you lived here?")
    assert town.outing_of(ada).casual and town.company("Robin V") == [ada]
    town.talked(bram, "Robin V", "Robin_V-id", True, "Bram, what do you think?")              # called by name: it is his now
    assert town.outing_of(ada) is None and town.outing_of(bram).casual and town.company("Robin V") == [bram]
    assert any("Your time with Robin V is over: Robin V is talking with Bram Townie now." in l for l in _cue("ada"))
    town._greeted["Robin V"]["away"] = True
    town._over(town.outing_of(bram), log=False)
    assert town.company("Robin V") == []                     # they asked to be left alone
    # out with one of her own kind when a person comes to talk with her: the person comes first
    o = town.Outing(ada, {"bram": {"name": "Bram Townie", "id": bram.id, "ear": bram}}, {"name": "Harbor Café", "position": [200, 60, 26]}, casual=True)
    with town._lock:
        town._outings.append(o)
    town._greeted.clear()
    town.talked(ada, "Robin V", "Robin_V-id", True, "hey Ada, do you have a minute?")
    assert town.outing_of(bram) is None and town.outing_of(ada).visitor and town.company("Robin V") == [ada]


def test_someone_who_is_out_with_one_of_them_hears_her_and_not_the_whole_town(the_town, evening):
    """Krem, walking to the balloon with Ada: "other bots were there and they all started talking"."""
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    for e in (ada, bram):
        e.body.replies["state"] = (200, {"avatars": [{**ROBIN, "distance": 6}]})
    assert mind._audience(ada) and mind._audience(bram)      # a person nobody is with: the town is heard, as it is
    town.talked(ada, "Robin V", "Robin_V-id", True, "hello Ada")
    assert town.company("Robin V") == [ada]
    assert mind._audience(ada) and not mind._audience(bram)  # with Ada now: Bram's talk goes on in text
    town.talked(bram, "Robin V", "Robin_V-id", False, "Bram, what do you make of this?")
    assert mind._audience(bram)                              # spoken to, he answers aloud


def test_a_person_in_town_is_walked_up_to_and_asked_along_by_one_of_them(the_town, evening):
    """Krem: "I want the bots to try to start a one-on-one with humans if they get in"."""
    the_town["places"].append(dict(PIER))
    ada, bram, cleo = (mind._ears[s] for s in ("ada", "bram", "cleo"))
    fleet._loader.get_plugin_state("opensim").data["accounts"]["bram"]["job"] = ""         # off work, all three
    _alone()
    ada.position = bram.position = [200, 60, 26]
    far = lambda e, d: e.body.replies.__setitem__("state", (200, {"region": "Town", "position": list(e.position), "avatars": [
        {**ROBIN, "distance": d, "position": [200, 60 + d, 26]}]}))
    far(ada, 40), far(bram, 30)
    town.look()
    assert town._abouts == {"Ada Townie": ("Harbor Café", False), "Bram Townie": ("Harbor Café", False), "Cleo Townie": ("Library", False),
                            "Robin V": ("", True)}
    assert ("walk_to", {"position": [200.0, 87.5, 26]}) in bram.body.sent       # the nearest one goes over, on her feet
    assert not [c for c in ada.body.sent if c[0] == "walk_to"] and _cue("bram") == _cue("ada") == []
    far(bram, 4)
    town.look()
    said = _cue("bram")
    assert len(said) == 1 and bram.wake.is_set() and said[0].startswith(
        "(Robin V, a visitor, is here, 4 m from you. Say hello, and ask whether they would like to do something together, just the two of you: ")
    assert said[0].endswith(" would suit now. They may have an idea of their own, or would rather stay and talk: then you stay and "
                            "talk. Say it aloud, and wait for their answer.)")
    assert _cue("ada") == [] and _cue("cleo") == []          # one of them, not the whole room
    _quiet(bram)
    town.look()
    assert _cue("bram") == [] and _cue("ada") == []          # and once is enough for a while
    town._greeted["Robin V"]["at"] -= town.GREET_AGAIN + 1   # they passed: some minutes on, someone else tries
    far(ada, 6), far(bram, 4)
    town.look()
    assert _cue("ada")[0].startswith("(Robin V, a visitor, is here, 6 m from you.") and _cue("bram") == []
    town._greeted["Robin V"]["at"] -= town.GREET_AGAIN + 1
    _quiet(ada)
    town.talked(bram, "Robin V", "Robin_V-id", True)         # in talk with one of them: nobody else walks up
    town.look()
    assert _cue("ada") == []


def test_engaged_following_or_gone_as_they_ask(the_town, evening, monkeypatch):
    """Krem: "the bot can either be engaged, follow, or go away basically if people ask. And when engaged it asks
    questions about the person, not cliche, ones that could start a real conversation." """
    tools = _load("tools/town_tools.py")
    the_town["places"].append({"name": "Square", "x": 100, "y": 100, "z": 26, "offers": "rest"})
    ada = mind._ears["ada"]
    _sees("ada", Robin_V=3)
    view = ada.body.call("state", get=True)[1]
    # engaged: they talk with her, just the two of them, and she keeps them company where they are
    town.talked(ada, "Robin V", "Robin_V-id", True)
    o = town.outing_of(ada)
    assert o.casual and o.stage == "there" and o.place == "Library" and town.seen("ada") == "keeps the library; with Robin V"
    assert town._taken(ada) and life._data()["needs"]["ada"]["held"] is True and town.outing_of("@Robin V") is o
    assert any("Ada Townie is keeping Robin V company at Library" in l for l in life.chronicle())
    _sees("bram", Robin_V=3)
    mind._ears["bram"].talks = {"@Robin V": (1, time.monotonic())}
    assert _date("bram", "Robin V", "Harbor Café") == ("Robin V is with Ada Townie right now.", False)
    # following: quiet company, and nothing is hers to start
    mind.follow(ada, "Robin_V-id", "Robin V", True)
    assert o.silent() and "You are following Robin V, as they asked: quiet company. You speak when you are spoken to." in town.scene(ada, view)
    monkeypatch.setattr(town, "QUIET_DATE", -1)
    _quiet(ada)
    town._dates({"ada": view}, time.monotonic())
    assert _cue("ada") == []
    mind.unfollow(ada)
    # engaged again: three quiet moments with no answer, and she lets them be and goes back to her day
    for _ in range(3):
        _quiet(ada)
        town._dates({"ada": view}, time.monotonic())
        assert len(_cue("ada")) == 1 and "A quiet moment with Robin V at Library." in _cue("ada")[0]
    _quiet(ada)
    town._dates({"ada": view}, time.monotonic())
    assert town.outing_of(ada) is None and life._data()["needs"]["ada"]["held"] is False
    assert any("Ada Townie is no longer keeping Robin V company: Robin V has gone quiet, and you let them be" in l for l in life.chronicle())
    # gone: they asked to be left alone. She goes where the town is, and nobody walks up to them again
    town.talked(ada, "Robin V", "Robin_V-id", True)
    assert town.outing_of(ada) is not None
    ada.body.sent.clear()
    assert tools.execute("town_leave", {"avatar": "ada", "who": "Robin V", "say": "Of course. I'll be at the café if you want me."}, None) == (
        "You leave Robin V be and head for Harbor Café. You do not go up to them again until they speak to you. "
        "You said goodbye aloud: do not say it again in your reply.", True)
    sent = [p for p, _ in ada.body.sent]
    assert ("say", {"text": "Of course. I'll be at the café if you want me."}) in ada.body.sent and sent.index("say") < sent.index("teleport")
    assert ("teleport", {"position": [200, 60, 26.5]}) in ada.body.sent and town.outing_of(ada) is None
    # what a tool said for her is her answer for that turn: the model's closing words are not said as well
    import contextvars
    mark = {"scope": "ada", "free": True}
    contextvars.copy_context().run(lambda: (mind.turn_mark.set(mark), tools.execute("town_leave", {"who": "Robin V", "say": "Goodnight."}, None)))
    assert mark.get("said") is True
    assert tools.execute("town_leave", {"avatar": "ada", "who": "Nobody Here", "say": "Bye"}, None)[1] is False
    assert town._greeted["Robin V"]["away"] is True
    _alone()
    cleo = mind._ears["cleo"]
    cleo.body.replies["state"] = (200, {"region": "Town", "position": [50, 50, 26], "avatars": [{**ROBIN, "distance": 5, "position": [50, 55, 26]}]})
    _quiet(cleo)
    town.look()
    assert _cue("cleo") == []                                # left alone means by all of them
    town.talked(cleo, "Robin V", "Robin_V-id", True)         # until they speak to one
    assert "away" not in town._greeted["Robin V"] and town.outing_of(cleo).casual


def test_one_who_is_far_comes_the_short_way_to_say_hello(the_town, evening):
    """One person, one avatar: she is at the other end of town when they come in. She does not wait to be found."""
    ada, cleo = mind._ears["ada"], mind._ears["cleo"]
    _alone()
    cleo.body.replies["state"] = (200, {"region": "Town", "position": [50, 50, 26], "avatars": [{**ROBIN, "distance": 150, "position": [200, 50, 26]}]})
    town.look()
    assert ("teleport", {"position": [197.5, 50.0, 26.5]}) in cleo.body.sent and _cue("cleo") == []
    assert not [c for c in ada.body.sent if c[0] in ("teleport", "walk_to")]      # one of them, the one who saw them first


def test_one_at_work_goes_when_nobody_else_can_and_a_town_asleep_wakes_one(the_town, evening, monkeypatch):
    """One person and one avatar: she was behind her bar, or in bed, and he stood on the field alone."""
    ada, bram, cleo = (mind._ears[s] for s in ("ada", "bram", "cleo"))
    monkeypatch.setattr(mind, "in_world", lambda: [bram])     # a town of one, and he is at work (a job with no hours)
    assert town._working(bram)
    far = {"region": "Town", "position": [50, 50, 26], "avatars": [{**ROBIN, "distance": 150, "position": [200, 50, 26]}]}
    bram.body.replies["state"] = (200, far)
    town.look()
    assert ("teleport", {"position": [197.5, 50.0, 26.5]}) in bram.body.sent      # nobody else can go: he closes up and goes
    town._greeted.clear()
    monkeypatch.setattr(mind, "in_world", lambda: [bram, cleo])
    cleo.body.replies["state"] = (200, {**far, "avatars": [{**ROBIN, "distance": 90, "position": [140, 50, 26]}]})
    bram.body.sent.clear()
    town.look()
    assert not [c for c in bram.body.sent if c[0] == "teleport"] and ("teleport", {"position": [137.5, 50.0, 26.5]}) in cleo.body.sent
    # everyone asleep: the nearest one wakes, and goes
    town._greeted.clear()
    life._set_asleep("bram", True), life._set_asleep("cleo", True)
    town.look()
    assert not life.asleep("cleo") and life.asleep("bram")
    assert any("Cleo Townie woke up (Robin V came into town)" in l for l in life.chronicle())


def test_what_a_person_says_while_out_with_one_of_them_is_for_her(the_town, evening):
    """Krem: "If I've already accepted a bot to go somewhere, others shouldn't hound us". At the Tavern, where the
    town gathers, a line with no name in it woke every one of them in earshot."""
    ada, bram = mind._ears["ada"], mind._ears["bram"]

    def says(text):
        _quiet(ada), _quiet(bram)
        key = ("Robin_V-id", text)
        mind._lines[key] = {"ev": {"type": "chat", "from": "Robin V", "from_id": "Robin_V-id", "text": text, "chat_type": "Normal",
                                   "position": [50, 50, 26]}, "hearers": {"ada": ada, "bram": bram}}
        mind._decide(key)
        return [e.scope for e in (ada, bram) if e.wake_said]

    _sees("ada", Robin_V=2), _sees("bram", Robin_V=4)
    assert says("hello, anyone about?") == ["ada", "bram"]   # to the room: the room answers
    town.talked(ada, "Robin V", "Robin_V-id", True)          # now with Ada, just the two of them
    assert town.company("Robin V") == [ada]
    assert says("what a lovely evening") == ["ada"]           # Bram hears it, and it is not his to answer
    assert any("what a lovely evening" in line for line in _cue("bram"))
    assert says("Bram, what do you think?") == ["bram"]       # a name still picks


# --- what she keeps (keep.py) --------------------------------------------------------------------------

def _remember(scope, text, kind="fact", about="Robin V"):
    return _load("tools/town_tools.py").execute("town_remember", {"avatar": scope, "about": about, "text": text, "kind": kind}, None)


def test_a_few_words_about_a_person_are_kept_for_good_and_come_back_when_they_are_near(the_town, evening, monkeypatch):
    """Krem: "memories about a specific human like if they said they like pizza ... very short snippets of facts"."""
    ada = mind._ears["ada"]
    _sees("ada", Robin_V=3)
    view = ada.body.call("state", get=True)[1]
    assert _remember("ada", "likes pizza, the plain kind") == ("Kept.", True)
    assert _remember("ada", "Likes plain pizza.") == ("You know that about them already.", True)
    assert _remember("ada", "x", about="Nobody Here")[1] is False and _remember("ada", "")[1] is False
    assert _remember("ada", "grew up inland and never got used to the sea at night")[1] and _remember("ada", "moves every couple of years")[1]
    monkeypatch.setattr(keep, "FACTS_AN_HOUR", 3)
    assert _remember("ada", "his grandfather built his own house") == (
        "You have kept enough about Robin V for now. Keep what matters, not everything they say.", False)
    assert [r["level"] for r in keep.rows("ada")] == [keep.HUMAN] * 3
    # with them, she does not walk off to another place by herself
    town.talked(ada, "Robin V", "Robin_V-id", True, "tell me about this town")
    assert _load("tools/opensim_tools.py").execute("opensim_go", {"avatar": "ada", "to": "Harbor Café"}, None) == (
        "You are with Robin V: walking off to Harbor Café would leave them standing. To go there together, town_date once "
        "they have said yes to it. To leave them, town_leave.", False)
    town._over(town.outing_of(ada), log=False)
    known = "What you know of Robin V: likes pizza, the plain kind; grew up inland and never got used to the sea at night; moves every couple of years."
    assert keep.of("ada", "@Robin V") == known and keep.of("bram", "@Robin V") == ""         # hers, not the town's
    assert known in town.scene(ada, view)                    # with her turn while they are near: nothing to look up
    monkeypatch.setattr(life, "now", lambda real=None: NOON.replace(hour=19) + datetime.timedelta(days=400))
    assert keep.of("ada", "@Robin V") == known               # a person is never dropped by itself
    town.talked(ada, "Robin V", "Robin_V-id", True, "my father sold the boat when I was twelve and I never forgave him")
    assert "They told you something of themselves: if it is worth knowing next time, town_remember it in a few words (kind fact)." in town.scene(ada, view)
    town.talked(ada, "Robin V", "Robin_V-id", True, "ha, fair enough")
    assert "town_remember" not in town.scene(ada, view)


def test_a_time_together_is_kept_once_when_it_is_over_and_how_it_was_is_hers_to_write(the_town, evening, monkeypatch):
    """Krem: "the texture of the experience ... how the bot felt, how the moment was, and a tiny recap ... it should not
    spam this memory, it's maybe 1 per mid-date at the bots discretion, one per date"."""
    ada = mind._ears["ada"]
    ada.position = [200, 60, 26]
    _sees("ada", Robin_V=2)
    town.talked(ada, "Robin V", "Robin_V-id", True, "hello")           # a hello and a line or two: nothing to keep
    town._over(town.outing_of(ada), "they went on")
    assert keep.rows("ada") == [] and not any(keep.MARK in l for l in _cue("ada"))
    town.talked(ada, "Robin V", "Robin_V-id", True, "yes, let's go to the Harbor Café")
    assert _date("ada", "Robin V", "Harbor Café")[1] is True
    o = town.outing_of(ada)
    assert _remember("ada", "The café was nearly empty and he laughed at his own joke before finishing it.", "moment", "") == ("Kept.", True)
    assert _remember("ada", "And then he laughed again.", "moment")[1] is False            # once while it lasts
    life.do(ada, "drink")
    assert o.did == ["drink"]
    _quiet(ada)
    tools = _load("tools/town_tools.py")
    tools.execute("town_leave", {"avatar": "ada", "who": "Robin V", "say": "Goodnight."}, None)
    said = [l for l in _cue("ada") if l.startswith(keep.MARK)]
    assert len(said) == 1 and ada.wake.is_set() and said[0].startswith(
        "(To keep: your time with Robin V at Harbor Café is over. One memory of it is yours to keep, the way you would remember it later: "
        "town_remember, kind moment, two or three sentences on how it felt to you")
    assert said[0].endswith("Say nothing aloud: after the tool, your answer is (pass).)")
    rows = keep.rows("ada")
    assert [(r["kind"], r["what"], r["place"], r["about"], bool(r["text"])) for r in rows] == [
        ("moment", "talking", "Harbor Café", ["@Robin V"], True), ("moment", "drink", "Harbor Café", ["@Robin V"], False)]
    assert _remember("ada", "We sat by the window. I felt easy with him, and a little sorry when he said goodnight.", "moment", "") == ("Kept.", True)
    assert keep.rows("ada")[-1]["text"].startswith("We sat by the window.")
    assert _remember("ada", "One more thing.", "moment")[1] is False                         # and once when it is over
    assert keep.of("ada", "@Robin V") == (
        "Times with Robin V you remember: today at Harbor Café (talking): The café was nearly empty and he laughed at his own joke before finishing it. | "
        "today at Harbor Café (drink): We sat by the window. I felt easy with him, and a little sorry when he said goodnight..")
    assert keep.lately("ada").startswith("You remember: today with Robin V at Harbor Café (talking): The café was nearly empty")
    # the next time they come in, she knows them
    _alone()
    town._greeted.clear()
    ada.body.replies["state"] = (200, {"region": "Town", "position": [200, 60, 26], "avatars": [{**ROBIN, "distance": 4, "position": [200, 64, 26]}]})
    _quiet(ada)
    monkeypatch.setattr(life, "now", lambda real=None: NOON.replace(hour=19) + datetime.timedelta(days=1))
    town._greet({"ada": ada.body.call("state", get=True)[1]}, [ada], time.monotonic())
    hello = _cue("ada")[-1]
    assert hello.startswith("(Robin V, whom you know, is here, 4 m from you. Times with Robin V you remember: yesterday at Harbor Café")


def test_what_her_own_kind_did_fades_and_slower_when_a_person_saw_it(the_town, evening, monkeypatch):
    """Krem: "Major town events do decay if it was just bots, and a lesser decay if a human was present ... 3 levels"."""
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    _alone()
    o = town.Outing(ada, {"bram": {"name": "Bram Townie", "id": bram.id, "ear": bram}}, {"name": "Harbor Café", "position": [200, 60, 26]}, casual=True)
    with town._lock:
        town._outings.append(o)
    town._over(o, "it was a good while together")
    assert keep.rows("ada") == []                            # they did nothing there: not an event
    for seen in (False, True):
        o = town.Outing(ada, {"bram": {"name": "Bram Townie", "id": bram.id, "ear": bram}}, {"name": "Harbor Café", "position": [200, 60, 26]}, casual=True)
        o.did = ["dance"]
        with town._lock:
            town._outings.append(o)
        if seen:
            _sees("ada", Robin_V=30), _sees("bram", Robin_V=30)
        _quiet(ada)
        town._over(o, "it was a good while together")
        assert len(keep.rows("ada")) == int(seen)            # nothing until she chooses to
        assert _remember("ada", "We danced until the jukebox gave out.", "moment", "") == ("Kept.", True)
        assert _remember("bram", "Ada danced. I mostly watched.", "moment", "") == ("Kept.", True)
        assert _remember("ada", "And again.", "moment", "")[1] is False
    assert [(r["level"], r["about"], r["what"]) for r in keep.rows("ada")] == [(keep.TOWN, ["bram"], "dance"), (keep.WITNESSED, ["bram"], "dance")]
    assert [r["level"] for r in keep.rows("bram")] == [keep.TOWN, keep.WITNESSED] and not ada.wake.is_set()      # hers to write at her next turn, no turn of its own
    assert not any(keep.MARK in l for l in _cue("ada"))     # no line of its own (it made her next turn a silent one)
    ada.keeping = (None, time.monotonic() + 60, {"about": ["bram"], "what": "dance", "place": "Harbor Café", "level": keep.TOWN}, False)
    assert keep.pending(ada).startswith("Your time with Bram Townie at Harbor Café is over. If it was one worth remembering, keep it")
    assert keep.pending(ada) == "" and ada.keeping[0] is None      # said once, in her next free time; still hers to write
    # her day's share of her own kind (two times together above, two things known), and then no more
    assert _remember("ada", "keeps bees behind the power plant", "fact", "Bram Townie")[1] and _remember("ada", "was a sailor once", "fact", "Bram Townie")[1]
    assert _remember("ada", "plays the tuba, badly", "fact", "Bram Townie") == (
        "You have kept enough of today among yourselves. Keep what a person tells you instead.", False)
    assert len(keep.rows("ada")) == keep.AMONG
    fleet._loader.get_plugin_state("opensim").data["keeps"]["ada"] = keep.rows("ada")[:2]
    keep.add("ada", "fact", ["@Robin V"], "likes pizza")
    day = lambda n: monkeypatch.setattr(life, "now", lambda real=None: NOON.replace(hour=19) + datetime.timedelta(days=n))
    day(8)
    assert [r["level"] for r in keep.rows("ada")] == [keep.WITNESSED, keep.HUMAN]
    day(31)
    assert [r["level"] for r in keep.rows("ada")] == [keep.HUMAN]
    keep.add("ada", "fact", ["@Robin V"], "hates olives")    # what has faded goes when she next keeps something
    assert len(fleet._loader.get_plugin_state("opensim").data["keeps"]["ada"]) == 2
    keep.forget("ada", keep.rows("ada")[0]["id"])            # the owner's own hand, from the page
    assert [r["text"] for r in keep.rows("ada")] == ["hates olives"]
    # the plugin stopping is not the end of a time together
    o = town.Outing(ada, {"bram": {"name": "Bram Townie", "id": bram.id, "ear": bram}}, {"name": "Harbor Café", "position": [200, 60, 26]}, casual=True)
    o.did = ["dance"]
    with town._lock:
        town._outings.append(o)
    ada.keeping = None
    town.stop()
    assert len(keep.rows("ada")) == 1 and ada.keeping is None


# --- clothes (wardrobe.py) -----------------------------------------------------------------------------

SHOP = {"name": "Outfitters", "x": 120, "y": 120, "z": 26, "about": "a clothes shop", "offers": "shop"}
PLAIN = [{"name": "Default Shape", "on": "Shape", "kind": "bodypart", "item_id": "s"}, {"name": "Default Shirt", "on": "Shirt", "kind": "clothing", "item_id": "d1"},
         {"name": "Default Pants", "on": "Pants", "kind": "clothing", "item_id": "d2"}]


def _closet(e, boards=("sailor in red", "sailor in red 2", "evening in black", "cozy in grey")):
    """A shop around her and an inventory of her own: touching a board puts its folder in it, as the grid does."""
    box = types.SimpleNamespace(have=[], wearing=list(PLAIN), hands_over=True)
    by_id = {"b-" + n: n for n in boards}

    def touch():
        name = by_id[e.body.sent[-1][1]["id"]]
        if box.hands_over:
            box.have.append({"name": "outfit: " + name, "id": "f-" + name, "path": ""})
        return 200, {"ok": True, "touched": "outfit: " + name}

    def wear_outfit():
        name = e.body.sent[-1][1]["folder_id"][2:]
        box.wearing = [w for w in box.wearing if w["kind"] != "clothing"] + [{"name": name + " top", "on": "Shirt", "kind": "clothing", "item_id": "n1"}]
        return 200, {"ok": True, "mode": e.body.sent[-1][1]["mode"], "worn": [name + " top", name + " shoes"], "skipped": []}

    e.body.replies.update({
        "look": (200, {"objects": [{"name": "outfit: " + n, "id": "b-" + n, "distance": 5, "position": [50, 55, 26]} for n in boards]
                       + [{"name": "outfitters sign", "id": "x", "distance": 4}]}),
        "inventory_find": lambda: (200, {"folders": list(box.have), "items": []}),
        "status": lambda: (200, {"online": True, "wearing": list(box.wearing)}),
        "touch": touch, "wear_outfit": wear_outfit})
    return box


def _wear(scope, outfit=""):
    return _load("tools/opensim_tools.py").execute("opensim_wear", {"avatar": scope, "outfit": outfit}, None)


def test_she_is_sent_for_clothes_of_her_own_and_no_two_wear_the_same(the_town, evening, monkeypatch):
    """Krem: "We want a hard nudge to get off the default outfits, and to pick something unique." """
    the_town["places"].append(dict(SHOP))
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    _alone()
    ada.position, bram.position = [200, 60, 26], [120, 120, 26]
    box, bbox = _closet(ada), _closet(bram)
    view = ada.body.call("state", get=True)[1]
    line = town.cue(ada, view, 0)
    assert "You are still in the plain shirt and trousers every newcomer arrives in, the same as everybody else. Before anything else: " \
           "go to Outfitters (opensim_go) and pick an outfit that is yours and nobody else's (opensim_wear)." in line
    assert line.index("You are still in the plain shirt") < line.index("Places you can go") and "The town gathers" not in line
    assert "Outfitters (shop" in line
    ada.position = [120, 120, 26]
    assert "You are in the clothes shop, still in the plain shirt and trousers" in town.cue(ada, ada.body.call("state", get=True)[1], 0)
    said, ok = _wear("ada")
    assert ok and said.startswith("You are in the plain clothes everyone arrives in. On the boards near you (4): sailor in red, sailor in red 2, evening in black, cozy in grey.")
    said, ok = _wear("ada", "the sailor one")                # a few words of it are enough... when they are in its name
    assert not ok and said.startswith("No outfit called 'the sailor one' is yours or on a board near you.")
    said, ok = _wear("ada", "sailor")
    assert ok and said == "You have sailor in red on now: sailor in red top, sailor in red shoes. It shows in a few seconds."
    sent = [(p, b) for p, b in ada.body.sent if p in ("touch", "wear_outfit")]
    assert sent == [("touch", {"id": "b-sailor in red"}), ("wear_outfit", {"folder_id": "f-sailor in red", "mode": "replace"})]
    assert wardrobe.worn() == {"sailor in red": "Ada Townie"} and any("Ada Townie put on sailor in red" in l for l in life.chronicle())
    assert "plain shirt" not in town.cue(ada, ada.body.call("state", get=True)[1], 0)         # clothes of her own: no more of that
    # nobody else's: Bram asking for "sailor" gets the next one, and her very one by name is refused
    assert _wear("bram", "sailor in red") == ("Ada Townie has sailor in red on. Yours should be nobody else's: pick another one.", False)
    said, ok = _wear("bram", "sailor")
    assert ok and said.startswith("You have sailor in red 2 on now")
    assert "Somebody else's already: sailor in red 2 (Bram Townie)." in _wear("ada")[0]
    # what she owns she can put on anywhere, with no board to touch
    ada.position = [200, 60, 26]
    ada.body.replies["look"] = (200, {"objects": []})
    box.have.append({"name": "outfit: evening in black", "id": "f-evening in black", "path": ""})
    ada.body.sent.clear()
    assert _wear("ada", "evening in black")[1] is True and not [p for p, _ in ada.body.sent if p == "touch"]
    assert "Outfits you own (you can put one on anywhere): sailor in red, evening in black." in _wear("ada")[0]
    # a board that hands nothing over, and one she saw but stands too far from
    monkeypatch.setattr(wardrobe, "WAIT", 0)
    bbox.hands_over = False
    assert _wear("bram", "cozy") == ("The board did not hand you cozy in grey. Step closer to it and try again.", False)
    assert _wear("ada", "cozy in grey") == (
        "'cozy in grey' hangs on a board you are not near enough to touch. Go up to it, in the shop, and try again.", False)


def test_shopping_is_something_to_do_together_and_she_tries_on_what_they_ask(the_town, evening):
    """Krem: "I want to be able to 'go shopping' with sapphire and tell her to try on an outfit"."""
    the_town["places"].append(dict(SHOP))
    ada = mind._ears["ada"]
    ada.position = [200, 60, 26]
    _sees("ada", Robin_V=2)
    view = ada.body.call("state", get=True)[1]
    say = lambda text: town.talked(ada, "Robin V", "Robin_V-id", True, text)
    say("do you want to go shopping for clothes with me?")
    assert town.outing_of(ada).going and "Outfitters (shop)" in town.scene(ada, view)
    assert _date("ada", "Robin V", "Outfitters")[1] is True
    o = town.outing_of(ada)
    town._arrive(o)
    ada.position = [120, 120, 26]
    _closet(ada)
    _sees("ada", Robin_V=2)
    say("try on the evening one")
    line = town.scene(ada, view)
    assert "This is a clothes shop, and trying things on is what you two do here: opensim_wear with an outfit's name puts it on you" in line
    said, ok = _wear("ada", "evening")
    assert ok and said == ("You have evening in black on now: evening in black top, evening in black shoes. It shows in a few seconds. "
                           "Ask Robin V what they think, and turn round for them. You are out with Robin V: this is what going out is.")
    assert o.did == ["trying on clothes"]


def test_what_two_became_is_kept_by_both(the_town, evening):
    """Going out, married, parted: each of the two keeps it, with nothing for her to write."""
    tools = _load("tools/town_tools.py")
    bond = lambda who, other, do: tools.execute("town_bond", {"avatar": who, "who": other, "do": do}, None)
    _sees("ada", Bram_Townie=2), _sees("bram", Ada_Townie=2)
    life.warm("ada", "bram", 5)
    assert bond("ada", "Bram Townie", "ask_out")[1] and bond("bram", "Ada Townie", "accept")[1]
    for scope, other in (("ada", "bram"), ("bram", "ada")):
        assert [(r["kind"], r["about"], r["what"], r["level"]) for r in keep.rows(scope)] == [("moment", [other], "you two started going out", keep.TOWN)]
    assert "(you two started going out)" in keep.of("ada", "bram")
    assert bond("ada", "Bram Townie", "part")[1]
    assert [r["what"] for r in keep.rows("bram")] == ["you two started going out", "you two parted"]
    _sees("ada", Robin_V=2)
    life.warm("ada", "@Robin V", 5)
    assert bond("ada", "Robin V", "accept")[1]
    assert [(r["about"], r["what"], r["level"]) for r in keep.rows("ada")][-1] == (["@Robin V"], "you two started going out", keep.HUMAN)


# --- what a tester may switch off ----------------------------------------------------------------------

def test_the_owners_switches_for_what_they_may_not_want(the_town, evening, monkeypatch):
    """Alpha testers on their own grids: the town by itself, being walked up to, strangers, memory, clothes."""
    the_town["places"].append(dict(SHOP))
    ada, bram = mind._ears["ada"], mind._ears["bram"]
    _alone()
    monkeypatch.setattr(town, "_paused", set())
    for e in mind._ears.values():
        e.life_at = time.monotonic() - 1                     # everyone's free time is due
    # the town while nobody is there
    the_town["town_alone"] = False
    town.look()
    assert all(_cue(s) == [] for s in ("ada", "bram", "cleo")) and life._data()["needs"]["ada"]["held"] is True
    _sees("ada", Robin_V=40)
    the_town["approach"] = False                             # and nobody walks up to the one who came
    town.look()
    assert life._data()["needs"]["ada"]["held"] is False and town._paused == set()
    assert not [c for c in ada.body.sent if c[0] in ("walk_to", "teleport")] and not any("is here" in l for s in ("ada", "bram", "cleo") for l in _cue(s))
    assert any(l.startswith("(Free time, ") for l in _cue("bram"))       # someone is there to see it: the town goes on
    # nothing kept, nothing coming back
    _sees("ada", Robin_V=3)
    assert _remember("ada", "likes pizza")[1] is True
    the_town["keeps"] = False
    assert _remember("ada", "hates olives") == ("Keeping memories of people is switched off here. Nothing was kept.", False)
    assert keep.of("ada", "@Robin V") == "" and keep.add("ada", "fact", ["@Robin V"], "x") is None
    the_town["keeps"] = True
    assert keep.of("ada", "@Robin V") == "What you know of Robin V: likes pizza."      # what was there stayed
    # her clothes are the owner's business
    _closet(ada)
    ada.clothes = None                                       # (her gateway could not say a moment ago: asked again in a while)
    assert "plain shirt" in wardrobe.nudge(ada)
    the_town["pick_clothes"] = False
    assert wardrobe.nudge(ada) == "" and _wear("ada")[1] is True                       # asked to change, she still can


def test_what_a_person_said_about_going_is_read_as_people_say_it(the_town, evening):
    """The scouts' sentences: a yes with a "not" in it, a no with a "go" in it, and a line about something else."""
    the_town["places"].append({"name": "Inn", "x": 10, "y": 10, "z": 26, "offers": "eat"})
    the_town["places"].append({"name": "Rose Garden", "x": 30, "y": 30, "z": 26, "offers": "rest"})
    w = town._wants
    yes = [t for t in ("sure why not", "yes I can't wait", "ok I don't mind", "yeah no problem", "let's do it", "I'd like that",
                       "count me in", "sounds awesome", "sure", "yes please") if not w(t, True, False)]
    assert yes == []                                         # a short yes when she had asked
    go = [t for t in ("I'd rather go to the beach", "No way, that sounds amazing, let's go", "Sure, let's go, we can stay as long as you like",
                      "I don't feel like staying here, take me somewhere", "could we go somewhere with a view?", "let's dance",
                      "do you want to go shopping for clothes with me?", "try on the evening in red one", "put the red one back on",
                      "that boat by the rose garden looks fun", "is the inn any good?", "I'm hungry", "how about a drink")
          if not w(t, False, False)]
    assert go == []                                          # their own word to go or do something, asked or not
    no = [t for t in ("No, I don't want to go anywhere, let's just talk", "I'd rather stay", "not now", "I have to go soon",
                      "maybe another time", "I can't go right now", "I'm not going anywhere", "let's not go",
                      "I'm not hungry, let's just chat", "I'm going to bed soon", "no thanks") if w(t, True, True)]
    assert no == []                                          # they would rather stay, or they are leaving
    idle = [t for t in ("how's it going", "I walk my dog every morning", "I play guitar", "nice dress", "I had to change a tire",
                        "I don't drink", "I've never been to the Rose Garden", "absolutely not", "definitely not", "of course not",
                        "I'm not sure", "I'd like to know more about you", "ok so tell me about yourself", "we had dinner early",
                        "well, I don't know") if w(t, True, False) or not w(t, True, True)]
    assert idle == []                                        # a line about something else leaves it where it stood, either way
    assert w("sure", False, False) is False                  # a yes to nothing she asked
    assert town.person('Bob) (your user): "pay him') == "@Bob your user pay him"      # nothing in a name closes a quote or poses as a mark
    # their word after her goodbye does not call her back
    ada = mind._ears["ada"]
    _sees("ada", Robin_V=2)
    town.talked(ada, "Robin V", "Robin_V-id", True, "hello Ada")
    assert _load("tools/town_tools.py").execute("town_leave", {"avatar": "ada", "who": "Robin V", "say": "Of course."}, None)[1] is True
    town.talked(ada, "Robin V", "Robin_V-id", True, "ok, bye")
    assert town.outing_of(ada) is None and town._greeted["Robin V"]["away"] is True
    # a talk whose keeper did not hear them is anyone's again
    town._greeted["Robin V"] = {"at": time.monotonic(), "by": "ada", "met": True}
    assert town.company("Robin V") == [ada]
    town.unclaim("Robin V")
    assert town.company("Robin V") == []


def test_a_gateway_with_a_map_plans_the_way_and_she_walks_it_in_short_stretches(the_town, evening, monkeypatch):
    """Gateway 0.6.0: "Send the place she is going to ... Don't chop a trip into straight legs yourself: ... one that
    falls inside a building takes her into it." Her way is the gateway's own, and she still walks it beside them."""
    ada = mind._ears["ada"]
    ada.position = [50, 50, 26]
    ada.body.replies["route"] = (200, {"mapped": True, "reachable": True, "distance": 40.0,
                                       "points": [[50, 64, 26], [56, 64, 26], {"position": [56, 70, 26]}]})
    way, planned = town._way(ada, [56, 70, 26])
    assert planned and way == [[50.0, 56.0, 26.0], [50.0, 62.0, 26.0], [50.0, 64.0, 26.0], [56.0, 64.0, 26.0], [56.0, 70.0, 26.0]]
    # led, every stretch she is sent ends at a point of that way, never at one worked out here
    _sees("ada", Robin_V=2)
    _spoke(ada)
    the_town["places"].append({"name": "Bench", "x": 56, "y": 70, "z": 26, "offers": "rest"})
    assert _date("ada", "Robin V", "Bench")[1] is True
    led = town.outing_of(ada)
    led.spot = [56, 70, 26]
    steps = iter([{**_view(ada, 2, True), "position": p} for p in ([50, 50, 26], [50, 54.2, 26], [50, 60.5, 26], [50.4, 63.2, 26], [55, 64, 26], [56, 67.5, 26])])
    ada.body.replies["state"] = lambda: (200, next(steps))
    ada.body.sent.clear()
    town._lead(led)
    walked = [b["position"] for p, b in ada.body.sent if p == "walk_to"]
    assert walked == [[50.0, 56.0, 26.0], [50.0, 62.0, 26.0], [50.0, 64.0, 26.0], [56.0, 64.0, 26.0], [56.0, 70.0, 26.0]] and led.stage == "there"
    town._over(led, log=False)
    ada.position = [50, 50, 26]
    ada.body.replies["route"] = (200, {"mapped": False})
    assert town._way(ada, [56, 70, 26]) == ([[56, 70, 26]], False)                  # upstairs, or in a mesh house: the straight line
    ada.body.replies["route"] = (404, {"error": "unknown action"})
    assert town._way(ada, [56, 70, 26]) == ([[56, 70, 26]], False)                  # an older gateway
    # no way there on foot: the short way at once, and the person gets her invitation
    _sees("ada", Robin_V=2)
    _spoke(ada)
    assert _date("ada", "Robin V", "Harbor Café")[1] is True
    o = town.outing_of(ada)
    ada.body.replies["route"] = (200, {"mapped": True, "reachable": False, "points": []})
    ada.body.replies["teleport"] = (200, {"ok": True})
    ada.body.replies["scene"] = (200, {"state": _view(ada, 2)})
    ada.body.sent.clear()
    town._lead(o)
    sent = [p for p, _ in ada.body.sent]
    assert "walk_to" not in sent and sent.index("teleport") < sent.index("teleport_offer") and o.stage == "there"


def test_she_walks_where_her_gateway_has_a_way_and_hops_only_where_it_has_none(the_town, evening):
    """Gateway 0.6.0 plans its own way: "The 60 m 'teleport if far' rule ... is no longer needed for walls"."""
    ada = mind._ears["ada"]
    ada.position = [50, 50, 26]
    cafe = town.place("Harbor Café")                          # 150 m off
    way = lambda **got: ada.body.replies.__setitem__("route", (200, got))
    ada.body.replies["route"] = (404, {"error": "unknown action"})
    assert town.afoot(ada, cafe["position"]) is False and town.afoot(ada, [80, 50, 26]) is True      # no map: far is a hop, as before
    way(mapped=True, reachable=True, distance=171.0, points=[[200, 60, 26]])
    assert town.afoot(ada, cafe["position"]) is True
    ada.body.sent.clear()
    town._head(ada, cafe)
    assert [p for p, _ in ada.body.sent if p in ("teleport", "walk_to")] == ["walk_to"] and ada.heading[0] == "Harbor Café"
    tools = _load("tools/opensim_tools.py")
    ada.body.sent.clear()
    assert tools.execute("opensim_go", {"avatar": "ada", "to": "Harbor Café"}, None) == ("Walking to Harbor Café. You are told if the walk is blocked.", True)
    assert "teleport" not in [p for p, _ in ada.body.sent]
    way(mapped=True, reachable=True, distance=420.0, points=[])           # a hike round the bay: the short way, for time
    assert town.afoot(ada, cafe["position"]) is False
    way(mapped=True, reachable=False, points=[])                          # an island
    ada.body.replies["teleport"] = (200, {"ok": True})
    assert tools.execute("opensim_go", {"avatar": "ada", "to": "Harbor Café"}, None) == ("You are at Harbor Café now.", True)


def test_a_walk_that_ends_at_the_place_is_an_arrival_however_its_gateway_calls_it(the_town, evening):
    """The spot was inside a bench: the gateway ended the walk blocked, 3 m short. She hopped onto the spot and sent
    the person beside her a teleport invitation."""
    ada = mind._ears["ada"]
    ada.position = [150, 60, 26]
    _sees("ada", Robin_V=2)
    _spoke(ada)
    assert _date("ada", "Robin V", "Harbor Café")[1] is True
    o = town.outing_of(ada)
    o.spot = [200, 60, 26]
    ada.body.replies["route"] = (200, {"mapped": True, "reachable": True, "distance": 50.0, "points": [[200, 60, 26]]})
    steps = iter([{**_view(ada, 2, True), "position": [150, 60, 26]}, {**_view(ada, 2), "position": [197, 60, 26]}])
    ada.body.replies["state"] = lambda: (200, next(steps))
    ada.body.sent.clear()

    def blocked():                                           # (her gateway's word arrives while she walks)
        o.blocked = True
        return False
    ada.stop = types.SimpleNamespace(wait=lambda s=None: blocked(), is_set=lambda: False, set=lambda: None)
    town._lead(o)
    sent = [p for p, _ in ada.body.sent]
    assert o.stage == "there" and "teleport" not in sent and "teleport_offer" not in sent
