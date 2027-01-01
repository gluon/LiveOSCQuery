# prism-oscquery

OSCQuery server and client in pure Python, for scripts, tools and hosts that are
not Max, Unity or TouchDesigner. It speaks OSCQuery with libossia (Max, Unity,
score) and with PRISM's TouchDesigner component, and adds what PRISM measured as
necessary between them: no echo to the sender, crossed writes resolved, values
sent as one bundle per tick, reconnection by itself, and who follows whom
(`?PEERS`, `CLIENT_NAME`).

`PEERS` and `CLIENT_NAME` are two optional extensions to the OSCQuery
proposal, which PRISM proposes for it: a client gives its name with the
WebSocket command `CLIENT_NAME`, and `GET /?PEERS` lists the clients of a
device, their names and what each one listens to. A server declares each in
the `EXTENSIONS` of its `HOST_INFO`, as the proposal provides for its
optional attributes, and a client uses one only on a server that declares
it. Both are backward compatible: a client or a server that does not know
them works with this package as with any other, and `proposal_only=True`
turns them off with every other extension of the package (see
[Extensions](#extensions)).

Made at [PRISM](https://www.prism.cnrs.fr/) (CNRS). MIT licence.

Version 0.8.0, 2027-01-01:
[Release](https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases/v0.8.0).
The same code is the core of the TouchDesigner component
`oscquery` of [prism-td-components](https://gitlab.prism.cnrs.fr/labo/outils/prism-td-components),
which embeds a frozen copy of a version of this package and is not where it is
developed. Every version: [CHANGELOG.md](CHANGELOG.md).

## Requirements

- Python 3.11 or later. Tested on 3.11.14, 3.12.11, 3.13.13 and 3.14.6, macOS 15
  (arm64). The test suite also ran on Windows and Linux, Python 3.11 (see Limits).
- [`websockets`](https://pypi.org/project/websockets/) 17 or later (BSD-3-Clause),
  installed with the package.
- For mDNS, the `mdns` extra: [`zeroconf`](https://pypi.org/project/zeroconf/)
  0.151.5 or later (LGPL-2.1-or-later) and [`ifaddr`](https://pypi.org/project/ifaddr/)
  0.2 or later (MIT). Without it a server still serves and a client still
  connects by host and port; neither announces nor finds a device by name.

The core (`prism_oscquery` without `net`) uses the standard library only.

## Installation

The repository is on the lab's GitLab, with the visibility *internal*: any
user signed in to `gitlab.prism.cnrs.fr` can clone it, with no access to ask
for. git asks for that sign-in (Git Credential Manager or a personal access
token, as in the lab's GitLab onboarding guide). `pip` also needs PyPI, for
`websockets`, `zeroconf` and the build backend `hatchling`. The package is not
on PyPI.

In a venv, at a version tag, here `v0.8.0` (the tags are listed on the
repository's GitLab page; `@main` takes the latest work, untagged):

```
python3 -m venv .venv
.venv/bin/python -m pip install "prism-oscquery[mdns] @ git+https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery.git@v0.8.0"
```

or from a clone:

```
git clone https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery.git
cd prism-oscquery
python3 -m venv .venv
.venv/bin/python -m pip install ".[mdns]"
```

Leave out `[mdns]` to install `websockets` only. Check:

```
.venv/bin/python -c "import prism_oscquery; print(prism_oscquery.__version__)"
```

## Quick start

A device with three parameters:

```python
from prism_oscquery.net import OscQueryServer

server = OscQueryServer("synth", http_port=7110, osc_port=7111)
server.add_float("/filter/cutoff", 1000.0, min=20.0, max=20000.0, clip="both")
server.add_bool("/filter/on", True)
server.add_pulse("/trigger")
server.on_change(lambda address, values: print("written by a client:", address, values))

with server:                        # start() ... close()
    server.set("/filter/cutoff", 440.0)
    input("serving on 7110, Enter to stop\n")
```

What a client gets at `http://127.0.0.1:7110/filter/cutoff`:

```json
{"FULL_PATH": "/filter/cutoff", "TYPE": "f", "ACCESS": 3, "DESCRIPTION": "/filter/cutoff", "CRITICAL": true,
 "RANGE": [{"MIN": 20.0, "MAX": 20000.0}], "CLIPMODE": ["both"], "VALUE": [440.0]}
```

Without a `description`, a parameter is described by its address.

Following that device from another Python:

```python
from prism_oscquery.net import OscQueryClient

client = OscQueryClient(host="127.0.0.1", port=7110, name="my_script")
# or OscQueryClient(device="synth"), found over mDNS and followed if it moves
client.on_change(lambda address, values: print("from the device:", address, values))
with client:
    client.wait_connected(5)
    print(client.parameters["/filter/cutoff"].style, client.get("/filter/cutoff"))   # Float (440.0,)
    client.set("/filter/cutoff", 880.0)
    input("following, Enter to stop\n")
```

The device shows `my_script` among the clients of its `?PEERS`. Everything public
is in [docs/api.md](docs/api.md).

## How it runs

Each server and each client owns one thread and one asyncio loop, which alone
touch the core, and ticks 60 times per second (`rate=`). The methods may be
called from any thread: what they ask goes through a queue drained at the next
tick. Callbacks run on the object's thread: they should not wait. The windows of
the core are counted in ticks: the crossing window of the server is 10 ticks,
167 ms at 60. Lowering `rate` widens it.

Within a tick, a local change is never lost to a value received in the same
tick. On a server the local value wins and reaches every client, its writer
included; on a client the write leaves, and the value of the device is read back
if the two crossed.

## Examples

Each one runs as it is, takes `--help`, and is run by a test of
`tests/test_net_examples.py` (`async_host.py`: of `tests/test_async_host.py`;
the demo: of `tests/test_demo.py`).

| Example | What it shows | Page |
|---|---|---|
| [`examples/server.py`](examples/server.py) | a device with five parameters, one of them moving by itself | [docs/examples/server.md](docs/examples/server.md) |
| [`examples/client.py`](examples/client.py) | following a device by host and port, or by its name over mDNS | [docs/examples/client.md](docs/examples/client.md) |
| [`examples/bridge.py`](examples/bridge.py) | a parameter of one device follows a parameter of another | [docs/examples/bridge.md](docs/examples/bridge.md) |
| [`examples/peers.py`](examples/peers.py) | who follows a device and what each one listens to, read from `?PEERS` with urllib | [docs/examples/peers.md](docs/examples/peers.md) |
| [`examples/calls.py`](examples/calls.py) | a function listened to: two players strike the same bowl, each sees the other's strikes, the host refuses some | [docs/examples/calls.md](docs/examples/calls.md) |
| [`examples/async_host.py`](examples/async_host.py) | a host with a thread and a model of its own, with the public API only: what is listened to, writes applied later, the tree changed while serving | [docs/examples/async_host.md](docs/examples/async_host.md) |
| [`examples/demo/`](examples/demo/) | a device with a tone and a colour, and a client that finds it by its name and plays with it; each shows the other's moves live | [examples/demo/README.md](examples/demo/README.md) |

To see two programs follow each other in a minute: the demo of
[`examples/demo/`](examples/demo/README.md). In a venv with the wheel of a
Release installed, 0.5.0 or later
([Releases](https://gitlab.prism.cnrs.fr/labo/outils/prism-oscquery/-/releases)), with the `mdns` extra, and `numpy` and `sounddevice` for the tone
(each optional), run in one terminal `python demo_server.py --sound --window`,
a device that sounds a tone and shows a colour, and in another
`python demo_client.py --sweep`, which finds it by its name and sweeps its
frequency and hue: you hear and see the device change, and the client shows the
value the device moves by itself. Its README has the install step by step and
the keys.

## Conformance to the OSCQuery proposal

Against the [OSCQuery proposal](https://github.com/Vidvox/OSCQueryProposal/blob/e3d8e3b/README.md)
at commit `e3d8e3b`; "l." is the line of its `README.md`. The proposal has no
version number and has no security: neither does this package (see Limits).

| Proposal | Server (`OscQueryServer`) | Client (`OscQueryClient`) | Test |
|---|---|---|---|
| HTTP 1.1 server; WebSocket on the same port or another (l. 52) | HTTP and WebSocket on one port | WebSocket on `WS_PORT` if published, else on the HTTP port | `test_host_info_answers_on_the_http_port`; `WS_PORT` itself: not by a test |
| Path of the URL is the OSC address (l. 63) | yes | yes | `test_tree_subtree_attribute_and_errors` |
| Query of the URL is one attribute (l. 64) | yes; a node attribute of the proposal it does not serve (`TAGS`, `OVERLOADS`, `HTML`), or a declared extension that is no attribute of the node: 204, without a body | asks `?HOST_INFO` and `?VALUE` | `test_a_node_attribute_of_the_proposal_we_do_not_serve_is_204_without_a_body`, `test_a_declared_extension_that_is_no_attribute_of_this_node_is_204` |
| Fragment stripped and disregarded (l. 65) | yes | sends none | `test_the_fragment_of_a_path_is_disregarded` |
| JSON answers, `application/json` (l. 66) | yes | yes | not by a test |
| mDNS, `_oscjson._tcp.` (l. 67) | announced with the `mdns` extra, withdrawn at close | finds a device by its name with the `mdns` extra | `test_the_device_is_announced_where_it_listens_and_withdrawn_at_close`, `test_a_device_is_followed_by_its_name`; on real mDNS, `test_the_client_follows_a_device_by_its_name` (run with `PRISM_MDNS_TESTS=1`) |
| Errors 204 and 400 (l. 70, 71) | 400 for an attribute outside the proposal and outside what `EXTENSIONS` declares, even beside one it serves (`/f?VALUE&BOGUS`); 204 as above (D-0063, the cases of libossia prism.14) | treats any error as a failed request | `test_an_attribute_outside_the_proposal_and_our_extensions_is_400`, `test_the_server_answers_the_same` |
| Error 404 (l. 72) | for an address it does not have | as above | `test_an_unknown_path_is_not_found` |
| Error 408, made by the client (l. 73) | | a request with no answer in time fails, and the connection is tried again | not by a test |
| `FULL_PATH`, `CONTENTS`, `TYPE` (l. 79 to 81) | yes; a container has `ACCESS` 0 and no `TYPE` | yes; a leaf without `TYPE` or `FULL_PATH` is refused | `test_tree_subtree_attribute_and_errors`, `test_leaf_without_type_or_path_is_refused` |
| `T` and `F` used interchangeably (l. 81, 132) | a toggle accepts `T`, `F` or a number; its `TYPE` is its value, as libossia publishes it | reads `T` and `F` as one toggle | `test_toggle_type_is_its_value`, `test_toggle_accepts_numbers_and_impulses_take_anything`, `test_null_booleans_take_their_value_from_the_typetag` |
| `HOST_INFO`: `NAME`, `EXTENSIONS` (l. 82 to 84) | yes; `EXTENSIONS` lists only what it serves | reads them; sends `CLIENT_NAME`, `PRISM_NAME` and `START_OSC_STREAMING` only to a server that declares them | `test_host_info_lists_only_what_is_served`, `test_the_client_gives_no_name_to_a_server_that_does_not_declare_it`, `test_a_device_that_does_not_declare_osc_streaming_is_not_sent_the_command` |
| `OSC_IP` (l. 85) | not published: the OSC server is at the HTTP server's address | used for writes over UDP, unless it is a loopback address from a device that is not on this machine | `test_values_written_over_udp_go_to_the_published_osc_ip`, `test_a_loopback_osc_ip_says_nothing_about_a_device_on_the_network` |
| `OSC_PORT`, `OSC_TRANSPORT` (l. 86, 87) | published, `UDP` | writes over UDP only to `UDP`; OSC over TCP: no | `test_demo_host_info`, `test_user_change_falls_back_to_udp_on_the_discovered_host` |
| `WS_IP` (l. 88) | not published | not used: a server may publish 127.0.0.1 while it is reached over the network; the host is the one discovered or given | `test_urls_use_the_discovered_host_not_ws_ip` |
| `WS_PORT` (l. 89) | not published: same port as HTTP | used if published | `test_demo_host_info` (read); its use: not by a test |
| `ACCESS` (l. 96 to 99) | 1 for read-only, 2 for a function or a write-only parameter, 3 otherwise, 0 for containers | `ACCESS` 0 skipped, 1 read-only and refused locally, 2 without `VALUE` a function for `call()`: every call leaves | `test_readonly_is_access_one`, `test_read_only_is_refused_locally`, `test_every_type_case` |
| `VALUE` (l. 100 to 102) | yes; a value not yet defined: `{}` | reads it; `{}` means no value yet | `test_a_value_not_yet_defined_is_an_empty_object`, `test_after_a_crossing_an_empty_object_means_no_value_yet` |
| `RANGE`: `MIN`, `MAX`, `VALS` (l. 103 to 106) | `MIN` and `MAX` for numbers, `VALS` for a menu | yes; `VALS` on a string makes a menu | `test_float_range_follows_the_clamps`, `test_menu_publishes_its_names_and_strmenu_none`, `test_every_type_case` |
| `DESCRIPTION` (l. 107) | yes | read, not given by the API | `test_tree_subtree_attribute_and_errors` |
| `TAGS` (l. 108) | no; `?TAGS` is 204 | read, not given by the API | `test_a_node_attribute_of_the_proposal_we_do_not_serve_is_204_without_a_body` |
| `EXTENDED_TYPE` (l. 109) | colors only, one name per component: `color.rgb.r`, `color.rgb.g`, `color.rgb.b` and `color.rgb.a`, the names libossia reads (the proposal's example, l. 477, writes `color.rgba.r` and the like) | a color is recognised by these names, in `EXTENDED_TYPE` or in `UNIT` | `test_rgb_and_rgba_carry_their_components_in_extended_type`, `test_color_as_libossia_writes_it` |
| `UNIT` (l. 110) | declared; no leaf carries one | read for colors (above), given in `ParSpec.units` | `test_describe_gives_access_type_range_and_unit` |
| `CRITICAL` (l. 111) | every leaf `true`, so that libossia writes on the WebSocket | writes on the WebSocket in any case | `test_every_leaf_is_critical_so_libossia_writes_on_the_websocket` |
| `CLIPMODE` (l. 112) | published; what clients write is bounded as it says | bounds its own writes as it says | `test_clipmode_of_each_side`, `test_decode_bounds_as_the_clipmode_says`, `test_write_is_clamped_and_typed` |
| `OVERLOADS` (l. 113) | no; `?OVERLOADS` is 204 | no | `test_a_node_attribute_of_the_proposal_we_do_not_serve_is_204_without_a_body` |
| `HTML` (l. 114) | no; `?HTML` is 204 | no | `test_a_node_attribute_of_the_proposal_we_do_not_serve_is_204_without_a_body` |
| A supported attribute absent from a node (l. 117; `{}`, l. 338 to 346) | `{}` for an attribute it serves that the node does not have (`?UNIT` on a float) | reads `{}` | `test_a_known_attribute_a_node_does_not_have_is_an_empty_object`, `test_a_served_attribute_the_node_does_not_have_is_an_empty_object` |
| One item per type; brackets make inner arrays (l. 118, 119) | publishes no brackets | reads inner arrays; a numeric `TYPE` with brackets such as `i[ff]i` becomes a parameter of its values | `test_nested_arrays_follow_the_brackets_of_the_type`, `test_a_type_with_brackets_also_reads_a_flat_array` |
| `null` as a placeholder (l. 120) | | yes | `test_null_booleans_take_their_value_from_the_typetag` |
| One value for all elements (l. 121) | always arrays | yes | `test_a_single_value_stands_for_every_element`, `test_a_single_value_may_stand_for_the_elements_of_an_inner_array` |
| OSC types and their JSON (l. 125 to 133) | `f` and `i` of 1 to 4 components, `T`/`F`, `s`, `I` for a pulse | `f` and `i` of 1 to 4 components, `T`/`F`, `s`, `N` and `I`; `h`, `d`, `t`, `S`, `c`, `r`, `b`, `m` and more than 4 components skipped and logged | `test_every_type_case`, `test_json_value_types` |
| WebSocket opened by the client (l. 141) | accepts it | opens it after reading `HOST_INFO` and the tree | `test_connecting_reads_the_tree_and_the_values` |
| Text messages, JSON `COMMAND` and `DATA` (l. 142 to 144) | yes | yes | `test_other_commands`, `test_listen_and_ignore` |
| Binary OSC on the WebSocket (l. 145) | yes, one bundle per client and per tick | yes, one bundle per tick | `test_the_values_of_a_tick_leave_as_one_bundle`, `test_a_frame_of_changes_goes_as_one_bundle_on_the_websocket` |
| `LISTEN` (l. 149, 150) | values go only to the clients that listen | listens to every leaf it follows | `test_values_go_only_to_listeners_once_per_frame_last_value`, `test_path_added_as_an_address_fetches_the_node_then_listens` |
| `LISTEN` is specific to the address (l. 151) | yes: a container delivers only its own address | | `test_listen_on_a_container_delivers_only_that_address` |
| Connection broken: listen again (l. 152) | forgets the client | reconnects by itself and listens again | `test_closed_websocket_retries_with_a_growing_delay`, `test_reconnection_keeps_parameters_whose_type_did_not_change` |
| `IGNORE` (l. 153, 154) | yes | | `test_ignore_stops_the_values`, `test_listen_and_ignore` |
| `PATH_CHANGED` (l. 158 to 160) | declared; every batch of changes of the structure ends with one, at the highest path common to all it removed, renamed or added (l. 160), after the `PATH_REMOVED`, `PATH_RENAMED` and `PATH_ADDED` it sums up | reads the path it names, one reading at a time | `test_a_batch_ends_with_one_path_changed_at_the_highest_common_path`, `test_a_batch_of_the_server_ends_with_one_path_changed`; client: `test_one_reading_at_a_time_and_the_changes_meanwhile_make_one_more`, `test_the_whole_tree_is_never_read_for_a_change`, `test_path_changed_carries_a_string_in_the_proposal` |
| `PATH_RENAMED` (l. 161 to 165) | declared; `rename()` sends one with `OLD` and `NEW`, and the clients that listened to the old addresses listen to the new ones (l. 165) | applies it without reading anything, and keeps the values | `test_a_renaming_gives_old_and_new`, `test_a_container_is_renamed_and_its_listeners_follow`; client: `test_a_renaming_is_applied_without_reading_anything` |
| `PATH_REMOVED` (l. 166) | yes, per tick | yes | `test_a_parameter_removed_while_serving_is_announced`, `test_path_removed_rebuilds_without_the_subtree` |
| `PATH_ADDED` (l. 167) | the address, as libossia sends it, then `ATTRIBUTES_CHANGED` with the node | takes the address or the node | `test_tree_changes_are_batched_and_libossia_gets_the_node`, `test_path_added_as_libossia_sends_it_and_as_a_node` |

## Extensions

### PRISM extensions

Optional extensions to the OSCQuery proposal. Each is declared in the
`EXTENSIONS` of the server's `HOST_INFO`, and the client uses it only on a server
that declares it: backward compatible with any client or server of the
proposal. `OscQueryServer(..., proposal_only=True)` declares, sends and serves
none of them, nor what it speaks of libossia (below): `?PEERS` and
`?PRISM_CONNECTIONS` are then 400, `CLIENT_NAME` and `PRISM_NAME` ignored (0.5.0). `?PEERS` and `CLIENT_NAME` are the names
PRISM proposes for OSCQuery; `?PRISM_CONNECTIONS` and `PRISM_NAME` are the
earlier names, kept until PRISM's other clients use the new ones, then removed.

| Key | What it does | Server | Client | Since | Test |
|---|---|---|---|---|---|
| `PEERS` | `GET /?PEERS`, at the root only: `CLIENTS` (`IP`, `PORT`, `NAME`, `OSC_PORT`, `SENDER_PORT`, `LISTEN`, `PACKETS`, `CALLS_LOST`) and `SENDERS`, the UDP sources that are no client (`IP`, `PORT`, `PACKETS`, `LAST_MS`), most recent first. A field it cannot fill is omitted. On another path: 204 | answers it; `peers()` gives the same | | 0.4.0 | `tests/test_peers.py`, `test_peers_is_served_over_http_and_by_the_api` |
| `CLIENT_NAME` | WebSocket text `{"COMMAND": "CLIENT_NAME", "DATA": "<name>"}`: the name the server shows for that client in `?PEERS` | accepts it, for that connection | sends `name=` on each connection | 0.4.0 | `test_a_client_name_shows_in_peers`, `test_the_client_gives_client_name_to_a_server_that_declares_it`, `test_the_device_sees_the_name_of_the_client` |
| `PRISM_CONNECTIONS` | `GET /?PRISM_CONNECTIONS`, on any path: the keys of `?PEERS` in the format of ossia-prism `2.1.0+prism.10` (`""` and 0 for what is unknown, senders oldest first) | answers it; `connections()` gives the same | | 0.3.3 | `test_prism_connections_lists_clients_and_senders_as_libossia_does`, `test_prism_connections_shows_the_name_a_client_gave` |
| `LISTEN_CALLS` | on a function (`ACCESS` 2, no `VALUE`), whether its calls can be listened to: a `LISTEN` then gives every call of the others | says it on each function, and sends the calls once accepted, their author excepted | sends `LISTEN` for a function only where it is `true` | 0.8.0 | `tests/test_listen_calls.py`, the `r20-*` frames of `tests/spec` |
| `PRISM_NAME`, implied by `PRISM_CONNECTIONS` | the earlier `CLIENT_NAME` | accepts it | sends it to a server that declares `PRISM_CONNECTIONS` and not `CLIENT_NAME`; never both | 0.3.5 | `test_the_client_gives_its_name_to_a_server_that_declares_prism_connections`, `test_a_server_that_declares_both_gets_client_name_only` |

### What it speaks of libossia

Not in the proposal, spoken by libossia (Max, Unity, score):

| Key | Server | Client | Test |
|---|---|---|---|
| `ATTRIBUTES_CHANGED` | declared; sent with the node after `PATH_ADDED` | applies the node it carries, without reading it (0.5.0); without the node, reads it through the one-reading-at-a-time queue of `PATH_CHANGED` | `test_tree_changes_are_batched_and_libossia_gets_the_node`, `test_the_node_carried_is_applied_without_a_reading`, `test_without_the_node_the_readings_go_one_at_a_time` |
| `OSC_STREAMING`, `START_OSC_STREAMING` | declared; the UDP ports a client gives (`LOCAL_SERVER_PORT`, `LOCAL_SENDER_PORT`) make its datagrams its own: not echoed to it | sends it only to a device that declares `OSC_STREAMING`, and only when writing over UDP | `test_a_udp_write_from_the_sender_port_a_client_announced_is_not_echoed_to_it`, `test_a_device_that_does_not_declare_osc_streaming_is_not_sent_the_command`, `test_a_client_writing_over_udp_declares_its_port_for_both_roles` |

## Functions

Every function of the package, with the version of the core that brought it,
where it is documented and what tests it. A name that starts with `test_` is a
test of `tests/`, run by `pytest`. Versions before 0.4.0 are those of the core
inside the TouchDesigner component, where it was developed; the `net` layer,
which makes it a package, came with 0.4.0.

| Function | Method or key | Since | Doc | Test |
|---|---|---|---|---|
| Server: publish parameters of every type | `OscQueryServer`, `add_float`, `add_int`, `add_bool`, `add_string`, `add_menu`, `add_rgb`, `add_rgba`, `add_pulse` | 0.4.0 | [API](docs/api.md#oscqueryserver) | `test_the_tree_and_a_value_are_served`, `test_vectors_and_colors_are_values_of_several_components`, `test_booleans_are_served_as_booleans` |
| Server: parameters added and removed while it serves | `add_*`, `remove` | 0.4.0 | [API](docs/api.md#oscqueryserver) | `test_a_parameter_added_while_serving_is_announced`, `test_a_parameter_removed_while_serving_is_announced` |
| Server: set, get and fire, from any thread, type and bounds kept | `set`, `get`, `pulse` | 0.4.0 | [API](docs/api.md#oscqueryserver) | `test_set_keeps_the_type_and_the_bounds_of_the_leaf` |
| Server: declaring leaves in linear time; only what changed published and compared | `add_*`, `remove`, `set` | 0.5.0 | [API](docs/api.md#parameters) | `test_declaring_leaves_takes_linear_time`, `test_one_leaf_added_to_a_large_device_is_published_alone`, `test_a_tick_compares_only_the_values_set_since_the_last_one` |
| Server: a container removed, a leaf or a container renamed (listeners follow), a container described, write-only leaves, changes grouped | `remove`, `rename`, `describe`, `writeonly=`, `batch` | 0.5.0 | [API](docs/api.md#parameters) | `tests/test_structure.py`, `tests/test_path_changed.py` |
| Server: the first client that listens to a leaf and the last one that stops, the counts | `on_listen`, `listeners`, `listen_counts` | 0.5.0 | [API](docs/api.md#who-follows-it) | `tests/test_listeners.py` |
| Server: a client's write handed to the host, applied when it can, the real value back to the writer if it differs | `on_write`, `Write`, `applied`, `set(after=)` | 0.5.0 | [API](docs/api.md#what-clients-write) | `tests/test_writes.py` |
| Server: the writer of a write `CLIPMODE` bounded told the bound, also when the host applies it; the value the host really holds published outside its range | `applied`, `bound=False` | 0.7.0 | [API](docs/api.md#what-clients-write) | `test_the_writer_of_a_bounded_write_is_told_once_the_host_applied_it`, `test_a_value_set_without_bound_is_published_as_the_host_holds_it` |
| Server: a function of the host, every message to it a call, in order | `add_call`, `on_call`, `Call` | 0.7.0 | [API](docs/api.md#what-clients-write) | `tests/test_calls.py` |
| Server: a function listened to by the other clients, its calls judged by the host or not | `add_call(listen=True)`, `call`, `on_call(judge=True)`, `accept_call`, `refuse_call`, `calls_refused`, `calls_lost` | 0.8.0 | [API](docs/api.md#a-function-that-is-listened-to) | `tests/test_listen_calls.py` |
| Client: the calls of the others received, every one | `on_call`, `listen` | 0.8.0 | [API](docs/api.md#listening-to-a-function) | `tests/test_listen_calls.py` |
| Server: what is written in one bundle, or changed in one tick, leaves in that order, impulses and calls among the values | | 0.8.0 | [CHANGELOG](CHANGELOG.md) | `tests/test_order_in_a_bundle.py` |
| Server: values over UDP to a program without WebSocket, subscribed by the host; a datagram taken by the host before it is read | `udp_open`, `udp_listen`, `udp_ignore`, `udp_close`, `on_datagram` | 0.7.0 | [API](docs/api.md#clients-that-have-udp-only) | `tests/test_udp_clients.py` |
| Server: the tree written a slice at a time, its ETag, a reply bounded by its reader's inactivity | `http_idle_timeout` | 0.5.0 | [API](docs/api.md#oscqueryserver) | `test_the_server_and_its_host_keep_ticking_while_the_tree_is_read`, `test_a_slow_reader_gets_the_whole_tree_past_the_handshake_bound`, `test_the_server_tags_the_tree_and_answers_304_while_it_is_unchanged` |
| Server: the proposal only, no extension of ours | `proposal_only` | 0.5.0 | [API](docs/api.md#oscqueryserver) | `tests/test_proposal_only.py` |
| Server: a web page of another site neither reads nor writes; those of this machine and of its local network do | `allowed_origins`, `weborigin.WebOrigins` | 0.7.0 | [API](docs/api.md#oscqueryserver) | `tests/test_web_origin.py` |
| Server: announced again when the machine's addresses change | `announce` | 0.5.0 | [API](docs/api.md#oscqueryserver) | `tests/test_announce_again.py` |
| Server and client: an address or a network gone is one line in the log of zeroconf, not a traceback | | 0.5.1 | [API](docs/api.md#logging) | `test_a_send_refused_because_the_address_went_away_is_one_line_without_traceback`, `test_every_error_of_a_gone_address_or_network_is_one_line`, `test_any_other_error_keeps_its_traceback`, `test_discovery_quiets_the_same_errors` |
| Server: what clients write | `on_change` | 0.4.0 | [API](docs/api.md#callbacks) | `test_a_write_over_the_websocket_is_applied_relayed_and_not_echoed` |
| Server: ports, 0 for a free one, a port taken raises | `http_port`, `osc_port`, `start` | 0.4.0 | [API](docs/api.md#oscqueryserver) | `test_a_taken_port_raises_from_start`, `test_close_frees_the_ports_and_leaves_no_thread` |
| Server: a burst of values over UDP kept while its thread is busy | `udp_receive_buffer` | 0.6.4 | [API](docs/api.md#oscqueryserver) | `tests/test_udp_burst.py` |
| Server: listen everywhere, on this machine or one interface; the announcement follows | `listen`, `interface` | 0.4.0 | [API](docs/api.md#oscqueryserver) | `test_the_device_is_announced_where_it_listens_and_withdrawn_at_close` |
| Server: announce over mDNS, withdraw at close; a name that cannot be announced refused | `announce` | 0.4.0 | [API](docs/api.md#oscqueryserver) | `test_the_device_is_announced_where_it_listens_and_withdrawn_at_close`, `test_a_name_that_cannot_be_announced_is_refused` |
| Server: tree, sub-tree and one attribute over HTTP | `/`, `/<address>?<ATTRIBUTE>` | 0.2.0 | [Conformance](#conformance-to-the-oscquery-proposal) | `test_tree_subtree_attribute_and_errors`, `test_host_info_lists_only_what_is_served` |
| Server: values out once per tick, one bundle per client, to the clients that listen | `LISTEN`, `IGNORE` | 0.2.0 | [How it runs](#how-it-runs) | `test_values_go_only_to_listeners_once_per_frame_last_value`, `test_the_values_of_a_tick_leave_as_one_bundle`, `test_unchanged_reading_sends_nothing` |
| Server: a write applied, relayed to the other listeners, not echoed to its writer | | 0.2.0 | [How it runs](#how-it-runs) | `test_incoming_values_are_applied_once_per_frame_bounded_and_not_echoed`, `test_a_write_applied_as_written_is_not_echoed` |
| Server: a write refused or bounded sends the real value back to its writer | | 0.2.0 | [How it runs](#how-it-runs) | `test_a_refused_write_sends_the_real_value_back_to_its_sender_only`, `test_a_write_beyond_the_range_is_bounded_and_its_writer_told` |
| Server: a write that crossed a value sent to its writer goes back to it | | 0.3.2 | [How it runs](#how-it-runs) | `test_a_write_that_crossed_a_value_sent_to_its_sender_goes_back_to_it`, `test_the_answer_to_a_crossing_write_does_not_make_the_next_writes_crossings` |
| Server: values over UDP, a client's declared sender port its own | `START_OSC_STREAMING` | 0.3.3 | [libossia](#what-it-speaks-of-libossia) | `test_udp_values_reach_every_websocket_listener`, `test_a_datagram_from_the_port_a_client_declared_is_not_echoed_to_it` |
| Server: tree changes, per tick | `PATH_ADDED`, `PATH_REMOVED`, `ATTRIBUTES_CHANGED`; `PATH_RENAMED`, `PATH_CHANGED` | 0.2.0; `PATH_RENAMED` and `PATH_CHANGED` 0.5.0 | [Conformance](#conformance-to-the-oscquery-proposal) | `test_tree_changes_are_batched_and_libossia_gets_the_node` |
| Server: pings its clients, drops one silent for 15 s | | 0.2.0 | [Limits](#limits) | `test_a_client_gets_pings_and_stays_while_it_answers`, `test_a_silent_client_is_dropped_once_and_gets_nothing_more` |
| Server: who follows it | `?PEERS`, `CLIENT_NAME`, `peers()` | 0.4.0 | [Extensions](#prism-extensions) | `tests/test_peers.py`, `test_peers_is_served_over_http_and_by_the_api` |
| Server: who follows it, earlier names | `?PRISM_CONNECTIONS`, `PRISM_NAME`, `connections()` | 0.3.3 | [Extensions](#prism-extensions) | `test_prism_connections_lists_clients_and_senders_as_libossia_does`, `test_prism_connections_shows_the_name_a_client_gave` |
| Client: follow a device by host and port | `OscQueryClient(host=, port=)` | 0.4.0 | [API](docs/api.md#oscqueryclient) | `test_connecting_reads_the_tree_and_the_values` |
| Client: follow a device by its name, at its new address when it moves | `device=`, `interface=` | 0.4.0 | [API](docs/api.md#oscqueryclient) | `test_a_device_is_followed_by_its_name`, `test_a_device_announced_again_replaces_the_retry`; on real mDNS, `test_the_client_follows_a_device_by_its_name` (`PRISM_MDNS_TESTS=1`) |
| Client: by name without zeroconf, says what to install | | 0.4.0 | [Troubleshooting](#troubleshooting) | `test_following_by_name_without_zeroconf_says_what_to_install` |
| Client: the device's parameters, their values, its state | `parameters`, `get`, `state`, `wait_connected` | 0.4.0 | [API](docs/api.md#oscqueryclient) | `test_connecting_reads_the_tree_and_the_values` |
| Client: every type both ways | `set`, `pulse`, `on_change` | 0.4.0 | [API](docs/api.md#oscqueryclient) | `test_every_type_goes_both_ways` |
| Client: a function of the device called, every call sent, in order, of any type | `call` | 0.7.1 | [API](docs/api.md#calling-a-function) | `tests/test_client_calls.py` |
| Client: every pulse of the device reported, in order, several in one tick included | `on_change`, `Pulsed` | 0.5.1 | [API](docs/api.md#callbacks) | `test_pulses_go_both_ways`, `test_the_pulses_of_one_tick_of_the_device_all_reach_the_client_in_order`, `test_every_pulse_received_in_one_tick_is_reported_in_order`, `test_pulses_received_are_bounded_and_counted` |
| Client: tree and status callbacks | `on_tree`, `on_status` | 0.4.0 | [API](docs/api.md#callbacks) | `test_a_parameter_added_on_the_device_appears`, `test_status_is_reported` |
| Client: what it listens to, chosen and changed | `listen=`, `listen`, `ignore` | 0.5.0 | [API](docs/api.md#oscqueryclient) | `test_a_client_that_listens_to_nothing_sends_no_listen_until_asked`, `test_a_chosen_address_is_listened_to_when_it_appears`, `test_listening_to_all_but_some` |
| Client: a device of 340,000 leaves followed: `LISTEN` in batches, a step timed out without a byte, a tree kept by its ETag, decoded without stalling its host | | 0.5.0 | [API](docs/api.md#oscqueryclient) | `tests/test_client_large_tree.py`, `tests/test_client_stall.py` |
| Client: what the device publishes, removes or renames while the client connects is not missed: the tree read once more once connected | `same_leaves`, `Session.confirming` | 0.7.3 | [Limits](#limits) | `tests/test_leaf_while_connecting.py` |
| Client: `IGNORE` in batches as `LISTEN`; `close()` not held by what waits to be sent, the thread ended and the client freed without the garbage collector | `ignore`, `close` | 0.5.2 | [API](docs/api.md#oscqueryclient) | `tests/test_client_close.py`, `test_ignore_goes_in_batches_as_listen`, `test_ignore_waits_while_the_websocket_has_frames_waiting`, `test_one_address_at_a_time_still_goes_one_batch_per_frame`, `test_listening_again_before_the_ignore_left_sends_neither` |
| Client: `LISTEN` as fast on a machine whose cores are busy; `close()` not held by what the device still sends; a request left at `close()` does not hold the client | `listen`, `close` | 0.5.3 | [Limits](#limits) | `test_listen_is_not_slowed_by_busy_cores`, `test_close_is_not_held_by_the_closing_handshake_while_the_device_sends`, `test_a_request_left_at_close_does_not_hold_the_client` |
| Server: HTTP queries and other clients answered while a client's frames go or come; its writer and its reader let the loop run every 20 ms | `TURN` | 0.6.1 | [CHANGELOG](CHANGELOG.md#061---2026-12-12) | `tests/test_server_turns.py` |
| Client: a step timed out by the device's silence only, the decoding of a reply held; an announcement of the device elsewhere does not restart an attempt it answered | `Session.hold`, `Session.release` | 0.6.3 | [API](docs/api.md#the-core) | `tests/test_device_silence.py`, among them `test_a_device_of_368962_leaves_slow_to_answer_and_to_decode_connects_at_the_first_attempt`, `test_an_announcement_elsewhere_during_the_reading_does_not_restart_it` |
| Client: the leaves of a large tree read together behind their `LISTEN`, one `GET` of their container, so that a write or a value does not wait behind one reading per leaf | `Session.listen_reads_each`, `Session.listen_reads_left` | 0.6.2 | [API](docs/api.md#oscqueryclient) | `test_the_values_of_a_client_reach_another_while_both_read_after_listen`, `test_many_leaves_are_read_in_one_reading_once_their_listens_are_applied`, `test_a_write_waits_behind_few_readings_whatever_the_tree`, `test_a_device_unchanged_since_its_tree_answers_without_it_and_a_kept_leaf_gets_its_value`, `test_a_container_that_cannot_be_read_is_asked_again_then_its_leaves_one_by_one` |
| Client: at most 32 readings after `LISTEN` wait for their answer at once (256 in 0.6.1), the next one going as an answer comes | `Session.listen_reads_ws` | 0.6.1 | [API](docs/api.md#oscqueryclient) | `test_at_most_listen_reads_ws_readings_wait_at_once`, `test_readings_held_go_over_http_when_the_device_answers_none`, `test_a_leaf_ignored_before_its_reading_went_is_not_read`, `test_an_answer_lets_the_next_reading_held_go_at_once` |
| Client: each value read again behind its `LISTEN`, on the WebSocket, matched by `FULL_PATH`; over HTTP for a device that answers nothing there | `read_after_listen` | 0.6.0 | [API](docs/api.md#oscqueryclient) | `tests/test_read_after_listen.py` |
| Client: the document of a reading, and the table of names, let go a piece at a time | `jsonparts.release` | 0.6.0 | [Limits](#limits) | `test_the_client_lets_the_decoded_tree_go_a_piece_at_a_time`, `test_release_empties_the_document_and_hands_back_every_batch` |
| Client and server: a host told when its requests have entered the core | `after` | 0.6.0 | [API](docs/api.md#oscqueryclient) | `tests/test_after.py` |
| Server: `set(after=)` and `applied()` for a host that keeps its own tree, without `add_*()` | `set`, `applied` | 0.6.0 | [API](docs/api.md#what-clients-write) | `test_applied_and_set_after_work_without_the_registry` |
| Server: a write handed to the host says whether `CLIPMODE` bounded it | `Write.as_written`, `Written.as_written` | 0.6.0 | [API](docs/api.md#what-clients-write) | `test_the_host_is_told_whether_a_write_was_bounded`, `test_the_core_hands_whether_a_write_was_bounded` |
| Core server: a host that keeps its own table of leaves keeps the index of the containers, the JSON kept and the ETag in step | `Server.reindex` | 0.6.0 | [API](docs/api.md#the-core) | `tests/test_reindex.py` |
| Server: a query on the WebSocket answered there, behind the `LISTEN` before it | `<address>?VALUE&FULL_PATH` | 0.6.0 | [API](docs/api.md#oscqueryserver) | `test_the_server_answers_value_and_full_path_on_the_websocket`, `test_the_server_gives_no_value_of_a_write_only_leaf` |
| Client: a value received for an address ends the wait for the echo of the writes to it: a device that comes back to the value written is followed, the value that settles a crossing is applied | | 0.6.0 | [How it runs](#how-it-runs) | `test_a_device_that_comes_back_to_our_value_is_followed` |
| Client: a write equal to the last value received, or to the tree's, is sent; only the repeat of the client's own last write is filtered, for a leaf listened to only | `set` | 0.6.0 | [API](docs/api.md#oscqueryclient) | `test_a_write_back_to_the_value_read_with_the_tree_is_sent`, `test_the_repeat_of_our_own_write_is_filtered_only_on_a_leaf_listened_to`, `test_a_write_equal_to_the_last_value_received_is_sent` |
| Client: two HTTP connections at most, one lane for the tree, one for the values and `HOST_INFO`; `close()` ends a reading under way | | 0.6.0 | [How it runs](#how-it-runs) | `test_a_client_never_has_more_than_one_http_connection_per_lane`, `test_close_ends_an_http_reading_under_way`, `test_close_ends_a_reading_whose_body_is_arriving`, `test_close_ends_the_decoding_of_a_tree` |
| Server: HTTP query keys in any case; several attributes in one query all answered; the value of a write-only leaf never streamed | | 0.6.0 | [API](docs/api.md#oscqueryserver) | `test_host_info_in_lower_case_is_host_info`, `test_several_attributes_in_one_query_are_all_answered`, `test_a_value_written_to_a_write_only_leaf_is_not_relayed` |
| Client: a value that does not suit the type of its leaf ignored, counted and logged once, as a value, as the answer to a reading or in the tree | `Session.stats["mistyped"]` | 0.6.0 | [API](docs/api.md#the-core) | `test_a_value_of_another_type_does_not_lose_the_values_of_the_frame`, `test_a_value_no_int_holds_is_ignored_for_an_int_leaf`, `test_a_reading_answered_with_a_value_of_another_type_is_said_not_raised`, `test_a_tree_whose_value_is_of_another_type_gives_the_leaf_without_that_value` |
| Client: `get()` keeps the device's value after a `set()` the client refused | `get` | 0.6.0 | [API](docs/api.md#oscqueryclient) | `test_get_does_not_tell_a_value_the_device_refused` |
| Client and server: an OSC string that is not UTF-8 is an undecodable packet, logged, the connection kept | | 0.6.0 | [API](docs/api.md#logging) | `test_a_string_that_is_not_utf8_is_an_osc_error`, `test_a_string_that_is_not_utf8_is_an_undecodable_frame_for_the_client`, `test_a_string_that_is_not_utf8_is_an_undecodable_packet_for_the_server` |
| Server: NaN and the infinities refused for every leaf, their writer told; refused by `set()` | `set` | 0.6.0 | [API](docs/api.md#values) | `test_a_nan_written_by_a_client_leaves_the_tree_valid_json`, `test_an_infinity_written_by_a_client_is_refused`, `test_a_nan_for_an_int_leaf_is_refused_not_raised`, `test_a_nan_in_a_bundle_does_not_take_the_other_values_with_it`, `test_the_host_cannot_set_a_value_that_is_not_finite` |
| Server: a write handed to the host that crossed a value sent to its writer goes back to it, however late the host applies it | `applied` | 0.6.0 | [API](docs/api.md#what-clients-write) | `test_a_deferred_write_that_crossed_a_value_goes_back_to_its_writer`, `test_a_deferred_write_that_crossed_is_answered_however_late_the_host_applies_it`, `test_a_deferred_write_that_did_not_cross_is_not_sent_back` |
| Core server: a value of the host that is not finite, or that 32 bits do not hold, ignored and counted, the leaf keeps its value; a float beyond 32 bits refused by `set()` | `Server.stats["host_ignored"]`, `set()` | 0.6.0, 0.7.0 | [API](docs/api.md#the-core) | `test_a_value_of_the_host_the_server_cannot_hold_is_ignored_and_counted`, `test_a_leaf_the_host_gives_with_a_value_the_server_cannot_hold_has_no_value`, `test_a_host_that_says_it_applied_a_value_the_server_cannot_hold_keeps_the_value_held`, `test_the_largest_and_the_smallest_int32_of_the_host_are_values`, `test_the_largest_float32_of_the_host_is_a_value`, `test_a_float_no_float32_holds_is_refused_and_the_tick_goes_on` |
| Server: a float 32 bits do not hold refused for an int leaf that does not bound it, its writer told | | 0.6.0 | [API](docs/api.md#the-core) | `test_a_float_no_int32_holds_is_refused_for_an_int_leaf`, `test_a_float_beyond_the_bounds_of_a_clamped_int_leaf_is_still_bounded` |
| Client: NaN and the infinities refused by `set()`, never sent | `set` | 0.6.0 | [API](docs/api.md#oscqueryclient) | `test_the_client_refuses_to_write_a_value_that_is_not_finite`, `test_get_keeps_the_value_of_the_device_after_a_write_that_is_not_finite` |
| Core server: a renaming costs what it moves; unknown addresses and commands grow no table | `MAX_LOGGED` | 0.6.0 | [API](docs/api.md#the-core) | `test_renaming_a_container_costs_what_it_moves`, `test_unknown_addresses_do_not_grow_the_tables_without_bound`, `test_unknown_commands_do_not_grow_the_lines_logged_without_bound` |
| Client and server: why a WebSocket closed is kept, the side that closed it, its code and reason, or a connection lost without one; each side closes with a code and a reason of its own | `Closed`, `last_close`, `closes` | 0.6.0 | [API](docs/api.md#closed) | `tests/test_close_reason.py` |
| Client and server: each argument checked against its OSC type before it is encoded (`i` int32, `h` int64, `f` a finite float32, `d` a finite double); a write refused is logged, the frame and the connection kept | `encode_write` | 0.6.0 | [CHANGELOG](CHANGELOG.md#060---2026-12-03) | `tests/test_osc_types.py` |
| CHOP input: a channel compared with its own last reading; a channel not finite, or outside what OSC carries for its leaf (int32, float32), refused, counted and reported once; a Pulse not finite does not fire | `ChopInput.frame`, `ChopInput.refused` | 0.6.0 | [CHANGELOG](CHANGELOG.md#060---2026-12-03) | `test_an_input_that_comes_back_to_the_value_received_is_sent`, `test_a_channel_not_finite_is_refused_on_every_leaf_a_chop_drives`, `test_a_channel_outside_int32_on_an_int_leaf_is_refused_counted_and_reported_once`, `test_a_channel_outside_float32_on_a_float_leaf_is_refused_counted_and_reported_once`, `test_a_pulse_not_finite_does_not_fire_and_is_refused_once` |
| Client: a discovery limited to an interface reads the interfaces again at each device found | | 0.6.0 | [API](docs/api.md#oscqueryclient) | `test_a_discovery_limited_to_an_interface_follows_a_change_of_network`, `test_a_discovery_whose_interface_lost_its_address_says_so` |
| Tests: the frames of the PRISM OSCQuery specification replayed against the server and the client | | 0.6.0 | [Tests](#tests) | `tests/spec/` |
| Client: a name reached over IPv4 | | 0.5.0 | [API](docs/api.md#oscqueryclient) | `test_localhost_is_reached_over_ipv4_on_a_dual_stack_server` |
| Client: a `PATH_CHANGED` reads its path only, one reading at a time; a `PATH_RENAMED` read nothing | `PATH_CHANGED`, `PATH_RENAMED` | 0.5.0 | [Conformance](#conformance-to-the-oscquery-proposal) | `tests/test_client_changes.py` |
| Client: a leaf becomes a parameter of its type, or is skipped and logged | `ParSpec` | 0.1.0 | [API](docs/api.md#parspec) | `test_every_type_case`, `test_demo_specs` |
| Client: a color by its component names becomes RGB or RGBA | `ParSpec.style` | 0.2.0 | [Conformance](#conformance-to-the-oscquery-proposal) | `test_color_as_libossia_writes_it`, `test_the_client_reads_the_published_color_as_rgb` |
| Client: writes bounded as `CLIPMODE` says; read-only refused locally | `set` | 0.1.0 | [API](docs/api.md#oscqueryclient) | `test_write_is_clamped_and_typed`, `test_clamp_follows_the_owner_clipmode`, `test_read_only_is_refused_locally` |
| Client: listens to every leaf it follows | `LISTEN` | 0.1.0 | [Conformance](#conformance-to-the-oscquery-proposal) | `test_path_added_as_an_address_fetches_the_node_then_listens`, `test_listen_and_ignore` |
| Client: one bundle per tick on the WebSocket | | 0.1.0 | [How it runs](#how-it-runs) | `test_a_frame_of_changes_goes_as_one_bundle_on_the_websocket`, `test_without_bundles_each_change_is_its_own_message` |
| Client: a value received is not sent back; the copy a device sends back of a write is dropped | | 0.1.0 | [How it runs](#how-it-runs) | `test_no_loop_a_received_value_is_not_sent_back`, `test_the_echo_of_our_own_write_is_dropped_before_decoding`, `test_an_echo_is_expected_for_a_bounded_time` |
| Client: the last value of each leaf per tick | | 0.1.0 | [How it runs](#how-it-runs) | `test_only_the_last_value_of_each_address_is_applied` |
| Client: a crossing write settled by reading `?VALUE` | | 0.3.2 | [How it runs](#how-it-runs) | `test_a_value_that_crossed_our_write_reads_the_device_value_again`, `test_a_value_newer_than_the_reading_wins` |
| Client: a crossing write read whenever the value comes, after a stall or from a late device | | 0.3.4 | [How it runs](#how-it-runs) | `test_a_value_processed_after_a_stall_reads_the_device_value`, `test_a_value_the_device_sends_late_reads_its_value`, `test_a_value_applied_while_our_write_is_queued_reads_the_device_value` |
| Client: a reading with no result asked again, then given up on and logged | | 0.3.4 | [How it runs](#how-it-runs) | `test_a_reading_dropped_for_a_newer_value_is_asked_again`, `test_an_answer_after_the_reading_was_given_up_on_is_ignored` |
| Client: follows the device's tree changes | `PATH_ADDED`, `PATH_REMOVED`, `PATH_CHANGED`, `ATTRIBUTES_CHANGED` | 0.1.0; `PATH_CHANGED` as a string 0.4.0 | [Conformance](#conformance-to-the-oscquery-proposal) | `test_path_added_as_an_address_fetches_the_node_then_listens`, `test_path_removed_rebuilds_without_the_subtree`, `test_attributes_changed_reads_the_node_at_the_frame_start`, `test_path_changed_reads_the_path_it_names` |
| Client: the forms of the proposal: one value for all, inner arrays, `null`, `{}` | | 0.4.0 | [Conformance](#conformance-to-the-oscquery-proposal) | `test_a_single_value_stands_for_every_element`, `test_nested_arrays_follow_the_brackets_of_the_type`, `test_a_value_read_again_takes_the_forms_of_the_proposal` |
| Client: reconnects with a doubling delay, parameters kept | | 0.1.0 | [Limits](#limits) | `test_closed_websocket_retries_with_a_growing_delay`, `test_retry_delay_is_capped_and_reset_on_success`, `test_reconnection_keeps_parameters_whose_type_did_not_change` |
| Client: a device gone without closing is noticed by its silence; any frame from it counts as an answer to its pings (0.6.0) | | 0.4.0 | [Limits](#limits) | `test_a_device_that_stops_answering_pings_is_noticed`, `test_a_device_that_never_answers_pings_and_sends_nothing_is_closed`, `test_a_device_that_never_answers_pings_but_sends_values_is_kept`, `test_the_pings_a_talking_device_never_answers_do_not_pile_up`, `test_the_pings_of_the_client_carry_text`, `test_an_idle_device_that_answers_its_pings_is_kept`, `test_a_busy_device_whose_pongs_come_late_is_kept`, `test_a_device_that_sends_nothing_for_the_timeout_is_closed` |
| Client: gives its name | `name=`, `CLIENT_NAME`, `PRISM_NAME` | 0.3.5; `CLIENT_NAME` 0.4.0 | [Extensions](#prism-extensions) | `test_the_client_gives_client_name_to_a_server_that_declares_it`, `test_the_name_is_given_again_on_each_connection`, `test_the_device_sees_the_name_of_the_client` |
| Client: writes over UDP, to `OSC_IP`, its port declared | `session.write_udp` | 0.4.0 | [API](docs/api.md#writing-over-udp) | `test_a_client_writing_over_udp_declares_its_real_port_on_the_wire`, `test_values_written_over_udp_go_to_the_published_osc_ip`, `test_write_udp_writes_over_udp_to_a_device_that_streams` |
| Core: no TouchDesigner, the standard library only, no network layer at import | `prism_oscquery` | 0.1.0 | [API](docs/api.md#the-core) | `test_core_never_imports_touchdesigner`, `test_the_core_uses_the_standard_library_only_and_no_concurrency`, `test_importing_the_package_loads_no_network_layer` |
| Example: a device | `examples/server.py` | 0.4.0 | [page](docs/examples/server.md) | `test_the_examples_run_against_each_other` |
| Example: following a device, by address or by name | `examples/client.py` | 0.4.0 | [page](docs/examples/client.md) | `test_the_examples_run_against_each_other`; by name, `test_the_client_follows_a_device_by_its_name` (`PRISM_MDNS_TESTS=1`) |
| Example: a bridge between two devices | `examples/bridge.py` | 0.4.0 | [page](docs/examples/bridge.md) | `test_the_bridge_makes_a_parameter_of_one_device_follow_one_of_another` |
| Example: who follows a device | `examples/peers.py` | 0.4.0 | [page](docs/examples/peers.md) | `test_peers_shows_who_follows_a_device_and_what_each_one_listens_to`, `test_peers_says_so_when_a_device_does_not_declare_peers` |
| Example: a host with a thread and a model of its own | `examples/async_host.py` | 0.5.0 | [page](docs/examples/async_host.md) | `tests/test_async_host.py` |

## Limits

- No security, as in the proposal: HTTP, WebSocket and OSC in clear, no
  authentication. Any client on the network that finds a device can drive it.
  `listen="localhost"` keeps a server on this machine.
- A server publishes floats and ints of 1 to 4 components, booleans, strings,
  menus, colors and pulses. Access is read-only or read-write.
- A client skips, and logs, the types with no equivalent: more than 4
  components, `h`, `d`, `t`, `S`, `c`, `r`, `b`, `m`, non-numeric mixes, and
  `ACCESS` 0. A function of mixed types, or of more than 4 arguments, is called
  all the same (0.7.1).
- A client cannot tell a function from a parameter that is only written: both
  are `ACCESS` 2 without `VALUE`. The program chooses: `call()` sends every call,
  `set()` the last value of a tick, and not its own last write again.
- A client rereads the whole tree on each reconnection, keeping what did not
  change, unless the server says the tree is unchanged (`ETag`, answered 304).
- Once after reading a whole large tree, a host thread in the client's process
  is held by one full collection of Python's garbage collector, which walks
  every object of the tree; the reading itself no longer holds the host, nor
  does letting its document go (0.6.0). Measured on 342,992 leaves (80.5 MB),
  Apple M1 Max, Python 3.11, on mains: 320 to 340 ms once after the reading at
  the connection (288 to 296 ms in 0.6.0, about 2 s after the connection, 5 s
  with the reading after `LISTEN`, which runs meanwhile), about 510 ms when
  the whole tree is read again while the previous one is held (a reconnection
  without a 304, a `PATH_CHANGED` on a path that holds nearly all of it).
  Connected for 10 minutes afterwards, 1,000 values per second: no full
  collection. Readings of one container, what a device that grows sends, make
  far fewer objects and were not measured on their own. Python 3.11 to 3.14.
- A client that writes without bundles (`client.session.bundle = False`) was
  measured in TouchDesigner, writing to Max, at about 400 messages per second,
  latency p50 215 ms, nearly every write of a tick replaced by the next one
  before it left. Outside TouchDesigner the same client writes to a Python
  device about 6,000 values per second, p50 about 20 ms, also with a thread
  that holds the GIL 10 ms of every frame (`benches/writes.md`). Where the
  limit lies, in TouchDesigner or in the receiving device, is not measured.
- A client notices a device gone without closing by its silence: any frame
  from it counts as an answer to its pings (R16), so a device that sends
  nothing for 15 s is closed (1011), whether it ever answered a ping or not;
  one that only sends late pongs and no values is closed if its pongs come
  more than 15 s apart.
- A client reads again what it listens to, once its `LISTEN` are applied
  (0.6.0, `read_after_listen`). Up to 256 leaves, one more text frame each way
  per leaf, 32 waiting for their answer at once. Past 256 leaves (0.6.2), one
  HTTP reading of the smallest container that holds them, `/` for a whole
  tree: the device sends that part of its namespace a second time, unless it
  knows `ETag` and nothing changed since. Leaves that are less than an eighth
  of their container are read one by one. A value the device changed before
  the `LISTEN` reached it comes with that reading. Around that
  reading values come late: measured 0.3 to 0.5 s late for about 1.5 s, on
  31,487 leaves under a host that keeps the GIL 30 ms at a time. In Ableton
  Live, on 31,434 leaves, a write of another client arrives after 0.08 to
  0.1 s (p50 of the first 4 s, 0.08 s without the reading), 0.6 s at most. A
  device that answers no query on the WebSocket is told after 1 s without an
  answer, and read over HTTP: by the container as above, or eight leaves at a
  time.
  With `read_after_listen=False`, or with the core's `Session`, whose default
  is off, a value the device changes between the reading of the tree and the
  moment the `LISTEN` reaches it stays stale until the device changes it
  again.
- A pulse of a leaf that the device adds and fires in the same tick, before
  the client has read the new leaf, is not reported.
- `close()` sends what still waits for the WebSocket for 0.25 s at most, then
  drops the rest and logs how many frames it dropped: a write queued behind
  more than 0.25 s of frames does not leave. Measured on 342,992 leaves, a
  client that has just ignored 337,948 of them: `close()` returns, its thread
  ends and the client is freed without a full collection in 0.13 s (load 18
  to 23 on 10 cores), and in 0.17 s with a thread of the host busy 10 ms of
  every 16.7 ms (load 4.3); Apple M1 Max, Python 3.11, on mains, other
  programs running. In TouchDesigner 2025.33230, at the reconnection of a
  follower of `/` on that device, Ableton Live running: 0.09 to 0.34 s
  (load 2.6 to 3.5).
- `close()` ends a reading under way, whether the device has answered or not,
  and the decoding of its tree. It does not end a connection being opened: with
  a device whose machine does not answer at all, it takes up to 4.5 s (macOS).
- A request made from another thread (`listen()`, `ignore()`, a write) after
  `close()` has returned, and before a new `start()`, waits for that
  `start()`: until then it holds the client, or the server, which is freed
  only by a full collection of Python's garbage collector if it is dropped
  meanwhile.
- While the client sends what waits for its WebSocket, its loop does not run:
  its ticks and its reading of the device wait. The batches of `LISTEN` and
  `IGNORE` bound that wait (1,024 per tick, while fewer than 4,096 frames
  wait): in TouchDesigner, while a device of 342,992 leaves is listened to,
  the client ticks 1.2 to 1.6 times per second instead of 60, and a value the
  device sends meanwhile may wait as long as between two ticks, 0.6 to 0.8 s
  (deduced from the ticks, not measured as such). Letting the loop
  run in between (0.5.2) halved the rate of `LISTEN` on a busy machine.
- A server does not send values to a client's UDP port: values leave on the
  WebSocket.
- The calls of a function that is listened to leave at the next tick, 17 ms at
  most, not as they are received. A host that judges the calls has 5 s for each,
  and its author is not told of a refusal.
- A client writes on the WebSocket unless `session.write_udp` is set.
- No `OVERLOADS`, `TAGS` or `HTML` from the server (see the conformance
  table).
- The `PATH_CHANGED` that ends a batch names the highest path common to all
  it changed: a batch that touches two tracks names their parent, and a
  client that reloads on `PATH_CHANGED`, this package's among them, reads
  all of it again (on a device of 342,992 leaves, a batch under two tracks
  reads `/tracks`, nearly the whole tree). Changes made in separate batches
  name each their own path. The client reads one path at a time and nothing
  else for it: a `PATH_CHANGED` whose path, or an ancestor of it, is already
  waiting to be read is not read apart; one that arrives while its path is
  being read makes one more reading after it, never more, since the reading
  under way may predate it (D-0066, as in libossia prism.14). On the large tree
  bench, 8 batches 0.5 s apart give 3 readings of `/tracks` and none of a
  leaf.
- A leaf the device publishes while a client connects, after the client read the
  tree and before its WebSocket is open, comes after the connection (0.7.3): the
  client reads the tree once more when its `LISTEN` have gone, so a program that
  has just waited for `wait_connected()` may not have that leaf yet. A device
  without `ETag`, or whose values moved, sends its whole tree for it. Measured on
  342,992 leaves of which one moves, both programs on an Apple M1 Max, Python
  3.11, on mains: every value read after 23.8 s instead of 22.7 s in 0.7.2, the
  longest time between two ticks of the client unchanged (0.42 s).
  If that reading fails, the log says so and the client stays on the first
  tree, without that leaf until it connects again. A device that opens the
  WebSocket some time before it counts the client among those it announces to
  could still leave a gap if the client reads nothing on the WebSocket
  (`read_after_listen=False`, or no leaf listened to), or if the device answers
  nothing there; this package's server does both at once.
- Developed and tested on macOS. On Windows and Linux, in virtual machines,
  Python 3.11, the test suite ran on the code of 0.8.0: nothing fails on either
  (1,310 pass on Windows, 1,313 on Linux), but for tests marked as expected
  failures, of rate and delay, not explained yet: on both, an HTTP reader that
  reads nothing not cut on some runs; on
  Windows, `LISTEN` slowed by busy cores and gaps of 0.158 s in the host's
  thread while a large tree is read. On other runs of the versions before, 2
  to 6 tests of delay failed on Linux when the other virtual machine of that
  computer works: `LISTEN` of 200,000 leaves in more than 60 s, a value of a
  client more than 5 s to reach another on a device made slow on purpose, the
  server or its host paused for up to 0.54 s while a tree of 100,000 leaves is
  read. On a second Mac, `LISTEN` goes half as fast when every core is busy,
  as before. The cross bench was not run on Windows nor on Linux, nor again
  with 0.8.0.

## Troubleshooting

| Symptom | Cause | What to do |
|---|---|---|
| `RuntimeError: ... prism-oscquery[mdns]` when following by name | `zeroconf` is not installed | `pip install "prism-oscquery[mdns] @ git+..."`, or follow by host and port |
| `not announced: zeroconf is not installed` in the log of a server | same | install the `mdns` extra; the server serves anyway |
| `OSError` from `start()` | a port is taken | another port, or 0 for a free one (`http_port`, `osc_port` tell it once started) |
| Values written over UDP in a burst do not all arrive | the system's receive buffer is full (`netstat -s -p udp`, "dropped due to full socket buffers") | a larger `udp_receive_buffer`, within what the system gives (`kern.ipc.maxsockbuf` on macOS, `net.core.rmem_max` on Linux), or write on the WebSocket |
| A client stays `waiting` | the device is not there, or not at that address | check `curl 'http://<host>:<port>/?HOST_INFO'`; by name, check that the device announces on a network this machine shares |
| A parameter of the device is missing from `parameters` | its type has no equivalent (see Limits) | the log says `skipped <address>: <reason>` at level WARNING |
| `peers.py` says `does not declare PEERS` | the device is not a PRISM one, or older | nothing to read: it does not say who follows it |

Log messages go to the logger `prism_oscquery`; `logging.basicConfig(level=logging.INFO)`
shows them.

## Tests

From a clone, in a venv with the package's requirements and `pytest`:

```
.venv/bin/python -m pip install ".[mdns]" pytest
.venv/bin/python -m pytest
```

`tests/spec/` replays the frames of the PRISM OSCQuery specification: the rules our
OSCQuery tools share (no echo, crossed writes, `LISTEN`, `ACCESS`, 400 and 204,
`PEERS`...), written once as text and as data in `spec/` of
[libossia PRISM](https://gitlab.prism.cnrs.fr/labo/outils/libossia). A frame is one
case of a rule as a JSON file: HTTP requests and replies, WebSocket frames, OSC
packets in hexadecimal; `tests/spec/frames/README.md` describes it. Each frame is
one test, against `OscQueryServer` or `OscQueryClient` on real sockets on the
loopback, the other side being played by `tests/spec/spec_replay.py`, which imports
nothing of the package.

- `tests/spec/frames/` is a copy pinned to the commit `tests/spec/SPEC` names (the tag
  does not exist yet for the version it holds, 1.6.0), and
  `tests/spec/SHA256SUMS` lists its files (`shasum -a 256 -c SHA256SUMS` in
  `tests/spec`). `python tests/spec/update_frames.py <clone of libossia PRISM> [<tag or commit>]`
  takes another copy; nothing is downloaded.
- `tests/spec/known_gaps.json` lists the frames this package is known to fail, each
  with the reason. They are expected failures; one that starts to pass fails the
  suite until it leaves the list. A reason that starts with `Intermittent:` marks a
  frame that fails on some runs only. The list is empty today: the four frames this
  package failed when they were first replayed (`client/r02-write-back-to-last-received`,
  `client/r09-two-http-connections`, `server/r04-lower-case-attribute`,
  `server/r05-write-only-not-streamed`) pass since the fixes of this version.
- The four frames of rule R10 (mDNS) are procedures to follow by hand and are skipped.
- The two frames of rule R17 are skipped: this server does not cap its rate.
- `server/r08-former-names` is skipped too: it asks `?PRISM_CONNECTIONS` only of a server that does not
  declare it, and this one still does.
- `PRISM_SPEC_RESULTS=<file>` appends one line per frame to a file: name, kind, result, detail.

`tests/test_live_demo.py` runs only with `PRISM_LIVE_DEVICE=<host>:<port>`, against
the ossia-prism demo device exposed in Max. `test_the_client_follows_a_device_by_its_name`
runs only with `PRISM_MDNS_TESTS=1`: it announces a device over mDNS on loopback.

The cross bench of this package against Max and TouchDesigner,
`oscquery/tests/python_run.py`, lives in prism-td-components with the Max patch
and the TouchDesigner peer it shares with that component's bench; it runs on the
`prism_oscquery` installed in its venv. Its last results are in that repository's
`oscquery/DEVELOPMENT.md`.

## License

MIT, see [LICENSE](LICENSE). Copyright 2026 CNRS. Author: Julien Bayle,
[PRISM](https://www.prism.cnrs.fr/).
