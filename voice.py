"""Live voice, heard: what a person says in the region's voice channel becomes their line in-world.

Her gateway (0.5.1 and later) joins the voice channel of a region that has one and cuts what it hears into
clips, one per stretch of speech: event `voice_heard {from, from_id, clip, seconds}`. Every avatar of ours in
range gets a copy of the same sentence, cut by her own gateway. So the copies are gathered for a moment, ONE
of them (the nearest hearer's, the loudest) is transcribed by Sapphire's own speech recognition, and the words
go on as that person's line of chat: who answers, the round, the town's dates and the fence are mind.py's,
exactly as for a typed line. Who heard it is told by where everyone stands, as far as typed chat carries; an
avatar called by name hears it as far as the voice does.

Whose words: the voice server says who spoke (wolfvoice), the sim's own list says what they are called. A
clip is a mix of everyone talking near her, named after the loudest, so a clip counts as the OWNER's word
(mind's fence: a free turn in a picked chat) only when nobody else was in range to be in it and our own
avatars are muted for her. Otherwise it is their line all the same, and the turn is fenced.

Her own voice comes back: out of a person's speakers into their microphone. A clip that says what one of
ours just said aloud is dropped, or she would answer herself for ever.

A transcript is what a stranger said: untrusted, like chat."""
import base64
import importlib
import logging
import os
import re
import tempfile
import threading
import time
from urllib.parse import quote

from core import acting

mind = importlib.import_module("plugins.opensim.mind")
logger = logging.getLogger(__name__)

GATHER = 0.5                    # seconds one sentence's copies are gathered from every avatar that heard it
CUT = 0.8                       # the gateway ends a clip this long after the speaker stopped
SHORT = 0.35                    # seconds: less is a click, a breath, a key
CARRY = 60                      # metres a voice carries (wolfvoice: nothing beyond)
ALONE = 70                      # nobody else within this of the hearer: only then is a clip surely one voice
ECHO = 2.0                      # seconds after she stopped speaking in which her own words may still come back
TURN = 15                       # metres: nearer than this she turns to whoever speaks to her
TWICE = 12                      # seconds within which the owner's sentence by live voice and by the desk microphone is one sentence

_lock = threading.Lock()
_copies = {}                    # speaker id -> [(Ear, event, when it came)] while one sentence's copies are gathered
_last = {}                      # speaker id -> (began, ended) of the sentence last taken: a late copy of it is dropped
_owner_said = {}                # owner id -> [(when, the words, "live" | "desk")] of their last sentences
_said_last = {}                 # speaker id -> (when, the words) of the sentence of theirs last taken
_noted = set()                  # reasons already logged: one line each, not one a sentence
_naming = set()                 # the grids whose voice server has named a speaker: there a clip with no name is a slip


def on():
    return bool(mind._settings().get("live_voice", False))


def _note(why):
    if why not in _noted:
        _noted.add(why)
        logger.info(f"[OPENSIM] live voice: {why}")


def flat(text):
    """Words only, lower case, one space apart: to tell a sentence from its echo."""
    return " ".join(re.findall(r"[^\W\d_]+", str(text or "").casefold()))


def twice(oid, text, source):
    """The owner's sentence reached her a moment ago by the other microphone AND was taken there (the viewer's and
    the desk's both hear them when they sit at this computer). Nothing is written down here: `took` does that,
    once someone of hers was really woken, or a sentence nobody answered would be swallowed by its own twin."""
    now, mine = time.monotonic(), set(flat(text).split())
    return bool(mine) and any(src != source and now - at < TWICE and len(mine & had) >= 0.6 * len(mine)
                              for at, had, src in _owner_said.get(oid, []))


def took(oid, text, source):
    now = time.monotonic()
    _owner_said[oid] = [r for r in _owner_said.get(oid, []) if now - r[0] < TWICE] + [(now, set(flat(text).split()), source)]


def heard(e, ev):
    """One avatar's copy of a stretch of speech (her gateway's `voice_heard`)."""
    if not on() or not ev.get("clip"):
        return
    fid = str(ev.get("from_id") or "")
    if mind._sister(e, fid, ev.get("from")) is not None:
        return                                           # one of ours, before her mute list was in place
    if mind.machine(e.grid, fid, ev.get("from")):
        return                                           # an AI run by someone else: she has its words as text
    if not mind._settings().get("answer_others", True) and not (fid and fid == e.owner_id):
        return                                           # she answers her user alone: nobody else's voice is even transcribed
    try:
        seconds = float(ev.get("seconds") or 0)
    except (TypeError, ValueError):
        return
    if seconds < SHORT:
        return
    if fid:
        _naming.add(e.grid)
    now = time.monotonic()
    span = (now - CUT - seconds, now - CUT)
    # one box per speaker; a server that names nobody has one box per region, not one for every grid there is
    key = fid or f"?{mind._grid_key(e.grid)}|{e.region}"
    with _lock:
        was = _last.get(key)
        # another avatar's copy of a sentence already taken: it covers the same stretch, or ends when that one
        # ended (a second sentence cannot end within a second of the first: the cut alone takes 0.8 s)
        if was and (min(span[1], was[1]) - max(span[0], was[0]) > 0.5 * seconds or abs(span[1] - was[1]) < 1.0):
            return
        box = _copies.get(key)
        if box is not None and any(row[0] is e for row in box):
            # A second clip from the same avatar before the first was taken (her listening had been held up and they
            # came in together): another sentence, not another copy. It gets a box of its own.
            key, box = f"{key}\x00{ev.get('clip')}", None
        if box is None:
            box = _copies[key] = []
            # one avatar in-world has no copies to wait for: her answer starts half a second sooner
            acting.house_timer(GATHER if len(mind.in_world()) > 1 else 0.05, lambda: take(key)).start()
        box.append((e, ev, span))


