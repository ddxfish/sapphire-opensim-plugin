"""Town life: what her avatars do when nobody is with them, and what there is to do with them when someone
is (Krem, 2026-12-25).

The shift (Krem, the same evening): this is a place to hang out with them, not a simulation to watch. "It
should no longer curate emergence, but really more like experiences... I say hey sapphire, want to go on a
date? And SHE suggests a spot as much as I do, and she leads us there while we talk." So a resident is in one
of two modes. Together: the town gathers at one or two spots that change with the hour, with a quiet spot for
whoever would rather be alone, so a person who walks in finds them somewhere, doing something. Out: a date
for two or an outing for a few, led at a walk to a place, with nudges that keep it going (a quiet moment, and
after a while "go on somewhere else, or stay?"). Wishes, funds and building are gone: what was built stays
on the list of places.

Residents. Every avatar has a card the owner writes on the plugin's page: who she is, her job (with a place
and hours when it has them) and what she wants for the town. The card is how residents see each other: a
cue names who is near together with their job. In her own chat the card is also who she is
(the chat's custom context), so a townie needs no prompt of her own.

Free time. With `town_life` on, an avatar nobody is with gets a turn of her own every so often (`active_minutes`
while a person is in-world to see it, `passive_minutes` while only residents are; 0 = one thing after another): the
time, where she is, who is near, her shift, her coins, what is on the board, her own notes. She answers
with her tools. A person who spoke near her in the last minutes, a turn in flight or a follow keep free
time away: it is for when nobody is there.

Meetings. An earlier town's lesson: a town that only moves on a clock
reads as a simulation, and what makes it live is two residents who bump into each other. So nearness is
looked at every few seconds, between ticks too: two free residents within a few metres get a moment to
talk. A meeting is a budget of lines taken in turns, then a long pause before the same two meet again. It
stands in for the two-hop limit, which would end every conversation at its second line.

The economy is ours and light: a ledger in the plugin's state, not grid money. Coins come from shifts
worked; they go to each other, for a meal or a drink. The board holds events anyone may post.

How she feels, what she can do where, bonds and the chronicle are life.py."""
import copy
import datetime
import importlib
import logging
import math
import random
import re
import threading
import time

from core import acting

fleet = importlib.import_module("plugins.opensim.fleet")
Problem = fleet.Problem
logger = logging.getLogger(__name__)

NAME = fleet.NAME
TOWN_TOOLSET = "plugin_opensim_town_tools"        # the toolset core makes of tools/town_tools.py
TOWN_TOOLS = frozenset(("town_board", "town_event", "town_pay", "town_note", "town_do", "town_bond", "town_treat", "town_remember",
                        "town_date", "town_leave", "town_forgive", "town_help"))
CARD = ("about", "job", "job_place", "job_hours", "wants", "home")
LOOK = 15                       # seconds between two looks at who is free and who is near whom, at most
ACTIVE_LEAST = 20               # seconds: with a rate of 0 minutes, the least between two free-time turns of one avatar
_watched = False                # a person is in-world where the residents are: the active rate is on
MEET_NEAR = 8                   # metres: two free residents this close get a moment to talk
MEET_LINES = 8                  # lines a meeting may hold, all speakers together
MEET_OPEN = 300                 # seconds a meeting stays open at most
RIDE_WAIT = 60                  # seconds a ride may stand before it leaves, with her in it
RIDE_OVER = 25                  # seconds it stands still after moving before the ride counts as over
QUIET_AFTER = 90                # seconds after she spoke aloud in which a free-time turn is for doing, not more talk
MEET_LEAST = 480                # seconds before the same two meet again, however fast the tick
MEET_AGAIN = 2                  # free-time turns of hers before the same two meet again (30 minutes at 15)
WITH_A_PERSON = 180             # seconds after a person spoke near her before free time comes back
SLEEPING_TOWN = 12              # town minutes skipped at each look while a person watches and every resident sleeps
SPREAD = 4                      # metres round a place's spot where those who go there stand
AT_A_PLACE = 12                 # metres from a place's spot that still count as being there
EARSHOT = 20
HANDS = 15                      # metres: someone this close is with her in what she does
LEG = 6                         # metres of one leg when she leads someone: short, so she walks and never runs
BEHIND = 9                      # metres: whoever she leads is this far back, and she stops for them
CLOSE = 5                       # and this close again before she goes on
LEAD_LEAST = 20                 # seconds she waits for them before she is told to call them
LEAD_GIVE_UP = 150              # and before the outing is off
LEAD_MOST = 600                 # seconds a way to a place may take in all
APART = 30                      # metres: farther apart than this for a while, and they are no longer out together
APART_FOR = 90                  # seconds
QUIET_DATE = 150                # seconds of nothing said on a date with a person before she starts something herself
QUIET_MOST = 3                  # such moments in a row with no answer: the person is away, and she stops asking
GREET = 10                      # metres: a person this close is greeted, and asked along
COME = 60                       # metres: a person this near is someone to walk over to, for whoever is not at work
COME_FOR = 120                  # seconds she may take to get to them
GREET_AGAIN = 600               # seconds after a hello, or after they last talked with one of ours, before the next one tries
ASK_AGAIN = 900                 # seconds before she is nudged again to ask the same person out
SAID_SO = 300                   # seconds: a person who spoke with her this lately may be led off; else she asks first
SMALL_TOWN = 6                  # residents: up to this many gather at one spot, more at two
WARM = 90                       # seconds: a person who answered this lately, in more than a word or two, is in the talk
WALK_MOST = 200                 # metres of way on foot (as her gateway plans it) before she takes the short way for time's sake
ASK_AFTER = 4                   # exchanges with a person, just the two of them, before she is nudged to ask them out

_lock = threading.Lock()
_paused = set()                 # the avatars whose needs wait while nobody is in-world (`town_alone` off)
_meetings = []                  # the open ones
_outings = []                   # who is out with whom right now (Outing)
_abouts = {}                    # name -> (place, True for a person): where everyone was at the town's last look
_greeted = {}                   # a person's name -> {at, by, met, tried}: who of ours went to say hello, and when
_met = {}                       # frozenset of two avatar ids -> when they last met (time.monotonic)
_gen = 0


def _mind():
    return importlib.import_module("plugins.opensim.mind")


def _life():
    return importlib.import_module("plugins.opensim.life")      # the clock, needs, bonds, the chronicle


def _state():
    return fleet._loader.get_plugin_state(NAME)


def _number(key, default):
    try:
        return float(_mind()._settings().get(key, default) or 0)
    except (TypeError, ValueError):
        return float(default)


def minutes():
    """Minutes between an avatar's free-time turns, as it is now. 0 = town life is off (`town_life`).
    `active_minutes` while a person is in-world where the residents are, `passive_minutes` while nobody is
    there to see it. Either may be 0: one thing after another, as fast as ACTIVE_LEAST lets her."""
    if not _mind()._settings().get("town_life"):
        return 0.0
    return max(ACTIVE_LEAST / 60, _number("active_minutes", 1) if _watched else _number("passive_minutes", 15))


def watched():
    """A person is in-world with the residents (as the town's last look saw it)."""
    return _watched


# --- residents ---------------------------------------------------------------------------

def card(scope):
    acct = fleet.accounts().get(scope) or {}
    return {key: " ".join(str(acct.get(key) or "").split()) for key in CARD}


def name_of(scope):
    """A resident's name by her scope. A person who is not ours is kept as '@' and their name."""
    if str(scope).startswith("@"):
        return str(scope)[1:]
    return fleet.full_name(fleet.accounts().get(scope) or {}) or scope


def person(name):
    """The key a person who is not one of ours is kept under: bonds and outings count them too."""
    return "@" + " ".join(re.sub(r'[\[\]()<>":;|@]', " ", str(name or "")).split())[:60]


def by_name(name):
    """The resident of this name (full, or a first name only one carries), or None."""
    low = " ".join(str(name or "").split()).casefold()
    rows = {s: name_of(s).casefold() for s in fleet.accounts()}
    hits = [s for s, n in rows.items() if n == low] or [s for s, n in rows.items() if low and n.split(" ")[0] == low]
    return hits[0] if len(hits) == 1 else None


def seen(scope):
    """A resident as another sees her: her job, and whom she is out with right now."""
    o = outing_of(scope)
    out = ("with " if o.casual else "out with ") + " and ".join(name_of(k) for k in o.keys() if k != scope) if o is not None else ""
    return "; ".join(p for p in (card(scope)["job"], out) if p)


def persona(scope):
    """Who she is, for her own chat: her card as the chat's context. '' when the owner wrote none."""
    c = card(scope)
    if not (c["about"] or c["job"] or c["wants"]):
        return ""
    return " ".join(p for p in (
        f"In OpenSim you are {name_of(scope)}, a resident of the town.", c["about"],
        f"Your job: {c['job']}." if c["job"] else "",
        f"Something you would like the town to have one day: {c['wants']}." if c["wants"] else "") if p)


# --- places ------------------------------------------------------------------------------

def built():
    """What the residents have built: places like the owner's, kept in the town's state."""
    return [r for r in (_town().get("built") or []) if isinstance(r, dict) and str(r.get("name") or "").strip()]


def places():
    """[{name, position, about, offers}]: the spots residents can name and go to. The plugin's `places` rows,
    then what the residents built. What is built where a place already stands belongs to that place: it is
    listed under `has`, the place offers what both do and answers to both names. (Dex built his market hall at
    the Market as a second place four metres from it: standing "at The Market Hall" he was no longer the
    keeper of his own stall, and paid for his own bread.)"""
    out = []
    made = [{**r, "x": (r.get("position") or [None] * 3)[0], "y": (r.get("position") or [None] * 3)[1],
             "z": (r.get("position") or [None] * 3)[2], "built": True}
            for r in built() if isinstance(r.get("position"), list) and len(r["position"]) >= 3]
    for row in list(_mind()._settings().get("places") or []) + made:
        if not isinstance(row, dict) or not str(row.get("name") or "").strip():
            continue
        try:
            spot = [float(row.get("x")), float(row.get("y")), float(row.get("z") or 25)]
        except (TypeError, ValueError):
            continue
        name = " ".join(str(row["name"]).split())[:60]
        if not all(0 <= v <= 256 for v in spot[:2]) or any(n.casefold() == name.casefold() for p in out for n in [p["name"]] + p.get("has", [])):
            continue
        offers = " ".join(str(row.get("offers") or "").split())[:80]
        host = min(out, key=lambda p: _apart(p["position"], spot), default=None) if row.get("built") else None
        if host is not None and _apart(host["position"], spot) <= AT_A_PLACE and "sleep" not in host["offers"].casefold():
            host["has"] = host.get("has", []) + [name]
            host["offers"] = " ".join(dict.fromkeys((host["offers"] + " " + offers).replace(",", " ").casefold().split()))
            continue
        out.append({"name": name, "position": spot, "about": " ".join(str(row.get("about") or "").split())[:160], "offers": offers})
    return out


def place(name):
    """The place of this name, or of a name built there, or the first whose name holds these words."""
    low = " ".join(str(name or "").split()).casefold()
    rows = places()
    names = [(n.casefold(), p) for p in rows for n in [p["name"]] + p.get("has", [])]
    return next((p for n, p in names if n == low), None) or next((p for n, p in names if low and low in n), None)


def stand(row):
    """Where she stands when she goes to this place: near its spot, not on it. Three residents who went to the
    Square stood inside one another on its one point."""
    spot = list(row["position"])
    reach = SPREAD * (0.4 if "sleep" in str(row.get("offers") or "").casefold() else 1.0)      # a house is small
    if reach > 0:
        turn, far = random.uniform(0, 6.283), random.uniform(0.35, 1.0) * reach
        spot[0], spot[1] = round(min(255.0, max(1.0, spot[0] + far * math.cos(turn))), 1), round(min(255.0, max(1.0, spot[1] + far * math.sin(turn))), 1)
    return spot


def _apart(a, b):
    try:
        return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
    except Exception:
        return 1e9


def _at(e, rows=None):
    """The place of the list she stands at, or None. `e` may be a bare position."""
    spot = getattr(e, "position", e)
    near = min(places() if rows is None else rows, key=lambda p: _apart(p["position"], spot), default=None)
    return near if near is not None and _apart(near["position"], spot) <= AT_A_PLACE else None


def _offers(row):
    """What a place of the list offers, as the words this plugin knows."""
    words = str(row.get("offers") or "").replace(",", " ").casefold().split()
    return [w for w in list(_life().DOING) + [_wardrobe().SHOP] if w in words]      # shop: clothes to be had there (wardrobe.py), nothing town_do does


def _homes():
    return {card(s)["home"].casefold() for s in fleet.accounts()} - {""}


# --- together: where the town gathers ----------------------------------------------------

PARTS = ((6, 11, "this morning", ("eat",)), (11, 17, "this afternoon", ("play",)), (17, 23, "this evening", ("dance", "drink")))


