# Settings

The name, the ports and who may connect are set in one file, outside the
script's folder, so that installing a new release keeps them:

```
~/Library/Application Support/LiveOSCQuery/settings.json
```

```json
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
```

| Key | Default | What it takes |
| :- | :- | :- |
| `name` | `LiveOSCQuery` | the name announced over mDNS and in `HOST_INFO`: 1 to 63 bytes, no dot. Two Lives on one network [need two names](#several-lives-on-one-network) |
| `http_port` | `7120` | HTTP and WebSocket: a whole number from 1024 to 65535 |
| `osc_port` | `7121` | OSC over UDP: the same, not the HTTP port |
| `network` | `all` | `"all"`: any machine on the network connects and finds the device by name. `"this machine"`: only clients on this Mac |
| `track_guid` | `true` | `true`: a track's identity, `/tracks/<n>/guid`, is stored in the set the first time a client reads it by its own address (`GET /tracks/<n>/guid?VALUE`); reading the tree or a `LISTEN` stores nothing. Live saves it only with a change it counts: a guid alone is lost at close. `/tracks/<n>/guid_from_file` reads `true` when the guid was read from the saved set. `false`: nothing is stored, and neither address is served |
| `allowed_origins` | `[]` | web pages that may connect besides this computer's, each as its origin: `"https://example.org"`, `"http://studio.local:8080"` (a scheme, a host, a port at most). Each one's host is also a name a client may reach the device by (the `Host` header) |
| `app` | `true` | `true`: the app is served at `http://<this computer>:7120/app/`. `false`: `/app/` answers 404, and the rest is served as before |
| `short_name` | `myliveset` | what one types in a browser of the network to open the app, `myliveset.local`: 1 to 60 small letters, digits and hyphens. If another computer has the name, this one [adds `-2`](#several-lives-on-one-network). It takes port 80, for that alone; if another program has it, the port is typed too: `myliveset.local:7120/app/`. `""`: no short name, and port 80 is left alone |

**Web pages.** A native client (Max, TouchDesigner, the OSCQuery Inspector, a
Python script) sends no origin and is always answered. A web page's browser
sends the page's origin; the device answers it over HTTP and the WebSocket
only if it is a page of this computer (`localhost`, `127.0.0.1`, `[::1]`),
a page served at the device's own IP address, or one of `allowed_origins`,
or a page whose origin is the very name and port the request was sent to,
once that name is answered (below): the app opened at
`http://liveoscquery-<computer>.local:7120/app/`; or an app installed on an
iPhone or an iPad (`capacitor://localhost`, which no page in a browser can
send). Any other origin, `null` included, is answered 403, and the first refusal of
each origin in a minute is a line in Live's log: `origin refused: <origin>`.

The device also checks the name a request was sent to, the `Host` header,
on HTTP and the WebSocket: a page served under a domain name that leads to
this computer sends no origin with a request to its own site, but the name
is in its `Host`. A request is answered if it has no `Host`, or if its host
is an IP address (an IPv6 one in brackets), `localhost`, a name in `.local`,
this computer's own name, or the host of one of `allowed_origins`; port,
case and a final dot do not count. Any other host is answered 403, and the
first refusal of each in a minute is a line in Live's log: `host refused:
<host>`. A native client that reaches the device by a domain name of yours
needs that name in `allowed_origins`, as `"http://studio.example.org"`.

Save it as UTF-8 (UTF-16 is read too). There is no file until you write one, and every key may be left out: a key
left out keeps its default. The file is read when the script starts: when Live
starts, or when you set the LiveOSCQuery row to None and back to LiveOSCQuery.
What was read is the first `settings:` line in Live's log. A file that is not
JSON, a key it does not know or a value it does not take is said in the log,
and the default is used for it: the script starts in every case.

## Several Lives on one network

A class, a duo, a studio with two computers: each Live serves its own set, and
nothing is shared between them.

With no settings, the first Live to start is `myliveset.local`, the next
`myliveset-2.local`, then `-3`. The order is the one of the day, so the same
computer may not have the same name tomorrow. The other programs (Max,
TouchDesigner, the OSCQuery Inspector) find a device by its `name`, and a name
already on the network is not announced twice: the second Live is served, but
not found by them.

So give each computer its own two names, once, in its `settings.json`:

```json
{
  "name": "Live Studio",
  "short_name": "studio"
}
```

```json
{
  "name": "Live Stage",
  "short_name": "stage"
}
```

Then `studio.local` opens the app of the first and `stage.local` the one of the
second, from any browser of the network, and each is listed under its name in
the other programs. Choose LiveOSCQuery again in Live's settings, or restart
Live, for the file to be read.

- **Which Live is it?** The address in the browser says it: `studio.local:7120`.
- **Two Lives open on one computer**: only the first is served. The other waits
  for the ports, and is served when the first one closes.
- **Names in `.local` stay on the local network**: they do not go through a
  router, and nobody reaches Live by them from the Internet.
- **No code is asked.** Whoever is on the network and knows the name can control
  that Live. In a venue or a school, use a network of your own, or
  `"network": "this machine"` when no phone nor other computer has to reach it.
