"""Where an avatar lives, and how what she hears becomes her turns.

Where she lives is on her rule (Triggers > Realtime, field Chat). Left empty, it is a chat of her own,
`opensim-<id>`, born apart from the owner's life the way a Discord voice chat is: her body's tools only, every
Mind scope set to the chat's own name, then the rule's prompt, tools and model whenever the rule changes. A
chat the owner picks is used as it is, with its own prompt, tools and memory. In both, her body's tools ride
on the chat as an extra toolset while she lives there, and come off a picked chat again when she leaves.

Hearing: one thread per avatar long-polls her gateway's /events and one more runs her turns. Most events are
only written down. The ones that wake her become a turn through the inbox, whose text is everything she
heard since her last turn, and whose answer is said in local chat. A private message is a turn of its own:
only that sender's lines, answered to that sender, never mixed with what was said aloud.

Who answers a line of chat (Krem, 2026-12-24): a line that names one of the owner's avatars (her full name, or
a first name, which names every avatar that carries it) wakes only her;
any other line from a person wakes every avatar that heard it, nearest first and one after another, so a
later one has heard the earlier answers and may pass. A line or a private message from one of the owner's
own avatars wakes nobody unless it names her, twice in a row at most: nothing else stops two of them
answering each other for ever.

The fence (hooks/fence.py reads it): every turn started here carries a mark in its context (`turn_mark`),
which the inbox copies into the turn. The turn is free only when its cue holds a line of the owner's and
nothing of anyone else's, or, in her own chat, when the owner ticked Allow all tools on that avatar. Any other
turn has her body's and the town's tools and nothing more: a picked chat may hold the owner's whole toolset and
memory, and her own chat whatever toolset her rule names. Her own events
alone (a walk that ended) are not the owner's word: "walk there, and when it ends do X" would be a way in.

The owner is an avatar id, pinned per grid the first time the sim lists exactly one avatar under the name
in the plugin's `owner` setting. A name is never proof by itself.

Everything in an event's text, every name and every caption is something a stranger typed."""
import base64
import collections
import contextvars
import importlib
import json
import logging
import queue
import re
import shutil
import threading
import time

from core import acting

fleet = importlib.import_module("plugins.opensim.fleet")
Problem = fleet.Problem
logger = logging.getLogger(__name__)

NAME = fleet.NAME
OWN_TOOLSET = "plugin_opensim_opensim_tools"      # the toolset core makes of tools/opensim_tools.py
TOWN_TOOLSET = "plugin_opensim_town_tools"        # and of tools/town_tools.py: the board, coins, her notes
CARRIED = (OWN_TOOLSET, TOWN_TOOLSET)             # what rides on the chat she lives in as extra toolsets
TOWNIE = "opensim_townie"                         # the plugin's own prompt (prompts/monoliths.json): a resident, nobody's assistant
BODY_TOOLS = frozenset((                          # the fence lets these through and nothing else (a test holds
    'opensim_status', 'opensim_say', 'opensim_im', 'opensim_go', 'opensim_follow', 'opensim_stop',   # it to the tool file)
    'opensim_teleport', 'opensim_sit', 'opensim_look', 'opensim_view', 'opensim_touch', 'opensim_answer',
    'opensim_anim', 'opensim_wear'))
PASS = "(pass)"
GATHER = 0.4                    # seconds one line's copies are gathered from every avatar that heard it
SETTLE = 1.0                    # seconds after the avatar before her has answered: those words reach her first
ROUND_WAIT = 60                 # seconds she waits for the avatar before her in a round, at most
BOT_HOPS = 2                    # avatar-to-avatar lines that may wake an avatar before a person has to speak
QUEUE_WAIT = 180                # seconds a cue waits for its chat to be free before it goes back to her ear
TURN_WAIT = 600                 # seconds a turn that started may take before its answer is no longer said
KEEP = 60                       # lines kept for her next turn
FAR = 25                        # metres: tagging along, farther than this from whom she follows she teleports to them
EARSHOT = 20                    # metres ordinary speech carries in-world: the owner's own voice reaches as far
REST = 3                        # seconds between two turns that someone other than the owner started
BUDGET = (10, 60)               # and at most this many of them in this many seconds
FOLD = ("arrived", "left", "object_chat", "object_im", "friend_online", "friend_offline", "script_error",
        "inventory_received", "friend_response")
WAKE = ("im", "dialog", "permission_request", "friend_offer", "teleport_offer", "teleport_request",
        "alert", "follow_lost", "follow_blocked")

# On a turn this plugin started: {"scope": avatar id, "free": bool}. Set before the item is queued; the
# inbox runs the turn, and every tool call of it, in a copy of that context. The copy holds this same
# dict, so her tools write on it what she already sent during the turn: "said" (aloud) and "told" (the
# names she sent a private message to). One answer a turn: what she sent with a tool is not sent again.
turn_mark = contextvars.ContextVar("opensim_turn", default=None)

_ears = {}                      # avatar id -> Ear
_lock = threading.Lock()
_lines = {}                     # (speaker id, text) -> {"ev", "hearers": {avatar id: Ear}} while its copies are gathered
_hops = 0                       # avatar-to-avatar wakes since a person last spoke
_hops_at = 0.0                  # when the last of them was (another's AI: after the cooldown a line or two may pass again)
# Other people's AIs. Two installs each put a Sapphire on one grid: each took the other for a person, every line was
# "a visitor spoke", and a visitor is always answered. Each also typed her line and then spoke it, so the other had
# every sentence twice. Thirty answers in a few seconds, on cloud models, with the voices queued behind them.
# So an AI run by someone else is told from a person, four ways: what this plugin's avatars type ends in a mark
# nobody sees (SIGN); the owner lists a name (`machines`); it types a line and then speaks the same words, as a
# gateway does (voice.py); or it is whom she answered when the breaker went (BREAK). Once known it is held to what
# our own avatars are held to among themselves: its line wakes her only when it is for her, twice, and then not
# until a person speaks or the cooldown has passed. What she says back is typed, never voiced, and its voice is
# never listened to. She does not greet it, court it, or count it as company.
SIGN = "\u200b\u200b"            # ends every line our avatars type: two zero-width spaces. A viewer shows nothing, and no
                                # person types them. (A space or a no-break space at the end is cut off on the way.)
DISCLOSED = "you are chatting with an ai-controlled avatar."     # what a gateway of ours tells whom its avatar first writes to
_machines = {}                  # (grid key, avatar id) -> the name they wear: worked out by her, kept while Sapphire runs
_typed = {}                     # speaker id -> [(when, the words)] of what they typed in the last half minute
BREAK = (16, 120)               # this many answers to others in this many seconds, and she goes quiet for the cooldown
STALE = 45                      # seconds a line may wait for her voice before it stays typed only
NUDGE = (8, 60)                 # this many turns that are not her user's in this many seconds, and she is told what that may mean
CHAIN = 2                       # turns in a row that what came of her own doing may start (a walk ended, she lost whom she followed)
FLOOR = 8                       # seconds she waits for another of ours near her to finish speaking


def _system():
    from core.api_fastapi import get_system
    return get_system()


def _town():
    return importlib.import_module("plugins.opensim.town")       # it reads this module: asked for late


def _hearing():
    return importlib.import_module("plugins.opensim.voice")      # live voice, heard. It reads this module too


def _state():
    return fleet._loader.get_plugin_state(NAME)


def _settings():
    try:
        return fleet._loader.get_plugin_settings(NAME) or {}
    except Exception:
        return {}


def owner_name():
    return " ".join(str(_settings().get("owner") or "").split())


def all_tools(scope):
    """The owner's second switch, per avatar: every turn in her own chat may use every tool her rule names."""
    return bool((fleet.accounts().get(scope) or {}).get("all_tools"))


def cooldown():
    """The owner's cooldown, in seconds: how long she leaves other AIs unanswered after two answers, and how long she
    goes quiet when she has answered too many times in too short a while."""
    try:
        return min(240.0, max(1.0, float(_settings().get("cooldown_minutes", 5) or 5))) * 60
    except (TypeError, ValueError):
        return 300.0


def machine(grid, fid, name):
    """An AI run by someone else: not one of ours, and not a person. Never the owner, whatever is written where."""
    fid = str(fid or "")
    if fid and fid == owner_id(grid):
        return False
    if fid and (_grid_key(grid), fid) in _machines:
        return True
    low = " ".join(str(name or "").split()).casefold()
    return bool(low) and low in {" ".join(n.split()).casefold() for n in re.split(r"[,;\n]+", str(_settings().get("machines") or ""))}


def flag_machine(grid, fid, name, why):
    key = (_grid_key(grid), str(fid or ""))
    if not key[1] or key in _machines or key[1] == owner_id(grid) or _sister(None, key[1], name, grid) is not None \
            or key[1] in {b.agent_id for b in list(fleet._bodies.values())}:      # (one of ours whose ear is not up yet)
        return False
    _machines[key] = " ".join(str(name or "").split())[:60]
    while len(_machines) > 200:
        _machines.pop(next(iter(_machines)))
    logger.warning(f"[OPENSIM] {_n(name)} is taken for an AI run by someone else ({why}): from now on answered a line or two "
                   "when it speaks to her, in typed chat, and no more")
    fleet.poke()                                         # her gateways are told not to listen to its voice
    return True


def machines():
    """For the page: the names she worked out by herself."""
    return sorted(set(_machines.values()))


def machine_ids(grid):
    return sorted(i for (g, i) in list(_machines) if g == _grid_key(grid))


def forget_machines():
    _machines.clear()
    fleet.poke()


def signed(text):
    """A line of hers as it goes into the world: with the mark that says a program wrote it. Not a lone gesture
    word ("/wave"): her gateway knows those by the whole of them."""
    text = str(text or "")
    if not text.strip() or (text.lstrip().startswith("/") and len(text.split()) == 1):
        return text
    return text + SIGN


def fenced():
    """True inside a turn started here that is not free. A mark that cannot be read is a fenced turn."""
    mark = turn_mark.get()
    return mark is not None and not (isinstance(mark, dict) and mark.get("free") is True)


