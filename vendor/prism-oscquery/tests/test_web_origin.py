# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""Which web pages a server answers: those of this machine and of its local
network, and no other. A browser lets the page of any site open a WebSocket to
127.0.0.1, and what comes on it is written. The same cases as libossia's
tests/Network/OSCQueryOriginTest.cpp."""

import http.client
import logging
import socket
import time

import pytest
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from prism_oscquery.net import OscQueryServer
from prism_oscquery.osc import encode_message as encode
from prism_oscquery.weborigin import WebOrigins, from_browser, host_of, is_local_address, parse_origin

ANSWERED = ["http://localhost:8080", "http://127.0.0.1:3000", "http://[::1]:3000", "http://192.168.1.20",
            "http://10.0.0.4:8000", "http://172.20.1.1", "http://tablet.local:8080", "http://console", "file://",
            "app://panel"]
REFUSED = ["http://attacker.example", "https://attacker.example", "https://8.8.8.8",
           "http://127.0.0.1.attacker.example"]


@pytest.fixture
def server():
    made = []

    def make(**options):
        s = OscQueryServer("origin", http_port=0, osc_port=0, listen="localhost", announce=False, **options)
        s.add_float("/p", 0.0, max=1000.0)
        s.start()
        made.append(s)
        return s
    yield make
    for s in made:
        s.close()


def get(s, target="/", **headers):
    c = http.client.HTTPConnection("127.0.0.1", s.http_port, timeout=5)
    c.putrequest("GET", target, skip_host="Host" in headers)
    for name, value in headers.items():
        c.putheader(name, value)
    c.endheaders()
    status = c.getresponse().status
    c.close()
    return status


def write(s, value, origin=None, host=None):
    """The status of a WebSocket opened with those headers, and what /p holds
    once `value` was sent on it."""
    try:
        with connect(f"ws://{host or '127.0.0.1'}:{s.http_port}", origin=origin, sock=socket.create_connection(
                ("127.0.0.1", s.http_port))) as ws:
            ws.send(encode("/p", [float(value)]))
            end = time.monotonic() + 2
            while s.get("/p") != (value,) and time.monotonic() < end:
                time.sleep(0.01)
            status = 101
    except InvalidStatus as e:
        status = e.response.status_code
        time.sleep(0.1)
    return status, s.get("/p")[0]


def test_a_program_that_is_not_a_browser_is_answered(server):
    s = server()
    assert get(s) == 200
    assert write(s, 1.0) == (101, 1.0)
    assert write(s, 2.0, host="console.lab.example") == (101, 2.0)


@pytest.mark.parametrize("origin", REFUSED)
def test_the_page_of_another_site_neither_reads_nor_writes(server, origin):
    s = server()
    assert get(s, Origin=origin) == 403
    assert get(s, "/?HOST_INFO", Origin=origin) == 403
    assert write(s, 2.0, origin) == (403, 0.0)


@pytest.mark.parametrize("origin", ANSWERED)
def test_the_pages_of_this_machine_and_of_its_network_are_answered(server, origin):
    s = server()
    assert get(s, Origin=origin) == 200
    assert write(s, 2.0, origin) == (101, 2.0)


def test_a_page_without_origin_reads_and_does_not_write(server):
    s = server()
    assert get(s, Origin="null") == 200
    assert write(s, 2.0, "null") == (403, 0.0)


def test_the_name_of_another_site_made_to_lead_here_reads_nothing(server):
    s = server()
    assert get(s, Host="attacker.example") == 403
    assert get(s, Host=f"attacker.example:{s.http_port}") == 403
    for host in ("localhost", f"[::1]:{s.http_port}", "192.168.1.20", socket.gethostname()):
        assert get(s, Host=host) == 200, host


BROWSER = [{"Accept-Language": "fr"}, {"Accept-Language": ""}, {"User-Agent": "Mozilla/5.0"},
           {"Accept-Language": "", "User-Agent": "x"}]


@pytest.mark.parametrize("sent", BROWSER)
def test_a_forged_name_that_starts_with_this_machine_s_reads_nothing(server, sent):
    """A site can guess the machine's short name and make <that name>.attacker.example lead here."""
    s = server()
    machine = socket.gethostname().partition(".")[0]
    for host in (f"{machine}.attacker.example", f"{machine.lower()}.attacker.example:{s.http_port}"):
        assert get(s, Host=host, **sent) == 403, host
        assert get(s, "/?HOST_INFO", Host=host, **sent) == 403, host
    for host in ("localhost", socket.gethostname(), f"{machine}.local"):
        assert get(s, Host=host, **sent) == 200, host