def _flat(a, b):
    return ((float(a[0]) - float(b[0])) ** 2 + (float(a[1]) - float(b[1])) ** 2) ** 0.5


def _spoke(span):
    """What our own avatars said by voice during this stretch of time: [(set of words, the sentence flat)]."""
    out = []
    for x in mind.in_world():
        for row in list(x.spoke):
            began, ended, words = row[:3]
            if began <= span[1] and span[0] <= (time.monotonic() if ended is None else ended) + ECHO:
                out.append((words, row[3] if len(row) > 3 else "", time.monotonic() if ended is None else ended))
    return out


def echo(text, span, wide=0):
    """Her own words, come back through a microphone during `span`. A long sentence: most of its longer words are
    words she spoke in that stretch, or in the `wide` seconds before it (a microphone that hears the room hands in
    two of her sentences as one). An answer that takes up a word or two of hers ("the lighthouse sounds good to
    me") is an answer. A short one ("Hello there!"): in her sentence word for word, and begun while she spoke."""
    mine, short = words_of(text), flat(text)
    said = set().union(*(row[0] for row in _spoke((span[0] - wide, span[1])))) if len(mine) >= 3 else set()
    if len(mine) >= 3 and len(mine & said) >= 0.7 * len(mine):
        return True
    return len(mine) < 3 and bool(short) and any(f" {short} " in f" {whole} " and span[0] <= ended for _, whole, ended in _spoke(span))


def words_of(text):
    return set(re.findall(r"[^\W\d_]{4,}", str(text or "").casefold()))


def take(key):
    """One sentence, all its copies in: who said it, what, and who of ours heard it."""
    with _lock:
        box = _copies.pop(key, None)
        if not box:
            return
        span = (min(s[0] for _, _, s in box), max(s[1] for _, _, s in box))
        _last[key] = span
        while len(_last) > 40:
            _last.pop(next(iter(_last)))
    try:
        _take("" if key.startswith("?") else key.split("\x00")[0], box, span)
    except OSError:
        pass                                             # her gateway is gone: the keeper says so
    except Exception:
        logger.exception("[OPENSIM] what was said on live voice could not be taken")


