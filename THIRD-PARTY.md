# Third-party code

LiveOSCQuery is MIT, Copyright (c) 2026 Julien Bayle ([LICENSE.md](LICENSE.md)).
The code below is not part of it. It is copied here unmodified and keeps its
own license, with its own license file.

In the release archive and in the repository, under `vendor/`:

| Folder | What | License | Copyright |
| :- | :- | :- | :- |
| `vendor/prism-oscquery` | prism-oscquery 0.7.3 | MIT, `vendor/prism-oscquery/LICENSE` | 2026 CNRS |
| `vendor/websockets` | websockets 17.4 | BSD-3-Clause, `vendor/websockets/LICENSE` | Aymeric Augustin and contributors |
| `vendor/zeroconf` | zeroconf 0.154.0 | LGPL-2.1-or-later, `vendor/zeroconf/COPYING` | the authors named in `COPYING` |
| `vendor/ifaddr` | ifaddr 0.2.0 | MIT, `vendor/ifaddr/LICENSE.txt` | 2014 Stefan C. Mueller |
| `vendor/cpython-ctypes` | the `ctypes` package of CPython 3.11.14 | PSF-2.0, `vendor/cpython-ctypes/LICENSE.txt` | the Python Software Foundation |

In the repository only: `tests/spec/`, a copy of the frames the server is
tested against. Its copyright and license are in the headers of its files.

## Versions and checksums

Copied unmodified under `vendor/`, each with its own license:

- `vendor/prism-oscquery`: prism-oscquery 0.7.3 (MIT), the tree of its tag `v0.7.3` (`4ca17b8`).
- `vendor/websockets`: websockets 17.4 (BSD-3-Clause), pure Python, built with `BUILD_EXTENSION=no`.
- `vendor/zeroconf`: zeroconf 0.154.0 (LGPL-2.1-or-later), pure Python, built with `SKIP_CYTHON=1`.
- `vendor/ifaddr`: ifaddr 0.2.0 (MIT).
- `vendor/cpython-ctypes`: the `ctypes` package of CPython 3.11.14 (PSF-2.0), used only by a Python that lacks it, as Live's does.

The versions satisfy what prism-oscquery 0.7.3 requires, as 0.6.0 to 0.6.4 did: websockets 17 or later, zeroconf 0.151.5 or later, ifaddr 0.2 or later. The sdists' SHA-256: websockets-17.4.tar.gz `09d3939b70df0c8ad2da145ebd50978bccaee1d565e838b0e7921a34d38571eb`, zeroconf-0.154.0.tar.gz `830315497af9bbd75924c2218cd3b64f0bde0e808ee316aabb5d9288836c0c43`, ifaddr-0.2.0-py3-none-any.whl `085e0305cfe6f16ab12d72e2024030f5d52674afad6911bb1eee207177b8a748`.