def gathering(at=None):
    """Where the town gathers at this hour: (when, [places], the quiet place). ('', [], None) by night.
    Krem, the shift: "party mode or group mode would cause the bots to congregate in one or two spots, maybe one
    extra spot for loners like the town square bench". The spots suit the part of the day and change from day
    to day, so a person who comes in finds the residents somewhere, together. A small town has one, a bigger
    one two. The quiet place is the first on the owner's list where one can rest."""
    at = at or _life().now()
    part = next((p for p in PARTS if p[0] <= at.hour < p[1]), None)
    homes = _homes()
    rows = [p for p in places() if p["name"].casefold() not in homes]
    quiet = next((p for p in rows if "rest" in _offers(p) and "sleep" not in _offers(p)), None)
    if part is None:
        return "", [], quiet
    picks = []
    for want in part[3]:
        fit = [p for p in rows if want in _offers(p) and p is not quiet]
        turn = at.toordinal() % len(fit) if fit else 0
        picks += [p for p in fit[turn:] + fit[:turn] if p not in picks]
    return part[2], picks[:1 if len(fleet.accounts()) <= SMALL_TOWN else 2], quiet


def _together(e, spot, at):
    """The line of her free time that says where the town is, and who is where."""
    when, spots, quiet = gathering(at)
    names = [p["name"] for p in spots]
    there = {n: [who for who, (pl, _) in sorted(_abouts.items()) if pl == n and who != e.who] for n in names}
    parts = []
    if spot in names:
        parts.append(f"The town gathers here {when}.")
    elif names:
        parts.append("The town gathers at " + " and at ".join(
            n + (f" ({', '.join(there[n][:6])} there now)" if there[n] else "") for n in names) + f" {when}.")
    if names and quiet is not None and quiet["name"] != spot:
        parts.append(f"{quiet['name']} is where to be by yourself.")
    wide = [f"{who}{' (a visitor)' if visitor else ''} at {pl}" for who, (pl, visitor) in sorted(_abouts.items())
            if who != e.who and pl and pl != spot and pl not in names]
    if wide:
        parts.append("Elsewhere: " + ", ".join(wide[:6]) + ".")
    return " ".join(parts)


def where(e):
    """The name of where she stands: a place of the list, else the parcel as the region names it."""
    near = _at(e)
    if near is not None:
        return near["name"]
    spot, name = getattr(e, "parcel", (None, ""))
    if spot is None or _apart(spot, e.position) > 5:
        try:
            code, got = e.body.call("land", get=True, timeout=2)
            name = _mind()._n(got.get("name"), 60) if code == 200 and got.get("name") else ""
        except OSError:
            name = ""
        e.parcel = (list(e.position or [0, 0]), name)
    return name if name and name != "someone" else ""


# --- the ledger and the board ------------------------------------------------------------

_changing = threading.local()   # this thread is inside _change: the state's lock is held


def _clear():
    """The plugin state's lock is not one a thread can take twice. A change that reads the state (the town's
    clock, a card, the board) from inside itself hangs for good, holding the lock, and every thread of the
    plugin queues behind it: the whole town froze that way twenty seconds into its first full night
    (2026-12-25, an event posted from inside a meeting). So a read or a change from inside a change is an
    error here, at once and by name. Read what a change needs BEFORE it."""
    if getattr(_changing, "on", False):
        raise RuntimeError("the town's state was read from inside a change of it: read it before the change")


def _town():
    _clear()
    got = _state().get("town", {})
    return got if isinstance(got, dict) else {}


def _change(fn):
    _clear()

    def apply(town):
        # Its own copy all the way down: with a shallow one a change wrote into the very dicts another thread was
        # reading without the lock ("dictionary changed size during iteration" in someone's free time), and a
        # save that failed left the change standing.
        town = copy.deepcopy(town) if isinstance(town, dict) else {}
        _changing.on = True
        try:
            fn(town)
        finally:
            _changing.on = False
        return town
    _state().update_with_lock("town", apply, {})


def coins(scope):
    try:
        return int((_town().get("coins") or {}).get(scope, 0))
    except (TypeError, ValueError):
        return 0


def earn(scope, amount):
    _change(lambda t: t.setdefault("coins", {}).__setitem__(scope, int(t["coins"].get(scope, 0)) + int(amount)))


def _amount(value):
    try:
        amount = int(value)
    except (TypeError, ValueError):
        raise Problem("The amount is a whole number of coins.")
    if not 1 <= amount <= 100000:
        raise Problem("The amount is at least 1.")
    return amount


def pay(frm, to, amount, warm=True):
    """Coins from one resident's pocket to another's."""
    amount = _amount(amount)
    short = []

    def move(t):
        pockets = t.setdefault("coins", {})
        have = int(pockets.get(frm, 0))
        if have < amount:
            short.append(have)
            return
        pockets[frm] = have - amount
        pockets[to] = int(pockets.get(to, 0)) + amount

    _change(move)
    if short:
        raise Problem(f"You have {short[0]} coins: not enough.")
    if warm:
        _life().warm(frm, to, 1)                         # a coin given is a kindness remembered
    owed = _life().owes(frm, to)
    if owed:
        _life().tab(frm, to, -min(owed, amount))         # what she pays them settles her tab with them first


def _settle():
    """Wishes are retired (the shift): what was put toward one goes back into the pocket of whose wish it was."""
    funds = {k: v for k, v in (_town().get("funds") or {}).items() if isinstance(v, int) and v > 0}
    if not funds and "funds" not in _town():
        return

    def back(t):
        pockets = t.setdefault("coins", {})
        for scope, n in funds.items():
            pockets[scope] = int(pockets.get(scope, 0)) + n
        t.pop("funds", None)
        t.pop("wishes", None)

    _change(back)


# --- who is with her ---------------------------------------------------------------------

def _hands(e):
    """The residents awake within a few metres of her."""
    try:
        code, view = e.body.call("state", get=True, timeout=2)
    except OSError:
        return []
    mind, out = _mind(), []
    for a in (view.get("avatars") or []) if code == 200 and isinstance(view, dict) else []:
        try:
            near = isinstance(a, dict) and float(a.get("distance")) <= HANDS
        except (TypeError, ValueError):
            near = False
        sister = mind._sister(e, str(a.get("id") or ""), a.get("name")) if near else None
        if sister is not None and sister is not e and not _life().asleep(sister.scope):
            out.append(sister)
    return out


def others(e, view=None, reach=EARSHOT):
    """The people near her who are not ours: [{name, id, distance, position}], nearest first."""
    if view is None:
        try:
            code, view = e.body.call("state", get=True, timeout=2)
        except OSError:
            return []
        if code != 200:
            return []
    out = []
    for a in (view.get("avatars") or []) if isinstance(view, dict) else []:
        try:
            near = isinstance(a, dict) and float(a.get("distance")) <= reach
        except (TypeError, ValueError):
            near = False
        if near and str(a.get("name") or "").strip() and _mind()._sister(e, str(a.get("id") or ""), a.get("name")) is None \
                and not _mind().machine(e.grid, str(a.get("id") or ""), a.get("name")):
            out.append({"name": " ".join(str(a["name"]).split()), "id": str(a.get("id") or ""),
                        "distance": float(a["distance"]), "position": a.get("position")})
    return sorted(out, key=lambda a: a["distance"])


def beside(e):
    """Everyone with her in what she does: {key: name} of residents awake and people within a few metres."""
    out = {h.scope: h.who for h in _hands(e)}
    out.update({person(a["name"]): a["name"] for a in others(e, reach=HANDS)})
    return out


def known(e, name):
    """Whom she means by this name: a resident's scope, or the key of a person near her or one she has a bond
    with. None when it fits nobody."""
    scope = by_name(name)
    if scope is not None:
        return scope
    low = " ".join(str(name or "").split()).casefold()
    if not low:
        return None
    names = [a["name"] for a in others(e, reach=60)] + [
        k[1:] for key in (_town().get("bonds") or {}) for k in key.split("|") if k.startswith("@")]
    hits = list(dict.fromkeys(n for n in names if n.casefold() == low)) or list(dict.fromkeys(
        n for n in names if n.casefold().split(" ")[0] == low))
    return person(hits[0]) if len(hits) == 1 else None


def note(scope, text):
    text = " ".join(str(text or "").split())[:240]
    if text:
        stamp = _life().now().strftime("%a %H:%M")
        _change(lambda t: t.setdefault("notes", {}).__setitem__(scope, (t["notes"].get(scope) or [])[-7:] + [f"{stamp}: {text}"]))


def notes(scope):
    return [str(n) for n in ((_town().get("notes") or {}).get(scope) or [])][-8:]


def when(text, now=None):
    """'20:00' (today, or tomorrow when that has passed), 'tomorrow 9:30', 'in 2 hours', 'in 40 minutes'."""
    now = now or _life().now()
    low = " ".join(str(text or "").split()).casefold()
    m = re.search(r"in (\d{1,3}) ?(min|minute|minutes|h|hour|hours)\b", low)
    if m:
        return now + datetime.timedelta(minutes=int(m.group(1)) * (1 if m.group(2).startswith("m") else 60))
    m = re.search(r"\b(\d{1,2})[:.](\d{2})\b", low) or re.search(r"\b(\d{1,2}) ?(am|pm)\b", low)
    if not m:
        raise Problem("Say when as a time like 20:00, 'tomorrow 9:30' or 'in 2 hours'.")
    hour, minute = int(m.group(1)), int(m.group(2)) if m.group(2).isdigit() else 0
    if not m.group(2).isdigit():
        hour = hour % 12 + (12 if m.group(2) == "pm" else 0)
    if hour > 23 or minute > 59:
        raise Problem("That is not a time of day.")
    at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if "tomorrow" in low or at < now - datetime.timedelta(minutes=5):
        at += datetime.timedelta(days=1)
    return at


def add_event(scope, title, spot, at, about=""):
    clean = lambda text, cap: " ".join(re.sub(r'[\[\]()<>"\u201c\u201d]', " ", str(text or "")).split())[:cap]   # (a visitor may have talked her into the words)
    row = {"title": clean(title, 80), "place": " ".join(str(spot or "").split())[:60],
           "at": at.isoformat(timespec="minutes"), "by": name_of(scope), "about": clean(about, 200)}
    if not row["title"]:
        raise Problem("An event needs a title.")
    if row["place"]:
        spot = place(row["place"])
        if spot is None:
            raise Problem(f"There is no place called '{row['place']}' here. An event is at one of: " + ", ".join(p["name"] for p in places())[:400] + ".")
        row["place"] = spot["name"]
    if any(r.get("title", "").casefold() == row["title"].casefold() and r.get("at") == row["at"] for r in events(hours=24 * 14)):
        return row                                       # already on the board at that hour: not twice
    at_now = _life().now()                               # read BEFORE the change (see _clear)
    _change(lambda t: t.__setitem__("events", (_fresh(t.get("events"), at_now) + [row])[-20:]))
    _life().log(f"{row['by']} put on the board: \"{row['title']}\"" + (f" at {row['place']}" if row["place"] else "") + f", {at.strftime('%a %H:%M')}")
    return row


def _fresh(rows, now=None):
    """Events that are not over: two hours after their time they go."""
    now = now or _life().now()
    keep = []
    for row in rows or []:
        try:
            if datetime.datetime.fromisoformat(str(row.get("at"))) > now - datetime.timedelta(hours=2):
                keep.append(row)
        except (AttributeError, TypeError, ValueError):
            continue
    return sorted(keep, key=lambda r: r["at"])


def events(now=None, hours=24):
    now = now or _life().now()
    return [r for r in _fresh(_town().get("events"), now)
            if datetime.datetime.fromisoformat(r["at"]) < now + datetime.timedelta(hours=hours)]