# --- who the owner is ------------------------------------------------------------------

def _grid_key(grid):
    return str(grid or "").strip().rstrip("/").casefold()


def owner_id(grid):
    """The avatar id pinned as the owner on this grid, or ''. A pin made under another name does not count."""
    name = owner_name().casefold()
    if not name:
        return ""
    try:
        pins = _state().get("owner_ids", {}) or {}
    except Exception:
        return ""
    pin = pins.get(_grid_key(grid)) if isinstance(pins, dict) else None
    # Seen under the owner's name is not yet the owner: on a grid where the owner has no account, anyone may
    # register that name and walk up. The owner says "that is me" on the plugin's page (`sure`).
    if isinstance(pin, dict) and str(pin.get("name") or "").casefold() == name and pin.get("sure") is True:
        return str(pin.get("id") or "")
    return ""


def _pin_owner(e, avatars):
    """The sim's own list of who is here names exactly one avatar as the owner: that id is the owner on this
    grid from now on. Never replaced by a later sighting: a region's owner can make an avatar of any name."""
    name = owner_name()
    if not name:
        return
    try:
        had = (_state().get("owner_ids", {}) or {}).get(_grid_key(e.grid))
    except Exception:
        return
    seen = isinstance(had, dict) and had.get("id") and str(had.get("name") or "").casefold() == name.casefold()
    if seen and had.get("sure") is True:
        return                                           # the owner said so: never replaced by a later sighting
    ids = {str(a.get("id")) for a in avatars or [] if isinstance(a, dict) and a.get("id")
           and " ".join(str(a.get("name") or "").split()).casefold() == name.casefold()}
    if len(ids) > 1:
        logger.warning("[OPENSIM] more than one avatar here carries the owner's name: none is taken as the owner")
    if len(ids) != 1:
        return
    key, oid = _grid_key(e.grid), ids.pop()
    if seen and had.get("id") == oid:
        return                                           # the same one, still waiting for the owner's word

    def put(pins):
        pins = dict(pins) if isinstance(pins, dict) else {}
        now = pins.get(key)
        if not (isinstance(now, dict) and now.get("sure") is True and str(now.get("name") or "").casefold() == name.casefold()):
            pins[key] = {"id": oid, "name": name, "sure": False}     # (unconfirmed: whoever carries the name NOW, not whoever came first)
        return pins

    _state().update_with_lock("owner_ids", put, {})
    logger.info(f"[OPENSIM] an avatar under the owner's name was seen on {e.scope}'s grid: the page asks the owner whether it is them")
    try:
        from core.notify import notify
        notify("OpenSim: is that your avatar?", level="info", source=NAME, key=f"opensim-owner-{key}",
               body=f"An avatar called {name} is near one of yours. Say so in Settings > Plugins > OpenSim, and she knows you there.")
    except Exception:
        pass


def owners():
    """For the page: [{grid, name, id}] of the pins that count now."""
    try:
        pins = _state().get("owner_ids", {}) or {}
    except Exception:
        return []
    name = owner_name().casefold()
    return [{"grid": g, "name": str(p.get("name") or ""), "id": str(p.get("id") or ""), "sure": p.get("sure") is True}
            for g, p in sorted(pins.items()) if isinstance(p, dict) and name and str(p.get("name") or "").casefold() == name]


def confirm_owner(grid, oid=None):
    """The owner's word, from the page: the avatar seen under their name on this grid is them. With `oid`: only if
    that is still the one the page showed when they pressed the button."""
    want = _grid_key(grid)

    def put(pins):
        return {g: ({**p, "sure": True} if isinstance(p, dict) and g == want and oid in (None, p.get("id")) else p)
                for g, p in (pins if isinstance(pins, dict) else {}).items()}

    _state().update_with_lock("owner_ids", put, {})


def forget_owner():
    _state().update_with_lock("owner_ids", lambda pins: {}, {})


# --- where she lives -------------------------------------------------------------------

def own_chat(scope):
    from core.chat.history import sanitize_chat_name
    return sanitize_chat_name(f"opensim-{scope}")


def _write(sm, chat, patch):
    """One write to a chat's settings, and the page is told (the sidebar would go on showing the old ones)."""
    if not sm.set_named_chat_settings(chat, patch, touch_updated=False):
        return False
    try:
        from core.event_bus import publish, Events
        publish(Events.CHAT_SETTINGS_CHANGED, {"chat": chat, "settings": dict(patch), "origin": None})
    except Exception as e:
        logger.debug(f"[OPENSIM] the page was not told of a chat's new settings: {e}")
    return True


def open_to_world(chat):
    """An ordinary chat that is there and not private. Asked again the moment a turn is about to run."""
    try:
        s = _system().llm_chat.session_manager.read_chat_settings(chat)
    except Exception:
        return False
    return isinstance(s, dict) and not s.get("private_chat") and not s.get("mode")


def home(scope, task):
    """The chat this avatar lives in under this rule, made ready. Raises Problem with words for the page:
    with no chat to live in she is out of the world (fleet._tend)."""
    from core.chat.function_manager import scope_setting_keys
    sm = _system().llm_chat.session_manager
    tc = (task or {}).get("trigger_config") or {}
    named = str(tc.get("chat") or "").strip()
    if named:
        s = sm.read_chat_settings(named)
        if s is None or s.get("private_chat"):               # no name here: this text is on a read route
            raise Problem("The chat her rule names is not there now, or it is locked or private. What is said "
                          "in-world is public, so she stays out of the world until her rule names an ordinary chat.")
        if s.get("mode") or s.get("archived"):
            raise Problem(f"Her rule names '{named}', which is a chat room, a game or an archived chat. Pick an "
                          "ordinary chat.")
        extras = list(s.get("extra_toolsets") or [])
        add = [t for t in CARRIED if t != s.get("toolset") and t not in extras]
        if add and not ((s.get("toolset") == OWN_TOOLSET or OWN_TOOLSET in extras) and named not in (_state().get("carried", []) or [])):
            # written down BEFORE the chat is touched: a record with nothing behind it is tidied away,
            # a chat left carrying her tools with no record never would be. A chat the owner gave her
            # tools by hand is theirs: nothing is added to it and nothing is ever taken off it.
            _state().update_with_lock("carried", lambda c: sorted(set(c or []) | {named}), [])
            if not _write(sm, named, {"extra_toolsets": extras + add}):
                raise Problem(f"Her OpenSim tools could not be added to the chat '{named}'.")
        return named
    chat = own_chat(scope)
    s = sm.read_chat_settings(chat)
    if s is None:
        # An outside line. Born from the owner's chat defaults it would answer strangers from the owner's
        # memories, with the owner's tools and the owner's own notes to the model: all set at birth.
        birth = {key: chat for key in scope_setting_keys()}
        birth.update(toolset=OWN_TOOLSET, extra_toolsets=[], custom_context="", ghost_context="", opensim_born=True)
        if not _system().llm_chat.create_chat(chat, settings=birth):
            raise Problem(f"Her own chat '{chat}' could not be made (a locked chat may hold that name).")
        s = sm.read_chat_settings(chat) or {}
    if not (s.get("opensim_born") or s.get("opensim_isolated")):
        raise Problem(f"A chat named '{chat}' is already there and was not made for this avatar. Rename or delete "
                      "it, or pick it as the Chat on her rule.")
    if s.get("private_chat"):
        raise Problem("Her own chat was made private. What is said in-world is public, so she stays out of the "
                      "world until it is an ordinary chat again.")
    updates = {key: chat for key in scope_setting_keys() if key not in s}      # a scope a plugin added since
    if not s.get("opensim_isolated"):
        # Once, after the birth: every scope the chat came to carry, registered or not (the chat defaults hold
        # scopes no plugin registers, and the first flight found two of them still on the owner's). Once, so a
        # scope the owner points elsewhere in the sidebar later stays where they put it.
        updates.update({key: chat for key in s if key.endswith("_scope")})
        updates["opensim_isolated"] = True
    toolset = str((task or {}).get("toolset") or "").strip()
    toolset = toolset if toolset and toolset != "none" else OWN_TOOLSET
    prompt = str((task or {}).get("prompt") or "").strip()
    provider = str((task or {}).get("provider") or "").strip() or "auto"
    model = str((task or {}).get("model") or "").strip() if provider != "auto" else ""
    who = _town().persona(scope)                         # her card on the plugin's page: who she is in this chat
    if who and prompt in ("", "default"):
        # The rule's untouched prompt is the owner's own, and what it says about the owner a townie would
        # say to anyone in-world (first flight of town life: one named Krem aloud). A resident with a card
        # gets the plugin's neutral prompt; a prompt the owner chose on the rule is the owner's choice.
        prompt = TOWNIE
    stamp = json.dumps([toolset, prompt, provider, model, who])
    if s.get("opensim_rule") != stamp:
        # The rule and her card shape her chat when one of them changes, in both directions: tools the rule
        # gave her and then took away go. Between two changes, what the owner sets in the sidebar stays.
        updates.update(toolset=toolset, llm_primary=provider, llm_model=model, custom_context=who, opensim_rule=stamp)
        if prompt:
            updates["prompt"] = prompt
    extras = list(s.get("extra_toolsets") or [])
    add = [t for t in CARRIED if t != updates.get("toolset", s.get("toolset")) and t not in extras]
    if add:
        updates["extra_toolsets"] = extras + add                  # whatever toolset the rule gave her, she has her body
    if updates and not _write(sm, chat, updates):
        raise Problem(f"Her own chat '{chat}' could not be set up, so she stays out of the world.")
    return chat


def _strip(sm, chat):
    """Her toolset off a chat's extras. False when the write failed."""
    s = sm.read_chat_settings(chat)
    if s is not None and set(CARRIED) & set(s.get("extra_toolsets") or []):
        return _write(sm, chat, {"extra_toolsets": [x for x in s["extra_toolsets"] if x not in CARRIED]})
    return True


