"""What a resident keeps: a thin memory of her own (Krem, 2026-12-26).

"Very short snippets of facts, but also a way for the bot to record the texture of the experience with the
user... think human memories where it's not perfect but the texture carries forever sometimes. I want the bots
to remember that, how the bot felt, how the moment was, and a tiny recap ... it should specifically not record
every single detail, and it should not spam this memory."

Two kinds of thing are kept, per avatar, in this plugin's own state. Never in Sapphire's memory: this is what
an avatar remembers of her time in-world, and it holds what other people said there.
  fact     a few words about someone: "likes pizza", "grew up inland". Hers to write (town_remember).
  moment   a time together. The plugin writes what it was (who, where, what they did, how long); she writes
           how it was, in her own words: once while it lasts if she wants to, and once when it is over.

Three levels, and the lower ones fade:
  HUMAN      a person was part of it, or it is about a person: kept for good
  WITNESSED  her own kind only, with a person near to see it: 30 days
  TOWN       her own kind only: 7 days
Fading is by age alone and happens when she next keeps something. Nothing of a person is ever dropped by itself.

What comes back: when that person is near, what she knows of them and the last times together (and one older
time, picked at random: a memory that comes back by itself) ride on her turn (town.scene, the hello, her free
time). She does not have to look anything up."""
import datetime
import importlib
import logging
import random
import re
import time

fleet = importlib.import_module("plugins.opensim.fleet")
Problem = fleet.Problem
logger = logging.getLogger(__name__)

HUMAN, WITNESSED, TOWN = 1, 2, 3
KEEP_DAYS = {HUMAN: None, WITNESSED: 30, TOWN: 7}
FACT, MOMENT = 160, 420           # characters: a fact is a few words, a moment two or three sentences
FACTS_AN_HOUR = 5                 # about one person: she keeps what matters, not a transcript
WORTH = 6                         # lines a person said to her, the two of them alone, before a talk with nothing done is a time to keep
HOLD = 900                        # seconds after a time together ended in which its memory is still hers to write
AMONG = 4                         # things a day she keeps of her own kind: in an afternoon three residents had kept fifteen each
MARK = "(To keep: "               # how the cue to write it begins: a turn made of nothing else is not spoken (mind._turn)


def _town():
    return importlib.import_module("plugins.opensim.town")


def _state():
    return fleet._loader.get_plugin_state(fleet.NAME)


def _now():
    return importlib.import_module("plugins.opensim.life").now()


def on():
    """The owner's switch (`keeps`). Off: nothing new is kept and nothing comes back; what is there stays, unread."""
    return bool(importlib.import_module("plugins.opensim.mind")._settings().get("keeps", True))


def _live(row, now):
    days = KEEP_DAYS.get(row.get("level"))
    try:
        return days is None or (now - datetime.datetime.fromisoformat(row["at"])).days < days
    except (KeyError, TypeError, ValueError):
        return False


def rows(scope):
    """What she keeps, oldest first, without what has faded."""
    if not on():
        return []
    try:
        got = (_state().get("keeps", {}) or {}).get(scope) or []
    except Exception:
        return []
    now = _now()
    return [r for r in got if isinstance(r, dict) and _live(r, now)]


def add(scope, kind, about, text="", what="", place="", level=HUMAN):
    """One thing kept. Returns its id. What has faded goes now."""
    if not on():
        return None
    now = _now()
    row = {"id": time.time_ns() // 1000, "at": now.isoformat(timespec="minutes"), "level": level, "kind": kind,
           "about": [str(k) for k in about], "place": str(place or ""), "what": str(what or ""), "text": str(text or "")}

    def put(keeps):
        keeps = dict(keeps) if isinstance(keeps, dict) else {}
        keeps[scope] = [r for r in keeps.get(scope) or [] if isinstance(r, dict) and _live(r, now)] + [row]
        return keeps

    _state().update_with_lock("keeps", put, {})
    return row["id"]


def _fill(scope, rid, text):
    def put(keeps):
        keeps = dict(keeps) if isinstance(keeps, dict) else {}
        keeps[scope] = [{**r, "text": text} if isinstance(r, dict) and r.get("id") == rid else r for r in keeps.get(scope) or []]
        return keeps

    _state().update_with_lock("keeps", put, {})


def forget(scope, rid=None):
    """The owner's own hand, from the page: one thing she keeps, or all of it."""
    def put(keeps):
        keeps = dict(keeps) if isinstance(keeps, dict) else {}
        keeps[scope] = [r for r in keeps.get(scope) or [] if rid is not None and isinstance(r, dict) and r.get("id") != rid]
        return keeps

    _state().update_with_lock("keeps", put, {})


