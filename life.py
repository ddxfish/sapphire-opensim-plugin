"""What makes a resident's day: the town's clock, how she feels, what she can do where, whom she is close
to, and the chronicle of what happened (Krem, 2026-12-25: "routines like sleeping and going to the tavern...
mood, food, sleep, love, dating and marriage... a village of bots working together and some weird stuff").

Everything here is state in the plugin (`town.*`), read and written by town.py and tools/town_tools.py.

The clock. `day_minutes` is how many real minutes one town day takes (1440 = real time). Shifts, events,
sleep and "it is 22:40" all read town time, so a whole day can be watched in two hours.

Needs are told to her in words, never as numbers: energy, food, fun, company. They run down by the town
hour and are mended by doing something at a place that offers it. They do not force anything: they are in
her cue, and what she does about being tired and hungry is hers to choose. That is where routine comes
from, and where the odd things come from too.

Bonds are a score between two that only they move: it warms when they talk, when one pays the other, when
they are out together, when one says so. Being a couple needs a warm bond and a yes; marriage needs that, a
warmer bond and a yes. A wedding puts itself on the board. The other of the two may be a person who is not
one of ours (kept as '@' and their name): a date with a visitor counts like any other, and they answer in
their own words."""
import datetime
import importlib
import logging
import threading

fleet = importlib.import_module("plugins.opensim.fleet")
Problem = fleet.Problem
logger = logging.getLogger(__name__)
NAME = fleet.NAME

NEEDS = ("energy", "food", "fun", "company")
DRAIN = {"energy": 4.5, "food": 5.0, "fun": 9.0, "company": 4.0}          # lost in a town hour awake
ASLEEP = {"energy": -13.0, "food": 2.0, "fun": 0.0, "company": 0.0}      # and asleep (a minus is a gain)
# what she can do -> (what it mends, coins it costs). A place offers some of these; sleep is also her home's.
DOING = {"eat": ({"food": 55}, 3), "drink": ({"fun": 14, "company": 6}, 2), "rest": ({"energy": 16}, 0),
         "dance": ({"fun": 40, "energy": -8}, 0), "play": ({"fun": 30}, 0), "ride": ({}, 0), "sleep": ({}, 0)}
RIDES = ("balloon", "car", "boat", "ferry", "carriage", "cart", "train", "tram", "coaster", "wheel", "gondola")
HAND = {"energy": -8, "fun": 6, "company": 8}        # an hour's hand at someone else's work, for the one who lends it
TALK = {"company": 5}            # what one line said or heard in a meeting mends. At 10 and 3 a festival filled
                                 # everyone for a day: nobody went to the tavern that evening, and nobody met.
LAST = {"energy": "You are about to drop: sleep comes before anything else.", "food": "You are faint with hunger: eat before anything else.",
        "fun": "You are sick of nothing but work and talk: something for the joy of it comes before more of the same.",
        "company": "You ache for company: go where people are."}
WORDS = {"energy": ("tired", "worn out"), "food": ("hungry", "very hungry"), "fun": ("bored", "restless and bored"),
         "company": ("a little lonely", "lonely")}
EASE = 60                       # out with a person, no need of hers stands lower than this
SETTLE = 300                    # seconds of the town's clock before her needs are written down again
KEEP = 400                      # lines of the chronicle
_lock = threading.Lock()
_told = {}                      # (actor, other) -> the town hour she last said warmer or cooler about them


def _town():
    return importlib.import_module("plugins.opensim.town")


def _state():
    return fleet._loader.get_plugin_state(NAME)


def _data():
    return _town()._town()                               # through the one door that refuses a read inside a change


def _change(fn):
    _town()._change(fn)


# --- the clock ---------------------------------------------------------------------------

def now(real=None):
    """Town time. With `day_minutes` at 1440 or more it is the computer's own time."""
    real = real or datetime.datetime.now()
    day = _town()._number("day_minutes", 1440)
    if day <= 0 or day >= 1440:
        return real
    clock = _data().get("clock") or {}
    try:
        real0, town0 = datetime.datetime.fromisoformat(clock["real"]), datetime.datetime.fromisoformat(clock["town"])
        speed = float(clock["speed"])
    except (KeyError, TypeError, ValueError):
        real0 = town0 = real
        speed = 0.0
    at = town0 + (real - real0) * speed if speed else real
    want = 1440.0 / day
    if abs(speed - want) > 1e-9:                         # the day's length was set or changed: time goes on from here
        _change(lambda t: t.__setitem__("clock", {"real": real.isoformat(), "town": at.isoformat(), "speed": want}))
    return at


def hurry(minutes):
    """The town's clock jumps ahead. Nothing when the town keeps the computer's time."""
    at = now()
    clock = _data().get("clock") or {}
    if not clock.get("speed"):
        return
    real = datetime.datetime.now()
    _change(lambda t: t.__setitem__("clock", {"real": real.isoformat(), "town": (at + datetime.timedelta(minutes=minutes)).isoformat(),
                                              "speed": clock["speed"]}))


