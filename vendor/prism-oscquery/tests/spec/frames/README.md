<!--
SPDX-FileCopyrightText: 2026 CNRS
SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
SPDX-License-Identifier: MIT
-->

# Frames

A frame is one test case of a rule of [rules.md](../rules.md), written as data: a JSON file that says what goes on the wire and what must come back. HTTP requests and replies, WebSocket text frames, OSC packets in hexadecimal. Nothing in a frame belongs to an implementation or to a language, so any OSCQuery server or client can be checked against the same files.

A **runner** replays frames against one implementation. It plays the other side of the wire with plain sockets, and reaches the implementation's host side (set a value, read a value) through a small **adapter** written for that implementation. Two runners exist: `tests/Network/SpecFramesTest.cpp` in this repository, for its two servers and its client, and `tests/spec/` in prism-oscquery, on a pinned copy of this folder.

- `server/*.json`: the implementation is a server. The runner plays one or more clients, the **peers**.
- `client/*.json`: the implementation is a client. The runner plays the server, the **device**.
- [frame.schema.json](frame.schema.json): the format, as a JSON Schema.

Everything runs on the loopback, `127.0.0.1`, on ports chosen at run time.

## A frame

```json
{
  "frame": 1,
  "id": "r04-unknown-attribute-400",
  "rule": "R4",
  "title": "An attribute that is neither in the proposal nor declared in EXTENSIONS: 400",
  "role": "server",
  "tree": {
    "/f": {"TYPE": "f", "ACCESS": 3, "VALUE": [0.5], "RANGE": [{"MIN": 0.0, "MAX": 1.0}], "CLIPMODE": "none"}
  },
  "steps": [
    {"peer": "a", "do": "http_get", "target": "/f?BOGUS", "expect": {"status": 400}}
  ]
}
```