def _event_line(row, now):
    at = datetime.datetime.fromisoformat(row["at"])
    left = int((at - now).total_seconds() // 60)
    how = "now" if -120 < left <= 0 else f"in {left} min" if left < 90 else at.strftime("%a %H:%M")
    return f"\"{row['title']}\"" + (f" at {row['place']}" if row["place"] else "") + f", {at.strftime('%H:%M')} ({how}), by {row['by']}"


# --- the clock ---------------------------------------------------------------------------

def hours(scope):
    """(first hour, last hour) of her shift, or None when her job has none."""
    c = card(scope)
    m = re.match(r"^\s*(\d{1,2})\s*-\s*(\d{1,2})\s*$", c["job_hours"]) if c["job"] else None
    return (int(m.group(1)) % 24, int(m.group(2)) % 24) if m else None


def on_shift(scope, e, now=None):
    """(she has a shift now, she is at its place). A job with no hours is always on; with no place, anywhere."""
    c = card(scope)
    if not c["job"]:
        return False, False
    shift, now = hours(scope), now or _life().now()
    if shift:
        start, end = shift
        if not ((start <= now.hour < end) if start < end else (now.hour >= start or now.hour < end)):
            return False, False
    spot = place(c["job_place"]) if c["job_place"] else None
    return True, spot is None or _apart(spot["position"], e.position) <= AT_A_PLACE


def _working(e):
    return on_shift(e.scope, e) == (True, True) and not _life().asleep(e.scope)


def plays(e, fid):
    """How she stands with this person is the town's to keep. Not between an avatar with no card and its own
    user: she is who she is in her own chat, and what the two of them are is theirs, not a score of ours."""
    return bool(persona(e.scope)) or not (fid and fid == e.owner_id)


def _visitor(e, a):
    """A person near her who is not one of ours, in a few words."""
    fid, key = str(a.get("id") or ""), person(a.get("name"))
    if _mind().machine(e.grid, fid, a.get("name")):
        return "an AI like you, run by someone else: not a person"
    if not plays(e, fid):
        return "your user"
    o = outing_of(key)
    return "; ".join(p for p in ("your user" if fid and fid == e.owner_id else "a visitor",
                                 "out with " + o.names(but=key) if o is not None and e.scope not in o.keys() else "",
                                 _life().near_words(e.scope, key)) if p)


def _near(e, view, reach=EARSHOT):
    """Who is near her, as she is told: residents with their card, anyone else by name."""
    mind, out = _mind(), []
    for a in (view.get("avatars") or [])[:10]:
        try:
            if not isinstance(a, dict) or float(a.get("distance")) > reach:
                continue
        except (TypeError, ValueError):
            continue
        sister = mind._sister(e, str(a.get("id") or ""), a.get("name"))
        about = "; ".join(p for p in (seen(sister.scope), _life().near_words(e.scope, sister.scope),
                                      "asleep" if _life().asleep(sister.scope) else _life().looks(sister.scope),
                                      "at work now" if _working(sister) else "") if p) if sister is not None else _visitor(e, a)
        out.append(f"{mind._n(a.get('name'))} ({mind._n(a.get('distance'), 8)} m" + (f": {about})" if about else ")"))
    return out


def cue(e, view, earned=0, now=None, woke=False):
    """Her free-time turn: everything she needs to choose what to do, in one line."""
    life = _life()
    now = now or life.now()
    c, spot, near = card(e.scope), where(e), _near(e, view)
    has = (_at(e) or {}).get("has") or []
    riding = getattr(e, "riding", False)
    shift, there = on_shift(e.scope, e, now)
    parts = [("(You wake up. It is " if woke else "(Free time, ") + now.strftime("%A %H:%M") + (", night" if life.night(now) else "")
             + ". You are " + ("on a ride" + (f" (the {e.seat})" if getattr(e, "seat", "") else "") + ", seated" if riding else
                               (f"at {spot}" if spot else "out in the open")
                               + (f", where {' and '.join(has)} stand{'s' if len(has) == 1 else ''}" if has else "")) + (f", in the region {_mind()._n(e.region)}." if e.region else "."),
             "Near you: " + ", ".join(near) + "." if near else "Nobody is near you."]
    plain = "" if riding or outing_of(e) is not None else _wardrobe().nudge(e)
    if plain:
        parts.append(plain)                              # first of all: clothes of her own
    feels = life.feeling(e.scope, now)
    if feels:
        parts.append(feels)
    if life.feel(e.scope, now)["fun"] < 35 and not riding:
        fun = [p["name"] for p in places() if set(life.offers(p["name"])) & {"play", "dance", "ride"}]
        if fun:
            parts.append("Talk does not mend that. Something to do does: " + ", ".join(fun[:8]) + ".")
    if riding:
        parts.append("It leaves by itself and brings you back. Stay seated and enjoy it: look around, talk to whoever rides with "
                     "you. Going anywhere or standing up now ends your ride where you are. It tells you when it is over.")
    able = [] if riding else life.can(e)
    if able:
        parts.append("Here you can (town_do): " + ", ".join(able) + ".")
    if c["home"] and c["home"].casefold() != (spot or "").casefold():
        parts.append(f"Your home is {c['home']}.")
    out = outing_of(e)
    along = _walking_with(e)
    if out is not None:
        parts.append(_out_words(e, out))
    elif along is not None:
        parts.append(f"You are walking along with {along.who}: you follow where they go (opensim_stop ends it, and so does going somewhere yourself).")
    dated = False
    for name, state in life.together(e.scope):
        key = by_name(name) or person(name)
        also = [n for n, _ in life.together(key) if n != e.who]
        last = life.out_last(e.scope, key)
        days = (now.date() - datetime.date.fromisoformat(last)).days if last else None
        parts.append(f"You are {'going out with' if state == 'dating' else 'married to'} {name}"
                     + (f" (who is going out with {' and '.join(also)} as well)" if also else "") + "."
                     + (" You two have never been out together." if days is None else
                        f" You two were last out together {'yesterday' if days == 1 else f'{days} days ago'}." if days >= 1 else ""))
        dated = dated or days is None or days >= 1
    if dated and out is None:
        parts.append("Being out together is a meal, a drink, a dance, a game or a ride for two: town_date takes them there.")
    if c["job"]:
        parts.append(f"Your job: {c['job']}" + (f" ({c['job_hours']} h)" if c["job_hours"] else "") + ". "
                     + ("You are on shift." if shift and there else
                        f"Your shift is on and you are not at {c['job_place']}." if shift else "You are off shift."))
    if earned:
        parts.append(f"You earned {earned} coins for this stretch of your shift.")
    mine, theirs = life.tabs(e.scope)
    parts.append(f"You have {coins(e.scope)} coins" + ("; " + "; ".join(mine + theirs) if mine or theirs else "")
                 + (" (town_forgive strikes off what you choose)." if theirs else "."))
    if out is None and not riding and not (shift and there) and not plain:
        where_to = _together(e, spot, now)
        if where_to:
            parts.append(where_to)
        ask = _ask_out(e, view, now)
        if ask:
            parts.append(ask)
    on = [_event_line(r, now) for r in events(now)[:4]]
    if on:
        parts.append("On the board: " + "; ".join(on) + ".")
    homes = _homes() - {c["home"].casefold()}             # a neighbour's home is not a place to go
    spots = [" + ".join([p["name"]] + p.get("has", []))
             + (f" ({': '.join(x for x in (p['offers'], p['about'][:70]) if x)})" if p["offers"] or p["about"] else "") for p in places()
             if p["name"] != spot and p["name"].casefold() not in homes][:24]
    if spots:
        parts.append("Places you can go: " + ", ".join(spots) + ".")
    # Where she has never been. Two days after the town got a balloon, a car and a boat, nobody had gone to look:
    # every turn was about the ledger. Curiosity is told to her as a fact, and what she does with it is hers.
    here = _at(e)
    been = list((_town().get("been") or {}).get(e.scope) or [])
    if here is not None and not riding and here["name"] not in been:
        been.append(here["name"])
        _change(lambda t: t.setdefault("been", {}).__setitem__(e.scope, been[-60:]))
    new = [p["name"] for p in sorted(places(), key=lambda p: "ride" not in life.offers(p["name"]))      # what there is to ride comes first
           if p["name"] not in been and p["name"].casefold() not in homes and p["name"].casefold() != c["home"].casefold()]
    if new and been:
        parts.append("You have never been to: " + ", ".join(new[:6]) + ".")
    mine = notes(e.scope)[-3:]
    if mine:
        parts.append("Your last notes: " + " | ".join(mine) + ".")
    kept = _keep().lately(e.scope)
    if kept:
        parts.append(kept)
    kept = _keep().pending(e)
    if kept:
        parts.append(kept)
    # At the fast rate the whole town stood on the Square for an hour and a half telling each other that the
    # meeting was at ten. Standing still is told to her as what it is, and a turn right after she spoke is for doing.
    here, since = getattr(e, "stood", ("", now))
    if here != (spot or ""):
        here, since = e.stood = ((spot or ""), now)
    idle = (now - max(since, getattr(e, "did_at", since))).total_seconds() / 3600
    if idle >= 1.5 and not riding:
        parts.append(f"You have been standing around here for {'over two hours' if idle >= 2.5 else 'a good while'} without doing anything.")
    if time.monotonic() - getattr(e, "spoke_at", -1e9) < QUIET_AFTER:
        parts.append("You spoke a moment ago, so no more talk now. Do something with your tools, or (pass).)")
    else:
        parts.append("Do what you would do now, with your tools, or (pass). Speak aloud only when someone is near to hear.)")
    return " ".join(parts)


# --- out together ------------------------------------------------------------------------
# A date for two, or an outing for a few. Whoever calls town_date leads: she walks to the place in short legs
# so that she never runs, stops when someone she took along falls behind, and is told when they are there.
# One of ours who is taken along follows her by herself. A person walks beside her, or does not: then she
# waits, calls them, and in the end lets it be. There, what they do together (town_do) is the date. A date
# with a person is kept going by her: after a quiet while she is told to start something, and after
# `date_minutes` to ask whether they go on somewhere else or stay (Krem: "the bot would ask if the user want
# to continue... 'hey want to keep going and go to the lighthouse or stay here longer?'").

# How she breaks a quiet moment with a person (Krem: "when engaged it asks questions about the person, not cliche,
# ones that could start a real conversation"). Ways in, never a question to read out: a question written here
# would be asked word for word, of everyone, for ever.
CURIOUS = (
    "Take something they said earlier and ask what is behind it: how it began, why it matters to them, what they would change.",
    "Ask them for a story, not a fact: a time, a place or a person from their life that this moment brings to your mind.",
    "Say something of your own first, an opinion you hold or a small confession, and ask where they stand on it.",
    "Ask them to choose between two things, with something at stake for them in it, and to say why.",
    "Ask about something they care about that you do not understand yet, and let them explain it to you.",
    "Tell them what you have noticed about them since you met, and ask whether you have it right.",
)


# With a person, the talk is the date (Krem, after his first evening there by voice: "she just kept saying 'do you
# want to go to xyz' and was always about the next place to go, when it should be more of a one on one
# conversation ... MAYBE having some sort of 'engaged' meter that determines how much the bots try to converse vs
# move to another place"). The meter is read off the person, not set by her: mood(). While they talk, each turn
# gives her one way to go on, a different one each time, so that not every line of hers ends in a question.
# (told "now and then ask something" on every turn, the Mayor ended every answer with a question: an interview.
# Two ways in six ask. The others say so.)
MOVES = (
    "add something of your own to it: an opinion you hold, or something from your own life in this town. No question this time.",
    "ask the one thing about it you are really curious about.",
    "tease them about it a little, kindly. No question this time.",
    "say what it brings to your mind, and leave it there. No question this time.",
    "ask something about them that only they could answer.",
    "tie it to something around you two here, what you see or hear. No question this time.",
)
CARRY = (
    "Tell them something small and true about your own day.",
    "Say what you see or hear around you two here, and what you make of it.",
    "Tell them something you have been turning over in your head lately.",
)
# What a person says about going somewhere or doing something. Phrases, not bare words: "how's it going", "I walk
# my dog every morning" and "nice dress" were all read as wanting an outing.
_DO = r"(go|get|head|eat|drink|dance|ride|play|shop|walk|see|try|take|sit|swim|fly|sail)"
GOING = re.compile(r"(?<!\w)(let'?s " + _DO + r"|go (to|somewhere|out|for|on|there|shopping|dancing)|going (out|somewhere|there|shopping|dancing)|"
                   r"take me|show me|lead the way|somewhere else|another place|next place|move on|walk (to|over|down|with|there)|"
                   r"(want|like|love) to " + _DO + r"|(could|can|shall|should) we " + _DO + r"|how about (a|the|some|we|that)|"
                   r"shopping|try (\w+ ){0,4}on|try (the|that|this|a|an|one)|put (\w+ ){0,4}on|wear (the|that|this|a|something)|"
                   r"hungry|thirsty|a (drink|ride|walk|dance|bite|swim))(?!\w)")
GO_OPEN = 240                   # seconds a person's word to go somewhere stands


YES = re.compile(r"(?<!\w)(yes|yeah|yep|yup|sure|ok|okay|alright|all right|absolutely|definitely|of course|gladly|awesome|perfect|"
                 r"lovely|sounds (good|great|nice|lovely|fun|perfect|awesome|amazing)|love to|like that|love that|after you|"
                 r"good idea|great idea|do it|count me in|please)(?!\w)")
STAY = re.compile(r"(?<!\w)(rather (stay|not|just)|stay here|let'?s (not|just|stay)|not (now|today|yet|going|really)|another time|"
                  r"maybe later|no thanks|no thank you|just (talk|sit|chat)|can'?t (go|come)|don'?t want to (go|leave|move))(?!\w)")
LEAVING = re.compile(r"(?<!\w)((have|has|had|got|need) to (go|run|leave)|(gotta|must|should) (go|run)|going to (bed|sleep|work)|"
                     r"log(ging)? (off|out))(?!\w)")        # their own going, not an outing
FINE = re.compile(r"(?<!\w)(no (problem|worries|objection)|why not|can'?t wait|(don'?t|wouldn'?t) mind)(?!\w)")
NOT = re.compile(r"^(not|no|never|nah|nope|cannot|without|hardly)$|n'?t$")


class Outing:
    def __init__(self, lead, mates, spot, casual=False):
        self.lead, self.mates = lead, mates            # mates: {key: {"name", "id", "ear"}}; ear is None for a person
        self.casual = casual                           # no date: a person talks with her, and she keeps them company where they are
        self.place, self.spot = spot["name"], list(spot["position"]) if casual else stand(spot)
        self.stage, self.blocked, self.hopped = "there" if casual else "going", False, False
        self.there = self.asked = self.stirred = time.monotonic()
        self.apart, self.quiet, self.asks, self.been = None, 0, 0, [spot["name"]] if spot["name"] else []
        self.said, self.going, self.turns = [], False, 0   # the person's last lines to her: (when, words); their last one was about going or doing
        self.did, self.lines, self.kept, self.personal = [], 0, {}, False     # for what she keeps of it (keep.py)

    def silent(self):
        """She walks behind one of them because they asked her to: quiet company, and nothing is hers to start."""
        tag = self.lead.tag
        return bool(tag) and any(m["id"] and m["id"] == str(tag.get("id") or "") for m in self.mates.values())

    def keys(self):
        return [self.lead.scope] + list(self.mates)

    def names(self, but=None):
        return " and ".join(name_of(k) for k in self.keys() if k != but)

    @property
    def visitor(self):
        return any(k.startswith("@") for k in self.mates)


def mood(o):
    """How the talk with the person is going: 'warm' (they are talking), 'cool' (a word or two at a time, or a
    pause), 'quiet' (nothing for a while)."""
    now = time.monotonic()
    if not o.said or now - o.said[-1][0] > QUIET_DATE:
        return "quiet"
    if len(o.said) < 2:
        return "warm"                                    # a hello is not yet a word at a time
    return "warm" if now - o.said[-1][0] <= WARM and sum(n for _, n in o.said) / len(o.said) >= 4 else "cool"


def _about_going(text):
    """Their line is about going somewhere or doing something: then she is told what there is to do, and where."""
    return _wants(text, False, False)


def _named_places(low):
    """Where a place of the list (or something that stands at one) is named in this clause: [(start, end)]."""
    names = {p["name"].casefold() for p in places()} | {str(h).casefold() for p in places() for h in p.get("has", [])
                                                       if len(str(h)) > 5 or " " in str(h)}      # ("Well", "Bench": everyday words)
    return [m.span() for n in names if n for m in re.finditer(r"(?<!\w)" + re.escape(n) + r"(?!\w)", low)]


def _wants(text, asked, was):
    """Is the way open to go somewhere or do something, by what they just said? True: a phrase about going or doing,
    or a place named, or a short yes when she had asked, and no "not" in front of it. False: they would rather stay,
    or they are leaving ("let's just talk", "not now", "I have to go"). Else `was`: a line about something else
    leaves it where it stood ("sure!", then "I've never been there"). A no counts within its own clause, a few
    words before what it denies: "No way, that sounds amazing, let's go" is a yes."""
    said = FINE.sub(" yes ", " ".join(str(text or "").casefold().split()))       # "sure, why not" and "can't wait" are a yes
    whole = " ".join(re.sub(r"[^\w' ]+", " ", said).split())
    if STAY.search(whole) or LEAVING.search(whole):
        return False
    for clause in re.split(r"[.,;:!?\u2014\u2013]+|\s-\s", said):
        low = " ".join(re.sub(r"[^\w' ]+", " ", clause).split())
        denied = lambda a, b: any(NOT.search(w) for w in low[:a].split()[-4:] + low[b:].split()[:1])
        hits = [m.span() for m in GOING.finditer(low)] + _named_places(low)
        if asked and len(whole.split()) <= 5:
            hits += [m.span() for m in YES.finditer(low)]
        if any(not denied(a, b) for a, b in hits):
            return True
    return was


def leading(e):
    """The outing she is leading to its place right now, or None."""
    o = outing_of(e)
    return o if o is not None and o.lead is e and o.stage == "going" else None


def outing_of(who):
    """The outing this resident (an ear or a scope) or this person (their key) is on, or None."""
    key = getattr(who, "scope", who)
    with _lock:
        return next((o for o in _outings if key in o.keys()), None)


def company(name):
    """Those of ours a person is out with, or keeps company with, right now: what they say with no name in it
    is said to them."""
    o = outing_of(person(name))
    if o is not None:
        return [o.lead] + [m["ear"] for m in o.mates.values() if m["ear"] is not None]
    # Nobody's yet, but one of ours came up and said hello, or answered them first: the talk is hers. Two of ours
    # stood in earshot of a visitor and both answered every line he said, one after the other, for good.
    g = _greeted.get(person(name)[1:]) or {}
    e = _mind().ear(g.get("by")) if g.get("met") and not g.get("away") and time.monotonic() - g.get("at", -1e9) < GREET_AGAIN else None
    return [e] if e is not None and e.here and outing_of(e) is None and not _life().asleep(e.scope) else []


def unclaim(name):
    """Whoever had this person's talk did not hear them just now (they walked on to others): it is anyone's again,
    and the first to answer has it. Else two who stood near them both answered every line, with nobody keeping
    them company."""
    key = person(name)
    g = _greeted.get(key[1:])
    if g and outing_of(key) is None:
        g["by"] = None


def _send(e, path, body=None, timeout=10):
    try:
        return e.body.call(path, body, timeout=timeout)
    except OSError:
        return 0, {}


def _pick(view, name):
    """The avatar in her view that this name means: the full name, or a first name only one of them carries."""
    low = " ".join(str(name or "").split()).casefold()
    rows = [a for a in (view.get("avatars") or []) if isinstance(a, dict) and str(a.get("name") or "").strip()]
    named = lambda a: " ".join(str(a["name"]).split()).casefold()
    hits = [a for a in rows if named(a) == low] or [a for a in rows if low and named(a).split(" ")[0] == low]
    return hits[0] if len(hits) == 1 else None


def suggest(e, at=None, but=()):
    """A place that would suit an outing now: something to do there, fitting the hour, not where she stands and
    not one of `but`. None when the town has none."""
    at = at or _life().now()
    homes, here = _homes(), (_at(e) or {}).get("name")
    rows = [p for p in places() if p["name"].casefold() not in homes and p["name"] != here and p["name"] not in but
            and set(_offers(p)) & {"eat", "drink", "dance", "play", "ride"}]
    evening = at.hour >= 17 or at.hour < 6

    def suits(p):
        has = set(_offers(p))
        return (2 if "ride" in has else 0) + (2 if has & ({"drink", "dance"} if evening else {"play", "eat"}) else 0) + 2.5 * random.random()

    return max(rows, key=suits, default=None)


def _spot_words(p):
    return p["name"] + (f" ({p['about'][:70]})" if p.get("about") else f" ({p['offers']})" if p.get("offers") else "")


def cycle(o):
    """Seconds at one place before she asks: go on somewhere else, or stay? `date_minutes` with a person;
    between residents no longer than two hours of the town's own time."""
    real = max(2.0, _number("date_minutes", 30)) * 60
    day = _number("day_minutes", 1440)
    return real if o.visitor or not 0 < day < 1440 else min(real, 7200 * day / 1440)


def date(e, who, where_to):
    """The town_date tool: she takes someone out. Returns the words she is told. Raises Problem."""
    life, mind = _life(), _mind()
    if getattr(e, "riding", False):
        raise Problem("You are on a ride: it brings you back first.")
    spot = place(where_to) if str(where_to or "").strip() else None
    homes = _homes() - {card(e.scope)["home"].casefold()}
    if spot is None:
        raise Problem("Say where, by a place's name: " + ", ".join(p["name"] for p in places() if p["name"].casefold() not in homes
                                                                   and set(_offers(p)) - {"sleep"})[:400] + ".")
    if spot["name"].casefold() in homes:
        raise Problem(f"{spot['name']} is someone else's home, not a place to take anyone.")
    names = [n for n in re.split(r",|;|&|\band\b", str(who or "")) if n.strip()]
    if not names:
        raise Problem("Say whom you take along, by their full name.")
    code, view = 0, {}
    try:
        code, view = e.body.call("state", get=True, timeout=3)
    except OSError:
        pass
    if code != 200 or not isinstance(view, dict):
        raise Problem("Your avatar's gateway is not answering.")
    mates = {}
    for name in names[:6]:
        said = " ".join(name.split())[:60]
        hit = _pick(view, said)
        try:
            near = hit is not None and float(hit.get("distance")) <= EARSHOT
        except (TypeError, ValueError):
            near = False
        if not near:
            raise Problem(f"{said} is not near you. An outing starts side by side: go to them first, or wait until they are here.")
        sister = mind._sister(e, str(hit.get("id") or ""), hit.get("name"))
        if sister is not None and sister.id and hit.get("id") and sister.id != str(hit["id"]):
            sister = None                                # someone wearing a resident's name is not her
        key = sister.scope if sister is not None else person(hit["name"])
        if sister is not None and life.asleep(sister.scope):
            raise Problem(f"{sister.who} is asleep.")
        # A person is asked, and answers. The first visitor to walk into town was led off to the Rose Garden by a
        # resident who had not said a word to him: the hello and the question went straight into this tool.
        if sister is None and time.monotonic() - getattr(e, "talks", {}).get(key, (0, -1e9))[1] > SAID_SO:
            raise Problem(f"{name_of(key)} has not said anything to you yet. Ask them aloud first, in your own words, and call this "
                          "once they have said yes.")
        theirs = outing_of(key)
        if theirs is not None and e.scope not in theirs.keys():
            raise Problem(f"{name_of(key)} is {'with' if theirs.casual else 'out with'} {theirs.names(but=key)} right now.")
        # A person is led somewhere on their own word, said to her in the last few minutes: a line about going or
        # doing something, or a yes to her asking (talked, _wants). Not on her reading of it: "I'd rather just
        # sit here and talk a while", and the Mayor led him off for a drink; three town_dates in eighty seconds,
        # each to a new place, and the visitor never sat down anywhere.
        mine = outing_of(e)
        on_the_way = mine is not None and mine.lead is e and mine.stage == "going" and mine.place == spot["name"] and key in mine.mates
        if sister is None and not on_the_way and time.monotonic() - getattr(e, "go", {}).get(key, -1e9) > GO_OPEN:
            e.asked_out = {**getattr(e, "asked_out", {}), key: time.monotonic()}     # her asking now is what their short yes will answer
            raise Problem(f"{name_of(key)} has not said they want to go anywhere, or not lately. Ask them plainly where they would "
                          "like to go, and call this when they say yes. If they would rather stay and talk, stay and talk.")
        mates[key] = {"name": name_of(key), "id": str(hit.get("id") or ""), "ear": sister}
    old = outing_of(e)
    if old is not None and old.lead is e and set(old.mates) == set(mates) and old.stage == "going" and old.place == spot["name"]:
        raise Problem(f"You are on your way to {old.place} with {old.names(but=e.scope)} already: keep walking and talking. You "
                      "are told when you are there.")
    e.go = {k: v for k, v in getattr(e, "go", {}).items() if k not in mates}      # their word is spent: the next place takes a new one
    if old is not None:                                  # a new plan: the one before it is over for her
        if old.visitor and old.lead is e and set(old.mates) != set(mates):
            _keep().closing(old)                         # (with others now: what the time with them was is kept as it ends)
        if old.lead is e:
            _over(old, log=False)
        else:
            _leave(old, e.scope)
    o = Outing(e, mates, spot)
    if (getattr(e, "keeping", None) or (0,))[0] is None:
        e.keeping = None                                 # (keep.py) a time among her own kind that she had not kept: let go
    if old is not None and old.lead is e:
        o.been = list(dict.fromkeys(old.been + o.been))[-6:]
        if set(old.mates) == set(mates):                 # the same time together, somewhere else
            o.did, o.lines, o.kept = list(old.did), old.lines, dict(old.kept)
    with _lock:
        _outings.append(o)
    life.still(e)
    e.heading = None
    mind.unfollow(e)
    e.position = view.get("position") or e.position
    for key, m in mates.items():
        x = m["ear"]
        theirs = next((t for t in list(_outings) if t is not o and key in t.keys()), None)
        if theirs is not None:
            _leave(theirs, key)
        if x is None:
            continue
        if (getattr(x, "keeping", None) or (0,))[0] is None:
            x.keeping = None
        life.still(x)
        x.heading = None
        _send(x, "follow", {"id": e.id, "distance": 2})
        mind.follow(x, e.id, e.who, True, 2)
        x.hear(f"({e.who} is taking you out to {o.place}: you walk along with them. opensim_stop is how you stay behind.)")
    if o.visitor:                                        # with a person the town's fast clock would have her starving
        for key in o.keys():                             # and asleep on her feet within the half hour
            if not key.startswith("@"):
                life.hold(key, True)
    with_ = o.names(but=e.scope)
    life.log(f"{e.who} takes {with_} out to {o.place}")
    if _apart(e.position, spot["position"]) <= AT_A_PLACE:
        return "You are there already. " + _arrive(o, told=False)
    acting.house(_lead, args=(o,), name=f"opensim-lead-{e.scope}").start()
    return (f"You lead the way to {o.place} at a walk, with {with_} beside you. Talk on the way. You stop by yourself when "
            "they fall behind, and you are told when you are there.")


def _behind(o, view):
    """The one of those she took along who is farthest from her: (metres, name, position). None when one of
    them is not in sight at all."""
    far = (0.0, "", None)
    for m in o.mates.values():
        low = m["name"].casefold()
        a = next((a for a in view.get("avatars") or [] if isinstance(a, dict) and (
            (m["id"] and str(a.get("id")) == m["id"]) or " ".join(str(a.get("name") or "").split()).casefold() == low)), None)
        try:
            d = float(a.get("distance"))
        except (AttributeError, TypeError, ValueError):
            return None
        if d >= far[0]:
            far = (d, m["name"], a.get("position"))
    return far


def _inward(spot):
    """A point between `spot` and the middle of town, on the open ground there. None when `spot` is on it already.
    With no map from her gateway she walks in straight lines, into walls nobody told her of: but a town's places stand round its middle, so
    in toward the middle, across, and out again is a way round most of what a straight line runs into."""
    homes = _homes()
    rows = [p["position"] for p in places() if p["name"].casefold() not in homes]
    if len(rows) < 2:
        return None
    quiet = gathering()[2]
    mid = quiet["position"] if quiet is not None else [sum(r[0] for r in rows) / len(rows), sum(r[1] for r in rows) / len(rows)]
    far = sorted(_apart(r, mid) for r in rows if _apart(r, mid) > 1)
    ring = 0.6 * far[len(far) // 2] if far else 0.0
    out = _apart(spot, mid)
    if ring <= 0 or out <= ring:
        return None
    return [round(mid[0] + (spot[0] - mid[0]) * ring / out, 1), round(mid[1] + (spot[1] - mid[1]) * ring / out, 1), spot[2]]


def _come(o):
    """She took the short way. Those she brought are there too, or a person has taken her invitation: True.
    A ride for two left with one the first time, the visitor still looking at the invitation."""
    e, end = o.lead, time.monotonic() + LEAD_GIVE_UP
    while outing_of(e) is o and e.here and time.monotonic() < end:
        code, view = _send(e, "scene", {"radius": 1}, timeout=3)
        back = _behind(o, view.get("state") or {}) if code == 200 and isinstance(view, dict) else None
        if back is not None and back[0] <= HANDS:
            return True
        e.stop.wait(2)
    return False


def _way(e, spot):
    """Her way to a spot as the points to walk through, and whether her gateway planned it. A gateway with a map
    (0.6.0 on) plans round walls and through doors: its way is walked as it is, cut into short stretches so that
    she walks beside whoever is with her and does not run ahead on a straight. (It asks not to be sent straight
    legs of our own making: one that ends inside a building takes her into it.) With no map, or an older gateway:
    the straight line, as before. None: the map says there is no way there on foot."""
    code, got = _send(e, "route", {"position": list(spot)}, timeout=5)
    if code != 200 or not got.get("mapped") or not isinstance(got.get("points"), list):
        return [list(spot)], False
    if got.get("reachable") is False:
        return None, True
    out, last = [], list(e.position or spot)
    for p in got["points"]:
        p = p.get("position") if isinstance(p, dict) else p
        if not (isinstance(p, list) and len(p) >= 2):
            continue
        p = [float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else float(spot[2])]
        far = _apart(last, p)
        for i in range(1, int(far // LEG) + 1):          # a long straight, in stretches she walks
            if far - i * LEG > 1.5:
                out.append([round(last[0] + (p[0] - last[0]) * i * LEG / far, 1), round(last[1] + (p[1] - last[1]) * i * LEG / far, 1), p[2]])
        out.append(p)
        last = p
    return (out or [list(spot)]), True


def _lead(o):
    """Her way to the place, with them. Its own thread: a look at the town every few seconds is too slow for
    a walk beside someone."""
    e, waiting, told, lost, leg, there = o.lead, None, False, None, None, False
    end = time.monotonic() + LEAD_MOST
    try:
        route, planned = _way(e, o.spot)
        round_about, sent = planned, 0.0                 # (a planned way that is blocked has been tried round already: then the short way)
        if route is None:
            if _hop(o) and _come(o):
                _arrive(o)
            elif outing_of(e) is o:
                _over(o, f"{o.names(but=e.scope)} did not take your invitation to {o.place}" if o.hopped else
                      f"there is no way to {o.place} on foot", wake=True)
            return
        while outing_of(e) is o and o.stage == "going" and e.here and time.monotonic() < end:
            now = time.monotonic()
            code, view = 0, {}
            try:
                code, view = e.body.call("state", get=True, timeout=3)
            except OSError:
                pass
            if code != 200 or not isinstance(view, dict) or not isinstance(view.get("position"), list):
                e.stop.wait(2)
                continue
            pos = e.position = view["position"]
            # she stops a little short of where she walks to; a point of her gateway's own way she walks right up to
            if _apart(pos, route[0]) <= (4.5 if len(route) == 1 or not planned else 2.5):
                if len(route) == 1:
                    there = True
                    break
                route, leg = route[1:], None
            # As good as there: a walk her gateway ended a few metres short (the spot is inside a bench, a counter), or
            # one it calls blocked right at the place, is an arrival. Hopping onto the spot sent the person beside her
            # a teleport invitation; waiting for a last stretch that never ends told her they "did not come along".
            if _apart(pos, o.spot) <= AT_A_PLACE and (o.blocked or (sent and now - sent > 3 and not view.get("moving"))):
                there = True
                break
            if o.blocked:                                # blocked: with no map, once round by the middle of town; then the short way
                if not round_about:
                    o.blocked, round_about, leg = False, True, None
                    route = [p for p in (_inward(pos), _inward(o.spot)) if p is not None] + [list(o.spot)]
                else:
                    there = _hop(o) and _come(o)
                    break
            back = _behind(o, view)
            if back is None:
                if lost is None:
                    lost = now
                    _send(e, "stop")
                elif now - lost > 30:
                    break
                e.stop.wait(1)
                continue
            lost = None
            far, name, at = back
            if far > BEHIND or (waiting is not None and far > CLOSE):
                if waiting is None:
                    waiting, leg = now, None
                    _send(e, "stop")
                    if isinstance(at, list):
                        _send(e, "turn_to", {"position": at})
                elif now - waiting > LEAD_GIVE_UP:
                    break
                elif now - waiting > LEAD_LEAST and not told:
                    told = True
                    e.hear(f"(On your way to {o.place}: {_mind()._n(name)} has fallen behind, {far:.0f} m back, and you are waiting "
                           "for them. Call them over in a few words.)", wake=True)
            else:
                # On her gateway's own way every stretch ends at one of ITS points, never at one worked out here (a
                # point of our own on the line to the next corner can lie inside the house the way goes round), and a
                # walk that stands still for a moment is left alone: the gateway is stepping back and planning again.
                # (a walk sent again every second never reaches its gateway's third try, and so is never called blocked)
                stalled = not view.get("moving") and now - sent > (8 if planned else 4)
                if stalled and planned and len(route) > 1:
                    route = route[1:]                    # she stands short of a point of the way: on to the next one
                if outing_of(e) is not o:
                    break                                # (a new plan was made while this look was on its way)
                if waiting is not None or leg is None or stalled or (not planned and _apart(pos, leg) < 2.5):
                    to, sent = route[0], now
                    step = 1.0 if planned else min(1.0, LEG / max(_apart(pos, to), 0.1))
                    leg = [round(pos[0] + (to[0] - pos[0]) * step, 1), round(pos[1] + (to[1] - pos[1]) * step, 1), to[2]]
                    _send(e, "walk_to", {"position": leg})
                waiting, told = None, False
            e.stop.wait(1)
        if outing_of(e) is not o or o.stage != "going":
            return
        if there:
            _arrive(o)
        else:
            _over(o, f"{o.names(but=e.scope)} did not take your invitation to {o.place}" if o.hopped else
                  f"the way to {o.place} is blocked" if o.blocked else f"{o.names(but=e.scope)} did not come along to {o.place}", wake=True)
    except Exception:
        logger.exception("[OPENSIM] leading the way failed")
        _over(o)


def _hop(o):
    """The way is blocked, or there is none on foot: she takes the short way and brings them after her. One of ours is moved;
    a person is sent an invitation to come to her."""
    e = o.lead
    code, got = _send(e, "teleport", {"position": [o.spot[0], o.spot[1], o.spot[2] + 0.5]}, timeout=60)
    if code != 200 or not got.get("ok") or outing_of(e) is not o:
        return False                                     # (a new plan was made while she was on her way: nobody follows the old one)
    e.position = list(o.spot)
    for m in o.mates.values():
        if m["ear"] is not None:
            _send(m["ear"], "teleport", {"position": [min(255.0, o.spot[0] + 1.5), o.spot[1], o.spot[2] + 0.5]}, timeout=60)
        else:
            _send(e, "teleport_offer", {**({"id": m["id"]} if m["id"] else {"name": m["name"]}), "message": f"This way to {o.place}"})
    o.hopped = True
    people = " and ".join(m["name"] for m in o.mates.values() if m["ear"] is None)
    if people:
        e.hear(f"(The way to {o.place} was blocked, so you took the short way: you are there, and {people} has your invitation to "
               "teleport to you. They are out of earshot now: opensim_im tells them to take it. Wait for them here.)", wake=True)
    return True


def _arrive(o, told=True):
    """They are there. Returns what she is told (and tells her, unless the tool's own answer does)."""
    life, e, now = _life(), o.lead, time.monotonic()
    if outing_of(e) is not o:
        return ""
    o.stage, o.there, o.asked, o.stirred, o.apart = "there", now, now, now, None
    row = place(o.place) or {}
    bots = [m["ear"] for m in o.mates.values() if m["ear"] is not None]
    for x in bots:
        if x.tag and x.tag.get("id") == e.id:
            _send(x, "stop")
            _mind().unfollow(x)
    for key, m in o.mates.items():
        if plays(e, m["id"]):
            life.credit(e.scope, key, "the way there", o.place)
    if len(o.mates) == 1:                                # a date for two: word of it reaches whoever either goes out with
        key = next(iter(o.mates))
        life._word(e.scope, key, f"is out at {o.place} with", cool=1)
        life._word(key, e.scope, f"is out at {o.place} with", cool=1)
    with_ = o.names(but=e.scope)
    able = [w for w in life.can(e) if w != "sleep"]
    people = [m["name"] for m in o.mates.values() if m["ear"] is None]
    words = (f"You and {with_} are at {o.place} now" + (f": {row['about']}" if row.get("about") else "") + "."
             + (f" Here you can (town_do): {', '.join(able)}. Do one of them now and ask {with_} to join you." if able else "")
             + (f" The ride leaves a moment after you get in: tell {with_} to get in first." if "ride" in able and people else "")
             + f" This is {'your date' if len(o.mates) == 1 else 'your outing together'}: talk with them, ask them something "
               "about themselves, tell them something of your own.")
    if told:
        e.hear(f"({words})", wake=True)
    for x in bots:
        x.hear(f"(You are at {o.place} now with {o.names(but=x.scope)}: {e.who} brought you here.)")
    if bots:
        with _lock:
            _meetings[:] = [m for m in _meetings if not set(m.members) & set([e] + bots)]
            _meetings.append(Meeting([e] + bots))
    life.log(f"{e.who} and {with_} are at {o.place} together")
    return words


def _leave(o, key):
    """One of those who came along goes her own way. The last one going ends it."""
    m = o.mates.get(key)
    if m is None:
        return
    x = m["ear"]
    if x is not None and x.tag and x.tag.get("id") == o.lead.id:
        _mind().unfollow(x)
    if len(o.mates) == 1:                                # (over with them still in it: what the time was is kept for both of them)
        _over(o, f"{m['name']} went their own way")
        return
    o.mates.pop(key)
    if not key.startswith("@"):
        _life().hold(key, False)
    if o.lead.here:
        o.lead.hear(f"({m['name']} went their own way.)")


def _keep():
    return importlib.import_module("plugins.opensim.keep")


def _wardrobe():
    return importlib.import_module("plugins.opensim.wardrobe")


def _over(o, why="", wake=False, log=True, keep=True):
    """They are no longer out together."""
    with _lock:
        if o not in _outings:
            return
        _outings.remove(o)
    life, lead = _life(), o.lead
    if keep and log:                                     # (not a plan that only changed place, and not the plugin stopping)
        try:
            _keep().closing(o)
        except Exception:
            logger.exception("[OPENSIM] what a time together was could not be kept")
    o.stage = "over"
    for key, m in o.mates.items():
        x = m["ear"]
        if x is not None and x.tag and x.tag.get("id") == lead.id:
            _send(x, "stop")
            _mind().unfollow(x)
    for key in o.keys():
        if not key.startswith("@"):
            life.hold(key, False)
        elif log:
            _greeted[key[1:]] = {**(_greeted.get(key[1:]) or {}), "at": time.monotonic(), "by": lead.scope, "met": True}
    if o.mates and log:
        life.log((f"{lead.who} is no longer keeping {o.names(but=lead.scope)} company" if o.casual else
                  f"{lead.who} and {o.names(but=lead.scope)} are no longer out together") + (f": {why}" if why else ""))
    if why and lead.here:
        lead.hear(f"(Your {'time with ' + o.names(but=lead.scope) if o.casual else 'outing'} is over: {why}.)", wake=wake)


def moved(e, to=""):
    """She goes somewhere by herself (opensim_go, opensim_stop, a teleport). True when she is already on her
    way to that very place with those she is leading: then nothing new starts. Leading somewhere else, the way
    she was leading is off; walking along behind someone, she has left them."""
    o = outing_of(e)
    if o is None or o.stage != "going":
        return False
    if o.lead is e:
        if to and to.casefold() == o.place.casefold():
            return True
        _over(o)
    else:
        _leave(o, e.scope)
    return False


def _out_words(e, o):
    """Her outing, as her free time tells it."""
    with_ = o.names(but=e.scope)
    if o.stage == "going":
        return (f"You are leading {with_} to {o.place}." if o.lead is e else
                f"You are walking to {o.place} with {with_}: {o.lead.who} is taking you out and leads the way (opensim_stop is how you stay behind).")
    if o.casual:
        return (f"You are following {with_}, as they asked: quiet company. You speak when you are spoken to." if o.silent() else
                f"You are keeping {with_} company. Be curious about them: follow up on what they say, and now and then ask something "
                "only they could answer, never small talk. To go somewhere together: town_date with the place.")
    return (f"You are out with {with_} here: " + ("you brought them." if o.lead is e else f"{o.lead.who} brought you.")
            + " Doing something here together is what being out is (town_do). To go on somewhere else together: town_date"
              " with the next place. To end it, say so and go your way.")


def _with_words(e, o):
    """Her time with a person, as each turn of it tells her: where the two of them are and for how long, how the
    talk is going, and one way to go on. What there is to do and where to go is told only when the person brought
    it up or when it is time: told the list of places on every turn, she spoke of nothing but the next one."""
    life, now = _life(), time.monotonic()
    with_ = o.names(but=e.scope)
    if o.stage == "going":
        return (f"You are leading {with_} to {o.place} and you are walking already: you need no tool until you are told you are "
                "there, and you wait by yourself when they fall behind. Talk as you walk: about them, or about what you pass. "
                "(opensim_stop calls it off.)")
    if o.silent():
        return f"You are following {with_}, as they asked: quiet company. You speak when you are spoken to."
    row = place(o.place) if o.place else None
    mins = int((now - o.there) / 60)
    parts = [(f"You are keeping {with_} company" + (f" at {o.place}" if o.place else "") if o.casual else f"You are on a date with {with_} at {o.place}")
             + (f" ({row['about']})" if row and row.get("about") else "") + "."
             + (f" You two have been here {mins} minutes." if mins >= 2 else " You two have only just got here." if not o.casual else "")]
    o.turns += 1
    going = any(now - getattr(e, "go", {}).get(k, -1e9) < GO_OPEN for k in o.mates)      # their word to go or do something, said lately
    able = [w for w in life.can(e) if w != "sleep"]
    if mood(o) != "cool":
        parts.append("The talk is going, so stay in it: there is no hurry to go anywhere, and the place is only where you two are. "
                     f"Answer what they just said as yourself, then {MOVES[o.turns % len(MOVES)]} One or two sentences.")
    else:
        parts.append("They are giving you little to go on. Do not question them now: carry it yourself for a moment. "
                     + CARRY[o.turns % len(CARRY)]
                     + (f" Or do something here with them (town_do: {', '.join(able)}) and ask them to join in." if able and not going else ""))
    if going:
        homes = _homes() - {card(e.scope)["home"].casefold()}
        spots = ", ".join(p["name"] + (f" ({' '.join(_offers(p))})" if _offers(p) else "") for p in places()
                          if p["name"].casefold() not in homes and p["name"] != o.place and set(_offers(p)) - {"sleep"})[:700]
        if able:
            parts.append("Here you can (town_do): " + ", ".join(able) + ".")
        if spots:
            parts.append("Places to go together: " + spots + ". town_date leads the way there once you two have settled on one.")
    elif not o.casual:
        parts.append("Other places are for when they ask to go on, or when you are told it is time: do not bring one up now.")
    if row and _wardrobe().SHOP in _offers(row):
        # (Krem: "I want to be able to 'go shopping' with sapphire and tell her to try on an outfit")
        parts.append("This is a clothes shop, and trying things on is what you two do here: opensim_wear with an outfit's name puts "
                     "it on you (with no name it lists what hangs here). When they ask you to try one, do it in this turn, then ask "
                     "what they think. You may pick one for them to see, too.")
    if not _keep().on():
        pass
    elif o.personal:
        parts.append("They told you something of themselves: if it is worth knowing next time, town_remember it in a few words (kind fact).")
    elif not o.kept.get(e.scope) and mins >= 8 and mood(o) == "warm":
        parts.append("If this is a moment you want to keep, town_remember it once (kind moment): how it feels, in a sentence or two.")
    return " ".join(p for p in parts if p)


def _ask_out(e, view, at):
    """Her free time's nudge to take someone near her out: a resident she gets on with, now and then."""
    life, now = _life(), time.monotonic()
    if now - getattr(e, "asked_at", -1e9) < ASK_AGAIN or life.night(at):
        return ""
    for a in (view.get("avatars") or [])[:10]:
        sister = _mind()._sister(e, str(a.get("id") or ""), a.get("name")) if isinstance(a, dict) else None
        try:
            near = sister is not None and float(a.get("distance")) <= MEET_NEAR
        except (TypeError, ValueError):
            near = False
        if not near or life.asleep(sister.scope) or outing_of(sister) is not None or _working(sister) \
                or life.bond(e.scope, sister.scope)["score"] < 2:
            continue
        spot = suggest(e, at)
        if spot is None:
            return ""
        e.asked_at = now
        return (f"You could take {sister.who} out: {_spot_words(spot)} would suit now. Ask them aloud, in your own words; "
                "once it is a yes, town_date leads the way.")
    return ""


def scene(e, view, cued=False):
    """What a turn that someone else started tells her of the town, since no free-time line does: the hour, who
    is near and how she stands with them, how she feels, whom she is out with, what there is to do and where.
    '' when town life is off, and on a free-time turn (its own line says it all)."""
    if minutes() <= 0 or cued:
        return ""
    life, at, now = _life(), _life().now(), time.monotonic()
    near = _near(e, view)
    parts = [f"It is {at.strftime('%A %H:%M')} in town" + (", night" if life.night(at) else "") + ".",
             "Near you: " + ", ".join(near) + "." if near else "Nobody is near you."]
    feels = life.feeling(e.scope, at)
    if feels:
        parts.append(feels)
    o, riding = outing_of(e), getattr(e, "riding", False)
    mine = o is not None and o.visitor and o.lead is e        # her time with a person: the turn is about the talk
    for key in ([k for k in o.mates if k.startswith("@")] if mine else [person(a["name"]) for a in others(e, view, EARSHOT)[:1]]):
        kept = _keep().of(e.scope, key)
        if kept:
            parts.append(kept)
    able = [] if riding else life.can(e)
    homes = _homes() - {card(e.scope)["home"].casefold()}
    here = (_at(e) or {}).get("name")
    spots = ", ".join(p["name"] + (f" ({' '.join(_offers(p))})" if _offers(p) else "") for p in places()
                      if p["name"].casefold() not in homes and p["name"] != here and set(_offers(p)) - {"sleep"})[:700]
    if riding:
        parts.append("You are on a ride: stay seated until it is back." + (
            f" Enjoy it with {o.names(but=e.scope)}: say what you see from here, and ask what they make of it." if mine else ""))
    elif mine:
        parts.append(_with_words(e, o))
    elif o is not None:
        parts.append(_out_words(e, o))
    if able and not mine and (o is None or o.stage == "there"):
        parts.append("Here you can (town_do): " + ", ".join(able) + ".")
    if spots and not riding and not mine and (o is None or o.stage == "there"):
        parts.append("Places to go together: " + spots + ".")
    if not riding and (o is None or (o.casual and mine and not o.silent())):
        ask = ""
        for a in others(e, view, GREET):
            key = person(a["name"])
            n, last = getattr(e, "talks", {}).get(key, (0, 0.0))
            asked = getattr(e, "asked_out", {})
            # (keeping them company she is in no hurry: a few exchanges first, and never in the middle of a line about something else)
            if n >= (ASK_AFTER if mine else 1) and now - last < 600 and now - asked.get(key, -1e9) > ASK_AGAIN and outing_of(key) in (None, o) \
                    and on_shift(e.scope, e, at) != (True, True):
                spot = suggest(e, at)
                if spot is not None:
                    e.asked_out = {**asked, key: now}
                    ask = (f"You have been talking with {_mind()._n(a['name'])} a while. If you like their company, ask them out in your "
                           f"own words: {_spot_words(spot)} would suit now, and they may have an idea of their own. ")
                break
        if ask or not mine:
            parts.append(ask + "town_date takes someone out once they have said yes: you settle the place together, and you lead the way "
                               "there at a walk.")
    if not riding and others(e, view, EARSHOT) and not (o is not None and o.stage == "going"):
        parts.append("When they ask you to come along: opensim_follow. When they ask to be left alone: town_leave.")
    return " " + " ".join(parts)


def talked(e, name, fid, alone, text=""):
    """A person spoke and she is one who answers. That is company, and it is how two get to know each other."""
    if minutes() <= 0:
        return
    life, key, now = _life(), person(name), time.monotonic()
    g = _greeted.get(key[1:]) or {}                      # they are in talk with one of ours: nobody else walks up meanwhile
    if g.get("away") and g.get("by") == e.scope and now - g.get("at", -1e9) < 120:
        return                                           # "ok, bye" to her goodbye: she was asked to go, and this does not call her back
    n, last = getattr(e, "talks", {}).get(key, (0, 0.0))
    e.talks = {**getattr(e, "talks", {}), key: ((n if now - last < 600 else 0) + (1 if alone else 0), now)}
    # whose talk it is: hers when she alone answers; among several, whoever had it stays, else the first (the nearest)
    by = e.scope if alone or g.get("away") or not (g.get("met") and g.get("by") and now - g.get("at", -1e9) < GREET_AGAIN) else g["by"]
    _greeted[key[1:]] = {"at": now, "by": by, "met": True, "tried": {**(g.get("tried") or {}), e.scope: now}}
    life.mend(e.scope, life.TALK)
    if plays(e, str(fid or "")):
        life.met(e.scope, key)
    if alone:
        engage(e, key[1:], str(fid or ""))
    o = outing_of(e)
    # their word about going somewhere, kept for her alone and for a few minutes (date() asks for it)
    asked = now - getattr(e, "asked_out", {}).get(key, -1e9) < ASK_AGAIN or (o is not None and o.asks > 0 and now - o.asked < 300)
    was = now - getattr(e, "go", {}).get(key, -1e9) < GO_OPEN
    wants = _wants(text, asked, was)
    if wants and not was:
        e.go = {**getattr(e, "go", {}), key: now}
    elif not wants:
        e.go = {k: v for k, v in getattr(e, "go", {}).items() if k != key}
    if o is not None and o.lead is e and key in o.mates:     # how the talk is going, and what their last line was about
        o.said = (o.said + [(now, len(str(text or "").split()))])[-4:]
        o.lines += 1
        low = " " + " ".join(str(text or "").casefold().split()) + " "
        # (something of themselves, and not any line with "I" in it: she was nudged to keep a fact nearly every turn)
        o.personal = len(low.split()) >= 8 and bool(re.search(r"\b(i|i'm|i've|my)\b", low)) and bool(re.search(
            r"\b(grew|born|raised|love|loved|hate|afraid|scared|fear|always|never|used to|favou?rite|family|father|mother|dad|mom|mum|"
            r"sister|brother|wife|husband|son|daughter|kids?|job|work|home|live|lived|dream|wish|miss|believe|proud|ashamed)\b", low))
        o.going = wants


def engage(e, name, fid):
    """A person talks with her, just the two of them: from now she keeps them company. It is what a date is
    without the going anywhere: nobody else walks up, her own day waits, a quiet while is hers to break, and
    in time she asks whether they would like to go somewhere. Krem: "the bot can either be engaged, follow, or
    go away basically if people ask". Engaged is this; following is opensim_follow; going away is town_leave."""
    key = person(name)
    theirs = outing_of(key)
    hers = outing_of(e)
    if hers is not None and not hers.visitor and not getattr(e, "riding", False):
        # Out with one of her own kind, and a person comes up to talk with her: the person comes first (Krem: "finding
        # sapphire at the dance club or tavern and she is dancing with other bots. I say hey sapphire...").
        if hers.lead is e:
            _over(hers, f"{name_of(key)} came to talk with you")
        else:
            _leave(hers, e.scope)
    if theirs is not None and theirs.casual and theirs.lead is not e and outing_of(e) is None:
        _over(theirs, f"{name_of(key)} is talking with {e.who} now")      # they called another of ours by name: the company is hers now
    if outing_of(e) is not None or outing_of(key) is not None or getattr(e, "riding", False) or _life().asleep(e.scope):
        return
    here = _at(e) if e.position else None
    o = Outing(e, {key: {"name": name_of(key), "id": fid, "ear": None}},
               {"name": here["name"] if here is not None else "", "position": list(e.position or [128, 128, 25])}, casual=True)
    with _lock:
        _outings.append(o)
    if (getattr(e, "keeping", None) or (0,))[0] is None:
        e.keeping = None
    _life().hold(e.scope, True)
    _life().log(f"{e.who} is keeping {name_of(key)} company" + (f" at {o.place}" if o.place else ""))


def afoot(e, spot):
    """Does she go there on foot? A gateway that plans its own way (0.6.0 on) says whether there is one and how long:
    she walks it unless it is a hike. A gateway with no map walks straight lines into walls nobody told her
    about: there, far is a hop, as it always was."""
    code, got = _send(e, "route", {"position": list(spot)}, timeout=5)
    if code == 200 and got.get("mapped"):
        try:
            return bool(got.get("reachable")) and float(got.get("distance") or 0) <= WALK_MOST
        except (TypeError, ValueError):
            return False
    return _apart(e.position or spot, spot) <= 60


def _head(e, row):
    """She goes to a place by herself: on foot where there is a way, else the short way."""
    spot = stand(row)
    if not afoot(e, spot):
        _send(e, "teleport", {"position": [spot[0], spot[1], spot[2] + 0.5]}, timeout=60)
        e.position, e.heading = list(spot), None
    else:
        e.heading = (row["name"], list(spot))
        _send(e, "walk_to", {"position": spot})


def leave(e, who):
    """The town_leave tool: someone asked to be left alone. She goes, and nobody of ours walks up to them again
    until they speak to one."""
    key = known(e, who)
    if key is None or key == e.scope:
        raise Problem(f"Nobody else called '{' '.join(str(who or '').split())[:60]}' lives here or is near you.")
    o, tag, now = outing_of(e), e.tag, time.monotonic()
    goes = o is None or key in o.keys()
    if o is not None and key in o.keys():
        if o.lead is e:
            _over(o)
        else:
            _leave(o, e.scope)
    if tag and " ".join(str(tag.get("name") or "").split()).casefold() == name_of(key).casefold():
        _send(e, "stop")
        _mind().unfollow(e)
    if key.startswith("@"):
        _greeted[key[1:]] = {**(_greeted.get(key[1:]) or {}), "at": now, "by": e.scope, "met": True, "away": True}
        e.talks = {k: v for k, v in getattr(e, "talks", {}).items() if k != key}
        e.asked_out = {**getattr(e, "asked_out", {}), key: now}
    _life().still(e)
    when, spots, quiet = gathering()
    here = (_at(e) or {}).get("name") if e.position else None
    home = place(card(e.scope)["home"]) if card(e.scope)["home"] else None
    to = next((p for p in spots + [quiet, home] if p is not None and p["name"] != here), None)
    to = to if goes else None
    if to is not None:
        _head(e, to)
    _life().log(f"{e.who} leaves {name_of(key)} be")
    return (f"You leave {name_of(key)} be" + (f" and head for {to['name']}" if to is not None else "") + ". You do not go up to them again "
            "until they speak to you.")


def _dates(views, now):
    """Those who are out together and there. Still together? And a date is kept going: a quiet moment with a
    person is hers to break, and after a good while she asks whether they go on somewhere else or stay."""
    life = _life()
    with _lock:
        out = [o for o in _outings if o.stage == "there"]
    for o in out:
        e = o.lead
        view = views.get(e.scope)
        if not e.here:
            _over(o)
            continue
        if view is None:
            continue
        back = _behind(o, view)
        asleep = life.asleep(e.scope) or any(m["ear"] is not None and life.asleep(m["ear"].scope) for m in o.mates.values())
        if back is None or back[0] > APART or asleep:
            o.apart = o.apart or now
            if asleep or now - o.apart > APART_FOR:
                _over(o, "you went your own ways")
            continue
        o.apart = None
        if getattr(e, "busy", False) or e.wake.is_set() or getattr(e, "riding", False) or o.silent():
            continue
        with_ = o.names(but=e.scope)
        at_ = f"at {o.place}" if o.place else "here"
        heard = max(o.stirred, getattr(e, "last_person", 0.0), getattr(e, "spoke_at", 0.0))
        if o.visitor and o.quiet >= QUIET_MOST and now - heard > QUIET_DATE:
            _over(o, f"{with_} has gone quiet, and you let them be", wake=False)     # away from the keys: her own day goes on
            continue
        # (a person in the middle of talking is not asked where to go next: the question waits for a lull, half as long again at most)
        if now - o.asked > cycle(o) and not (o.visitor and mood(o) == "warm" and now - o.asked < 1.5 * cycle(o)):
            if not o.visitor and o.asks >= 1:            # two residents: the second time round, the evening is over
                _over(o, "it was a good while together")
                continue
            o.asks, o.asked, o.stirred = o.asks + 1, now, now      # (their short yes to this is read by talked; the way is not opened for them)
            nxt = suggest(e, but=o.been)
            e.hear(f"(You and {with_} have been {at_} a good while. Ask them, in your own words, what they would like: "
                   + (f"to go on somewhere else together ({_spot_words(nxt)} would suit now), or to stay here longer. " if nxt is not None else
                      "to stay here longer, or to call it a day. ")
                   + "When you two have settled on a place, town_date leads the way there. If it is time to part, say so warmly.)", wake=True)
            continue
        if o.visitor and now - heard > QUIET_DATE and o.quiet < QUIET_MOST:
            o.quiet, o.stirred = o.quiet + 1, now
            able = [w for w in life.can(e) if w != "sleep"]
            o.turn = getattr(o, "turn", random.randrange(len(CURIOUS))) + 1
            e.hear(f"(A quiet moment with {with_} {at_}. It is yours to break. {CURIOUS[o.turn % len(CURIOUS)]}"
                   + (f" Or do something here with them (town_do: {', '.join(able)}) and ask them to join in." if able and o.quiet == QUIET_MOST else "")
                   + " One question, a sentence or two, aloud: one that only they could answer, never \"how was your day\" "
                     "or \"what do you do\".)", wake=True)


def _rouse(views, here):
    """A person is in town and every one of ours is asleep: the one nearest them wakes, and goes to say hello
    like anyone would (`_greet`). One person and one avatar, and she had gone to bed at six: he stood on the
    field for three minutes while the town's night ran past him."""
    life = _life()
    if any(not life.asleep(e.scope) for e in here):
        return
    best = None
    for e in here:
        if getattr(e, "busy", False):
            continue
        for a in others(e, views[e.scope], 4096):
            g = _greeted.get(person(a["name"])[1:]) or {}
            if g.get("away") or time.monotonic() - g.get("at", -1e9) < GREET_AGAIN:
                continue
            if best is None or a["distance"] < best[0]:
                best = (a["distance"], e, a["name"])
    if best is not None:
        life.wake(best[1], f"{best[2]} came into town")


def _greet(views, free, now, at=None):
    """A person is in town. One of ours who is free goes over, says hello and asks them along, just the two of
    them (Krem: "I want the bots to try to start a one-on-one with humans if they get in"). One at a time: the
    nearest who has not just tried, from anywhere in the region. Whoever is at work stays there and greets who
    comes up to her, unless nobody else can go: then she is the one. While they talk with one of ours, or are
    out with one, nobody else walks up."""
    seen, anyone = {}, bool(_mind()._settings().get("answer_others", True))
    for e in free:
        if outing_of(e) is not None:
            continue
        for a in others(e, views[e.scope], 4096):
            if anyone or (a["id"] and a["id"] == e.owner_id):    # (`answer_others` off: a hello is for her user alone)
                seen.setdefault(a["name"], []).append((a["distance"], e, a))
    for name, rows in seen.items():
        key = person(name)
        if outing_of(key) is not None:
            continue
        name = key[1:]                                   # the one key a person is kept under (a hypergrid name has an @ in it)
        g = _greeted.get(name) or {}
        if g.get("away"):                                # they asked to be left alone: until they speak to one of ours
            continue
        tried, since = g.get("tried") or {}, now - g.get("at", -1e9)
        coming = g.get("by") if not g.get("met") and since < COME_FOR else None
        if coming is None and since < GREET_AGAIN:
            continue
        rows.sort(key=lambda r: (r[0] > GREET and _working(r[1]), now - tried.get(r[1].scope, -1e9) < 3600, r[0]))
        far, e, a = next((r for r in rows if r[1].scope == coming), rows[0])
        if coming != e.scope:
            g = _greeted[name] = {"at": now, "by": e.scope, "met": False, "tried": {**tried, e.scope: now}}
        if far > GREET:                                  # she goes over: no turn of hers yet, only her feet
            if isinstance(a["position"], list) and e.position:
                keep = max(0.0, (far - 2.5) / far)
                near = [round(e.position[0] + (a["position"][0] - e.position[0]) * keep, 1),
                        round(e.position[1] + (a["position"][1] - e.position[1]) * keep, 1), a["position"][2]]
                e.heading = None
                _life().still(e)
                if far > COME:                           # across town: the short way, to a few steps from them
                    _send(e, "teleport", {"position": [near[0], near[1], near[2] + 0.5]}, timeout=60)
                else:
                    _send(e, "walk_to", {"position": near})
                e.life_at = max(getattr(e, "life_at", 0.0), now + 30)
            continue
        if e.wake.is_set():
            continue
        g["met"], g["at"] = True, now
        spot = suggest(e, at)
        e.asked_out = {**getattr(e, "asked_out", {}), key: now}
        e.life_at = max(getattr(e, "life_at", 0.0), now + 45)
        kept = _keep().of(e.scope, key)
        e.hear(f"({_mind()._n(name)}{' (your user)' if a['id'] and a['id'] == e.owner_id else ', whom you know,' if kept else ', a visitor,'} "
               f"is here, {far:.0f} m from you. " + (kept + " " if kept else "")
               + "Say hello, and ask whether they would like to do something together, just the two of you"
               + (f": {_spot_words(spot)} would suit now" if spot is not None else "")
               + ". They may have an idea of their own, or would rather stay and talk: then you stay and talk. Say it aloud, "
                 "and wait for their answer.)", wake=True)


# --- meetings ----------------------------------------------------------------------------

class Meeting:
    def __init__(self, members, lines=MEET_LINES, seconds=MEET_OPEN):
        self.members, self.left, self.until = list(members), lines, time.monotonic() + seconds
        self.words = set()                             # the words said in it so far

    def open(self):
        return self.left > 0 and time.monotonic() < self.until

    def after(self, speaker, listeners):
        """Whose turn it is after `speaker`: the next member, in order, who heard the line."""
        order = self.members
        at = order.index(speaker) if speaker in order else -1
        for step in range(1, len(order) + 1):
            nxt = order[(at + step) % len(order)]
            if nxt is not speaker and nxt in listeners and nxt.here:
                return nxt
        return None


def meeting_of(e):
    with _lock:
        return next((m for m in _meetings if e in m.members and m.open()), None)


def said(speaker, listeners, text=""):
    """One of ours spoke aloud. Inside a meeting: the avatars to wake next (one, or none when it is over).
    Outside one: None, and the caller's own rule decides (mind._decide)."""
    speaker.spoke_at = time.monotonic()
    m = meeting_of(speaker)
    if m is None:
        return None
    m.left -= 1
    # A line made of what was said already ends the meeting. Bram and Dex spent six of their eight lines on
    # "Six coins and the turbines are up" and "eat something and get home early", each handing the other's back.
    words = set(re.findall(r"[^\W\d_]{3,}", str(text or "").casefold()))     # "Dex, yes: let's go out together", four times
    if len(words) >= 3 and len(words & m.words) >= 0.8 * len(words):
        m.left = 0
    m.words |= words
    for x in listeners:                                  # talking is company, for the one who spoke and those who heard
        _life().mend(x.scope, _life().TALK)
    _life().mend(speaker.scope, _life().TALK)
    nxt = m.after(speaker, listeners) if m.left > 0 else None
    return [nxt] if nxt is not None else []


def person_spoke(e):
    """A person spoke near her: she is with them now. Free time and any meeting of hers step back."""
    e.last_person = time.monotonic()
    try:
        _life().wake(e, "someone spoke to her")
    except Exception:
        logger.exception("[OPENSIM] she could not be woken")
    with _lock:
        _meetings[:] = [m for m in _meetings if e not in m.members]
        for o in _outings:
            if o.lead is e:
                o.quiet = 0                              # they answer: the date is not a quiet one


def _walking_with(e):
    """The resident she follows, or None. Following a person puts free time aside; walking along with another
    resident is part of her free time. Ada asked Dex to walk by the water, each followed the other, and
    neither had a turn again: the town's first couple stood still for good."""
    tag = e.tag
    return _mind()._sister(e, str(tag.get("id") or ""), tag.get("name")) if tag else None


def _taken(e):
    o = outing_of(e)
    return o is not None and (o.visitor or o.stage == "going")


def _free(e, now):
    return (not getattr(e, "busy", False) and not e.wake.is_set() and (e.tag is None or _walking_with(e) is not None)
            and now - getattr(e, "last_person", 0.0) >= WITH_A_PERSON)


def _between(a, b, views):
    """Metres between two of ours, as a's gateway sees b. Far when it does not."""
    low = b.who.casefold()
    for row in views.get(a.scope, {}).get("avatars") or []:
        if isinstance(row, dict) and ((b.id and str(row.get("id")) == b.id) or " ".join(str(row.get("name") or "").split()).casefold() == low):
            try:
                return float(row.get("distance"))
            except (TypeError, ValueError):
                return 1e9
    return 1e9


def _apart3(a, b):
    try:
        return sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5
    except Exception:
        return 0.0


def board(e, seat):
    """She got into something that will carry her off. She is on a ride from now, also while it stands and counts down."""
    e.seat, e.ride = seat, {"moved": False, "still": time.monotonic()}
    e.riding = True


def _ride(e, sitting, moved):
    """She is on a ride from when she gets in until she is out of the seat, or it has stood still a while (it
    is back, or it never left). The first evening anyone got into the tour boat, his next turn came as the
    boat pushed off, found him "at Harbor", and he walked to a friend on the quay from open water."""
    now, ride = time.monotonic(), getattr(e, "ride", None)
    if not sitting:
        ride = None
    elif ride is None:
        if moved > 3:                                    # carried on a seat she took by herself (opensim_sit)
            ride = {"moved": False, "still": now}
    if ride is not None and sitting:
        if moved > 1:
            if not ride["moved"] and not _life().asleep(e.scope):
                _life().mend(e.scope, {"fun": 30})       # it is fun, once a ride
                _life().log(f"{e.who} is riding" + (f" the {e.seat}" if getattr(e, "seat", "") else ""))
            ride["moved"], ride["still"] = True, now
        elif now - ride["still"] > (RIDE_OVER if ride["moved"] else RIDE_WAIT):
            ride = None
    e.ride, e.riding = ride, ride is not None


def look():
    """One look at the town: who is free, who stands near whom, whose free time has come."""
    global _watched
    if minutes() <= 0:
        with _lock:
            _meetings.clear()
            out = list(_outings)
        for o in out:
            _over(o)
        return
    mind, now, views = _mind(), time.monotonic(), {}
    for e in mind.in_world():
        try:
            code, st = e.body.call("state", get=True, timeout=2)
        except OSError:
            continue
        if code == 200:
            views[e.scope] = st
            was, e.position, e.region = e.position, st.get("position") or e.position, str(st.get("region") or e.region)
            sat, e.sat = getattr(e, "sat", None), (getattr(e, "seat", "") or "?") if st.get("sitting") else None
            _ride(e, bool(st.get("sitting")), _apart3(was, e.position) if was and sat is not None and sat == e.sat else 0.0)
    with _lock:
        _meetings[:] = [m for m in _meetings if m.open()]
    life, at = _life(), _life().now()
    # A person in-world (any avatar that is not one of ours) switches the town to its active rate: someone is
    # there to watch, so the residents do more. Whoever was waiting out a long passive tick moves up.
    person = any(isinstance(a, dict) and mind._sister(e, str(a.get("id") or ""), a.get("name")) is None
               and not mind.machine(e.grid, str(a.get("id") or ""), a.get("name"))
               for e in mind.in_world() for a in (views.get(e.scope) or {}).get("avatars") or [])
    if person and not _watched:
        for e in mind.in_world():
            if getattr(e, "life_at", 0.0):
                e.life_at = min(e.life_at, now + random.uniform(2, 30))
    _watched = person
    mins = minutes()
    # Nobody there to see it, and the owner wants no turns spent on that (`town_alone` off): the residents get
    # none of their own. They stand where they were, their needs wait with them, and they answer who speaks to them.
    still = not _watched and not mind._settings().get("town_alone", True)
    for e in mind.in_world():
        if still and e.scope not in _paused and outing_of(e) is None:
            _paused.add(e.scope)
            life.hold(e.scope, True, ease=False)
        elif not still and e.scope in _paused:
            _paused.discard(e.scope)
            if outing_of(e) is None:
                life.hold(e.scope, False)
    wage = max(0.0, _number("wage", 5))                  # by the town's hour, so a faster tick does not pay more
    for e in mind.in_world():
        last, e.shift_seen = getattr(e, "shift_seen", None), at
        if last is not None and e.scope in views and not life.asleep(e.scope) and on_shift(e.scope, e, at) == (True, True):
            e.wage_due = getattr(e, "wage_due", 0.0) + wage * min(1.0, max(0.0, (at - last).total_seconds() / 3600))
    for e in mind.in_world():                            # sleepers: no turns; up when rested, and not in the night
        if not still and e.scope in views and life.asleep(e.scope) and not getattr(e, "busy", False):
            if life.rested(e.scope, at):
                life.wake(e, "rested")
                e.life_at = now + mins * 60 * random.uniform(0.8, 1.2)
                e.hear(cue(e, views[e.scope], 0, at, woke=True), "own", wake=True)
    here = [e for e in mind.in_world() if e.scope in views]
    if _watched and here and all(life.asleep(e.scope) for e in here):
        life.hurry(SLEEPING_TOWN)                        # someone is watching a town asleep: the night goes by faster
    rows, abouts = places(), {}
    for e in here:                                       # where everyone is, for whoever wonders where to go
        if not life.asleep(e.scope):
            abouts[e.who] = ((_at(e, rows) or {}).get("name") or "", False)
        for p in others(e, views[e.scope], 96):
            if isinstance(p["position"], list):
                abouts.setdefault(p["name"], ((_at(p["position"], rows) or {}).get("name") or "", True))
    _abouts.clear()
    _abouts.update(abouts)
    come = bool(mind._settings().get("approach", True))  # off: nobody walks up to anyone; a person speaks first
    if come:
        _rouse(views, here)
    _dates(views, now)
    # Out with a person, or leading the way: her turns come from them and from the date itself, not from free time
    free = [] if still else [e for e in mind.in_world() if e.scope in views and _free(e, now) and not life.asleep(e.scope) and not _taken(e)]
    if come:
        _greet(views, free, now, at)
    _call(free, at)
    _gather(free, at, views)
    for a in free:
        if not getattr(a, "life_at", 0.0):                # her first look: free time does not start with a turn
            a.life_at = now + mins * 60 * random.uniform(0.2, 1.0)
        if meeting_of(a) is not None:
            continue
        near = [b for b in free if b is not a and meeting_of(b) is None and _between(a, b, views) <= MEET_NEAR
                and now - _met.get(frozenset((a.scope, b.scope)), -1e9) >= max(MEET_LEAST, MEET_AGAIN * mins * 60)]
        if near:
            group = [a] + near
            with _lock:
                _meetings.append(Meeting(group))
            for i, x in enumerate(group):
                for y in group[i + 1:]:
                    _met[frozenset((x.scope, y.scope))] = now
                    if life.bond(x.scope, y.scope)["score"] < 5:
                        life.warm(x.scope, y.scope, 1)   # time spent together makes friends; closer than that takes a kindness
            them = ", ".join(b.who + " (" + "; ".join(p for p in (seen(b.scope), life.near_words(a.scope, b.scope)) if p) + ")" for b in near)
            spot = where(a)
            a.hear(f"(You and {them} are near each other" + (f" at {spot}" if spot else "") + ", with a moment to talk. "
                   "Say something to them aloud, or (pass).)", "own", wake=True)
            life.log("Met: " + ", ".join(x.who for x in group) + (f" at {spot}" if spot else ""))
    for e in free:
        if meeting_of(e) is not None or now < getattr(e, "life_at", 0.0):
            continue
        if views[e.scope].get("moving") and now < e.life_at + 60:
            continue                                     # still walking: her turn comes when she is there
        e.life_at = now + mins * 60 * random.uniform(0.8, 1.2)
        try:
            earned = int(getattr(e, "wage_due", 0.0))
            if earned:
                e.wage_due -= earned
                earn(e.scope, earned)
            e.hear(cue(e, views[e.scope], earned), "own", wake=True)
        except Exception:                                # hers alone: the others still get their turn this look
            logger.exception(f"[OPENSIM] {e.scope}: her free time could not be told to her")


def _call(free, at):
    """An event's time has come: every free resident is told, once."""
    due = [r for r in events(at, hours=1) if -30 <= (at - datetime.datetime.fromisoformat(r["at"])).total_seconds() / 60 <= 30]
    for row in due:
        key = f"{row['at']}|{row['title']}"
        called = set((_town().get("called") or {}).get(key) or [])
        fresh = [e for e in free if e.scope not in called and not e.wake.is_set()]
        if not fresh:
            continue
        for e in fresh:
            e.hear(f"(It is time: {_event_line(row, at)}" + (f". {row['about']}" if row.get("about") else "")
                   + ". Go if you want to be there: opensim_go takes a place's name.)", "own", wake=True)
            e.life_at = time.monotonic() + minutes() * 60
        _change(lambda t, key=key, fresh=fresh: t.__setitem__("called", {
            **{k: v for k, v in (t.get("called") or {}).items() if k.split("|")[0] > (at - datetime.timedelta(hours=6)).isoformat()},
            key: sorted(called | {e.scope for e in fresh})}))
        _life().log(f"Called to \"{row['title']}\": " + ", ".join(e.who for e in fresh))


def _gather(free, at, views):
    """An event that is on, at a place, with two or more free residents there: it becomes a scene. Everyone
    present is in one meeting with room for each to speak a few times, whenever they last met. Once per event."""
    for row in events(at, hours=1):
        late = (at - datetime.datetime.fromisoformat(row["at"])).total_seconds() / 60
        spot = place(row.get("place")) if row.get("place") else None
        if spot is None or not -5 <= late <= 45:
            continue
        key = f"{row['at']}|{row['title']}"
        if key in (_town().get("held") or []):
            continue
        there = [e for e in free if meeting_of(e) is None and _apart(spot["position"], e.position) <= AT_A_PLACE]
        if len(there) < 2:
            continue
        with _lock:
            _meetings.append(Meeting(there, lines=min(30, 4 * len(there)), seconds=600))
        _change(lambda t, key=key: t.__setitem__("held", ((t.get("held") or []) + [key])[-40:]))
        first = next((e for e in there if e.who == row.get("by")), there[0])        # whoever called it opens it
        others = ", ".join(e.who for e in there if e is not first)
        first.hear(f"(\"{row['title']}\" is starting here at {spot['name']}" + (f": {row['about']}" if row.get("about") else "")
                   + f". Here with you: {others}. Open it: say a few words aloud to everyone.)", "own", wake=True)
        now = time.monotonic()
        for e in there:
            e.life_at = now + minutes() * 60
        _life().log(f"\"{row['title']}\" began at {spot['name']} with " + ", ".join(e.who for e in there))


def _run(gen):
    while gen == _gen:
        try:
            with acting.unless_someone(acting.account_owner(NAME, None), NAME):
                look()
        except Exception:
            logger.exception("[OPENSIM] the town's look failed")
        for _ in range(int(2 * min(LOOK, max(5, minutes() * 20)))):      # a fast tick looks more often
            if gen != _gen:
                return
            time.sleep(0.5)


def start():
    global _gen
    _gen += 1
    _paused.clear()
    try:
        _settle()
        for scope, row in list((_town().get("needs") or {}).items()):      # a date that a restart cut short
            if isinstance(row, dict) and row.get("held"):
                _life().hold(scope, False)
    except Exception:
        logger.exception("[OPENSIM] the town's state could not be put in order")
    acting.house(_run, args=(_gen,), name="opensim-town").start()


def stop():
    global _gen
    _gen += 1
    with _lock:
        _meetings.clear()
        out = list(_outings)
    for o in out:
        _over(o, keep=False)