def night(at=None):
    hour = (at or now()).hour
    return hour >= 23 or hour < 6


def bedtime(at=None):
    """Nine in the evening to six: the hours a sleeper sleeps through, and when anyone may lie down."""
    hour = (at or now()).hour
    return hour >= 21 or hour < 6


def rested(scope, at=None):
    """A sleeper has slept enough. By day that is her energy back at 70. In bed at night she sleeps on to six,
    or to the hour before her shift. The second night a rested mayor was woken at one, saw the hour, lay
    down again and was woken three minutes later: eight times before two o'clock."""
    at = at or now()
    if feel(scope, at)["energy"] < 70:
        return False
    hours = _town().hours(scope)
    # from seven on a nap runs into the night (the Mayor lay down at 18:20, woke rested at 20:57 and was up till two)
    return not (bedtime(at) or at.hour >= 19) or (hours is not None and (at.hour + 1) % 24 == hours[0])


# --- the chronicle -----------------------------------------------------------------------

def log(text):
    """One line of what happened in the town, for the page and for whoever wants to see what emerged."""
    line = f"{now().strftime('%a %H:%M')} | {' '.join(str(text).split())[:300]}"
    _change(lambda t: t.__setitem__("chronicle", (t.get("chronicle") or [])[-(KEEP - 1):] + [line]))


def chronicle(last=40):
    return [str(x) for x in (_data().get("chronicle") or [])][-last:]


# --- how she feels -----------------------------------------------------------------------

def _settled(row, at, wears):
    """(her needs brought up to `at`, the hours that have really passed since they were written: None when never,
    negative when the town's clock was set back). Pure: nothing is read or written here, so it may run inside a
    change. A held stretch and a need nothing in this town can mend do not wear on her, but the time is still
    counted as gone: `at` moves on."""
    row = dict(row or {})
    try:
        passed = (at - datetime.datetime.fromisoformat(row["at"])).total_seconds() / 3600
    except (KeyError, TypeError, ValueError):
        passed = None
    hours = 0.0 if passed is None or row.get("held") else max(0.0, min(48.0, passed))
    rates = ASLEEP if row.get("asleep") else DRAIN
    for need in NEEDS:
        # A need nothing in this town can mend does not wear: on a region with no place to eat, every turn of
        # hers was "faint with hunger: eat before anything else", for ever.
        lost = rates[need] * hours if need in wears or rates[need] < 0 else 0.0
        row[need] = round(max(0.0, min(100.0, float(row.get(need, 75) if need in wears else max(float(row.get(need, 75)), EASE)) - lost)), 2)
    row["at"] = at.isoformat()
    return row, passed


def feel(scope, at=None):
    """Her needs now, each 0 to 100, after the hours since they were last looked at. Written back when a while
    has really passed (every look of the town wrote the whole state for every sleeper), when there was nothing
    written yet, and when the clock was set back (a stamp ahead of now would stand her needs still for days)."""
    at = at or now()
    wears = mendable(scope)                              # read before the change
    row, passed = _settled((_data().get("needs") or {}).get(scope), at, wears)
    if passed is not None and 0 <= passed < SETTLE / 3600:
        return row
    out = {}

    def run(t):
        new, _ = _settled(t.setdefault("needs", {}).get(scope), at, wears)
        t["needs"][scope] = new
        out.update(new)

    _change(run)
    return out


def _settle_then(scope, change):
    """Her needs brought up to now and `change(row)` made in the same write. Whatever changes how the hours wear
    on her (held, asleep, a meal) starts from now, not from whenever her needs were last written: a hold that
    was released without this was charged for the whole time it had held."""
    at, wears = now(), mendable(scope)                   # read before the change

    def run(t):
        row, _ = _settled(t.setdefault("needs", {}).get(scope), at, wears)
        change(row)
        t["needs"][scope] = row

    _change(run)


def mendable(scope):
    """The needs something in this town can mend for her: food where a place offers eat, fun where one offers
    play, dance, ride or drink, energy where she has a bed or a seat. Company is mended by talk, anywhere."""
    town = _town()
    has = {w for p in town.places() for w in town._offers(p)}
    out = {"company"}
    if "eat" in has:
        out.add("food")
    if has & {"play", "dance", "ride", "drink"}:
        out.add("fun")
    if has & {"sleep", "rest"} or not home_of(scope):
        out.add("energy")
    return out


def mend(scope, changes):
    def run(row):
        for need, by in changes.items():
            if need in NEEDS:
                row[need] = round(max(0.0, min(100.0, float(row.get(need, 75)) + by)), 2)

    _settle_then(scope, run)


def asleep(scope):
    return bool(((_data().get("needs") or {}).get(scope) or {}).get("asleep"))