| Key | |
|---|---|
| `frame` | version of the format: `1` |
| `id` | the file name without `.json`; starts with the rule, `r04-` |
| `rule` | `R1` to `R21` |
| `title` | what the frame checks, one sentence |
| `role` | `server` or `client`: what the implementation is |
| `kind` | absent for a rule; `case` for one precise situation in which implementations were found to differ; `observation` for a frame that records and judges nothing; `manual` for a frame no runner can replay alone |
| `note` | free text: where the expected result comes from when no decided rule gives it |
| `needs` | what the frame asks of the adapter, see [Needs](#needs) |
| `tree` | the parameters, see [The tree](#the-tree) |
| `device` | `client` frames: how the device behaves, see [The device](#the-device) |
| `steps` | what happens, in order |
| `procedure` | `manual` frames, in place of `steps`: what to do and what to see, by hand |

A frame passes when every step passes. A runner stops a frame at its first failing step and reports the step, counted from 1, and what it received instead.

## The tree

A flat object: OSC address, then the attributes of the parameter there. Containers are implied by the addresses.

```json
"tree": {
  "/mix/gain": {"TYPE": "f", "ACCESS": 3, "VALUE": [0.5], "RANGE": [{"MIN": 0.0, "MAX": 1.0}], "CLIPMODE": "both"},
  "/mix/mute": {"TYPE": "F", "ACCESS": 3, "VALUE": [false]},
  "/go":       {"TYPE": "I", "ACCESS": 3}
}
```

- `TYPE`: `f` float, `i` integer, `T` or `F` boolean (the value says which), `s` string, `I` impulse (a parameter with no value, triggered by a message). A function (R19) has `ACCESS` 2, no `VALUE`, and one type tag per argument: `ff`, `fis`.
- `LISTEN_CALLS`: on a function, whether its calls can be listened to (R20).
- `ACCESS`: 1 read only, 2 write only, 3 both.
- `VALUE`, `RANGE`, `CLIPMODE`, `DESCRIPTION`: as in the proposal. Frames give a `RANGE` to every number, the arguments of a function apart, since some implementations cannot declare a number without one, and write values inside it.

In a `server` frame the adapter builds these parameters in the implementation; how the implementation then describes them in its own tree is its business, and frames do not depend on it. In a `client` frame the device serves the tree as OSCQuery JSON with `FULL_PATH` and `CONTENTS` added, and every attribute of a parameter exactly as written, so that a frame can serve an unusual node.

## Steps

A step is an object. Its first key says who acts: `peer` (a client played by the runner, named by a letter), `host` (the application around the implementation, through the adapter), `device` (the server played by the runner), `client` (the implementation as a client, through the adapter), or `wait_ms`.

Times: `within_ms` is how long the runner waits for something to happen, and the step passes as soon as it happens; `for_ms` is how long something must not happen. They are generous on purpose: a frame is about what happens, not how fast.

A step of a `server` frame may carry `"when": {"extension": "<KEY>", "is": true}`: it is replayed only if the server's `HOST_INFO` has, or has not, that key set to true in `EXTENSIONS`. A runner reads `HOST_INFO` once, before the first step, for that; it takes `OSC_PORT` and `WS_PORT` there too, the HTTP port standing for either when it is absent. A runner says which steps it left out; a frame of which no step was replayed is not applicable to that server, never passed.

### OSC packets

An OSC packet is a string of hexadecimal digits, two per byte, exactly the bytes on the wire: `"2f6600002c6600003f000000"` is `/f ,f 0.5`. Spaces are allowed between bytes and ignored. A packet to send is sent as is, so a frame can send a malformed one.

To compare, a runner decodes what it received: a bundle is opened, to any depth, and each message is compared on its own. Two messages are equal when their address, their type tags and the bytes of their arguments are equal. An expectation may name an `address` in place of a packet: any message for that address then matches, which is how frames expect an impulse, whose type tags differ between implementations.

### `server` frames: peers

Each peer has an inbox of the OSC messages it received, on its WebSocket and on its UDP port, in order of arrival: a server may stream to either. An expectation reads the messages that no earlier step of that peer has consumed.

| `do` | Keys | |
|---|---|---|
| `http_get` | `target`, `expect` | A new connection, `GET <target>`. `expect`: see below |
| `ws_open` | | Opens the peer's WebSocket to the server |
| `ws_close` | | Closes it |
| `ws_text` | `json` or `text` | Sends a text frame |
| `udp_open` | | Binds the peer's UDP port; `"${a.udp_port}"` then names it |
| `send_osc` | `osc`, `via`: `ws` or `udp`, `repeat` | Sends the packet in a binary frame, or from the peer's UDP port to the server's `OSC_PORT`; `repeat`, 1 by default: that many times, one after the other, in as many packets |
| `expect_osc` | `osc` or `address`, `within_ms` | A message equal to `osc`, or any message for `address`, arrives. Consumes the inbox up to it |
| `expect_no_osc` | `address`, `for_ms` | No message for `address` arrives. Consumes the inbox |
| `expect_last_osc` | `osc`, `for_ms` | After `for_ms`, the last message received for the address of `osc` equals it. Consumes the inbox |
| `expect_bundle` | `addresses`, `within_ms` | One packet arrives that is a bundle holding a message for each address. Consumes the inbox up to it |
| `expect_all_osc` | `addresses`, `within_ms` | A message arrives for each address, in any order and any packets. Consumes the inbox |
| `expect_ws_text` | `json`, `within_ms` | A text frame arrives whose JSON contains `json`. Consumes that frame |
| `expect_no_ws_text` | `json`, `for_ms` | No such text frame has arrived, since the start |
| `drain` | | Consumes the inbox and the text frames |

`expect` of `http_get`:

| Key | |
|---|---|
| `status` | the HTTP status, or a list of accepted statuses |
| `body` | `"empty"`: no body |
| `body_lacks` | strings that the body, as text, must not contain |
| `json` | the body is JSON and contains this value, see [Containing](#containing) |
| `json_exact` | the body is JSON and equals this value |
| `json_any_of` | the body equals one of these values |
| `strict_json` | `true`: the body is JSON by RFC 8259, with no `NaN` and no `Infinity` |

Where a frame compares a `VALUE`, it accepts the array of the proposal, `{"VALUE": [0.5]}`, and the bare value the servers of this repository write for a parameter of one value, `{"VALUE": 0.5}`: the difference is known and is not what these frames are about.

### `server` frames: host

| `host` | Keys | |
|---|---|---|
| `set` | `address`, `value` | The application changes a value |
| `set_many` | `values` | It changes several in one tick (needs `host.set_many`) |
| `expect` | `address`, `value`, `within_ms` | The application sees this value |
| `expect_stays` | `address`, `value`, `for_ms` | It sees this value and no other |
| `pulse` | `address` | It triggers an impulse |
| `expect_pulses` | `address`, `count`, `within_ms` | The application saw the impulse triggered that many times since the start, no more. To use before any `pulse` of the host: whether its own pulses count is the adapter's business |
| `expect_calls` | `address`, `calls`, `within_ms` | The application received exactly these calls of a function since the start, in this order: `calls` is a list of lists of arguments, `[]` for a call without argument (needs `host.calls`) |
| `call` | `address`, `arguments` | The application of the server calls a function itself (needs `host.listen_calls`) |
| `touch` | `address`, `value` | A user moves the control to this value and holds it (needs `host.touch`) |
| `rename` | `from`, `to` | A node gets another name under the same parent (needs `host.rename`) |
| `remove` | `address` | (needs `host.remove`) |
| `add` | `address`, `leaf` | (needs `host.add`) |
| `defer_writes` | | From now on the application applies the writes of clients itself (needs `host.deferred_writes`) |
| `apply_writes` | | It applies the writes it received, as written |
| `judge_calls` | | From now on the application judges the calls of clients: each one waits until the application accepts or refuses it (R20, needs `host.judged_calls`) |
| `accept_call` | `address`, `arguments`, `within_ms` | It accepts the oldest call that waits with exactly these arguments, once received (needs `host.judged_calls`) |
| `refuse_call` | `address`, `arguments`, `within_ms` | It refuses that call (needs `host.judged_calls`) |
| `expect_refused_calls` | `count`, `within_ms` | The server counted exactly this many calls refused since the start, all functions together (needs `host.judged_calls`) |
| `interval` | `interval_ms` | From now on the server sends at most one value of a parameter per `interval_ms`, the first at once, the last one always (needs `host.interval`) |
| `stop` | | The server stops |

`{"expect_converged": {"address": ..., "peers": [...], "for_ms": ...}}` is a step of its own: after `for_ms`, the application and each named peer hold the same value. What a peer holds is the last value it sent or received for the address.

### `client` frames: device and client

The device is a small OSCQuery server with fixed behaviour:

- `GET <path>` gives the node from the tree, 404 if there is none; `GET <path>?HOST_INFO` gives `device.host_info`, whatever value the query gives it; `GET <path>?VALUE` gives `{"VALUE": [...]}` from the value the device holds, `{}` for a node that has none; any other query is answered 204;
- it accepts a WebSocket on any path and records every text frame;
- it binds the UDP port it names `"${device.osc_port}"`, which is never its HTTP port;
- a value it receives by OSC, or sends, becomes the value it holds;
- it answers the WebSocket pings of the client, unless `device.answers_pings` is false, and counts them;
- it sends nothing on its own: no stream, no echo, no arbitration. Every packet it sends is a step.

Requests and text frames are consumed by the expectation that matches them, one each, whenever they arrived; OSC messages are read in order, as for a peer.

| `device` | Keys | |
|---|---|---|
| `expect_http` | `target` or `target_any_of`, `within_ms` | The client asked exactly this target |
| `expect_no_http` | `target`, `for_ms` | It did not |
| `expect_ws_text` | `json`, `within_ms` | It sent a text frame whose JSON contains `json` |
| `expect_no_ws_text` | `json`, `for_ms` | It did not, since the start |
| `expect_osc` | `osc` or `address`, `via`: `ws`, `udp` or `any`, `within_ms` | It sent this message, over this transport |
| `expect_no_osc` | `address`, `for_ms` | It sent none for `address` |
| `expect_read` | `address`, `within_ms` | It read the value: `GET <address>?VALUE`, or a text frame `<address>?VALUE` on the WebSocket, with or without other keys in the query |
| `send_osc` | `osc`, `via`: `ws`, `udp` or `auto`, `hold` | Sends a packet. `udp`: to the port the client declared with `START_OSC_STREAMING`; `auto`, the default: there if it declared one, on the WebSocket otherwise. `"hold": false`: the device does not hold the values it sends, as when it sent them before a write it has since applied |
| `send_text` | `json` | Sends a text frame |
| `set` | `address`, `value` | Changes the value the device holds, and sends nothing |
| `add` | `address`, `leaf` | Adds a parameter to the tree, and sends nothing |
| `expect_max_http_connections` | `max` | Since the start, the client never had more than `max` HTTP connections open at once (the WebSocket is not counted) |
| `expect_ws_ping` | `within_ms` | The client sent a WebSocket ping. Consumes one ping, whenever it arrived |
| `expect_ws_open` | `for_ms` | The client keeps its WebSocket open all that time: it sends no close frame and does not close the socket |
| `expect_ws_closed` | `within_ms` | The client closes its WebSocket, by a close frame or by closing the socket. Consumes one closing |
| `drain` | | Consumes the requests, the text frames and the OSC messages received so far |

| `client` | Keys | |
|---|---|---|
| `connect` | | The application connects the client to the device and waits until it has the tree. The client listens to nothing yet |
| `listen` | `address` | It asks for the values of this address |
| `bind` | `address` | The application binds the address to a control of its host, the way a user does: a control that writes the leaf, and that follows it if the client follows values (needs `client.bind`) |
| `set` | `address`, `value` | It writes a setting: the client may filter a repeat, and send only the last value of a tick (R2, R19) |
| `call` | `address`, `arguments` | It calls a function (R19) with these arguments, of the types its `TYPE` gives: 1 for an `f` is a float; `[]` for none (needs `client.call`) |
| `expect` | `address`, `value`, `within_ms` | It sees this value |
| `expect_calls` | `address`, `calls`, `within_ms` | It received exactly these calls of a function since the start, in this order, as the step of the host of the same name (needs `client.listen_calls`) |
| `disconnect` | | It closes the connection |

### The device

```json
"device": {
  "host_info": {"NAME": "spec-device", "OSC_PORT": "${device.osc_port}", "OSC_TRANSPORT": "UDP",
                "EXTENSIONS": {"ACCESS": true, "VALUE": true, "LISTEN": true, "PATH_ADDED": true}},
  "chunked": false,
  "keep_alive": false,
  "reply_delay_ms": 0,
  "value_reply_delay_ms": 0,
  "ws_queries": false,
  "bare_value_answers": false,
  "answers_pings": true
}
```

- `host_info`: served as written.
- `chunked`: HTTP replies use `Transfer-Encoding: chunked`.
- `keep_alive`: the device does not close the connection after a reply; the reply has a `Content-Length`.
- `reply_delay_ms`: the device waits before each HTTP reply; `value_reply_delay_ms`: before each reply to a `?VALUE` query.
- `ws_queries`: the device answers a text frame `<path>?VALUE`, with or without other keys, on the WebSocket, with a text frame `{"FULL_PATH": "<path>", "VALUE": [...]}`. Otherwise it records the frame and does not answer.
- `answers_pings`: `false`, the device does not answer the WebSocket pings of the client, as a device whose machine still holds the connection while its application no longer runs; it still sends what the steps say.
- `bare_value_answers`: the device answers a value query, over HTTP and on the WebSocket, with the bare value of a parameter of one value, `{"VALUE": 0.5}`, as the servers of this repository do, in place of the array of the proposal, `{"VALUE": [0.5]}`. The tree keeps the array.

### Placeholders

A JSON string that is exactly one of these is replaced by the integer it names: `"${a.udp_port}"` (the UDP port of peer `a`), `"${server.osc_port}"`, `"${server.http_port}"`, `"${device.osc_port}"`, `"${device.http_port}"`.

### Containing

A received JSON value contains an expected one when: both are objects and each key of the expected one is in the received one with a value that contains it; both are arrays and each item of the expected one is contained in some item of the received one; or they are equal. Numbers are compared as numbers, with the precision of a float of 32 bits; a boolean is never a number.

## Needs

A frame lists in `needs` what it cannot do without. A runner whose adapter cannot give one reports the frame as not applicable, with the need, and never as passed.

| Need | |
|---|---|
| `host.set_many` | the application can change several values in one tick |
| `host.tick` | the implementation gathers the changes of a tick itself, and leaves out what did not change |
| `host.touch` | the application can say a user holds a control |
| `host.rename`, `host.remove`, `host.add` | the application can change the tree while the server runs |
| `host.deferred_writes` | the application can apply the writes of clients itself, later |
| `host.calls` | the application sees every message a function receives, one by one |
| `host.listen_calls` | the server follows R20: the adapter gives each function the `LISTEN_CALLS` of the tree, and the application can call it |
| `host.judged_calls` | the application can judge the calls of clients itself, later and in any order, and read how many were refused |
| `host.interval` | the server sends at most one value of a parameter per interval of time, and the application sets that interval |
| `client.udp` | the client writes over UDP when the server offers it; an adapter may have to set its client so |
| `client.call` | the application can call a function through the client, and not only write a setting: the step, `call` or `set`, says which it does, the tree does not |
| `client.listen_calls` | the client follows R20, and the application sees every call it receives, one by one |
| `client.bind` | the application binds an address to a control of its host, as `bind` says; a client that writes and follows no value binds this way, and cannot `listen` |

## Results

For each frame, a runner reports one of: `pass`; `fail`, with the step and what was received instead; `not applicable`, with the need; `not replayed`, for a frame of a rule the implementation does not follow yet; `manual`. For an `observation` it reports `observed: yes` or `observed: no`, and never counts it as a failure.

An implementation keeps beside its runner the list of the frames it is known to fail, each with one sentence saying why. Its runner fails when a result differs from that list, in either direction, so that a gap that closes is noticed as well as one that opens. A frame that a race makes fail on some runs only is listed as intermittent, with the race: its result is recorded and not judged.

## Writing a frame

- One frame, one situation. Name it after what must hold, not after a defect.
- Expect what a rule says. When the expected result is a proposed behaviour and not a decided rule, say so in `note`.
- Do not depend on what the proposal lets an implementation choose: the type tags of an impulse, the transport a server streams on, the order of two packets sent in the same tick, ports, IP addresses.
- Use numbers a float of 32 bits holds exactly (0.25, 0.5, 0.75), so that a value compared is the value sent.
- Use addresses from the documentation ranges if one is needed: `192.0.2.0/24`.
- A frame that passed at once proves little: make its expectation wrong, see the runner fail at that step, then put it back.
