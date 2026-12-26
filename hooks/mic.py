"""The owner's own voice, while their avatar stands near one of hers in-world (Krem, 2026-12-25).

For a grid without voice chat, or a viewer without a microphone: the owner speaks into Sapphire's microphone as always. When their avatar
is in earshot of an avatar of hers, those words are heard THERE: they go to her ears as the owner's line,
who answers is decided as for a typed line (a name picks, no name means everyone in earshot), and she
answers from her avatar, in her voice and in local chat. Taken words run no turn here (the hook empties
them), so nothing is said on the desk speakers and nobody answers twice.

Only this computer's own microphones: the wake word, the browser's mic button and conversation mode. Never
a satellite in another room, a phone call or the MCP `listen` tool. Never words meant for a private chat:
what is said in-world is public."""
import importlib
import logging

logger = logging.getLogger(__name__)
LANES = ("wake", "browser", "conversation")


def post_stt(event):
    try:
        if (event.metadata or {}).get("lane") not in LANES or event.chat_private:
            return
        text = " ".join(str(event.input or "").split())
        if text and importlib.import_module("plugins.opensim.mind").spoken(text):
            logger.info("[OPENSIM] the owner's spoken words were heard in-world: no turn here")
            event.input = ""
    except Exception:
        logger.exception("[OPENSIM] the owner's voice could not be taken in-world: it is answered here")


handle = post_stt