def hold(scope, on, ease=True):
    """Her needs stand still while she is out with a person, and run again after. A town day can be two real
    hours: a half hour's date would otherwise leave her faint with hunger and asleep on her feet. And nothing
    presses on her when it starts: the first resident to take a visitor out sat through it "restless and bored,
    sick of nothing but work and talk", held at where his day had left him."""
    if bool(((_data().get("needs") or {}).get(scope) or {}).get("held")) == bool(on):
        return

    def run(row):
        row["held"] = bool(on)
        if on and ease:                                  # (waiting for someone to come by is not a refill: ease=False)
            for need in NEEDS:
                row[need] = max(float(row.get(need, 75)), EASE)

    _settle_then(scope, run)


def still(e):
    """She stops the dance she is in the middle of: before she walks off, sits down or lies down."""
    if getattr(e, "dancing", False):
        e.dancing = False
        try:
            e.body.call("anim", {"name": "dance", "stop": True}, timeout=10)
        except OSError:
            pass


def _set_asleep(scope, value):
    _settle_then(scope, lambda row: row.__setitem__("asleep", bool(value)))


def feeling(scope, at=None):
    """How she feels, in words. '' when nothing presses."""
    row = feel(scope, at)
    said = [WORDS[n][1] if row[n] < 15 else WORDS[n][0] for n in NEEDS if row[n] < 35]
    # At nothing left it is said as what comes first. Ada stood at food 0 and fun 0 with six coins in her
    # pocket and put them, one at a time, toward a bench.
    first = [LAST[n] for n in NEEDS if row[n] < 5]
    return ("You feel " + ", ".join(said[:-1]) + (" and " if len(said) > 1 else "") + said[-1] + "." if said else "") \
        + (" " + " ".join(first) if first else "")


# --- what a place offers, and doing it ---------------------------------------------------

def offers(spot):
    """What can be done at this place: the words in its `offers` column that this plugin knows."""
    low = " ".join(str(spot or "").split()).casefold()   # by its very name: a parcel called "Market" is not the Market Hall across town
    row = next((p for p in _town().places() if low and low in [p["name"].casefold()] + [str(h).casefold() for h in p.get("has", [])]), None)
    words = str((row or {}).get("offers") or "").replace(",", " ").casefold().split()
    return [w for w in DOING if w in words]


def home_of(scope):
    return " ".join(str((fleet.accounts().get(scope) or {}).get("home") or "").split())


def _keeper(spot, but=None):
    """The resident who works this place and is there on shift now: she is paid for what is bought."""
    town, mind = _town(), importlib.import_module("plugins.opensim.mind")
    for scope in fleet.accounts():
        if scope == but or (town.card(scope)["job_place"] or "").casefold() != str(spot or "").casefold() or not spot:
            continue
        ear = mind.ear(scope)
        if ear is not None and ear.here and town.on_shift(scope, ear) == (True, True) and not asleep(scope):
            return scope
    return None


SEATS = ("chair", "stool", "bench", "seat", "log", "sofa", "couch")
REST_TO = 60                    # a rest never lifts her energy above this
AT_RIDE = 14                    # metres from where she stands to the ride of a place


def _take(e, kinds, reach, last=False):
    """She takes the nearest free thing of this kind within reach: sits on a chair, lies on a bed, steps onto a
    dance spot. Its name, or '' when there is none (the town in the ledger and the town in the world are two
    things: where the world has a chair she uses it, and where it has none she does without)."""
    try:
        code, got = e.body.call("scene", {"radius": reach}, timeout=5)
    except OSError:
        return ""
    if code != 200 or not isinstance(got, dict):
        return ""
    people = [a.get("position") for a in ((got.get("state") or {}).get("avatars") or []) if isinstance(a, dict)]
    have = str(getattr(e, "seat", "") or "")
    if (got.get("state") or {}).get("sitting") and have and not last and "dance" not in kinds and set(have.casefold().split()) & set(kinds):
        return have                                      # seated on one already: she stays where she is

    def apart(a, b):
        try:
            return sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5
        except Exception:
            return 1e9

    # last: the kind is the name's last word ("hot air balloon" is a balloon; "balloon bell" is a bell), and
    # someone on it already is company, not a taken seat
    words = lambda o: str(o.get("name") or "").casefold().split()
    picks = [o for o in got.get("objects") or [] if isinstance(o, dict) and isinstance(o.get("position"), list) and o.get("id")
             and (words(o)[-1:] and words(o)[-1] in kinds if last else set(words(o)) & set(kinds))
             and (last or all(apart(o["position"], p) > 1.0 for p in people))]
    picks.sort(key=lambda o: apart(o["position"], e.position or o["position"]))
    for o in picks[:3]:
        try:
            path, body = ("walk_to", {"position": o["position"]}) if "dance" in kinds else ("sit", {"id": o["id"]})
            code, done = e.body.call(path, body, timeout=10)
        except OSError:
            return ""
        if code == 200 and isinstance(done, dict) and done.get("ok"):
            e.seat = "" if "dance" in kinds else str(o.get("name") or "")
            return str(o.get("name") or "")
    return ""