def tidy(lived_in):
    """Her tools come off every picked chat no avatar lives in now. `lived_in`: the chats of the avatars the
    keeper holds. Called after every look's tending, so a crash or a kill between adding and leaving is repaired."""
    state = _state()
    for chat in list(state.get("carried", []) or []):
        if chat in lived_in:
            continue
        try:
            if not _strip(_system().llm_chat.session_manager, chat):
                continue                                 # kept on the list: tried again at the next look
            state.update_with_lock("carried", lambda c: [x for x in (c or []) if x != chat], [])
        except Exception as e:
            logger.warning(f"[OPENSIM] her tools could not be taken off a chat she left: {type(e).__name__}")


def renamed(old, new):
    """A picked chat was renamed: her tools come off it under its new name. Her rule still names the old one,
    so the keeper takes her out of the world and says so on the page."""
    state = _state()
    if old not in (state.get("carried", []) or []):
        return
    if _strip(_system().llm_chat.session_manager, new):
        state.update_with_lock("carried", lambda c: [x for x in (c or []) if x != old], [])
    fleet.poke()


def chats():
    """The chats an avatar may live in: ordinary ones. Not private, not a room, a seat, a game or an archived
    one, and not another avatar's own."""
    out = []
    try:
        for c in _system().llm_chat.list_chats():
            name = c.get("name") if isinstance(c, dict) else None
            if not name or c.get("mode") or c.get("private_chat") or c.get("archived") or name.startswith("opensim-"):
                continue
            out.append(name)
    except Exception as e:
        logger.warning(f"[OPENSIM] the chats could not be listed: {e}")
    return sorted(out)


# --- one avatar's ears -----------------------------------------------------------------

Job = collections.namedtuple("Job", "kind to lines done name", defaults=("",))   # lines: [(text, whose)], whose = owner | other | own


class Ear:
    """What one avatar has heard since her last turn, the thread that listens and the thread that turns."""

    def __init__(self, body, who, chat, own, grid=""):
        self.body, self.scope, self.who, self.chat, self.own, self.grid = body, body.scope, who, chat, own, grid
        self.lock = threading.Lock()
        self.said = collections.deque(maxlen=KEEP)     # what was said aloud around her, and what happened
        self.ims = collections.OrderedDict()           # sender id -> that sender's private lines
        self.im_names = {}                             # sender id -> the name they wear
        self.wake_said = False                         # something in `said` wants her turn
        self.wake_ims = []                             # the senders whose private lines want one, oldest first
        self.after = None                              # a round: the Event of the avatar who answers before her
        self.done = []                                 # Events to set when her next spoken turn is over
        self.wake = threading.Event()
        self.pending = {}                              # kind -> {sender id: event} waiting for opensim_answer
        self.asked = {}                                # name -> id of those who asked to come to her
        self.tag = None                                # whom she follows: {id, name, teleport, distance, lost} (tag-along)
        self.heading = None                            # the place she is walking to: (name, position). A blocked walk hops there
        self.lately = collections.deque(maxlen=14)     # the words of her last sentences said aloud (mind.fresh)
        self.seat = ""                                 # what she last sat on, by its name
        self.riding = False                            # on a ride: from getting in until it is back (town._ride)
        self.ride = None
        self.tag_looked = 0.0
        self.moving = threading.Lock()                 # one tag-along reflex at a time
        self.position = None
        self.region = ""
        self.quiet_until = 0.0                         # after a login everyone "arrives": not worth a line each
        self.turns = collections.deque(maxlen=BUDGET[0])   # when the last turns other people started began
        self.rest_until = 0.0
        self.voice = queue.Queue(maxsize=4)            # what she said aloud, waiting to be heard as her voice
        self.spoke = collections.deque(maxlen=8)       # [began, ended, her words] of what she said by voice (voice.py: her echo)
        self.speaking = False                          # her voice is sounding now (ours near her wait their turn)
        self.answers = collections.deque(maxlen=BREAK[0])      # when her last turns for anyone but the owner began
        self.callers = collections.deque(maxlen=BREAK[0])      # (when, id, name) of who typed the lines those turns were for
        self.hush_until = 0.0                          # quiet until then: too many answers in too short a while
        self.nudged = -1e9                             # when she was last told she is answering very fast
        self.chain = 0                                 # turns in a row that her own doings started: nobody spoke between them
        self.busy = False                              # a turn of hers is running (town.py: no free time meanwhile)
        self.failed = (0, "")                          # turns of hers that failed in a row, and why (the page says so)
        self.last_person = 0.0                         # when a person last spoke near her
        self.life_at = 0.0                             # when her next free-time turn is due (town.py sets it)
        self.parcel = (None, "")                       # where the region's parcel name was last read, and the name
        self.stop = threading.Event()
        self.threads = []

    @property
    def id(self):
        return self.body.agent_id                      # her avatar id on the grid, from her login

    @property
    def owner_id(self):
        return owner_id(self.grid)

    @property
    def here(self):
        return self.body.state == "in" and not self.stop.is_set()

    def hear(self, line, whose="own", wake=False):
        with self.lock:
            self.said.append((line, whose))
            if wake:
                self.chain = 0
                self.wake_said = True
                self.wake.set()

    def result(self, line):
        """What came of something she did herself: a walk that ended short, someone she followed and lost. It may
        start a turn, CHAIN times in a row. Blue, 2026-12-26, alone with her user: a walk failed, she said so and
        tried again, that failed, she said so... a sentence every few seconds, her own doings driving her and
        nothing to stop them. After that it is written down for her next turn, and someone else has to start it."""
        with self.lock:
            self.chain += 1
            if self.chain > CHAIN:
                self.said.append((line, "own"))
                return False
            if self.chain == CHAIN:
                line += (" (That is twice running. Nothing of this kind starts a turn of yours again until someone "
                         "speaks to you: say where you stand in a sentence if someone is waiting on you, and leave it.)")
            self.said.append((line, "own"))
            self.wake_said = True
            self.wake.set()
            return True

    def hear_im(self, sender, line, whose, wake, name=""):
        with self.lock:
            self.im_names[sender] = name
            while len(self.im_names) > 40:
                self.im_names.pop(next(iter(self.im_names)))
            lines = self.ims.get(sender)
            if lines is None:
                while len(self.ims) >= 20:             # senders who never woke her do not pile up
                    old, _ = self.ims.popitem(last=False)
                    if old in self.wake_ims:
                        self.wake_ims.remove(old)
                lines = self.ims[sender] = collections.deque(maxlen=KEEP)
            lines.append((line, whose))
            if wake:
                self.chain = 0
                if sender not in self.wake_ims:
                    self.wake_ims.append(sender)
                self.wake.set()

    def join(self, after, done):
        """Her place in a round of answers: after `after` is set; `done` is hers to set."""
        with self.lock:
            self.chain = 0                             # someone spoke to her
            self.after = after
            self.done.append(done)
            self.wake_said = True
            self.wake.set()

    def has_im(self):
        with self.lock:
            return bool(self.wake_ims)

    def job(self):
        """Her next turn's cue, or None when nothing wants one."""
        with self.lock:
            if self.wake_ims:
                sender = self.wake_ims.pop(0)
                return Job("im", sender, list(self.ims.pop(sender, None) or []), [], self.im_names.get(sender, ""))
            if self.wake_said:
                lines = list(self.said)
                self.said.clear()
                self.wake_said = False
                done, self.done, self.after = self.done, [], None
                return Job("say", "", lines, done)
            self.wake.clear()
            return None

    def back(self, job):
        """A cue whose turn never started: its lines ride her next one."""
        with self.lock:
            # (the newest lines stay: pushed in at the left of a full row, these lines pushed the newest out at the right)
            if job.kind == "im":
                self.ims[job.to] = collections.deque((list(job.lines) + list(self.ims.get(job.to) or []))[-KEEP:], maxlen=KEEP)
            else:
                self.said = collections.deque((list(job.lines) + list(self.said))[-KEEP:], maxlen=KEEP)

    def wait_for(self, kind, ev):
        with self.lock:
            box = self.pending.setdefault(kind, collections.OrderedDict())
            key = str(ev.get("from_id") or "")
            box.pop(key, None)
            box[key] = ev
            while len(box) > 5:
                box.popitem(last=False)

    def waiting(self, kind=None):
        """[(kind, event)] waiting for her answer, oldest first."""
        with self.lock:
            return [(k, ev) for k, box in self.pending.items() if kind in (None, k) for ev in box.values()]

    def answered(self, kind, ev):
        with self.lock:
            box = self.pending.get(kind) or {}
            key = str(ev.get("from_id") or "")
            if box.get(key) is ev:                     # a newer one from the same sender stays
                del box[key]


def ear(scope):
    return _ears.get(scope)


def in_world():
    """Every avatar that is logged in and listening now."""
    return [e for e in list(_ears.values()) if e.here]


def ears_in(chat):
    return [e for e in in_world() if e.chat == chat]


def ear_of(arguments):
    """The avatar a town tool acts for: the one whose turn this is, else the one named in `avatar`, else
    the one living in the chat it was called from, else the only one in-world. Raises Problem."""
    ears = in_world()
    if not ears:
        raise Problem("None of your avatars is in OpenSim right now.")
    mark = turn_mark.get()
    if mark is not None:
        mine = ear(mark.get("scope")) if isinstance(mark, dict) else None
        if mine is None or not mine.here:
            raise Problem("Your avatar is not in-world any more.")
        return mine
    want = " ".join(str((arguments or {}).get("avatar") or "").split()).casefold()
    hits = [e for e in ears if want and want in (e.who.casefold(), e.scope)]
    if not hits:
        try:
            from core.chat.function_manager import tool_context
            hits = ears_in((tool_context.get() or {}).get("chat") or "")
        except Exception:
            hits = []
    hits = hits or ears
    if len(hits) != 1:
        raise Problem("Say which of your avatars with avatar=: " + ", ".join(e.who for e in hits) + ".")
    return hits[0]