def _words(text):
    return set(re.findall(r"[^\W\d_]{3,}", str(text or "").casefold()))


def _when(row, now):
    try:
        days = (now.date() - datetime.datetime.fromisoformat(row["at"]).date()).days
    except (KeyError, TypeError, ValueError):
        return "once"
    return "today" if days <= 0 else "yesterday" if days == 1 else f"{days} days ago" if days < 14 else \
        datetime.datetime.fromisoformat(row["at"]).strftime("in %B")


def _line(row, now, names=False):
    who = " and ".join(_town().name_of(k) for k in row.get("about") or []) if names else ""
    head = _when(row, now) + (f" with {who}" if who else "") + (f" at {row['place']}" if row.get("place") else "") \
        + (f" ({row['what']})" if row.get("what") else "")
    return head + (f": {row['text']}" if row.get("text") else "")


def of(scope, key):
    """What she keeps of this one, as her turn tells it. '' when nothing."""
    now = _now()
    mine = [r for r in rows(scope) if key in (r.get("about") or [])]
    facts = [r["text"] for r in mine if r.get("kind") == "fact" and r.get("text")][-8:]
    times = [r for r in mine if r.get("kind") == "moment"]
    if not facts and not times:
        return ""
    name, parts = _town().name_of(key), []
    if facts:
        parts.append(f"What you know of {name}: " + "; ".join(f.rstrip(".") for f in facts) + ".")
    if times:
        shown = times[-2:]
        if len(times) > 2:
            shown = [random.choice(times[:-2])] + shown      # an older one comes back by itself, a different one each time
        parts.append(f"Times with {name} you remember: " + " | ".join(_line(r, now) for r in shown) + "."
                     + (f" ({len(times)} times in all.)" if len(times) > len(shown) else ""))
    return " ".join(parts)


def lately(scope, n=2):
    """Her last times with anyone, for her free time. '' when none."""
    now = _now()
    times = [r for r in rows(scope) if r.get("kind") == "moment" and r.get("text")][-n:]
    return "You remember: " + " | ".join(_line(r, now, names=True) for r in times) + "." if times else ""


def shown(scope, n=200):
    """For the page: what she keeps, newest first, each with its id (it is thin: all of it, up to a couple of hundred)."""
    now = _now()
    return [{"id": r.get("id"), "level": r.get("level"), "line": ("knows of " + " and ".join(_town().name_of(k) for k in r.get("about") or []) + ": " + str(r.get("text") or ""))
             if r.get("kind") == "fact" else _line(r, now, names=True)} for r in reversed(rows(scope)[-n:])]


def _level(o, e):
    if o.visitor:
        return HUMAN
    return WITNESSED if _town().others(e, reach=40) else TOWN


def _what(o):
    mins = int((time.monotonic() - o.there) / 60) if o.stage != "going" else 0
    return ", ".join(p for p in (", ".join(o.did) or ("talking" if o.visitor else ""), f"{mins} min" if mins >= 2 else "") if p)


def _full(scope):
    """She has kept her day's share of what goes on among her own kind (what involves a person is never counted)."""
    today = _now().date().isoformat()
    return sum(1 for r in rows(scope) if r.get("level") != HUMAN and str(r.get("at") or "")[:10] == today) >= AMONG