def _may_sleep(scope, spot):
    """Sleep is for her own home; for the home of someone she is going out with or married to; for a place that
    offers it and is nobody's home (an inn); and anywhere at all when she has no home. Not for a neighbour's bed:
    on the first night a baker went to sleep in the tavern keeper's house because it was the nearest roof."""
    home = home_of(scope)
    if not home:
        return True
    low = (spot or "").casefold()
    if low == home.casefold():
        return True
    owners = [s for s in fleet.accounts() if home_of(s).casefold() == low and low]
    if owners:
        partners = {name for name, _ in together(scope)}
        return any(_town().name_of(s) in partners for s in owners)
    return "sleep" in offers(spot)


def can(e):
    """What she can do where she stands, as her cue says it: ['eat (3 coins)', 'dance', ...]."""
    spot = _town().where(e)
    here = [w for w in offers(spot) if w != "sleep"]
    if _may_sleep(e.scope, spot):
        here.append("sleep")
    return [w + (f" ({DOING[w][1]} coins)" if DOING[w][1] else "") for w in here]


def do(e, what):
    """She does one of the things a place offers. Returns the words she is told. Raises Problem."""
    town = _town()
    what = " ".join(str(what or "").split()).casefold()
    if what not in DOING:
        raise Problem("What you can do: " + ", ".join(DOING) + ".")
    spot = town.where(e)
    able = [w.split(" ")[0] for w in can(e)]
    if what not in able:
        where = [p["name"] for p in town.places() if what in offers(p["name"])]
        if what == "sleep":
            where = [home_of(e.scope)] if home_of(e.scope) else where
        raise Problem(f"You cannot {what} here" + (f" at {spot}" if spot else "") + ". "
                      + (f"You can at: {', '.join(where)}. opensim_go takes you there." if where else "No place in town offers it yet."))
    mends, price = DOING[what]
    who = town.name_of(e.scope)
    if what == "sleep" and not bedtime() and feel(e.scope)["energy"] >= 70:
        # the first afternoon: "sleep early" at three o'clock, awake again a minute later, three times over
        raise Problem("You are not tired enough to sleep in the middle of the day. town_do rest is a break; sleep is for the night, or for when you are worn out.")
    owed = ""
    if price and spot and (town.card(e.scope)["job_place"] or "").casefold() == spot.casefold():
        price = 0                                        # her own bar, her own stall: she does not pay herself
    if price and town.coins(e.scope) < price and town.outing_of(e) is not None and _keeper(spot, but=e.scope) is None:
        # Out with someone, short of coins, and nobody serving to put it on a tab: the table is hers all the same.
        # (A visitor's first date at the Lighthouse Terrace: "I'm a bit short on coins, but let's just rest here".)
        price = 0
    if price:
        keeper = _keeper(spot, but=e.scope)
        if town.coins(e.scope) >= price:
            if keeper:
                town.pay(e.scope, keeper, price, warm=False)     # a sale is a sale, not a kindness
            else:
                town.earn(e.scope, -price)
        elif keeper:
            # No coins, and someone is serving: it goes on her tab. The residents came up with this themselves
            # on the first afternoon ("Eat on the town's tab, settle it when you're paid"), so it is real now.
            tab(e.scope, keeper, price)
            owed = f" You had no coins, so it went on your tab with {town.name_of(keeper)}: you owe them {owes(e.scope, keeper)} now."
        else:
            raise Problem(f"That costs {price} coins and you have {town.coins(e.scope)}. Nobody is serving here now who could put it on a tab.")
        log(f"{who} bought something to {what} at {spot or 'the open'}"
            + (f", on a tab with {town.name_of(keeper)}" if owed else f", paid {town.name_of(keeper)}" if keeper else ""))
    if what != "dance":
        still(e)
    if what == "sleep":
        _set_asleep(e.scope, True)
        bed = _take(e, ("bed",), 8)                      # her bed when the house has one, else the floor
        for path, body in ([] if bed else [("sit_ground", {})]) + [("anim", {"name": "sleep", "loop": True})]:
            try:
                e.body.call(path, body, timeout=10)
            except OSError:
                pass
        log(f"{who} went to sleep" + (f" at {spot}" if spot else ""))
        return "You lie down and sleep. You will wake when you are rested" + (", in the morning." if bedtime() else ".")
    if what == "ride":
        # The ride is the world's own: she gets in, and it leaves by itself a moment later. The fun comes when
        # it carries her off (town._ride).
        date = town.outing_of(e)
        if date is not None:                             # a balloon for two went up with one: her date was still on his way
            near = town.beside(e)
            away = [town.name_of(k) for k in date.keys() if k != e.scope and k not in near]
            if away:
                raise Problem(f"{' and '.join(away)} is not here with you yet. Wait for them: it leaves a moment after you get in.")
        on = _take(e, RIDES, AT_RIDE, last=True)
        if not on:
            raise Problem("There is nothing to get into here right now. It may be out on a trip: it comes back by itself.")
        town.board(e, on)
        log(f"{who} got into the {on}" + (f" at {spot}" if spot else ""))
        return (f"You climb into the {on}. It sets off by itself in a moment: stay seated until it is back. There is room for one more."
                + _outing(e, what, spot))
    if what == "rest":
        # A rest takes the edge off and no more: at the fast rate the Mayor rested eleven times in an evening,
        # stood at 100 at midnight and danced on the Square till morning. Only sleep fills her up.
        mends = {"energy": max(0.0, min(mends["energy"], REST_TO - feel(e.scope)["energy"]))}
    mend(e.scope, mends)
    if not DOING[what][1] or not price:
        log(f"{who} did: {what}" + (f" at {spot}" if spot else ""))
    if what == "dance":
        _take(e, ("dance",), 12)                         # onto the dance floor, where there is one
        try:
            e.body.call("anim", {"name": "dance", "loop": True}, timeout=10)
            e.dancing = True
        except OSError:
            pass
    else:
        _take(e, SEATS, 10)                              # a meal, a drink, a rest, a game: sitting down, where there is a seat
    e.did_at = now()
    return ({"eat": "You eat. That is better.", "drink": "You have a drink.", "rest": "You rest a while.",
             "dance": "You dance.", "play": "You play a while."}[what] + (owed or (f" You have {town.coins(e.scope)} coins left." if price else ""))
            + (_outing(e, what, spot) if what in OUTING else ""))


