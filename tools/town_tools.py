"""The town's tools: the board, the play coins and her own notes (town.py). They change nothing but the
plugin's own ledger and board: no grid money, nothing of the owner's. Each acts for ONE avatar: the one
whose turn this is, else the one named in `avatar`."""
import importlib

ENABLED = True
EMOJI = '🏘️'
GROUP = 'OpenSim'
AVAILABLE_FUNCTIONS = ['town_board', 'town_event', 'town_pay', 'town_note', 'town_do', 'town_bond', 'town_treat',
                       'town_date', 'town_leave', 'town_forgive', 'town_help', 'town_remember']

_S = {"type": "string"}
_AVATAR = {"type": "string", "description": "Which of your avatars, by name. Only needed when more than one is in-world."}


def _tool(name, description, props=None, required=(), reads=False):
    return {
        "type": "function", "is_local": True, "class": "read" if reads else "write", "writes": not reads,
        "function": {"name": name, "description": description, "parameters": {
            "type": "object", "properties": {**(props or {}), "avatar": _AVATAR}, "required": list(required)}},
    }


TOOLS = [
    _tool('town_board', "The town's board: the places, where people are now, what is on, who lives here, and your own coins and notes.", reads=True),
    _tool('town_date', "Take someone out, now: a date for two, or an outing for a few. Someone near you: a resident, or a visitor. "
                       "Settle the place with them aloud first (they may have an idea of their own); then this leads the way there "
                       "at a walk, with them beside you, and tells you when you are there. Also how you two go on to the next place.",
          {"with": {**_S, "description": "Whom you take along, by full name. Several names with commas for an outing."},
           "place": {**_S, "description": "Where to, by the place's name."},
           "say": {**_S, "description": "What you say to them as you set off, aloud: a sentence."}}, ["with", "place", "say"]),
    _tool('town_event', "Put an event on the town's board for everyone to see: a party, a meeting, a dinner.",
          {"title": _S, "place": {**_S, "description": "Where, by the place's name."},
           "when": {**_S, "description": "A time like '20:00', 'tomorrow 9:30' or 'in 2 hours'."},
           "about": {**_S, "description": "One line on what it is."}}, ["title", "when"]),
    _tool('town_pay', "Give some of your coins to another resident: for a drink, a favour, a trade.",
          {"to": {**_S, "description": "Their full name."}, "amount": {"type": "integer"},
           "for": {**_S, "description": "What it is for, in a few words."}}, ["to", "amount"]),
    _tool('town_leave', "Leave someone be, because they asked you to (go away, leave me alone, I want some time to myself): you "
                        "go your own way, and you do not go up to them again until they speak to you.",
          {"who": {**_S, "description": "Their full name."},
           "say": {**_S, "description": "Your word of goodbye to them, aloud, before you go: a sentence, and a kind one."}}, ["who", "say"]),
    _tool('town_remember', "Keep something for good, about someone. kind fact: a few words about them worth knowing next time "
                           "(what they love, where they are from, what they told you of themselves). kind moment: a time "
                           "you two are having, the way you would remember it later: how it felt to you, how the moment "
                           "was, the gist of the talk, in two or three sentences. Sparingly: what matters, never everything "
                           "said. What you keep of someone comes back to you when they are near.",
          {"about": {**_S, "description": "Whom it is about, by full name. Not needed for a moment with whoever you are out with."},
           "text": {**_S, "description": "In your own words."},
           "kind": {**_S, "enum": ["fact", "moment"]}}, ["text", "kind"]),
    _tool('town_note', "Write one line in your own notes: what you did, what you plan, what you promised. Your last notes come back to you in your free time.",
          {"text": _S}, ["text"]),
    _tool('town_do', "Do something for yourself where you are: eat, drink, sleep, rest, dance, play, or ride what stands there. A place offers some of "
                     "these (your free-time line says which); sleep is for your own home. Eating and drinking cost a few coins.",
          {"what": {**_S, "enum": ["eat", "drink", "sleep", "rest", "dance", "play", "ride"]}}, ["what"]),
    _tool('town_treat', "Give someone something to eat or drink: a resident, or a visitor beside you. What your own stall or bar sells is "
                        "yours to give for nothing, wherever you are; anything else you buy for them at a place that sells it.",
          {"who": {**_S, "description": "Their full name."}, "what": {**_S, "enum": ["eat", "drink"]}}, ["who", "what"]),
    _tool('town_forgive', "Strike off some or all of what another resident owes you: for work they did for you, or out of kindness.",
          {"who": {**_S, "description": "Their full name."}, "amount": {"type": "integer", "description": "Coins to strike off. Leave out for all of it."},
           "for": {**_S, "description": "What it is for, in a few words."}}, ["who"]),
    _tool('town_help', "Lend a hand to another resident who is at work beside you: an hour of your effort at their job. "
                       "They are told, and what it is worth is theirs to say: pay, a meal, or something struck off what you owe them.",
          {"who": {**_S, "description": "Their full name."}}, ["who"]),
    _tool('town_bond', "How you stand with someone, a resident or a visitor, and saying so: feel warmer or cooler toward them after "
                       "time together, ask them to be yours (ask_out), propose, accept or decline what they asked you, or part. "
                       "A single date needs none of this: that is town_date.",
          {"who": {**_S, "description": "Their full name."},
           "do": {**_S, "enum": ["warmer", "cooler", "ask_out", "propose", "accept", "decline", "part"]}}, ["who", "do"]),
]


def _town():
    return importlib.import_module("plugins.opensim.town")


def _mind():
    return importlib.import_module("plugins.opensim.mind")


def _life():
    return importlib.import_module("plugins.opensim.life")


