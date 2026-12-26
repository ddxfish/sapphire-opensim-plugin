"""Clothes: an outfit from a shop's board, and the ones she owns.

A clothes shop in-world is a wall of boards, each named "outfit: <name>". Touching one gives her a folder of that
name with the clothes in it; her gateway puts a whole folder on in one change. So wearing an outfit is: find the
board near her (or the folder she already has), touch, wait for the folder, wear it. What she owns is what is
in her inventory: nothing is written down here but which outfit each avatar has on, so that no two wear the same.

Everyone arrives in the same plain shirt and trousers ("Default Shirt", "Default Pants"). Until she has picked
something of her own, her free time opens with that (Krem: "a hard nudge to get off the default outfits, and to
pick something unique"). With a person at the shop she tries on what they ask for ("go shopping with sapphire and
tell her to try on an outfit")."""
import importlib
import logging
import re
import time

fleet = importlib.import_module("plugins.opensim.fleet")
Problem = fleet.Problem
logger = logging.getLogger(__name__)

PREFIX = "outfit:"                # how a board, and the folder it gives, is named
REACH = 28                        # metres: her gateway touches within 30
WAIT = 12                         # seconds a board may take to hand its folder over
LOOKED = 600                      # seconds what she has on is taken as known before her gateway is asked again
SHOP = "shop"                     # the word in a place's Offers that says clothes are to be had there

_boards = {}                      # every board any of ours has seen: {name casefold: {"name", "id", "position"}}


def _mind():
    return importlib.import_module("plugins.opensim.mind")


def _town():
    return importlib.import_module("plugins.opensim.town")


def _state():
    return fleet._loader.get_plugin_state(fleet.NAME)


def _plain(name):
    """An outfit's name as she says it: 'outfit: sailor in red' -> 'sailor in red'."""
    name = " ".join(str(name or "").split()).strip("'" + '"')
    return name[len(PREFIX):].strip() if name.casefold().startswith(PREFIX) else name


def _call(e, path, body=None, get=False, timeout=8):
    try:
        code, got = e.body.call(path, body, get=get, timeout=timeout)
    except OSError:
        raise Problem("Your avatar's gateway is not answering.")
    if code != 200:
        raise Problem(str(got.get("error") or f"That did not work ({code})."))
    return got


def has_on(e, fresh=False):
    """(the names of the clothes she has on, True when they are the ones everyone arrives in). Asked of her
    gateway now and then, not at every turn."""
    known = getattr(e, "clothes", None)
    if known and not fresh and time.monotonic() - known[0] < LOOKED:
        return known[1], known[2]
    try:
        code, st = e.body.call("status", get=True, timeout=4)
    except OSError:
        code, st = 0, {}
    if code != 200 or not isinstance(st.get("wearing"), list):
        e.clothes = (time.monotonic(), known[1] if known else [], known[2] if known else False)     # not asked again at every turn
        return e.clothes[1], e.clothes[2]                # not known: she is not sent shopping on a guess
    clothes = [str(w.get("name") or "") for w in st["wearing"] if isinstance(w, dict) and w.get("kind") == "clothing"]
    plain = all(c.casefold().startswith("default ") for c in clothes)
    e.clothes = (time.monotonic(), clothes, plain)
    return clothes, plain


def worn():
    """{outfit name casefold: the avatar who has it on} for every avatar the owner still has."""
    try:
        got = _state().get("outfits", {}) or {}
    except Exception:
        return {}
    town, have = _town(), fleet.accounts()
    return {str(name).casefold(): town.name_of(scope) for scope, name in got.items() if scope in have and name}


def mine(scope):
    try:
        return str((_state().get("outfits", {}) or {}).get(scope) or "")
    except Exception:
        return ""


def owned(e, timeout=20):
    """The outfits in her inventory: [{name, id}]."""
    got = _call(e, "inventory_find", {"name": PREFIX, "type": "folder"}, timeout=timeout)
    return [{"name": _plain(f.get("name")), "id": str(f.get("id") or "")} for f in got.get("folders") or []
            if isinstance(f, dict) and str(f.get("name") or "").casefold().startswith(PREFIX) and f.get("id")]


def boards(e):
    """The boards near her, nearest first: [{name, id, distance}]. Her gateway lists the 40 nearest things."""
    got = _call(e, "look", {"radius": REACH})
    out = []
    for o in got.get("objects") or []:
        if isinstance(o, dict) and str(o.get("name") or "").casefold().startswith(PREFIX) and o.get("id"):
            row = {"name": _plain(o["name"]), "id": str(o["id"]), "distance": o.get("distance"), "position": o.get("position")}
            _boards[row["name"].casefold()] = row
            out.append(row)
    return out


def _pick(want, rows, taken):
    """The one of these outfits she means: its name, else every word of what she said in it. Of several that
    fit, one nobody else has on, the plainest name first."""
    low = " ".join(re.sub(r"[^\w ]+", " ", _plain(want).casefold()).split())
    if not low:
        return None
    exact = [r for r in rows if r["name"].casefold() == low]
    words = low.split()
    fits = exact or [r for r in rows if all(w in r["name"].casefold().split() or w in r["name"].casefold() for w in words)]
    fits.sort(key=lambda r: (r["name"].casefold() in taken, len(r["name"])))
    return fits[0] if fits else None