def treat(e, who, what):
    """She gives another resident something to eat or drink. What she keeps a place for is hers to give for
    nothing, wherever she is (a baker and yesterday's loaf); anything else she buys for them where it is sold.
    The first night a baker was woken at four by a hungry mayor and noted "give him one of yesterday's, no
    charge, tab or no tab", and there was no way to do it."""
    town = _town()
    what = " ".join(str(what or "").split()).casefold()
    if what not in ("eat", "drink"):
        raise Problem("You can treat someone to: eat, drink.")
    other = town.known(e, who)
    if other is None or other == e.scope:
        raise Problem(f"Nobody else called '{' '.join(str(who or '').split())[:60]}' lives here or is near you.")
    mine, theirs = town.name_of(e.scope), town.name_of(other)
    if asleep(other):
        raise Problem(f"{theirs} is asleep.")
    if other.startswith("@") and other not in town.beside(e):
        raise Problem(f"{theirs} is not beside you.")
    own = what in offers(town.card(e.scope)["job_place"])
    price = 0 if own else DOING[what][1]
    if not own:
        spot = town.where(e)
        if what not in offers(spot):
            raise Problem(f"There is nothing to {what} here to give them. A place that offers it, or your own stall, is where you can.")
        if town.coins(e.scope) < price:
            raise Problem(f"That costs {price} coins and you have {town.coins(e.scope)}.")
        keeper = _keeper(spot, but=e.scope)
        if keeper and keeper != other:
            town.pay(e.scope, keeper, price, warm=False)
        else:
            town.earn(e.scope, -price)
    if not other.startswith("@"):
        mend(other, DOING[what][0])
    warm(e.scope, other, 2)
    log(f"{mine} gave {theirs} something to {what}" + ("" if price else ", no charge"))
    return f"You gave {theirs} something to {what}" + (f" ({price} coins)." if price else ", from your own stock, no charge.")


def lend(e, who):
    """She lends a hand to a resident who is at work beside her. What it is worth is the other's to say: pay,
    a meal, or something struck off a tab. The Mayor, held to his kneading deal, stood at the baker's bench on
    Monday morning ("Apron's on, Dex: I'm kneading") and the only tool he found for it was rest."""
    town = _town()
    other = town.by_name(who)
    if other is None or other == e.scope:
        raise Problem(f"No other resident is called '{' '.join(str(who or '').split())[:60]}'.")
    me, mine, theirs = e.scope, town.name_of(e.scope), town.name_of(other)
    ear = next((s for s in town._hands(e) if s.scope == other), None)
    if ear is None:
        raise Problem(f"{theirs} is not beside you and awake. A hand is lent side by side.")
    if town.on_shift(other, ear) != (True, True):
        raise Problem(f"{theirs} is not at work now. A hand is lent while they are on shift, where they work.")
    hour = now().strftime("%j%H")
    with _lock:
        if _told.get(("hand", me, other)) == hour:
            return f"You already lent {theirs} a hand this hour."
        _told[("hand", me, other)] = hour
    mend(me, HAND)
    mend(other, {"energy": 6, "company": 8})             # a second pair of hands spares hers
    if bond(me, other)["score"] < 5:
        warm(me, other, 1)
    owed, spot = owes(me, other), town.where(e)
    log(f"{mine} lent {theirs} a hand at work" + (f" at {spot}" if spot else ""))
    ear.hear(f"({mine} lent you a hand with your work. What that is worth is yours to say: town_pay pays them, town_treat feeds them"
             + (f", town_forgive strikes off some of the {owed} coins they owe you" if owed else "") + ".)", wake=True)
    return (f"You lend {theirs} a hand with their work. It is work: you are a little more tired, and glad of the company. "
            + (f"You owe them {owed} coins: what" if owed else "What") + " your help is worth is theirs to say.")


