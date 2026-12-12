"""
Tests for downloading job posting pages.

A local HTTP server stands in for the web. It listens on loopback, which the
fetcher refuses, so tests that need a page served lift that check explicitly.
"""

import http.server
import threading

import pytest

from backend.app import ats_service
from backend.app.ats_service import JobPageError, fetch_page_text


@pytest.fixture
def site():
    """A local web server; set `site.response` to (status, headers, body) per test."""
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            status, headers, body = server.response
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    server.response = (200, {"Content-Type": "text/html"}, b"<p>Data Engineer</p>")
    server.hits = hits
    server.url = f"http://127.0.0.1:{server.server_port}/job"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def allow_loopback(monkeypatch):
    """Let the fetcher reach the local test server."""
    monkeypatch.setattr(ats_service, "_require_public_address", lambda address: None)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.0.1",
        "192.168.1.10",
        "169.254.169.254",  # cloud metadata service
        "100.64.0.1",
        "0.0.0.0",
        "::1",
        "fe80::1%eth0",
        "fd00::1",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.5",
    ],
)
def test_non_public_addresses_are_refused(address):
    with pytest.raises(ats_service._BlockedAddressError):
        ats_service._require_public_address(address)


@pytest.mark.parametrize("address", ["93.184.215.14", "2606:4700:4700::1111"])
def test_public_addresses_are_allowed(address):
    ats_service._require_public_address(address)


def test_pages_on_the_local_machine_are_not_fetched(site):
    with pytest.raises(JobPageError, match="public internet"):
        fetch_page_text(site.url)

    assert site.hits == []


def test_page_text_is_returned(site, allow_loopback):
    assert fetch_page_text(site.url) == "Data Engineer"


def test_redirects_cannot_reach_local_files(site, allow_loopback):
    site.response = (302, {"Location": "file:///etc/passwd"}, b"")

    with pytest.raises(JobPageError):
        fetch_page_text(site.url)


def test_the_declared_charset_is_used(site, allow_loopback):
    site.response = (
        200,
        {"Content-Type": "text/html; charset=iso-8859-1"},
        "<p>Ingénieur</p>".encode("iso-8859-1"),
    )

    assert fetch_page_text(site.url) == "Ingénieur"


def test_oversized_pages_are_refused(site, allow_loopback, monkeypatch):
    monkeypatch.setattr(ats_service, "MAX_PAGE_BYTES", 10)

    with pytest.raises(JobPageError, match="too large"):
        fetch_page_text(site.url)