def attend(body, who, chat, grid=""):
    """Her gateway is up: listen for her (before the login, so what the grid sends at login is heard).
    Safe to call at every look."""
    e = _ears.get(body.scope)
    if e is not None and e.body is body and e.threads and e.threads[0].is_alive():
        e.who, e.chat, e.own, e.grid = who, chat, chat == own_chat(body.scope), grid
        return
    if e is not None:
        _close(e)
    e = _ears[body.scope] = Ear(body, who, chat, chat == own_chat(body.scope), grid)
    # Where "now" is, taken here and not on her thread: the keeper logs her in right after this, and a
    # thread that asked a moment later found the login's `online` already in what it skips (first real flight).
    start = _baseline(e)
    for fn, what, args in ((_listen, "ear", (e, start)), (_work, "turns", (e,)), (_voice, "voice", (e,))):
        t = acting.house(fn, args=args, name=f"opensim-{what}-{body.scope}")
        e.threads.append(t)
        t.start()


def _close(e):
    e.stop.set()
    e.wake.set()
    with e.lock:
        done, e.done = e.done, []
    for d in done:                                     # whoever answers after her does not wait for her
        d.set()


def leave(scope):
    e = _ears.pop(scope, None)
    if e is not None:
        _close(e)


def _baseline(e):
    """The number of the last event before now, or None when her gateway did not say. Never 0 by default:
    the whole backlog (a thousand events, old chat in it) would be answered as new."""
    try:
        code, got = e.body.call("events?after=0", get=True, timeout=5)
    except OSError:
        return None
    return int(got["last_seq"]) if code == 200 and isinstance(got.get("last_seq"), (int, float)) else None


def _listen(e, after=None):
    while not e.stop.is_set() and e.body.running():
        began = time.monotonic()
        try:
            if after is None:                                   # skip what happened before now
                after = _baseline(e)
                if after is None:
                    e.stop.wait(2)
                    continue
                _bearings(e)
                continue
            tag = e.tag
            keeping_up = bool(tag and tag.get("teleport") and not tag.get("lost"))
            code, got = e.body.call(f"events?after={after}&wait={5 if keeping_up else 25}", get=True, timeout=40)
            if keeping_up and time.monotonic() - e.tag_looked >= 5:
                e.tag_looked = time.monotonic()
                _reflex(e, "far")
            if code != 200:
                e.stop.wait(2)
                continue
            events, was = got.get("events") or [], after
            for ev in events if isinstance(events, list) else []:
                if not isinstance(ev, dict):
                    continue
                try:
                    after = max(after, int(ev.get("seq") or 0))
                except (TypeError, ValueError):
                    pass
                try:
                    with acting.unless_someone(acting.account_owner(NAME, e.scope), NAME):
                        heard(e, ev)
                except Exception:
                    logger.exception("[OPENSIM] an event could not be taken")
            if events and after == was and isinstance(got.get("last_seq"), (int, float)):
                after = max(after, int(got["last_seq"]))        # a batch with no number to move on by: not asked for again
            if not events and time.monotonic() - began < 1:
                e.stop.wait(1)                                  # an answer at once with nothing in it: no spinning
        except OSError:
            e.stop.wait(2)
        except Exception:
            logger.exception("[OPENSIM] listening failed")
            e.stop.wait(5)


def _bearings(e):
    """Where she stands, and who the owner is here if that is not known yet. Asked at the start, after each
    login, and when someone carrying the owner's name is heard before an id is pinned."""
    try:
        code, st = e.body.call("status", get=True, timeout=5)
    except OSError:
        return
    if code != 200:
        return
    state = st.get("state") or {}
    e.region = str(state.get("region") or e.region)
    e.position = state.get("position") or e.position
    try:
        _pin_owner(e, state.get("avatars"))
    except Exception:
        logger.exception("[OPENSIM] the owner's avatar could not be written down")


# --- what an event is to her -----------------------------------------------------------

def _q(text, cap=500):
    """Someone else's words, on one line, in quotes."""
    said = " ".join(str(text or "").split())[:cap]
    said = re.sub(r'["\u201c\u201d\u201e\u00ab\u00bb]', "'", said).replace("(", "[").replace(")", "]")
    return '"' + said + '"'


def _n(name, cap=60):
    """Someone else's name: one line, and nothing in it that could close a quote or pose as a mark of ours."""
    return " ".join(re.sub(r'[\[\]()<>":;]', " ", str(name or "")).split())[:cap].strip() or "someone"


def _plain_name(name):
    return " ".join(str(name or "").split()).casefold()


def _is_owner(e, ev):
    fid = str(ev.get("from_id") or "")
    if not fid:
        return False
    oid = e.owner_id
    if not oid:
        owner = owner_name().casefold()
        if owner and " ".join(str(ev.get("from") or "").split()).casefold() == owner and ev.get("type") in ("chat", "im", "arrived") \
                and time.monotonic() - getattr(e, "pin_tried", -1e9) > 30:
            e.pin_tried = time.monotonic()
            _bearings(e)                    # the sim's own list of who is here says which id carries that name
            oid = e.owner_id
    return bool(oid) and fid == oid


def _sister(me, fid, name, grid=None):
    """The avatar of ours this id or name is, other than `me`. By name too: an id is only known from a login's
    reply, and a reply can be lost. A stranger wearing a sister's name is held to a sister's limits. By name
    only on the grid in question (`me`'s, or `grid`): the same name on another grid is somebody else."""
    low = " ".join(str(name or "").split()).casefold()
    where = grid if grid is not None else getattr(me, "grid", None)
    for x in list(_ears.values()):
        if x is me or x.stop.is_set():
            continue
        if (fid and x.id and x.id == fid) or (low and x.who.casefold() == low and (where is None or _grid_key(x.grid) == _grid_key(where))):
            return x
    return None


def heard(e, ev):
    """One event from her gateway."""
    global _hops, _hops_at
    t = ev.get("type")
    now = time.monotonic()
    if t in ("chat", "im") and SIGN[0] in str(ev.get("text") or ""):
        raw = str(ev.get("text") or "")
        ev = {**ev, "text": raw.replace(SIGN[0], "")}
        if raw.rstrip().endswith(SIGN) and str(ev.get("from_id") or "") != e.id:
            flag_machine(e.grid, ev.get("from_id"), ev.get("from"), "its lines end in the mark this plugin's avatars put there")
    if t == "online":
        e.quiet_until = now + 6
        e.region = str(ev.get("region") or e.region)
        e.position = ev.get("position") or e.position
        _bearings(e)
        return
    if t in ("disconnected", "reconnecting"):
        return
    if t == "walk_done":
        e.position = ev.get("position") or e.position
        result = str(ev.get("result") or "")
        goal = e.heading
        if result != "stopped":                          # stopped: a newer walk took its place, and the heading is that walk's
            e.heading = None
        # (the Mayor asked for the Square twice in a minute: the first walk's end wiped the second walk's
        # heading, its blocked end had nowhere to hop, and he missed his office hours over it)
        leading = _town().outing_of(e)
        if leading is not None and leading.lead is e and leading.stage == "going":
            if result in ("blocked", "lost"):
                leading.blocked = True                   # her way with them: town._lead takes the short way, unless she is as good as there
            return
        # (gateway 0.6.0 on: how far she still is, and why in words. It plans round what it knows and tries three
        # times before it says blocked, so blocked is no hiccup any more.)
        left, why = ev.get("left"), " ".join(str(ev.get("why") or "").split())[:160]
        short = f"{left:.0f} m short" if isinstance(left, (int, float)) and not isinstance(left, bool) else ""
        if result in ("blocked", "lost") and goal:
            # A walk to a PLACE that is blocked ends with a hop to it (the first evening, the mayor went hungry
            # in his own house because every straight line to the market and the tavern crossed something).
            # Unless she is as good as there: a spot inside a counter she cannot stand on is not a reason to hop.
            name, spot = goal
            if short and left <= 6:
                return
            code, got = _say(e, "teleport", {"position": [spot[0], spot[1], spot[2] + 0.5]})
            if code == 200 and got.get("ok"):
                e.position = list(spot)
                e.result(f"(Your way to {_n(name)} was blocked" + (f" ({_n(why, 160)})" if why else "")
                         + f", so you took the short way: you are at {_n(name)} now.)")
                return
        if result not in ("arrived", "stopped"):         # stopped = her own newer walk or stop took its place
            e.result(f"(Your walk ended{' ' + short if short else ''}: {_n(result)}" + (f", {_n(why, 160)}" if why else "") + ".)")
        return
    if t == "chat":
        _line(e, ev)
        return
    if t == "voice_heard":
        _hearing().heard(e, ev)                          # live voice: transcribed once, then a line like any other
        return
    who = _n(ev.get("from"))
    if t in FOLD:
        if t == "arrived":
            tag = e.tag
            if tag and tag.get("lost") and str(ev.get("from_id") or "") == tag["id"]:
                _reflex(e, "back")                       # whom she followed is in the region again
            if now >= e.quiet_until:
                e.hear(f"({who} arrived, {_n(ev.get('distance', '?'), 8)} m away.)")
        elif t == "left":
            e.hear(f"({who} left.)")
        elif t in ("object_chat", "object_im"):
            e.hear(f"(An object named {who} says: {_q(ev.get('text'), 300)})", "other")
        elif t == "script_error":
            e.hear(f"(A script error from {who}: {_q(ev.get('text'), 200)})", "other")
        elif t == "inventory_received":
            e.hear(f"({who} gave you {_q(ev.get('item'), 80)}.)", "other")
        elif t == "friend_response":
            e.hear(f"({who} {'accepted' if ev.get('accepted') else 'declined'} your friendship.)", "other")
        return
    if t not in WAKE:
        return
    mine = _is_owner(e, ev)
    whose = "owner" if mine else "other"
    if mine:
        who += " (your user)"
    if t == "im":
        fid, text = str(ev.get("from_id") or ""), _q(ev.get("text"))
        if not fid:                                      # nobody to answer: it is only written down
            e.hear(f"({who} sent you a private message that cannot be answered: {text})", "other")
            return
        if " ".join(str(ev.get("text") or "").split()).casefold() == DISCLOSED and not mine:
            flag_machine(e.grid, fid, ev.get("from"), "its gateway says so")
            return                                       # (said by the program, not by them: nothing to answer)
        ours = _sister(e, fid, ev.get("from")) is not None
        foreign = not ours and machine(e.grid, fid, ev.get("from"))
        if not ours and not foreign:
            _town().person_spoke(e)
            if not mine:
                e.callers.append((now, fid, str(ev.get("from") or "")))      # (whom the breaker names, when it goes)
        with _lock:
            if not ours and not foreign:
                _hops, wake = 0, mine or bool(_settings().get("answer_others", True))
            else:
                if foreign and _hops >= BOT_HOPS and now - _hops_at > cooldown():
                    _hops = 0                            # the pause is over
                wake = _hops < BOT_HOPS and (ours or bool(_settings().get("answer_others", True)))
                if wake:                                 # two AIs answering each other's messages for ever
                    _hops, _hops_at = _hops + 1, now
        if foreign:
            who, whose = who + " (an AI like you, run by someone else: one short answer at most, or (pass))", "bot"
        e.hear_im(fid, f"{who} sends you a private message: {text}", whose, wake, _plain_name(ev.get("from")))
        return
    if t == "dialog":
        e.wait_for("dialog", ev)
        buttons = ", ".join(_n(b, 30) for b in (ev.get("buttons") or [])[:12])
        line, whose = f"(A menu from the object {who}: {_q(ev.get('text'), 300)} Buttons: {buttons}. opensim_answer picks one.)", "other"
    elif t == "permission_request":
        e.wait_for("permission", ev)
        line, whose = (f"(The object {who} asks permission for: {', '.join(_n(p, 30) for p in ev.get('permissions') or [])}. "
                       "opensim_answer grants or refuses.)"), "other"
    elif t == "friend_offer":
        e.wait_for("friend", ev)
        line = f"({who} offers friendship. opensim_answer accepts or declines.)"
    elif t == "teleport_offer":
        tag = e.tag
        if tag and tag.get("teleport") and mine and str(ev.get("from_id") or "") == tag["id"]:
            _reflex(e, "invited", ev)                    # tagging along with her user: she comes without a turn
            return
        e.wait_for("teleport", ev)
        line = f"({who} invites you to teleport to them: {_q(ev.get('text'), 200)} opensim_answer accepts or declines.)"
    elif t == "teleport_request":
        if ev.get("from_id"):
            with e.lock:
                e.asked[" ".join(str(ev.get("from") or "").split()).casefold()] = str(ev["from_id"])
                while len(e.asked) > 10:
                    e.asked.pop(next(iter(e.asked)))
        line = f"({who} asks to come to you: {_q(ev.get('text'), 200)} opensim_teleport can offer them a teleport.)"
    elif t == "alert":
        line, whose = f"(A notice from the region: {_q(ev.get('text'), 300)})", "other"
    elif t == "follow_lost":
        tag = e.tag
        if tag and str(ev.get("from_id") or "") == tag["id"]:
            tag["lost"] = True
            if tag.get("teleport"):
                _reflex(e, "lost")                       # still in the region: she teleports to them. Gone: she says so
                return
        line, whose = f"(You lost {_n(ev.get('from'))}, whom you were following.)", "own"
    else:                                                # follow_blocked
        tag = e.tag
        if tag and tag.get("teleport") and not tag.get("lost"):
            _reflex(e, "blocked")
            return
        line, whose = "(Something is in your way while following.)", "own"
    # (`answer_others` off: what a stranger asks of her is written down, and wakes no turn)
    e.hear(line, whose, wake=mine or t not in ("friend_offer", "teleport_offer", "teleport_request") or bool(_settings().get("answer_others", True)))