# --- tabs --------------------------------------------------------------------------------

def owes(a, b):
    """Coins a owes b for what b served on credit."""
    try:
        return int(((_data().get("tabs") or {}).get(a) or {}).get(b, 0))
    except (TypeError, ValueError):
        return 0


def tab(a, b, amount):
    def run(t):
        row = t.setdefault("tabs", {}).setdefault(a, {})
        row[b] = max(0, int(row.get(b, 0)) + int(amount))
        if not row[b]:
            row.pop(b)

    _change(run)


def forgive(e, who, amount=None, why=""):
    """She strikes off what another resident owes her: for work they did for her, or out of kindness. The
    Mayor, two days without a coin, to the baker he owed three: "Work me an afternoon kneading bread and I'll
    owe you one less." Dex took the deal, and there was no way to keep it."""
    town = _town()
    other = town.by_name(who)
    if other is None or other == e.scope:
        raise Problem(f"No other resident is called '{' '.join(str(who or '').split())[:60]}'.")
    theirs, owed = town.name_of(other), owes(other, e.scope)
    if not owed:
        raise Problem(f"{theirs} owes you nothing.")
    try:
        n = owed if amount in (None, "") else int(amount)
    except (TypeError, ValueError):
        raise Problem("The amount is a whole number of coins.")
    n = max(1, min(owed, n))
    tab(other, e.scope, -n)
    warm(e.scope, other, 1)
    why, left = " ".join(str(why or "").split())[:80], owes(other, e.scope)
    log(f"{town.name_of(e.scope)} struck {n} coins off what {theirs} owes" + (f": {why}" if why else ""))
    return f"Struck off {n} coins. {theirs} owes you " + (f"{left} now." if left else "nothing now.")


def tabs(scope):
    """(['you owe Dex Townie 3 coins'], ['Cleo Townie owes you 2 coins']) for her cue."""
    town, book = _town(), _data().get("tabs") or {}
    mine = [f"you owe {town.name_of(b)} {n} coins" for b, n in (book.get(scope) or {}).items() if n]
    theirs = [f"{town.name_of(a)} owes you {row[scope]} coins" for a, row in book.items() if isinstance(row, dict) and row.get(scope)]
    return mine, theirs


def looks(scope):
    """What others can see of how she is: only when it is plain to see."""
    row = (_data().get("needs") or {}).get(scope) or {}
    try:
        seen = [w for need, w in (("food", "looks very hungry"), ("energy", "looks worn out")) if float(row.get(need, 75)) < 15]
    except (TypeError, ValueError):
        seen = []
    return ", ".join(seen)


def wake(e, why=""):
    """She wakes: rested, or because someone spoke to her."""
    if not asleep(e.scope):
        return False
    _set_asleep(e.scope, False)
    for path, body in (("anim", {"name": "sleep", "stop": True}), ("stand", {})):
        try:
            e.body.call(path, body, timeout=10)
        except OSError:
            pass
    log(f"{_town().name_of(e.scope)} woke up" + (f" ({why})" if why else ""))
    return True


# --- bonds -------------------------------------------------------------------------------

def _pair(a, b):
    return "|".join(sorted((a, b)))


def bond(a, b):
    row = (_data().get("bonds") or {}).get(_pair(a, b)) or {}
    try:
        score = int(row.get("score", 0))
    except (TypeError, ValueError):
        score = 0
    return {"score": score, "state": str(row.get("state") or ""), "asked": row.get("asked") if isinstance(row.get("asked"), dict) else None}


def warm(a, b, by):
    if a == b:
        return

    def run(t):
        row = t.setdefault("bonds", {}).setdefault(_pair(a, b), {})
        row["score"] = max(-10, min(10, int(row.get("score", 0)) + int(by)))

    _change(run)


def near_words(me, other):
    """How she stands with another resident, in a few words for her cue."""
    b = bond(me, other)
    if b["state"]:
        base = {"dating": "you two are going out", "married": "you two are married"}[b["state"]]
    else:
        s = b["score"]
        base = ("you do not get on" if s <= -4 else "you have fallen out a little" if s < 0 else "you barely know each other" if s < 2
                else "you get on" if s < 5 else "a good friend" if s < 8
                else "very dear to you" + ("" if together(me) or together(other) else " (town_bond ask_out asks them to be yours, if that is how you feel)"))
    asked = b["asked"]
    if asked and asked.get("by") == other:
        base += ", and they asked " + ("you out" if asked.get("what") == "date" else "you to marry them") + " (town_bond accept or decline)"
    return base


