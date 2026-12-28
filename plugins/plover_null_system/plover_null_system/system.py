"""Null: English Stenotype keys with no dictionaries, so strokes come out untranslated.

Only two dictionaries: null-commands.json (Plover on/off) and the shared
switch.json (switch between English Stenotype, Lapwing and Null).
"""

from plover.system.english_stenotype import *  # noqa: F401,F403

DICTIONARIES_ROOT = "asset:plover_null_system:dictionaries"
DEFAULT_DICTIONARIES = ("switch.json", "null-commands.json")