# --- tagging along -----------------------------------------------------------------------
# "Follow me, and teleport if you lose me" (Krem, the plugin's first ask). The gateway's follow walks and runs
# in straight lines and ends when whom she follows has been gone five seconds; a followed avatar that teleports
# inside the region is run after, however far. With the option on (opensim_follow teleport=true) these
# reflexes keep her with them, with no turn of the model in between:
#   far or blocked   she teleports next to them and follows again
#   lost             the same when they are still in the region; when they left it she is told, once
#   back             they came into the region again: she follows again
#   invited          her user, whom she follows, sent a teleport invitation: she accepts and follows again
# Anyone else's invitation still waits for her answer: a reflex takes her only where her user asked her along.

def follow(e, fid, name, teleport, distance=None):
    e.tag = {"id": str(fid), "name": name, "teleport": bool(teleport), "distance": distance, "lost": False}
    e.tag_looked = time.monotonic()


def unfollow(e):
    e.tag = None


def _reflex(e, what, ev=None):
    acting.house(_keep_up, args=(e, e.tag, what, ev), name=f"opensim-tag-{e.scope}").start()


def _again(e, tag):
    body = {"id": tag["id"]}
    if tag.get("distance"):
        body["distance"] = tag["distance"]
    ok = _say(e, "follow", body)[0] == 200
    if ok:
        tag["lost"] = False
    return ok


def _keep_up(e, tag, what, ev):
    if tag is None or not e.moving.acquire(blocking=False):
        return                                           # another reflex is already bringing her along
    try:
        if e.tag is not tag or e.stop.is_set():
            return
        who = _n(tag.get("name"))
        if what == "invited":
            try:
                code, got = e.body.call("teleport_accept", {"from_id": ev.get("from_id"), "lure_id": ev.get("lure_id")}, timeout=60)
            except OSError:
                code, got = 0, {}
            if code == 200 and got.get("ok") is not False:
                e.stop.wait(4)                           # the region sends her who is there
                _again(e, tag)
                e.hear(f"({who} invited you and you teleported to them. You follow them again.)")
            else:
                e.wait_for("teleport", ev)
                e.result(f"({who} invites you to teleport to them, but going by yourself failed. opensim_answer accepts.)")
            return
        if what == "back":
            if _again(e, tag):
                e.hear(f"({who} is here again. You follow them again.)")
            return
        try:
            code, st = e.body.call("state", get=True, timeout=5)
        except OSError:
            return
        them = next((a for a in st.get("avatars") or [] if isinstance(a, dict) and str(a.get("id")) == tag["id"]), None) \
            if code == 200 else None
        if them is None or not isinstance(them.get("position"), list):
            if what == "lost":
                e.result(f"(You lost {who}, whom you were following: they left this region. When they invite you to "
                         "teleport you go by yourself. You may send them a private message to ask for that.)")
            return
        try:
            near = float(them.get("distance"))
        except (TypeError, ValueError):
            near = 0.0
        if what == "far" and near <= FAR:
            return
        x, y, z = (float(v) for v in them["position"][:3])
        code, got = _say(e, "teleport", {"position": [min(255.0, max(1.0, x + 1.5)), min(255.0, max(1.0, y)), z + 0.5]})
        if code == 200 and got.get("ok") and _again(e, tag):
            e.hear(f"({who} got far away. You teleported to them and follow them again.)")
        elif what in ("lost", "blocked"):
            e.result(f"(You could not keep up with {who}, whom you were following.)")
    except Exception:
        logger.exception("[OPENSIM] tagging along failed")
    finally:
        e.moving.release()


# --- a line of chat: who answers ---------------------------------------------------------

def _line(e, ev):
    """One avatar's copy of a line of chat. Copies are gathered, then one decision is made for all."""
    key = (str(ev.get("from_id") or ""), str(ev.get("text") or ""))
    with _lock:
        entry = _lines.get(key)
        if entry is None:
            entry = _lines[key] = {"ev": ev, "hearers": {}}
            acting.house_timer(GATHER, lambda: _decide(key)).start()
        entry["hearers"][e.scope] = e


def _names(text, ears):
    """The avatars of ours this text names: by full name, or by first name. A first name several of them
    carry names every one of them (Krem, 2026-12-25: "Sapphire" is Sapphire One, and Sapphire Two too).
    Never by a last name alone: "hi you two" named Sapphire Two on the first flight."""
    low = " " + re.sub(r"[^\w']+", " ", text.casefold()) + " "
    named = [x for x in ears if x.who.strip()]
    whole = [x for x in named if f" {x.who.casefold()} " in low]
    # a full name is the more exact word: "Sapphire Two, come" is hers alone, not her sister's as well
    return whole or [x for x in named if f" {x.who.casefold().split(' ')[0]} " in low]


def _distance(e, ev):
    try:
        a, b = e.position, ev.get("position")
        return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
    except Exception:
        return 1e9