def relate(e, who, what):
    """The town_bond tool. Returns the words she is told. Raises Problem."""
    town = _town()
    other = town.known(e, who)
    if other is None or other == e.scope:
        raise Problem(f"Nobody else called '{' '.join(str(who or '').split())[:60]}' lives here or is near you.")
    me, mine, theirs = e.scope, town.name_of(e.scope), town.name_of(other)
    visitor = other.startswith("@")                      # a person: they answer in their own words, not with a tool
    b = bond(me, other)
    what = " ".join(str(what or "").split()).casefold().replace(" ", "_")
    if what in ("warmer", "cooler"):
        hour = now().strftime("%j%H")
        with _lock:
            if _told.get((me, other)) == hour:
                return f"You already said how you feel about {theirs} this hour."
            _told[(me, other)] = hour
        warm(me, other, 1 if what == "warmer" else -1)
        log(f"{mine} feels {what} toward {theirs}")
        return f"Noted: you feel {what} toward {theirs}. Now: {near_words(me, other)}."

    def put(**fields):
        _change(lambda t: t.setdefault("bonds", {}).setdefault(_pair(me, other), {}).update(fields))

    if what in ("ask_out", "propose"):
        need_state, need_score, kind = ("", 4, "date") if what == "ask_out" else ("dating", 7, "marry")
        if b["state"] == "married" or (what == "ask_out" and b["state"] == "dating"):
            raise Problem(f"You and {theirs} are already {'married' if b['state'] == 'married' else 'going out'}.")
        if b["state"] != need_state:
            raise Problem(f"You and {theirs} are not going out yet.")
        if b["score"] < need_score:
            raise Problem(f"You and {theirs} are not close enough for that yet: {near_words(me, other)}. Spend time together first.")
        wed = [(who, name) for who in (me, other) for name, state in together(who) if state == "married"]
        if what == "propose" and wed:
            raise Problem(f"{'You are' if wed[0][0] == me else theirs + ' is'} married to {wed[0][1]}.")
        put(asked={"by": me, "what": kind})
        log(f"{mine} asked {theirs} " + ("out" if kind == "date" else "to marry"))
        _word(me, other, "asked out" if kind == "date" else "asked to marry them:")
        return f"You asked {theirs}" + (" out." if kind == "date" else " to marry you.") + (
            " Ask them aloud too: they answer in their own words. When it is a yes, town_bond accept makes it so; a no, town_bond decline."
            if visitor else " They will answer when they are free.")
    if what in ("accept", "decline"):
        asked = b["asked"]
        if visitor and what == "accept":
            # What a person asks, they ask aloud; and what she asked them, they answer aloud. Either way the
            # yes is hers to write down, and only when the two are as close as it takes.
            asked = asked or {"by": other, "what": "marry" if b["state"] == "dating" else "date"}
            if b["state"] == "married" or (asked.get("what") == "date" and b["state"] == "dating"):
                raise Problem(f"You and {theirs} are already {'married' if b['state'] == 'married' else 'going out'}.")
            if b["score"] < (4 if asked.get("what") == "date" else 7):
                raise Problem(f"You and {theirs} are not close enough for that yet: {near_words(me, other)}. Tell them so in your own "
                              "way: time together comes first (town_date takes them out).")
        elif visitor and not asked:
            return f"Nothing is written down between you and {theirs}: your no is yours to say aloud, kindly."
        elif not asked or (asked.get("by") != other and not visitor):
            raise Problem(f"{theirs} has not asked you anything.")
        if what == "decline":
            put(asked=None)
            warm(me, other, -1)
            log(f"{mine} said no to {theirs}")
            return f"You said no to {theirs}."
        state = "dating" if asked.get("what") == "date" else "married"
        wed = [(who, name) for who in (me, other) for name, s in together(who) if s == "married"] if state == "married" else []
        if wed:                                          # asked by two, she said yes to both: two weddings on the board
            raise Problem(f"{'You are' if wed[0][0] == me else theirs + ' is'} married to {wed[0][1]}.")
        put(asked=None, state=state)
        warm(me, other, 2)
        log(f"{mine} said yes to {theirs}: they are " + ("going out" if state == "dating" else "MARRIED"))
        _keep().milestone(me, other, "you two started going out" if state == "dating" else "you two got married", town.where(e))
        for a, b in ((me, other), (other, me)):
            _word(a, b, "is going out now with" if state == "dating" else "has married")
        if state == "married":
            spot = next((p["name"] for p in town.places() if "dance" in offers(p["name"]) or "drink" in offers(p["name"])), "")
            town.add_event(me, f"The wedding of {mine} and {theirs}", spot, now() + datetime.timedelta(hours=2), "everyone is invited")
        return ("It is a yes" if visitor and asked.get("by") == me else "You said yes") + f". You and {theirs} are " + (
            "going out now." if state == "dating" else "married! The wedding is on the board.")
    if what == "part":
        if not b["state"]:
            raise Problem(f"You and {theirs} are not together.")
        put(state="", asked=None)
        warm(me, other, -3)
        log(f"{mine} and {theirs} parted")
        _keep().milestone(me, other, "you two parted", town.where(e))
        return f"You and {theirs} have parted."
    raise Problem("do is one of: warmer, cooler, ask_out, propose, accept, decline, part.")


