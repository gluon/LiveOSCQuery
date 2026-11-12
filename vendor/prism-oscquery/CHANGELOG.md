# Changelog

Every notable change of prism-oscquery. Format:
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions:
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Up to 0.4.0 this package was developed as the core of the TouchDesigner component
`oscquery` of prism-td-components, and released inside it under the tags
`oscquery/vX.Y.Z`. That history is in the component's
[CHANGELOG](https://gitlab.prism.cnrs.fr/labo/outils/prism-td-components/-/blob/oscquery/v0.4.0/oscquery/CHANGELOG.md).
This repository is the only source of the package since 0.4.0.

## [Unreleased]

## [0.4.0] - 2026-11-12

First release as a standalone repository. The package, `src/prism_oscquery`, is
the core released inside the TouchDesigner component under the tag
`oscquery/v0.4.0` on 2026-11-11, unchanged, and keeps its version: what that
version brought, `prism_oscquery.net` among it, is in the
[CHANGELOG of the component](https://gitlab.prism.cnrs.fr/labo/outils/prism-td-components/-/blob/oscquery/v0.4.0/oscquery/CHANGELOG.md#040---2026-11-11).
This release adds the repository, its documentation and two examples.

### Added

- This repository: the README with the conformance table to the OSCQuery
  proposal, the extensions and the functions; `docs/`, the API reference and a
  page per example; this CHANGELOG; the MIT `LICENSE`.
- `examples/bridge.py`: a parameter of one device follows a parameter of another,
  rescaled from one range to the other with `--rescale`.
- `examples/peers.py`: who follows a device and what each one listens to, read
  from `?PEERS` with urllib, from a device that declares `PEERS`.
- `examples/client.py --interface`: where to look for a device found by name.
- A test runs each example. The one that follows a device by its name announces
  it over mDNS on loopback, and runs only with `PRISM_MDNS_TESTS=1`.
- A wheel and an sdist attached to the Release, with their SHA-256.

### Changed

- Installation from this repository:
  `pip install "prism-oscquery[mdns] @ git+https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery.git@v0.4.0"`.
  The `#subdirectory=oscquery` of prism-td-components still installs the package
  at the tags `oscquery/v0.4.0` and earlier; it no longer follows it.
- The examples are in `examples/`, no longer in `examples/python/`.
- Tests: the addresses of `tests/test_peers.py` are in the documentation range
  `192.0.2.0/24`.

[Unreleased]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/compare/v0.4.0...main
[0.4.0]: https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases/v0.4.0
