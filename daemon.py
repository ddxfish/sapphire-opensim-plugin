"""The plugin's daemon: the avatars' keeper (fleet.py). Stopping it takes every avatar out of the world."""
import importlib

_fleet = None                                    # the fleet that was started: stop() ends THAT one, whatever an import would find by then


def start(plugin_loader, settings):
    global _fleet
    _fleet = importlib.import_module("plugins.opensim.fleet")
    _fleet.start(plugin_loader)


def stop():
    global _fleet
    fleet, _fleet = _fleet, None
    if fleet:
        fleet.shutdown()
