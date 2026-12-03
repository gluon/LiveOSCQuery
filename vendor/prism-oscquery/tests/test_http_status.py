# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT
"""The status of an HTTP request for an attribute (D-0063), the cases of
libossia's [http-status] test (prism.14, tests/Network/ReproHttpJsonTest.cpp).

Proposal, l. 72: 404 for a path that does not exist. L. 71: 400 for an
unrecognized attribute; l. 64: 204 for an attribute the server does not
support. An attribute outside the proposal and outside what the server
declares in EXTENSIONS is unrecognized: 400, even beside a served one. A node
attribute of the proposal (l. 79 to 81, 96 to 114) the server does not serve:
204. A served attribute the node does not have: {}."""

import http.client
import json

import pytest

from prism_oscquery import server as core
from prism_oscquery.publish import ParDesc, leaf_of


def served():
    s = core.Server(name="h")
    s.change({"/f": leaf_of(ParDesc("", "/f", "Float", address="/f"))}, (), {"/f": (0.5,)})
    return s


def query(text):
    """`?a&b=1` as the server is given it."""
    from urllib.parse import parse_qsl
    return dict(parse_qsl(text, keep_blank_values=True))


def status(s, target):
    path, _, q = target.partition("?")
    return s.http(path, query(q))


@pytest.mark.parametrize("target", ["/nothing", "/nothing?TYPE", "/nothing?BOGUS"])
def test_a_missing_path_is_404(target):
    assert status(served(), target).code == 404


@pytest.mark.parametrize("target", ["/f?BOGUS", "/f?BOGUS=1", "/?BOGUS", "/f?VALUE&BOGUS", "/f?bogus",
                                    "/f?HOST_INFO&BOGUS", "/f?HTML&BOGUS", "/f?TAGS&BOGUS", "/?PEERS&BOGUS"])
def test_an_attribute_outside_the_proposal_and_our_extensions_is_400(target):
    assert status(served(), target).code == 400


@pytest.mark.parametrize("attribute", ["OVERLOADS", "TAGS", "HTML"])
def test_a_node_attribute_of_the_proposal_we_do_not_serve_is_204_without_a_body(attribute):
    reply = status(served(), f"/f?{attribute}")
    assert (reply.code, reply.body) == (204, "")


@pytest.mark.parametrize("target", ["/f?LISTEN", "/f?PATH_CHANGED", "/f?PEERS", "/f?CLIENT_NAME"])
def test_a_declared_extension_that_is_no_attribute_of_this_node_is_204(target):
    assert status(served(), target).code == 204


def test_a_served_attribute_the_node_does_not_have_is_an_empty_object():
    reply = status(served(), "/f?UNIT")
    assert (reply.code, json.loads(reply.body)) == (200, {})


@pytest.mark.parametrize("target", ["/f?VALUE", "/f?value", "/nothing?HOST_INFO", "/f?PRISM_CONNECTIONS", "/?PEERS"])
def test_what_is_served_is_200(target):
    assert status(served(), target).code == 200


# -- on real sockets ------------------------------------------------------------------

pytest.importorskip("websockets")

from prism_oscquery.net import OscQueryServer       # noqa: E402


def test_the_server_answers_the_same():
    server = OscQueryServer("h", http_port=0, osc_port=0, listen="localhost", announce=False)
    server.add_float("/f", 0.5)
    with server:
        def get(target):
            c = http.client.HTTPConnection("127.0.0.1", server.http_port, timeout=5)
            try:
                c.request("GET", target)
                r = c.getresponse()
                return r.status, r.read()
            finally:
                c.close()
        assert [get(t)[0] for t in ("/nothing", "/nothing?TYPE", "/nothing?BOGUS")] == [404, 404, 404]
        assert [get(t)[0] for t in ("/f?BOGUS", "/f?BOGUS=1", "/?BOGUS", "/f?VALUE&BOGUS")] == [400] * 4
        # R4 (D-0118, D-0123): an attribute not served, or an extension, beside an unknown one
        assert [get(t)[0] for t in ("/f?HTML&BOGUS", "/?PEERS&BOGUS")] == [400] * 2
        assert get("/f?OVERLOADS") == (204, b"")
        assert get("/f?UNIT") == (200, b"{}")
        assert get("/f?VALUE")[0] == 200
