# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The version, and the settings a user changes without editing Python.

The settings are one JSON file outside the script's folder, so that replacing
the folder with a new release keeps them:

    ~/Library/Application Support/LiveOSCQuery/settings.json      macOS
    %APPDATA%\\LiveOSCQuery\\settings.json                          Windows

    {
      "name": "LiveOSCQuery",
      "http_port": 7120,
      "osc_port": 7121,
      "network": "all",
      "track_guid": true,
      "allowed_origins": [],
      "app": true,
      "short_name": "myliveset"
    }

Every key may be left out; a key left out keeps its default. "network" is
"all", the default (any machine on the network reaches the device and finds it
by name), or "this machine" (only clients on this Mac). "track_guid": true,
the default, stores a track's identity in the set the first time a client
asks for /tracks/<n>/guid; false stores nothing, and the guid is not served.
"allowed_origins", empty by default, lists the web origins whose pages may
connect, as "https://example.org" or "http://studio.local:8080": a page
sends its origin, and those of this computer (localhost, 127.0.0.1, [::1])
and of the address the device is served at are always allowed, any other
refused (app/server.py). Each one's host is also a name a request may be
sent to (the Host header), besides IP addresses, localhost, names in .local
and this machine's name. "app": true, the default, serves the app under
/app/ on the HTTP port (app/webapp.py); false turns it off alone, the tree
and every client served as before. "short_name", "myliveset" by default, is what
one types in a browser of the network, myliveset.local, to have the app
(app/shortname.py); "" announces none and leaves port 80 alone. The file is read when
the script starts: at Live's start, when LiveOSCQuery is selected again in
Live's settings, or at a reload. A file that cannot be read, a key that is not
known and a value that is not valid are each logged, and the default is used:
the script starts in every case.
"""

from __future__ import annotations

import json
import os
import re

VERSION = "0.5.1"



def settings_path(system=None, environ=None):
    """Where the settings live: where each system keeps an application's own files.

    macOS: ~/Library/Application Support/LiveOSCQuery/settings.json.
    Windows: %APPDATA%\\LiveOSCQuery\\settings.json, the roaming folder, or
    ~\\AppData\\Roaming when APPDATA is not set.
    """
    system = os.name if system is None else system
    environ = os.environ if environ is None else environ
    if system == "nt":
        base = environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
        return os.path.join(base, "LiveOSCQuery", "settings.json")
    return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "LiveOSCQuery",
                        "settings.json")


PATH = settings_path()

DEFAULTS = {"name": "LiveOSCQuery", "http_port": 7120, "osc_port": 7121, "network": "all", "track_guid": True,
            "allowed_origins": [], "app": True, "short_name": "myliveset"}

NETWORK = {"all": "", "this machine": "localhost"}     # the value, and the core's `listen`


def _name(value):
    # the core refuses an empty name, a dot, or more than 63 bytes: it would not be announced
    if not isinstance(value, str) or not value.strip() or "." in value or len(value.encode()) > 63:
        return None
    return value


def _port(value):
    if isinstance(value, bool) or not isinstance(value, int) or not 1024 <= value <= 65535:
        return None
    return value


def _network(value):
    return value if value in NETWORK else None


def _flag(value):
    return value if isinstance(value, bool) else None


def _short_name(value):
    # one label of a host name, or "" for none
    if not isinstance(value, str) or not re.fullmatch(r"([a-z0-9]([a-z0-9-]{0,58}[a-z0-9])?)?", value):
        return None
    return value


def _origins(value):
    from .server import normal_origin
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        return None
    origins = [normal_origin(v) for v in value]
    return None if None in origins else origins


CHECKS = {"name": _name, "http_port": _port, "osc_port": _port, "network": _network, "track_guid": _flag,
          "allowed_origins": _origins, "app": _flag, "short_name": _short_name}

WHY = {"name": "a name of 1 to 63 bytes, without a dot", "http_port": "a whole number from 1024 to 65535",
       "osc_port": "a whole number from 1024 to 65535", "network": '"all" or "this machine"',
       "track_guid": "true or false",
       "allowed_origins": 'a list of origins such as "https://example.org", each a scheme, a host and a port at most',
       "app": "true or false",
       "short_name": '"", or 1 to 60 small letters, digits and hyphens, with no hyphen at the ends'}


def shown(path):
    """The path as the log writes it: the home folder as ~, no user name in a log shared to report a bug."""
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path == home or path.startswith(home + os.sep) else path


def read(path=PATH):
    """The settings, and what to log about them: (settings, [lines])."""
    settings, notes = dict(DEFAULTS), []
    real, path = path, shown(path)
    try:
        with open(real, "rb") as f:
            text = f.read()
    except FileNotFoundError:
        return settings, [f"settings: no file at {path}, defaults used"]
    except OSError as e:
        return settings, [f"settings: {path} not read ({e.strerror}), defaults used"]
    try:
        given = json.loads(text)            # UTF-8 or UTF-16, with a mark at the start or not
    except UnicodeError:
        return settings, [f"settings: {path} is not saved as UTF-8, defaults used; save it again with the encoding UTF-8"]
    except ValueError as e:
        return settings, [f"settings: {path} is not JSON ({e}), defaults used"]
    if not isinstance(given, dict):
        return settings, [f"settings: {path} holds no JSON object, defaults used"]
    for key, value in given.items():
        if key not in CHECKS:
            notes.append(f"settings: unknown key {key!r} ignored; the keys are {', '.join(DEFAULTS)}")
            continue
        checked = CHECKS[key](value)
        if checked is None:
            notes.append(f"settings: {key} = {value!r} is not {WHY[key]}; {DEFAULTS[key]!r} used")
            continue
        settings[key] = checked
    if settings["http_port"] == settings["osc_port"]:
        notes.append(f"settings: http_port and osc_port are both {settings['http_port']}; "
                     f"the defaults {DEFAULTS['http_port']} and {DEFAULTS['osc_port']} used")
        settings["http_port"], settings["osc_port"] = DEFAULTS["http_port"], DEFAULTS["osc_port"]
    changed = {k: v for k, v in settings.items() if v != DEFAULTS[k]}
    said = ", ".join(f"{k} {v!r}" for k, v in changed.items()) or "nothing changed from the defaults"
    return settings, notes + [f"settings: {path} read: {said}"]


def options(settings):
    """The keyword arguments of App for these settings."""
    return {"name": settings["name"], "http_port": settings["http_port"],
            "osc_port": settings["osc_port"], "listen": NETWORK[settings["network"]],
            "track_guid": settings["track_guid"], "allowed_origins": tuple(settings["allowed_origins"]),
            "app": settings["app"], "short_name": settings["short_name"]}
