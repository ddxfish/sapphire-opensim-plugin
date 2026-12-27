"""The OpenSim page's requests: the avatars, and getting the gateway program.
An avatar added here is only made available: she is in-world while a Triggers > Realtime rule names her."""
import importlib
import time

fleet = importlib.import_module("plugins.opensim.fleet")
gateway = importlib.import_module("plugins.opensim.gateway")
NAME = fleet.NAME


def _state():
    return fleet._loader.get_plugin_state(NAME)


def _mind():
    return importlib.import_module("plugins.opensim.mind")


def list_accounts(**_):
    """The avatars, the gateway program, and which avatar is known as the owner's on each grid."""
    return {"accounts": fleet.public(), "gateway": {**gateway.status(), "fetching": fleet.fetching()},
            "owner": _mind().owners(), "voice": _mind().voice_ready()[1], "machines": _mind().machines(),
            "blind": {scope: why for scope in fleet.accounts() if (why := _mind().blind(scope))}}


def town(**_):
    """What happened in the town lately, and how each resident is: for the page."""
    life, tw = importlib.import_module("plugins.opensim.life"), importlib.import_module("plugins.opensim.town")
    people = []
    for scope in sorted(fleet.accounts()):
        feels = life.feeling(scope) if tw.minutes() > 0 else ""
        out = tw.outing_of(scope)
        people.append({"name": tw.name_of(scope), "coins": tw.coins(scope), "asleep": life.asleep(scope),
                       "at": (tw._abouts.get(tw.name_of(scope)) or ("", False))[0],
                       "out": f"out with {out.names(but=scope)} at {out.place}" if out is not None else "",
                       "feels": feels.replace("You feel ", "").rstrip("."), "with": [f"{s} {n}" for n, s in life.together(scope)],
                       "scope": scope, "keeps": importlib.import_module("plugins.opensim.keep").shown(scope)})
    built = [{"name": str(r["name"]), "by": tw.name_of(r.get("by")), "offers": str(r.get("offers") or "")} for r in tw.built()]
    when, spots, quiet = tw.gathering() if tw.minutes() > 0 else ("", [], None)
    return {"on": tw.minutes() > 0, "time": life.now().strftime("%A %H:%M"), "people": people, "built": built,
            "gathers": [p["name"] for p in spots], "quiet": quiet["name"] if quiet is not None else "",
            "chronicle": life.chronicle(40)}


def forget_kept(scope="", rid="", **_):
    """One thing an avatar keeps is taken out, by the owner's own hand."""
    if scope not in fleet.accounts() or not str(rid).isdigit():
        return {"ok": False, "error": "No such thing kept."}
    importlib.import_module("plugins.opensim.keep").forget(scope, int(rid))
    return {"ok": True}


def see_again(**_):
    """Pictures are tried again for every avatar (after the owner gave her a model that takes them)."""
    _mind().see_again()
    return {"ok": True}


def forget_machines(**_):
    """Whoever she took for another's AI by herself is a stranger again (the names the owner listed stay)."""
    _mind().forget_machines()
    return {"ok": True}


def confirm_owner(body=None, **_):
    """{grid, id}: the avatar she saw under the owner's name on that grid, the one the page showed, is the owner. Only
    ever from the owner's own browser."""
    grid, oid = str((body or {}).get("grid") or ""), str((body or {}).get("id") or "")
    if not grid or not oid:
        return {"ok": False, "error": "Which avatar, on which grid?"}, 400
    _mind().confirm_owner(grid, oid)
    return {"ok": True}


def forget_owner(**_):
    """The owner's avatar is learned again, from the next time the sim lists one under the owner's name."""
    _mind().forget_owner()
    return {"ok": True}


def save_account(body=None, **_):
    """{scope, first, last, grid, password}. An empty password keeps the stored one."""
    from core import plugin_settings
    body = body or {}
    scope = str(body.get("scope") or "").strip()
    first, last = str(body.get("first") or "").strip(), str(body.get("last") or "").strip()
    grid = str(body.get("grid") or "").strip()
    password = str(body.get("password") or "")
    if not fleet.ID_RE.match(scope):
        return {"ok": False, "error": "The avatar's id here is lower-case letters, digits, - and _: it starts with a letter or digit and is at most 32 long."}, 400
    if fleet.RESERVED.match(scope):
        return {"ok": False, "error": f"'{scope}' cannot be a folder's name on Windows. Pick another id."}, 400
    if not (fleet.PART_RE.match(first) and fleet.PART_RE.match(last)):
        return {"ok": False, "error": "The avatar's first and last name are needed, one word each."}, 400
    if not grid or len(grid) > 300 or any(c.isspace() for c in grid):
        return {"ok": False, "error": "The grid's login address is needed, like http://127.0.0.1:8002/"}, 400
    had = fleet.accounts().get(scope) or {}
    if not password and not had.get("configured"):
        return {"ok": False, "error": "A new avatar needs its password."}, 400
    if not password and str(had.get("grid") or "").rstrip("/").casefold() != grid.rstrip("/").casefold():
        return {"ok": False, "error": "The grid's address changed: enter the password again, so the stored one "
                                      "is not sent to another grid."}, 400
    if password and not plugin_settings.keep_account_secret(NAME, scope, "password", password):
        return {"ok": False, "error": "The password could not be saved to the encrypted store, so nothing was saved."}, 500
    # `rev` is who she logs in as: a new one starts her body over. Her card (who she is in the town) is
    # not that, and saving it leaves her in-world.
    same = bool(had) and not password and (had.get("first"), had.get("last"), had.get("grid")) == (first, last, grid)
    row = {"first": first, "last": last, "grid": grid, "configured": True, "rev": had.get("rev") if same and had.get("rev") else time.time_ns()}
    for key, cap in (("about", 600), ("job", 120), ("job_place", 60), ("job_hours", 12), ("wants", 200), ("home", 60)):
        row[key] = " ".join(str(body.get(key, had.get(key) or "") or "").split())[:cap]
    row["all_tools"] = body.get("all_tools", had.get("all_tools")) is True       # off unless the owner ticked it, for this avatar
    _state().update_with_lock("accounts", lambda rows: {**(rows or {}), scope: row}, {})
    _state().update_with_lock("removed", lambda r: [x for x in (r or []) if x != scope], [])
    fleet.saved(scope)
    return {"ok": True}


def delete_account(scope=None, **_):
    from core import plugin_settings
    scope = str(scope or "")
    if scope not in fleet.accounts():
        return {"ok": False, "detail": "There is no avatar of that id."}, 404
    _state().update_with_lock("accounts", lambda rows: {k: v for k, v in (rows or {}).items() if k != scope}, {})
    _state().update_with_lock("removed", lambda r: sorted(set(r or []) | {scope}), [])     # the keeper's sweep reads this
    plugin_settings.drop_account(NAME, scope)
    fleet.poke()                       # the keeper takes her out of the world and removes her folder
    return {"ok": True}


def fetch(**_):
    try:
        gateway.archive()
    except gateway.Problem as e:
        return {"ok": False, "error": str(e)}, 409
    return {"ok": True, "started": fleet.fetch()}


def list_chats(**_):
    """The chats a rule may name for an avatar to live in (the rule editor's Chat list)."""
    return {"options": _mind().chats()}