def _take(fid, box, span):
    first = box[0][0]
    code, st = first.body.call("state", get=True, timeout=3)
    if code != 200 or not isinstance(st.get("position"), list):
        return
    ours = [x for x in mind.in_world() if x.id]
    where = {str(a.get("id")): a for a in st.get("avatars") or [] if isinstance(a, dict) and isinstance(a.get("position"), list)}
    people = [a for i, a in where.items() if mind._sister(None, i, a.get("name"), first.grid) is None
              and not mind.machine(first.grid, i, a.get("name"))]
    if fid:
        them = where.get(fid)
    else:
        # A voice server that does not say who speaks (Janus: one mix for the whole region). One person here:
        # it was them. More: nobody can say, and a line put in the wrong mouth is worse than a line missed.
        # A server that does name speakers leaves the name off now and then (Krem's second sentence in-world,
        # with one more avatar far off in the region, was dropped for it): there only those in reach of her
        # hearing can have spoken.
        if first.grid in _naming:
            people = [a for a in people if _flat(a["position"], st["position"]) <= CARRY]
        them = people[0] if len(people) == 1 else None
        if _spoke(span):
            return                                       # and with no names, her own voice comes back as "someone's"
    if them is None:
        _note("someone spoke whom she cannot put a name to (the voice server did not say who, and more than one "
              "person could have), so it was not taken")
        return
    spot = them["position"]

    def far(x):
        at = st["position"] if x is first else (where.get(x.id) or {}).get("position")
        return _flat(at, spot) if at else 1e9

    best, ev, _ = min(box, key=lambda row: far(row[0]))
    code, got = best.body.call("voice_clip?id=" + quote(str(ev["clip"]), safe=""), get=True, timeout=10)
    if code != 200 or not got.get("audio"):
        return
    text = " ".join(_words(best, base64.b64decode(got["audio"])).split())
    if not text:
        return
    # Her sentence again, nearly word for word. An answer that takes up a word or two of hers ("the lighthouse
    # sounds good to me") is an answer: mind.fresh's measure, the longer words, most of them hers.
    # A gateway types its line and then speaks the same words; no person does both. Whoever does is an AI run by
    # someone else, and this second copy of their sentence is not a second sentence.
    same, now = set(flat(text).split()), time.monotonic()
    if len(same) >= 3 and any(now - at < 30 and len(same & had) >= 0.7 * len(same) for at, had in mind._typed.get(str(them.get("id") or ""), [])):
        if mind.flag_machine(first.grid, them.get("id"), them.get("name"), "it types a line and then speaks the same words, as a gateway does"):
            return
    # (and a short one, "Hello there!", by being in her sentence word for word, when it began while she was still
    # speaking: "Tea or coffee?", and their "Coffee." a moment after she stopped is an answer)
    if echo(text, span):
        logger.info("[OPENSIM] live voice: her own words came back through a microphone, and were not answered")
        return
    near = [x for x in ours if far(x) <= mind.EARSHOT]
    called = [x for x in mind._names(text, ours) if far(x) <= CARRY]
    hearers = {x.scope: x for x in near + called}
    if not hearers:
        return
    who = str(them.get("id") or "")
    # Surely one voice, and surely theirs: the server named them, nobody else stands where the hearer's mix
    # reaches, and our own avatars are muted for her (what one of them says may be a stranger's sentence).
    at = st["position"] if best is first else (where.get(best.id) or {}).get("position") or spot
    sure = bool(fid) and not any(str(a.get("id")) != who and _flat(a["position"], at) <= ALONE for a in people) \
        and set(getattr(best.body, "muted", None) or ()) >= {x.id for x in ours if x is not best}
    owner = any(x.owner_id and x.owner_id == who for x in near + called)
    if owner and twice(who, text, "live"):
        return                                           # the desk microphone carried this sentence in a moment ago
    said = (time.monotonic(), set(flat(text).split()))
    with _lock:                                          # one avatar's copy came in late and was transcribed again: the same words
        had = _said_last.get(who)
        if had and said[0] - had[0] < 10 and said[1] and len(said[1] & had[1]) >= 0.8 * len(said[1]) and len(said[1]) >= 3:
            return
        _said_last[who] = said
        while len(_said_last) > 40:
            _said_last.pop(next(iter(_said_last)))
    line = {"type": "chat", "from": str(them.get("name") or ev.get("from") or ""), "from_id": who, "text": text,
            "chat_type": "Normal", "position": spot, "voice": True, "sure": sure}
    # (never the words: Sapphire's log is not where what people say aloud is kept)
    logger.info(f"[OPENSIM] live voice: {mind._n(line['from'])} was heard through {best.scope} ({len(box)} "
                f"cop{'y' if len(box) == 1 else 'ies'}, {len(text.split())} words, {len(hearers)} of hers listening"
                + ("" if sure or not any(x.owner_id == who for x in near) else ", not surely the owner alone") + ")")
    key = (who, text)
    with mind._lock:
        mind._lines[key] = {"ev": line, "hearers": hearers}
    if mind._decide(key) and owner:
        took(who, text, "live")
    for x in near:
        _face(x, far(x), spot)


def _face(x, distance, spot):
    """She turns to whoever speaks to her, as her gateway does by itself for typed chat."""
    if distance > TURN or x.tag or x.riding or x.heading:
        return
    try:
        code, st = x.body.call("state", get=True, timeout=2)
        if code == 200 and not st.get("moving") and not st.get("sitting"):
            x.body.call("turn_to", {"position": spot}, timeout=5)
    except OSError:
        pass


def _words(e, audio):
    """The clip as words, by Sapphire's own speech recognition, or '' (silence, noise, or it could not be done)."""
    from core.stt.providers.base import STTFailed
    from core.stt.utils import can_transcribe
    from core.voice_privacy import HearingRefused, stt_gate_reason, transcribe_for
    system = mind._system()
    ok, why = can_transcribe(getattr(system, "whisper_client", None))
    if not ok:
        _note(f"she cannot hear what is said aloud ({why}). Turn speech recognition on in Sapphire's settings.")
        return ""
    fd, path = tempfile.mkstemp(suffix=".wav")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(audio)
        with acting.unless_someone(acting.account_owner(mind.NAME, e.scope), mind.NAME):
            return str(transcribe_for(system, path, lambda: stt_gate_reason(
                system.llm_chat.session_manager.read_chat_settings(e.chat))) or "")
    except (HearingRefused, STTFailed) as err:
        _note(f"what was said aloud was not transcribed ({' '.join(str(err).split())[:160]})")
        return ""
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