def listing(e):
    """What there is to wear, as words: what she has on, what she owns, what hangs near her."""
    town = _town()
    clothes, plain = has_on(e, fresh=True)
    have, near, taken = owned(e), boards(e), worn()
    on = mine(e.scope)
    parts = [("You are in the plain clothes everyone arrives in." if plain else
              f"You have on {on}: {', '.join(clothes)}." if on else f"You have on: {', '.join(clothes) or 'nothing much'}.")]
    if have:
        parts.append("Outfits you own (you can put one on anywhere): " + ", ".join(h["name"] for h in have) + ".")
    free = [b["name"] for b in near if taken.get(b["name"].casefold(), e.who) == e.who]
    here = town.where(e)
    if not near and any(p["name"] == here for p in town.places() if SHOP in town._offers(p)):
        e.no_boards = time.monotonic()                   # in the shop, and nothing hangs here (nudge: she is not sent again for a while)
    n = _mind()._n                                       # (a board's name is whatever its maker typed: words, never a mark of ours)
    if near:
        parts.append(f"On the boards near you ({len(near)}): " + ", ".join(n(x) for x in free[:40]) + ". opensim_wear with a name puts it on you.")
        theirs = sorted({f"{b['name']} ({taken[b['name'].casefold()]})" for b in near if b["name"].casefold() in taken and taken[b["name"].casefold()] != e.who})
        if theirs:
            parts.append("Somebody else's already: " + ", ".join(theirs) + ".")
    elif not have:
        shops = [p["name"] for p in town.places() if SHOP in town._offers(p) and p["name"] != here]
        parts.append("There are no outfits where you stand." + (f" The clothes shop is {' and '.join(shops)}: go there first (opensim_go)." if shops else ""))
    return " ".join(parts)


def wear(e, what):
    """The opensim_wear tool. Returns the words she is told. Raises Problem."""
    town, life = _town(), importlib.import_module("plugins.opensim.life")
    if not " ".join(str(what or "").split()):
        return listing(e)
    if getattr(e, "riding", False):
        raise Problem("You are on a ride: it brings you back first.")
    taken = {k: v for k, v in worn().items() if v != e.who}
    have = owned(e)
    hit = _pick(what, have, taken)
    near = [] if hit is not None else boards(e)
    board = None if hit is not None else _pick(what, near, taken)
    if hit is None and board is None:
        seen = _pick(what, list(_boards.values()), taken)
        if seen is not None:
            raise Problem(f"'{seen['name']}' hangs on a board you are not near enough to touch. Go up to it, in the shop, and try again.")
        raise Problem(f"No outfit called '{' '.join(str(what).split())[:60]}' is yours or on a board near you. " + listing(e))
    name = (hit or board)["name"]
    if name.casefold() in taken:
        raise Problem(f"{taken[name.casefold()]} has {name} on. Yours should be nobody else's: pick another one.")
    if hit is None:                                          # hers by touching its board: it hands her a folder of that name
        _call(e, "touch", {"id": board["id"]})
        end = time.monotonic() + WAIT
        while hit is None and time.monotonic() < end:
            e.stop.wait(1)
            try:
                hit = next((h for h in owned(e, timeout=5) if h["name"].casefold() == name.casefold()), None)
            except Problem:
                continue                                 # one slow answer is not the end of it: the board has handed it over
        if hit is None:
            raise Problem(f"The board did not hand you {name}. Step closer to it and try again.")
    st = _call(e, "status", get=True, timeout=5)
    wearing = [w for w in st.get("wearing") or [] if isinstance(w, dict)]
    attached = any(w.get("kind") == "attachment" for w in wearing)
    # A whole change of clothes in one go. With something attached to her (a mesh body, hair) a plain replace
    # would take that off too: then the new clothes go on over, and the old ones come off one by one.
    got = _call(e, "wear_outfit", {"folder_id": hit["id"], "mode": "add" if attached else "replace"}, timeout=40)
    new = [str(n) for n in got.get("worn") or []]
    if attached:
        for w in wearing:
            if w.get("kind") == "clothing" and w.get("name") not in new and w.get("item_id"):
                try:
                    e.body.call("take_off", {"item_id": w["item_id"]}, timeout=10)
                except OSError:
                    pass
    e.clothes = (time.monotonic(), new, False)
    _state().update_with_lock("outfits", lambda rows: {**(rows if isinstance(rows, dict) else {}), e.scope: name}, {})
    life.log(f"{e.who} put on {name}")
    spot = town.where(e)
    with_ = life._outing(e, "trying on clothes", spot) if town.outing_of(e) is not None else ""
    seen = town.others(e, reach=12)
    return (f"You have {name} on now: {', '.join(new) or 'its clothes'}. It shows in a few seconds."
            + (f" Ask {seen[0]['name']} what they think, and turn round for them." if seen else "") + with_)


def nudge(e):
    """Her free time's opening while she is still in what everyone arrives in. '' once she has clothes of her own."""
    if not _mind()._settings().get("pick_clothes", True) or mine(e.scope):
        return ""                                        # the owner dresses her, or likes her as she came; or she has picked already
    if time.monotonic() - getattr(e, "no_boards", -1e9) < 6 * 3600:
        return ""                                        # the shop had nothing hanging in it: not an errand for every free hour
    try:
        clothes, plain = has_on(e)
    except Exception:
        return ""
    if not plain or not clothes:
        return ""
    town = _town()
    shops = [p for p in town.places() if SHOP in town._offers(p)]
    if not shops:
        return ""
    here = town.where(e)
    if any(p["name"] == here for p in shops):
        return ("You are in the clothes shop, still in the plain shirt and trousers every newcomer arrives in, the same as "
                "everybody else. Pick an outfit that is yours and nobody else's, now: opensim_wear with no name lists what "
                "hangs here, opensim_wear with a name puts it on.")
    return ("You are still in the plain shirt and trousers every newcomer arrives in, the same as everybody else. Before "
            f"anything else: go to {shops[0]['name']} (opensim_go) and pick an outfit that is yours and nobody else's "
            "(opensim_wear).")
