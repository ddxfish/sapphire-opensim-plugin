"""A chat an avatar lives in was renamed: her tools come off it (mind.renamed). The rule still names the
old chat, so the keeper takes her out of the world and the page says why."""
import importlib
import logging

logger = logging.getLogger(__name__)


def chat_renamed(event):
    try:
        meta = event.metadata or {}
        old, new = str(meta.get("old") or ""), str(meta.get("new") or "")
        if old and new:
            importlib.import_module("plugins.opensim.mind").renamed(old, new)
    except Exception as e:
        logger.warning(f"[OPENSIM] a renamed chat was not tidied: {type(e).__name__}")


handle = chat_renamed