def test_a_program_reads_by_the_full_name_of_this_machine(server):
    s = server()
    name = f"{socket.gethostname().partition('.')[0]}.lab.example"
    assert get(s, Host=name) == 200
    assert get(s, Host=name, **{"User-Agent": "python-requests/2.32"}) == 200


@pytest.mark.parametrize("machine", ["MacBook-Pro.local", "mini1", "mini1.lab.example"])
def test_the_rule_alone_refuses_a_forged_name_to_a_browser(machine):
    label = machine.lower().partition(".")[0]
    rule = WebOrigins(machine=machine)
    for browser in (False, True):
        assert rule.refused(hosts=[f"{label}.local:5678"], browser=browser) is None
        assert rule.refused(hosts=[machine], browser=browser) is None
    assert rule.refused(hosts=[f"{label}.attacker.example:5678"], browser=True)
    assert rule.refused(hosts=[f"{label}.attacker.example:5678"])       # not said: a browser's
    assert rule.refused(hosts=[f"{label}.attacker.example:5678"], browser=False) is None


def test_what_tells_a_browser():
    assert from_browser([""]) and from_browser(["fr"]) and from_browser((), ["Mozilla/5.0 (X11)"])
    assert not from_browser() and not from_browser((), ["python-requests/2.32", "Max/Mozilla/"])


def test_allowed_origins_opens_a_page_and_its_host(server):
    s = server(allowed_origins=["https://Show.example:8443/", "null"])
    assert write(s, 2.0, "https://show.example:8443") == (101, 2.0)
    assert write(s, 3.0, "null") == (101, 3.0)
    assert get(s, Host="show.example") == 200
    assert write(s, 4.0, "https://show.example") == (403, 3.0)
    s = server(allowed_origins=["*"])
    assert write(s, 2.0, "http://attacker.example") == (101, 2.0)
    assert get(s, Host="attacker.example") == 200


@pytest.mark.parametrize("wrong", ["show.example", "http://", "", "http://*.example/path"])
def test_what_is_not_an_origin_is_refused_at_once(wrong):
    with pytest.raises(ValueError):
        WebOrigins([wrong])
    with pytest.raises(ValueError):
        WebOrigins("http://show.example")


def test_a_page_that_tries_again_gets_one_line_in_the_log(server, caplog):
    s = server()
    with caplog.at_level(logging.WARNING):
        for _ in range(5):
            get(s, Origin="http://attacker.example")
    lines = [r.getMessage() for r in caplog.records if "attacker.example" in r.getMessage()]
    assert len(lines) == 1


def test_the_rule_alone():
    assert host_of("Example.ORG.:80") == "example.org"
    assert host_of("[FE80::1]:80") == "fe80::1"
    assert host_of("a:b") == host_of("a/b") == ""
    assert parse_origin("null") is None and parse_origin("example.org") is None
    rule = WebOrigins(machine="console.local")
    page = ["http://193.0.2.7:8000"]
    assert rule.refused(page, websocket=True, reached="193.0.2.7") is None
    assert rule.refused(page, websocket=True, reached="::ffff:193.0.2.7") is None
    assert rule.refused(page, websocket=True, reached="193.0.2.8")
    assert rule.refused(["http://127.0.0.1", "http://attacker.example"], websocket=True)
    assert rule.refused(hosts=["console.lab.example:80"], browser=False) is None
    assert rule.refused(hosts=["other.lab.example"], browser=False) == "host other.lab.example"
    for ip in ("172.15.0.1", "172.32.0.1", "11.0.0.1", "100.63.0.1", "100.128.0.1", "192.169.0.1", "2001:4860::1"):
        assert not is_local_address(ip), ip
    for ip in ("172.31.0.1", "100.64.0.1", "169.254.1.1", "fe80::1", "fd00::1", "::ffff:10.0.0.1"):
        assert is_local_address(ip), ip
