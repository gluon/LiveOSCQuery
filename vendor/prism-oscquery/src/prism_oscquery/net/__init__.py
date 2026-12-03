# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""OSCQuery server and client on real sockets, for use outside TouchDesigner.

TouchDesigner takes only discovery.py, announce.py and ports.py from this
folder, as text DATs: importing this package there is never needed.
"""

from .client import OscQueryClient
from .host import Closed
from .server import OscQueryServer

__all__ = ["Closed", "OscQueryClient", "OscQueryServer"]