def remember(e, about, text, kind):
    """The town_remember tool. Returns the words she is told. Raises Problem."""
    town = _town()
    if not on():
        raise Problem("Keeping memories of people is switched off here. Nothing was kept.")
    text = " ".join(str(text or "").split())
    if len(text) < 3:
        raise Problem("Say what, in your own words.")
    if str(kind or "").strip().casefold() == "moment":
        held = getattr(e, "keeping", None)
        if held and time.monotonic() < held[1]:              # the time together that just ended: its one memory
            if held[0] is None:                              # among her own kind nothing was written until she chose to
                if held[2].get("level") != HUMAN and _full(e.scope):
                    e.keeping = None
                    raise Problem("You have kept enough of today among yourselves. Let this one go.")
                add(e.scope, "moment", text=text[:MOMENT], **held[2])
            else:
                _fill(e.scope, held[0], text[:MOMENT])
            e.keeping = None
            return "Kept."
        o = town.outing_of(e)
        if o is None:
            raise Problem("There is no moment to keep right now: this is for a time you are out with someone, once while it "
                          "lasts and once when it is over. A thing you learned about someone is kind fact.")
        if o.kept.get(e.scope):
            raise Problem("You have kept a moment of this time together already. The next one is for when it is over.")
        o.kept[e.scope] = True
        add(e.scope, "moment", [k for k in o.keys() if k != e.scope], text[:MOMENT], what=_what(o), place=o.place, level=_level(o, e))
        return "Kept."
    key = town.known(e, about)
    if key is None or key == e.scope:
        raise Problem("A fact is about someone: say whom, by their full name (about). Nobody else called "
                      f"'{' '.join(str(about or '').split())[:60]}' lives here or is near you.")
    mine = [r for r in rows(e.scope) if r.get("kind") == "fact" and key in (r.get("about") or [])]
    new = _words(text)
    if new and any(len(new & _words(r.get("text"))) >= 0.7 * len(new) for r in mine):
        return "You know that about them already."
    now = _now()
    hour = []
    for r in mine:
        try:                                             # (a row stamped ahead of now, after the town's clock was changed, is not "this hour")
            if 0 <= (now - datetime.datetime.fromisoformat(r["at"])).total_seconds() < 3600:
                hour.append(r)
        except (KeyError, TypeError, ValueError):
            continue
    if len(hour) >= FACTS_AN_HOUR:
        raise Problem(f"You have kept enough about {town.name_of(key)} for now. Keep what matters, not everything they say.")
    if not key.startswith("@") and _full(e.scope):
        raise Problem("You have kept enough of today among yourselves. Keep what a person tells you instead.")
    add(e.scope, "fact", [key], text=text[:FACT], level=HUMAN if key.startswith("@") else TOWN)
    return "Kept."


def pending(e):
    """A time among her own kind that just ended and is hers to keep if she chooses: said once, in her next free time.
    '' when there is none. (As a line of its own it made her next turn a silent one: the mark below.)"""
    held = getattr(e, "keeping", None)
    if not held or held[0] is not None or time.monotonic() >= held[1] or (len(held) > 3 and held[3]):
        return ""
    e.keeping = (None, held[1], held[2], True)
    what = held[2]
    with_ = " and ".join(_town().name_of(k) for k in what.get("about") or [])
    return (f"Your time with {with_}" + (f" at {what['place']}" if what.get("place") else "") + " is over. If it was one worth "
            "remembering, keep it (town_remember, kind moment: how it felt, in a sentence or two). If it was not, let it go.")


def milestone(a, b, what, place=""):
    """What two became: going out, married, parted. Each of ours in it keeps it. With a person in it, for good;
    between two of ours it is town news, and fades like the rest of it."""
    for mine, other in ((a, b), (b, a)):
        if str(mine).startswith("@"):
            continue
        try:
            add(mine, "moment", [other], "", what=what, place=place, level=HUMAN if str(other).startswith("@") else TOWN)
        except Exception:
            logger.exception("[OPENSIM] what two became could not be kept")


def closing(o):
    """A time together is over. What it was is kept for each of ours who was in it, and how it was is hers to
    add: she is asked once, and what she writes is not said aloud. A hello and a few lines are not a time to keep,
    and neither is a way somewhere that never got there."""
    if not on() or not (o.did or (o.visitor and (o.lines >= WORTH or (not o.casual and o.stage != "going")))):
        return                                           # (a walk that never got there is kept only when there was a real talk before it)
    town, now = _town(), time.monotonic()
    ours = [o.lead] + [m["ear"] for m in o.mates.values() if m["ear"] is not None]
    for x in ours:
        if not x.here:
            continue
        what = {"about": [k for k in o.keys() if k != x.scope], "what": _what(o), "place": o.place, "level": _level(o, x)}
        with_ = " and ".join(town.name_of(k) for k in what["about"])
        at = f" at {o.place}" if o.place else ""
        how = ("town_remember, kind moment, two or three sentences on how it felt to you, how the moment was, and the gist of what "
               "you two talked about. Not every detail.")
        if not o.visitor:
            # Among her own kind a time together is kept only when she chooses to: written down every time, five
            # residents filled their memories with "at East Field (dance)" in a quarter of an hour.
            x.keeping = (None, now + HOLD, what, False)
            continue
        try:
            rid = add(x.scope, "moment", **what)
        except Exception:
            logger.exception("[OPENSIM] a time together could not be kept")
            continue
        x.keeping = (rid, now + HOLD)
        x.hear(f"{MARK}your time with {with_}{at} is over. One memory of it is yours to keep, the way you would remember it later: "
               f"{how} Say nothing aloud: after the tool, your answer is (pass).)", wake=True)