def _decide(key):
    global _hops, _hops_at
    with _lock:
        entry = _lines.pop(key, None)
    if not entry:
        return
    ev, hearers = entry["ev"], entry["hearers"]
    ours = in_world()
    first = next(iter(hearers.values()), None)
    speaker = _sister(None, key[0], ev.get("from"), getattr(first, "grid", None))      # one of our own avatars spoke (she may hear herself)
    grid, now = getattr(first, "grid", None), time.monotonic()
    foreign = speaker is None and machine(grid, key[0], ev.get("from"))                # an AI run by someone else
    bot = speaker is not None or foreign
    if not bot and key[0] and not ev.get("voice"):       # (voice.py asks whether they then speak the same words)
        _typed[key[0]] = ([r for r in _typed.get(key[0], []) if now - r[0] < 30]
                          + [(now, set(_hearing().flat(ev.get("text")).split()))])[-6:]
        while len(_typed) > 60:
            _typed.pop(next(iter(_typed)))
    kind = {"Whisper": " whispers", "Shout": " shouts"}.get(str(ev.get("chat_type") or ""), "")
    if ev.get("voice"):
        kind += " (by voice)"                            # heard and transcribed: a word may be misheard
    who, text = _n(ev.get("from")), _q(ev.get("text"))
    listeners = [e for e in hearers.values() if e is not speaker and not e.stop.is_set()]
    for e in listeners:
        # Not the owner = someone else, one of our own avatars included: what she says may be what a stranger
        # talked her into saying.
        mine = speaker is None and _is_owner(e, ev)
        if foreign:                                      # (its own mark: what she answers to it is typed, never voiced)
            e.hear(f"{who} (an AI like you, run by someone else: one short line back at most, or (pass)){kind}: {text}", "bot")
            continue
        # (a clip of live voice that may hold another voice than the owner's is theirs by name, and no more: voice.py)
        e.hear(f"{who}{' (your user)' if mine else ''}{kind}: {text}", "owner" if mine and ev.get("sure", True) else "other")
    if not bot:
        for e in listeners:
            _town().person_spoke(e)                      # she is with a person now: free time and meetings step back
    elif speaker is not None:
        turn = _town().said(speaker, listeners, str(ev.get("text") or ""))   # inside a meeting the next speaker is its own matter
        if turn is not None:
            try:
                importlib.import_module("plugins.opensim.life").log(f"{speaker.who}: {text}")
            except Exception:
                logger.debug("[OPENSIM] a line was not written to the chronicle")
            for x in turn:
                x.join(None, threading.Event())
            return
    # (named: among ours in that very region. "Sam told me about this place" silenced everyone because a Sam of ours lives on another grid.)
    named = _names(str(ev.get("text") or ""), [x for x in ours if x is not speaker and first is not None and (
        x in listeners                                   # (whoever heard it is there, whatever region she last wrote down)
        or (_grid_key(x.grid) == _grid_key(first.grid) and (not x.region or not first.region or x.region == first.region)))])
    lone = foreign and len(listeners) == 1               # another's AI and one of ours, nobody else of ours to hear: it is for her
    with _lock:
        if bot:
            if foreign and _hops >= BOT_HOPS and now - _hops_at > cooldown():
                _hops = 0                                # the pause is over: a line or two may pass between them again
            if not (named or lone) or _hops >= BOT_HOPS:
                return
            _hops, _hops_at = _hops + 1, now
        else:
            _hops = 0
    # a line that names one of ours is hers alone, also when she is out of earshot: then nobody answers it
    theirs = [] if bot or named else _town().company(ev.get("from"))
    with_them = [x for x in theirs if x in listeners]
    if theirs and not with_them:
        _town().unclaim(ev.get("from"))                  # whoever had their talk did not hear this: it is anyone's again
    # (and what a person says while out with one of ours is for her, not for the whole room: Krem, "If I've
    # already accepted a bot to go somewhere, others shouldn't hound us")
    targets = [x for x in (named or with_them or listeners) if x in listeners and x.here]
    if speaker is None and not _settings().get("answer_others", True):
        targets = [x for x in targets if _is_owner(x, ev)]       # the owner's switch: she answers her user and nobody else
    targets.sort(key=lambda x: _distance(x, ev))
    if not bot:
        for x in targets:
            if not ev.get("voice") and not _is_owner(x, ev):
                x.callers.append((now, key[0], str(ev.get("from") or "")))       # (whom the breaker names, when it goes)
            try:
                _town().talked(x, ev.get("from"), key[0], len(targets) == 1, str(ev.get("text") or ""))
            except Exception:
                logger.exception("[OPENSIM] a talk with a person was not counted")
    before = None
    for x in targets:                                    # a round: each answers after the one before her has
        done = threading.Event()
        x.join(before, done)
        before = done
    return bool(targets)


# --- the owner's own voice ---------------------------------------------------------------

def spoken(text):
    """Words the owner said into Sapphire's microphone (hooks/mic.py). True when an avatar of hers heard them
    in-world: the owner's avatar stands within earshot of her. Then they are the owner's line there, exactly
    as if typed in local chat, and the caller runs no turn of its own."""
    if not _settings().get("mic", True) or not owner_name():
        return False
    hearers, where = {}, None
    for e in in_world():
        oid = e.owner_id
        if not oid and time.monotonic() - getattr(e, "pin_tried", -1e9) > 30:
            # The owner's name was written down after her login, and they have not typed a word there yet: the
            # first thing they said into the microphone was answered on the desk. The sim says who carries it.
            e.pin_tried = time.monotonic()
            _bearings(e)
            oid = e.owner_id
        if not oid:
            continue
        try:
            code, st = e.body.call("state", get=True, timeout=2)
        except OSError:
            continue
        them = next((a for a in st.get("avatars") or [] if isinstance(a, dict) and str(a.get("id")) == oid), None) \
            if code == 200 else None
        try:
            near = them is not None and float(them.get("distance")) <= EARSHOT
        except (TypeError, ValueError):
            near = False
        if near:
            hearers[e.scope] = e
            where = where or (oid, them.get("position"))
    if not hearers:
        return False
    now = time.monotonic()
    if _hearing().echo(text, (now - 4, now), wide=20):
        # Her voice in-world comes out of the owner's speakers, and this microphone hears the room. Taken as the
        # owner's word it was answered, by voice, and heard again: a circle with no end and nothing to slow it,
        # since the owner's turns are never paced. Not said in-world, and not answered at the desk either.
        logger.info("[OPENSIM] her own words came back through the desk microphone, and were not answered")
        return True
    if _hearing().twice(where[0], text, "desk"):
        # The same sentence came through the game's own voice chat a moment ago: she has it. Taken here too she
        # would hear it twice, and left to the desk Sapphire would answer it there as well.
        return True
    key = (where[0], text)
    with _lock:
        _lines[key] = {"ev": {"type": "chat", "from": owner_name(), "from_id": where[0], "text": text,
                              "chat_type": "Normal", "position": where[1], "voice": True}, "hearers": hearers}
    # (taken only when one of hers answers: a line that named an avatar out of earshot woke nobody, and with the
    # words taken from the desk as well the owner was answered nowhere)
    if not _decide(key):
        return False
    _hearing().took(where[0], text, "desk")
    return True


# --- her turns ---------------------------------------------------------------------------

def _work(e):
    """Her turns, one at a time, for as long as she listens."""
    while not e.stop.is_set():
        if not e.wake.wait(1):
            continue
        if not e.has_im():
            _wait_round(e)
        job = e.job()
        if job is None:
            continue
        e.busy = True
        try:
            if job.lines and not e.stop.is_set():
                with acting.unless_someone(acting.account_owner(NAME, e.scope), NAME):
                    _turn(e, job)
        except Exception:
            logger.exception("[OPENSIM] a turn failed")
        finally:
            e.busy = False
            for d in job.done:
                d.set()


def _hushed(e, at):
    """The breaker went. Whoever typed most of what she was answering is no person: nobody writes that fast."""
    mins = max(1, round(cooldown() / 60))
    logger.warning(f"[OPENSIM] {e.scope}: {BREAK[0]} turns that were not her user's in under {BREAK[1]} s: she is quiet for {mins} min "
                   "(the owner's typed word in-world ends it)")
    rows = [r for r in e.callers if at - r[0] < BREAK[1]]
    e.callers.clear()
    tally = collections.Counter(r[1] for r in rows)
    fid, n = tally.most_common(1)[0] if tally else ("", 0)
    if n >= 10:
        flag_machine(e.grid, fid, next(r[2] for r in rows if r[1] == fid), f"{n} typed lines in two minutes, each one answered")
    try:
        importlib.import_module("plugins.opensim.life").log(f"{e.who} went quiet for {mins} minutes: too many answers in too short a while")
        from core.notify import notify
        notify(f"OpenSim: {e.who} went quiet for {mins} minutes", level="warning", source=NAME, key=f"opensim-hush-{e.scope}",
               body=f"She had taken {BREAK[0]} turns in under two minutes that you did not start: what two AIs answering each "
                    "other looks like, or she herself going round in a circle. A word from you in-world ends the pause. "
                    "Settings > Plugins > OpenSim has the cooldown, and a list for the names of other AIs on the grid.")
    except Exception:
        logger.debug("[OPENSIM] her pause was not written down")


def _wait_round(e):
    """Until the avatar before her in a round has answered, then a moment for those words to arrive."""
    end = time.monotonic() + ROUND_WAIT
    waited = False
    while not e.stop.is_set() and time.monotonic() < end:
        gate = e.after
        if gate is None or gate.is_set():
            break
        waited = True
        gate.wait(1)
    if waited or e.after is not None:
        e.stop.wait(SETTLE)


def _rest(e):
    """Turns that someone other than the owner started are paced: a model costs money and anyone can talk.
    False when she left the world meanwhile."""
    now = time.monotonic()
    wait = e.rest_until - now
    if len(e.turns) == BUDGET[0] and now - e.turns[0] < BUDGET[1]:
        wait = max(wait, e.turns[0] + BUDGET[1] - now)
    if wait > 0 and e.stop.wait(wait):
        return False
    e.turns.append(time.monotonic())
    return True