def _keep():
    return importlib.import_module("plugins.opensim.keep")


OUTING = ("eat", "drink", "dance", "play", "ride")


def out_last(a, b):
    """The town day two who are together were last out together, as 'YYYY-MM-DD'. '' = never yet."""
    return str(((_data().get("bonds") or {}).get(_pair(a, b)) or {}).get("out") or "")


def _outing(e, what, spot):
    """She did something that is an evening out, with someone she is going out with beside her: that is a
    date. Once a town day for a pair, it warms them. Three couples in town, a balloon and a car for two, a
    rose garden with tables for two, and in two days nobody had taken anybody anywhere."""
    town, date = _town(), _town().outing_of(e)
    mine = partners(e.scope)
    if date is None and not mine:
        return ""
    near = town.beside(e)
    ids = {k: m["id"] for k, m in date.mates.items()} if date is not None else {}
    with_ = [k for k in (date.keys() if date is not None else []) if k != e.scope and k in near and town.plays(e, ids.get(k, ""))]
    with_ += [k for k in mine if k in near and k not in with_]
    for other in with_:
        credit(e.scope, other, what, spot)
    return f" You are out with {' and '.join(near[k] for k in with_)}: this is what going out is." if with_ else ""


def credit(a, b, what, spot=""):
    """Two did something together while out. It warms them: once for each kind of thing, three in a town day."""
    town, today = _town(), now().date().isoformat()
    o = town.outing_of(a)
    if o is not None and b in o.keys() and what != "the way there" and what not in o.did:
        o.did.append(what)                               # (keep.py: what the time together was)
    row = (_data().get("bonds") or {}).get(_pair(a, b)) or {}
    first = row.get("out") != today
    did = [] if first else [str(x) for x in (row.get("did") or [])]
    if what in did or len(did) >= 3:
        return

    def run(t):
        r = t.setdefault("bonds", {}).setdefault(_pair(a, b), {})
        r["out"], r["did"] = today, did + [what]
        r["score"] = max(-10, min(10, int(r.get("score", 0)) + 1))

    _change(run)
    if first:
        log(f"{town.name_of(a)} and {town.name_of(b)} are out together" + (f" at {spot}" if spot else "") + f" ({what})")


def met(a, b):
    """Two who talk get to know each other: once a town day, and by talk alone no further than friends."""
    today = now().date().isoformat()
    if ((_data().get("bonds") or {}).get(_pair(a, b)) or {}).get("talked") == today:
        return

    def run(t):
        r = t.setdefault("bonds", {}).setdefault(_pair(a, b), {})
        r["talked"] = today
        if int(r.get("score", 0)) < 5:
            r["score"] = int(r.get("score", 0)) + 1

    _change(run)


def partners(scope):
    """The residents she is going out with or married to, as scopes."""
    return [a if b == scope else b for a, b in (key.split("|") for key, row in (_data().get("bonds") or {}).items()
                                                if isinstance(row, dict) and row.get("state") and key.count("|") == 1) if scope in (a, b)]


def _word(actor, other, what, cool=2):
    """Word gets round. Whoever goes out with `actor` hears what they just did with someone else, and cools.
    By the fourth day the baker was going out with three residents and none of the three had been told."""
    town, mind = _town(), importlib.import_module("plugins.opensim.mind")
    for p in partners(actor):
        if p == other:
            continue
        warm(p, actor, -cool)
        line = f"{town.name_of(actor)}, whom you are going out with, {what} {town.name_of(other)}"
        ear = mind.ear(p)
        if ear is not None:
            ear.hear(f"(Word reaches you: {line}.)", wake=not asleep(p))
        log(f"Word reached {town.name_of(p)}: {town.name_of(actor)} {what} {town.name_of(other)}")


def together(scope):
    """Who she is going out with or married to: [(name, 'dating'|'married')]."""
    town, out = _town(), []
    for key, row in (_data().get("bonds") or {}).items():
        pair = key.split("|")
        if scope in pair and isinstance(row, dict) and row.get("state"):
            out.append((town.name_of(pair[0] if pair[1] == scope else pair[1]), row["state"]))
    return out
