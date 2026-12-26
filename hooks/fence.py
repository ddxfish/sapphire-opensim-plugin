"""The fence around a turn that is not the owner's alone: in a chat the owner picked for an avatar, and in her
own chat unless Allow all tools is ticked on that avatar. A picked chat may hold the owner's whole toolset and
memory, her own chat whatever her rule names; words typed by a stranger in-world must not drive them. Such a
turn has her body's and the town's tools and nothing else.

The fence is on the turn, not on the chat: mind._turn marks the context its item is queued in, the inbox
runs the turn and every tool call of it in a copy of that context, and both gates read the mark there
(mind.fenced). Nothing is counted and nothing has to be taken down when a wait ends.

Two gates, so one failing leaves the other: the tools she is shown (tools_filter), and the tool she calls
(pre_execute). Each is closed by its own errors: if the answer cannot be worked out, the tools go. The
plugin is `privacy_aware` so the runner never withholds them."""
import importlib
import logging

logger = logging.getLogger(__name__)


def _mind():
    return importlib.import_module("plugins.opensim.mind")


def _allowed():
    """Her body's tools, and the town's: the board and a ledger of play coins, nothing of the owner's."""
    return _mind().BODY_TOOLS | importlib.import_module("plugins.opensim.town").TOWN_TOOLS


def tools_filter(event):
    try:
        mind = _mind()
        if not mind.fenced():
            return
        had = len(event.tools or [])
        event.tools = [t for t in (event.tools or [])
                       if isinstance(t, dict) and (t.get("function") or {}).get("name") in _allowed()]
        logger.info(f"[OPENSIM] a turn that is not the owner's alone: {had} tools held to her {len(event.tools)} OpenSim ones")
    except Exception:
        event.tools = []                     # the runner would ship the whole list on a raise


def pre_execute(event):
    try:
        mind = _mind()
        blocked = mind.fenced() and event.function_name not in _allowed()
    except Exception:
        blocked = True
    if blocked:
        event.skip_llm = True
        event.result = ("This turn was started by what was heard in OpenSim, not by your user alone, so only "
                        "your OpenSim tools work in it.")