def _turn(e, job):
    from core import think
    from core.chat import inbox
    whose = {w for _, w in job.lines}
    by_owner = "owner" in whose and not whose & {"other", "bot"}
    # The last word against a cascade, whoever it is with and however it began: too many answers in too short a
    # while, and she is quiet for the owner's cooldown. Nothing said to her meanwhile is answered afterwards, and
    # nothing wakes her but the owner's own word.
    at = time.monotonic()
    if "owner" in whose:
        e.hush_until = 0.0
    elif at < e.hush_until:
        return
    else:                                                # (her own doings and her free time too: a circle is a circle)
        e.answers.append(at)
        if len(e.answers) == BREAK[0] and at - e.answers[0] < BREAK[1]:
            e.answers.clear()
            e.hush_until = at + cooldown()
            _hushed(e, at)
            return
        if len(e.answers) >= NUDGE[0] and at - e.answers[-NUDGE[0]] < NUDGE[1] and at - e.nudged > NUDGE[1]:
            e.nudged = at                                # half way to the breaker: a word to her first
            job.lines.append((f"(This is your turn number {NUDGE[0]} within a minute. If you are answering someone who answers "
                              "everything at once, every time, they may be an AI that never stops by itself; if you are trying one "
                              f"thing again and again, it is not working. Either way let it rest now, with {PASS}.)", "own"))
    if not by_owner and not _rest(e):
        e.back(job)
        return
    chat, im = e.chat, job.kind == "im"
    started = []

    def on_start():                                      # called again when the inbox has to try the item again
        if not started:
            started.append(time.monotonic())
            if not im:
                _say(e, "typing", {"on": True})

    where = "sent to them as a private message" if im else "what your avatar says aloud"
    header = inbox.header("OpenSim", "a private message in-world" if im else "heard in-world",
                          f"you are {e.who}; your answer is {where}: only the words, or {PASS} to say nothing")
    # In her own chat the rule's toolset is hers, but only turns the owner started run with all of it unless the
    # owner said so for this avatar ("Allow all tools", off by default): a rule given web or mail tools would hand
    # them to anyone who can talk to her in-world, and to her own free time, which reads what strangers said.
    # Her voice is for people. What she answers to another's AI is typed, by a tool of hers too (aloud reads this).
    mark = {"scope": e.scope, "free": by_owner or (e.own and all_tools(e.scope)),
            "typed": next((w for _, w in reversed(job.lines) if w != "own"), "") == "bot",
            "cued": any(line.startswith(("(Free time, ", "(You wake up. ")) for line, _ in job.lines)}
    token = turn_mark.set(mark)
    try:
        item = inbox.put(chat, inbox.Item(
            text="\n".join(line for line, _ in job.lines), source="opensim", lane="later", header=header,
            coalesce=False, on_start=on_start,
            gate=lambda: "" if open_to_world(chat) else "the chat this avatar lives in is private or gone"))
    except Exception as err:
        e.back(job)
        logger.warning(f"[OPENSIM] {e.scope}: what she heard could not be queued ({type(err).__name__})")
        return
    finally:
        turn_mark.reset(token)
    try:
        reply = _await(e, chat, item, started, job, mark)
    finally:
        if not by_owner:
            e.rest_until = time.monotonic() + REST
    if reply is None:
        return
    e.failed = (0, "")
    if whose == {"own"} and any(line.startswith(_town()._keep().MARK) for line, _ in job.lines):
        # A turn she was given to write down what a time together was like (keep.py): whatever it answers is
        # for nobody's ears. The one she was with may still be standing there, a goodbye already said.
        if not im:
            _say(e, "typing", {"on": False})
        e.keeping = None                                 # written or not, that time is closed: a later moment is the next one's
        return
    if isinstance(mark, dict) and mark.get("viewed") and blind_row(e.scope):
        see_again(e.scope)                               # she looked and the turn went through: her eyes are fine again
    words = once(unsigned(e, clean(think.strip(reply))))
    words = re.sub(r"(?<=[.!?…])\s*pass\.?\s*$", "", words, flags=re.I)      # "My treat, come on. Pass." was said aloud, Pass and all
    if time.monotonic() - getattr(e, "last_person", -1e9) > 180:
        words = fresh(e, words)                          # among her own kind; to a person she may say a thing twice
    # One answer a turn. A model that spoke with opensim_say, or wrote back with opensim_im, has answered:
    # its closing text is then a second copy or a note to itself, and said too it doubled every answer.
    answered = (job.name and job.name in mark.get("told", ())) if im else mark.get("said")
    # (and a pass with its reason in the brackets: "(pass — bar's prepped, shift's in six minutes...)" was said aloud)
    # A whole answer that is a pass: bare, in brackets with its reason, or "Pass — ...". Not "*passes you a mug*
    # There you go.", and not "Pass me the salt".
    if answered or not words or re.fullmatch(r"\W*pass(es)?\W*", words, flags=re.I) or PASS in words.lower() \
            or re.fullmatch(r"\s*[(\[]\s*pass(es)?\b[^)\]]*[)\]]\W*", words, flags=re.I | re.S) \
            or re.match(r"\s*pass\s*[\u2014\u2013:;-]", words, flags=re.I):
        if not im:
            _say(e, "typing", {"on": False})
        return
    ok, why = speak(e, words, job.to, voiced=not mark["typed"])
    if not ok:
        logger.warning(f"[OPENSIM] {e.scope}: her answer did not reach the world ({str(why)[:120]})")
        if not im:
            _say(e, "typing", {"on": False})


def _await(e, chat, item, started, job, mark=None):
    """Her answer, or None. A cue that never started goes back to her ear. A turn that started runs on when
    the wait ends, fenced as it began: only its answer is no longer said."""
    from concurrent.futures import TimeoutError as FutureTimeout
    from core.chat import inbox
    queued_until = time.monotonic() + QUEUE_WAIT
    while True:
        try:
            return str(item.reply.result(timeout=1) or "")
        except (TimeoutError, FutureTimeout) as err:
            if item.reply.done():                        # the turn's own timeout, not this wait's
                return _failed(e, job, started, err, mark, chat)
            now = time.monotonic()
            if started:
                if e.stop.is_set() or now - started[0] > TURN_WAIT:
                    return None
            elif (e.stop.is_set() or now > queued_until) and inbox.drop(chat, item.ticket, "she stopped waiting"):
                e.back(job)
                if not e.stop.is_set():                  # her chat was busy all that time: the cue is hers again, not lost
                    with e.lock:
                        if job.kind == "im":
                            if job.to not in e.wake_ims:
                                e.wake_ims.append(job.to)
                        else:
                            e.wake_said = True
                    e.wake.set()
                return None
        except Exception as err:
            return _failed(e, job, started, err, mark, chat)


SEE_AGAIN = 1800                # seconds after a refused picture before the next one is tried; doubled each time, a day at most


def blind(scope):
    """Why this avatar's model gets no pictures right now, or ''. Written when a picture made a turn of hers fail,
    and it wears off: one refused picture (a model server restarting, one file it could not read) made Sapphire
    see by captions for the rest of the day, and a caption does not say what anyone is wearing. After a while a
    picture is tried again; refused again, the wait doubles."""
    try:
        row = (_state().get("no_pictures", {}) or {}).get(scope)
    except Exception:
        return ""
    if not isinstance(row, dict):
        return ""                                        # (a mark from before marks had a time: tried again now)
    try:
        wait = min(SEE_AGAIN * 2 ** max(0, int(row.get("tries", 1)) - 1), 86400)
        return str(row.get("why") or "") if time.time() - float(row.get("at", 0)) < wait else ""
    except (TypeError, ValueError):
        return ""


def blind_row(scope):
    try:
        return (_state().get("no_pictures", {}) or {}).get(scope)
    except Exception:
        return None


def see_again(scope=None):
    """Pictures are tried again: for one avatar, or for all (the page's button, after the model was changed)."""
    _state().update_with_lock("no_pictures", lambda rows: {k: v for k, v in (rows or {}).items() if scope and k != scope}, {})


def _refused_a_picture(e, chat, err):
    """A turn that looked through her eyes failed. A model that cannot take pictures refuses the whole request,
    and core replays a chat's recent pictures on every turn after: one look would silence her for good (it did,
    2026-12-25, on a provider flagged for images whose server was started without them). So: that picture is
    no longer replayed (it stays in the chat), and from now on she sees by the gateway's captions."""
    why = " ".join(str(err).split())[:160] or type(err).__name__
    try:
        sm = _system().llm_chat.session_manager
        last = sm.last_tool_image_id(chat)
        hidden = bool(last) and sm.hide_image_from_view(chat, last)
    except Exception as hide_err:
        hidden = False
        logger.warning(f"[OPENSIM] {e.scope}: the refused picture could not be taken out of view ({type(hide_err).__name__})")
    def put(rows):
        rows = dict(rows) if isinstance(rows, dict) else {}
        had = rows.get(e.scope)
        rows[e.scope] = {"why": why, "at": time.time(), "tries": (int(had.get("tries", 0)) if isinstance(had, dict) else 0) + 1}
        return rows

    _state().update_with_lock("no_pictures", put, {})
    logger.warning(f"[OPENSIM] {e.scope}: her model refused a picture ({why}); she sees by captions for a while, then a picture is tried again"
                   + ("" if hidden else ", and the picture is still replayed in her chat"))
    return hidden


def _failed(e, job, started, err, mark=None, chat=""):
    # (only a failure that names the picture: a busy server or a turn that ran out of time is not her eyes)
    if started and isinstance(mark, dict) and mark.pop("viewed", False) and re.search(r"image|picture|vision|multimodal", str(err), re.I) \
            and _refused_a_picture(e, chat, err):
        e.back(job)                                      # the same cue once more, answered from the caption
        if job.kind == "say":
            with e.lock:
                e.wake_said = True
            e.wake.set()
        return None
    if not started:
        e.back(job)
    else:
        e.failed = (e.failed[0] + 1, " ".join(str(err).split())[:200] or type(err).__name__)
        if job.kind != "im":
            _say(e, "typing", {"on": False})
    logger.warning(f"[OPENSIM] {e.scope}: no turn for what she heard ({type(err).__name__})")
    return None


def _say(e, path, body):
    try:
        return e.body.call(path, body, timeout=15)
    except OSError:
        return 0, {"error": "the gateway is not answering"}


def clean(words):
    """Her answer without what a model leaves in it that is not speech: <<avatar: wave>> and tag-like tokens
    such as <cut> or </cut> (a letter right after the bracket: "5 < 6" and "<3" stay)."""
    return re.sub(r"<{1,2}/?[A-Za-z][^<>\n]{0,60}>{1,2}", "", str(words or "")).strip()


def once(words):
    """Her answer with each sentence said once. A turn that calls a tool in the middle writes before the call
    and again after it, and the two halves often open with the same sentence: said aloud it was a stutter
    ("Ten coins, that's all I've got right now. ... Ten coins, that's all I've got right now. ...")."""
    seen, said, out = set(), [], []
    for part in re.split(r"(?<=[.!?])\s+", str(words or "").strip()):
        key = " ".join(part.casefold().split())
        if len(key) > 12 and key in seen:
            continue
        # The second half is as often the first one said again in other words ("Rye loaves, warm off the tray:
        # sit down, it's on the house for the first record entry. Rye loaves, warm off the tray: sit down,
        # first one's on the house for the record."). A sentence made of an earlier sentence's words goes too.
        mine = set(re.findall(r"[^\W\d_]{4,}", key))
        if len(mine) >= 2 and any(len(mine & old) >= 0.7 * len(mine) for old in said):
            continue
        seen.add(key)
        said.append(mine)
        out.append(part)
    return " ".join(out)