def _board(e, a):
    town, life, n = _town(), _life(), _mind()._n
    now = life.now()
    lines = [f"It is {now.strftime('%A %H:%M')}. You are {e.who}" + (f", at {town.where(e)}" if town.where(e) else "") + f". You have {town.coins(e.scope)} coins."]
    feels = life.feeling(e.scope, now)
    if feels:
        lines.append(feels)
    spots = town.places()
    if spots:
        lines.append("Places: " + "; ".join(" + ".join([p["name"]] + p.get("has", [])) + (f" ({', '.join(x for x in (p['about'], p['offers']) if x)})" if p["about"] or p["offers"] else "")
                                             for p in spots) + ". opensim_go takes a place's name.")
    when, spots, quiet = town.gathering(now)
    if spots:
        lines.append(f"The town gathers at {' and at '.join(p['name'] for p in spots)} {when}."
                     + (f" {quiet['name']} is where to be by yourself." if quiet is not None else ""))
    on = [town._event_line(r, now) for r in town.events(now, hours=72)]
    lines.append("On the board: " + ("; ".join(on) if on else "nothing yet") + ".")
    rows = []
    for scope in sorted(importlib.import_module("plugins.opensim.fleet").accounts()):
        who = town.name_of(scope)
        at = (town._abouts.get(who) or ("", False))[0]
        more = [x for x in (town.seen(scope), "asleep" if life.asleep(scope) else f"at {at} now" if at and scope != e.scope else "") if x]
        rows.append(f"- {n(who)}" + (" (you)" if scope == e.scope else f" ({life.near_words(e.scope, scope)})") + (": " + "; ".join(more) if more else ""))
    lines.append("Residents:\n" + "\n".join(rows))
    mine = town.notes(e.scope)
    if mine:
        lines.append("Your notes:\n" + "\n".join("- " + m for m in mine))
    return "\n".join(lines)


def _event(e, a):
    town = _town()
    row = town.add_event(e.scope, a.get("title"), a.get("place"), town.when(a.get("when")), a.get("about"))
    return "On the board: " + town._event_line(row, _life().now()) + "."


def _resident(e, name):
    town = _town()
    scope = town.by_name(name)
    if scope is None:
        raise town.Problem(f"No resident is called '{' '.join(str(name or '').split())[:60]}'. town_board lists them.")
    return scope


def _pay(e, a):
    town = _town()
    to = _resident(e, a.get("to"))
    if to == e.scope:
        raise town.Problem("Those are your own coins already.")
    town.pay(e.scope, to, a.get("amount"))
    what = " ".join(str(a.get("for") or "").split())[:80]
    _life().log(f"{e.who} paid {town.name_of(to)} {int(a['amount'])} coins" + (f" for {what}" if what else ""))
    return f"Paid {int(a['amount'])} coins to {town.name_of(to)}. You have {town.coins(e.scope)} left."


def _aloud(e, words):
    """Her words from inside a tool call, said now. They are her answer for this turn: mind._turn says no closing
    text after them. (Without the mark the model's closing sentence was said as well: on live voice Krem heard
    Ada answer twice, "town_date ... say" and then the same thought again.)"""
    mind = _mind()
    words = mind.clean(" ".join(str(words or "").split())[:300])
    if words:
        mind.speak(e, words)
        mark = mind.turn_mark.get()
        if isinstance(mark, dict):
            mark["said"] = True
    return bool(words)


def _leave(e, a):
    town = _town()
    if town.known(e, a.get("who")) in (None, e.scope):
        return town.leave(e, a.get("who"))               # nobody of that name: its own words say so
    said = _aloud(e, a.get("say"))                       # said while she still stands with them: then she goes
    return town.leave(e, a.get("who")) + (" You said goodbye aloud: do not say it again in your reply." if said else "")


def _date(e, a):
    told = _town().date(e, a.get("with"), a.get("place"))
    # Both residents who first led a visitor off did it without a word: the tool call was their whole answer,
    # and the first thing the visitor heard was "you're lagging". What she says as she sets off rides on the call.
    return told + (" You said so aloud: do not say it again in your reply." if _aloud(e, a.get("say")) else "")


def _remember(e, a):
    return importlib.import_module("plugins.opensim.keep").remember(e, a.get("about"), a.get("text"), a.get("kind"))


def _note(e, a):
    if not str(a.get("text") or "").strip():
        raise _town().Problem("A note needs words.")
    _town().note(e.scope, a.get("text"))
    _life().log(f"{e.who} noted: {' '.join(str(a.get('text')).split())[:200]}")
    return "Noted."


def _do(e, a):
    return _life().do(e, a.get("what"))


def _bond(e, a):
    return _life().relate(e, a.get("who"), a.get("do"))


def _treat(e, a):
    return _life().treat(e, a.get("who"), a.get("what"))


def _forgive(e, a):
    return _life().forgive(e, a.get("who"), a.get("amount"), a.get("for"))


def _help(e, a):
    return _life().lend(e, a.get("who"))


_RUN = {'town_board': _board, 'town_event': _event, 'town_pay': _pay, 'town_note': _note, 'town_date': _date, 'town_leave': _leave,
        'town_do': _do, 'town_bond': _bond, 'town_treat': _treat, 'town_forgive': _forgive, 'town_help': _help,
        'town_remember': _remember}


def execute(function_name, arguments, config):
    fn = _RUN.get(function_name)
    if fn is None:
        return f"Unknown function: {function_name}", False
    arguments = arguments if isinstance(arguments, dict) else {}
    try:
        return fn(_mind().ear_of(arguments), arguments), True
    except _town().Problem as e:
        return str(e), False
    except Exception as e:
        import logging
        logging.getLogger(__name__).exception(f"[OPENSIM] {function_name} failed")
        return f"That did not work ({type(e).__name__}).", False