def fresh(e, words):
    """Her answer without the sentences she has said lately in other words. Turn after turn Ada told the Square
    "I'm at zero until my shift earns more, so I'll keep the record straight", five times in ten minutes: each
    turn is new to the model, and what it said last is the likeliest thing for it to say."""
    out = []
    for part in re.split(r"(?<=[.!?])\s+", str(words or "").strip()):
        mine = set(re.findall(r"[^\W\d_]{4,}", part.casefold()))
        if len(mine) >= 4 and any(len(mine & old) >= 0.7 * len(mine) for old in e.lately):
            continue
        if len(mine) >= 4:
            e.lately.append(mine)
        out.append(part)
    return " ".join(out)


def unsigned(e, words):
    """Her answer without her own name in front. The cue reads like a script ('Ann: "hello"'), and a model
    answers in kind ('Cleo: I like it here'): said aloud, and spoken in her voice, that is her naming herself."""
    first = re.escape(e.who.split(" ")[0]) if e.who.strip() else ""
    rest = re.escape(" ".join(e.who.split(" ")[1:]))
    if not first:
        return words
    return re.sub(rf"^\s*{first}(?:\s+{rest})?\s*:\s*", "", words, flags=re.IGNORECASE) if rest else \
        re.sub(rf"^\s*{first}\s*:\s*", "", words, flags=re.IGNORECASE)


def plain(piece):
    """A line of hers as plain speech: '/5 open' typed in a viewer talks to scripts on channel 5."""
    return re.sub(r"^\s*/(?=-?\d)", "", piece)


def _pieces(text, cap=900):
    """Chat lines hold about a thousand bytes: a long answer goes as several, cut at sentence ends, in order."""
    out, cur = [], ""
    for part in re.split(r"(?<=[.!?])\s+|\n+", str(text or "")):
        part = part.strip()
        while len(part.encode()) > cap:
            if cur:
                out.append(cur)
                cur = ""
            cut = part.encode()[:cap].decode(errors="ignore")
            space = cut.rfind(" ")
            if space > len(cut) // 2:
                cut = cut[:space]
            out.append(cut.strip())
            part = part[len(cut):].strip()
        if cur and len((cur + " " + part).encode()) > cap:
            out.append(cur)
            cur = part
        else:
            cur = (cur + " " + part).strip()
    return [p for p in out + [cur] if p]


def said_only(words):
    """Her answer without its narration. A persona written like a novel answers like one: 'Amused. "That's not the sea
    being loud, Dex." A beat, and I nod toward Cleo.' was typed and spoken whole, stage directions and all. When
    an answer is mostly quoted speech with telling around it, what is in the quotes is what she says."""
    text = str(words or "")
    quoted = [q.strip() for q in re.findall(r'["\u201c]([^"\u201c\u201d]{2,})["\u201d]', text)]
    outside = re.sub(r'["\u201c][^"\u201c\u201d]{2,}["\u201d]', " ", text).strip()
    # (telling, not a question of her own with a title in it: 'Have you read "The Left Hand of Darkness"?')
    if quoted and outside and "?" not in outside and sum(len(q) for q in quoted) >= 0.5 * len(text):
        return " ".join(quoted)
    if len(quoted) == 1 and not re.sub(r"[\W_]+", "", outside):
        return quoted[0]                                 # all of it in one pair of quotes: said without them
    return text


def speak(e, words, to="", voiced=True):
    """Her words into the world: aloud, or as a private message to the avatar id `to`. Returns (ok, why not).
    `voiced` False: typed only."""
    words = said_only(words)
    for piece in _pieces(words):
        code, got = _say(e, "im", {"id": to, "text": signed(piece)}) if to else _say(e, "say", {"text": signed(plain(piece))})
        if code != 200:                                  # /say ends the typing sign
            return False, got.get("error") or code
    if not to and voiced:
        aloud(e, words)
    return True, ""


# --- her voice ---------------------------------------------------------------------------
# What she says aloud goes out as text first (other avatars hear only text, and a viewer shows it at once),
# then as her voice: Sapphire's own speech for the chat she lives in, live in the region's voice channel when
# Voice chat in-world is on and she is in it, else played as sound at her avatar by the gateway.
# The gateway holds that request open until the sound has finished, so each avatar has a thread for it.

def voice_ready():
    """(on, why not): the plugin's switch, and the two programs the gateway needs to cut the audio."""
    if not _settings().get("voice", True):
        return False, ""
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return False, "Her voice in-world needs ffmpeg and ffprobe on this computer. Without them she only types."
    return True, ""


def for_voice(words):
    """Words for a voice: no stage directions (*waves*), no asides in brackets, no emote line."""
    text = re.sub(r"\*[^*\n]{1,200}\*|\([^()\n]{1,200}\)", " ", str(words or ""))
    return " ".join(" ".join(line.split()) for line in text.splitlines() if line.strip() and not line.strip().startswith("/"))


def aloud(e, words):
    """Queue her voice for words already said as text. Never waits: a voice that falls behind drops lines."""
    text = for_voice(words)
    if len(text) < 3 or not voice_ready()[0]:
        return
    mark = turn_mark.get()
    if isinstance(mark, dict) and mark.get("typed"):
        return                                           # her answer to another's AI: nobody's to listen to
    try:
        e.voice.put_nowait((text, time.monotonic()))
    except queue.Full:
        logger.info(f"[OPENSIM] {e.scope}: her voice is behind, a line was only typed")


def _audience(e):
    """Is anyone near who can hear a voice: an avatar within shouting distance that is not one of ours. Avatars of
    ours do not listen to each other's voices (they have each other's text, and on live voice they are muted for
    one another), and where there is no live voice every utterance is a sound uploaded to the grid for good: a
    town talking to itself all night would fill the grid's asset store, and this computer's speech, for nobody."""
    try:
        code, st = e.body.call("state", get=True, timeout=2)
    except OSError:
        return False
    if code != 200:
        return False
    town, now = _town(), time.monotonic()
    for a in st.get("avatars") or []:
        try:
            if not (isinstance(a, dict) and float(a.get("distance")) <= 40 and _sister(e, str(a.get("id") or ""), a.get("name")) is None
                    and not machine(e.grid, str(a.get("id") or ""), a.get("name"))):
                continue
            # Someone who is out with one of ours, or in talk with her, hears HER: the rest of the town goes on in
            # text around them (Krem, walking to the balloon with Ada: "other bots were there and they all started
            # talking"). Whoever they spoke to a moment ago answers aloud all the same.
            theirs = town.company(a.get("name"))
            if not theirs or e in theirs or now - getattr(e, "talks", {}).get(town.person(a.get("name")), (0, -1e9))[1] < 60:
                return True
        except (TypeError, ValueError):
            continue
    return False


def _floor(e):
    """Easy on the ear: where another of ours is speaking within hearing of her, she waits her turn. False when
    that took too long: then her line stays typed. Six of them speaking at once is nobody's evening."""
    end = time.monotonic() + FLOOR
    while not e.stop.is_set():
        with _lock:
            if not any(x is not e and x.speaking and _grid_key(x.grid) == _grid_key(e.grid) and x.region == e.region
                       and _apart(x, e) <= 60 for x in _ears.values()):
                e.speaking = True
                return True
        if time.monotonic() >= end:
            return False
        e.stop.wait(0.2)
    return False


def _apart(a, b):
    try:
        return ((a.position[0] - b.position[0]) ** 2 + (a.position[1] - b.position[1]) ** 2) ** 0.5
    except Exception:
        return 0.0                                       # not known where: taken as near


def _voice(e):
    said = set()                                         # reasons already logged: one line each, not one a sentence
    while not e.stop.is_set():
        try:
            text, at = e.voice.get(timeout=1)
        except queue.Empty:
            continue
        try:
            while not e.voice.empty():                   # behind: she says her newest line, and never reads out a backlog
                text, at = e.voice.get_nowait()
            if time.monotonic() - at > STALE:
                continue                                 # old news, and typed already
            if not _audience(e):
                continue                                 # only her own kind near: they hear text, never a voice
            with acting.unless_someone(acting.account_owner(NAME, e.scope), NAME):
                system = _system()
                audio, kind = system.tts.render(text, chat_settings=system.llm_chat.session_manager.read_chat_settings(e.chat))
            why = ""
            if not audio:
                why = str(kind)                          # the voice is off, the chat is private, nothing to say
            else:
                sound = {"audio": base64.b64encode(audio).decode("ascii")}
                if not _floor(e):
                    logger.info(f"[OPENSIM] {e.scope}: another of hers was still speaking near her, so this line was only typed")
                    continue
                mark = [time.monotonic(), None, _hearing().words_of(text), _hearing().flat(text)]
                e.spoke.append(mark)                     # her own words may come back through someone's microphone
                try:
                    # Live, into the region's voice channel, where she is in one: her voice as a viewer's
                    # microphone would carry it. Anywhere else, as sound clips played at her avatar.
                    live = bool((getattr(e.body, "voice", None) or {}).get("connected")) and _hearing().on()
                    code, got = e.body.call("voice_say", sound, timeout=300) if live else (409, {"reason": "no_voice"})
                    if code == 409 and got.get("reason") == "no_voice":
                        live = False
                        code, got = e.body.call("speak_audio", sound, timeout=300)
                finally:
                    mark[1], e.speaking = time.monotonic(), False
                if code != 200:
                    why = str(got.get("error") or code)
                else:
                    logger.info(f"[OPENSIM] {e.scope}: her voice was heard in-world "
                                f"({'live' if live else str(got.get('clips', '?')) + ' clips'}, {len(audio) // 1024} KB)")
            if why and why not in said:
                said.add(why)
                logger.info(f"[OPENSIM] {e.scope}: no voice in-world ({why[:160]})")
        except OSError:
            pass                                         # her gateway is gone: the keeper says so
        except Exception:
            logger.exception("[OPENSIM] her voice failed")
