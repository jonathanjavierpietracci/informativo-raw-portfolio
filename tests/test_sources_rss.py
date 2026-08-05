"""Tests para sources/rss_generic.py — RSS/Atom parser y RssGenericSource."""

import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from xml.etree import ElementTree

import pytest

from sources.rss_generic import (
    _strip_ns,
    _parse_date,
    _parse_rss,
    _parse_atom,
    _text,
    RssGenericSource,
    NS,
)


class TestStripNs:
    def test_strips_namespace(self):
        assert _strip_ns("{http://foo}tag") == "tag"

    def test_no_namespace(self):
        assert _strip_ns("tag") == "tag"

    def test_empty(self):
        assert _strip_ns("") == ""


class TestParseDate:
    def test_rss_format(self):
        assert _parse_date("Mon, 01 Jan 2024 12:00:00 +0000") == "2024-01-01 12:00:00"

    def test_atom_format(self):
        assert _parse_date("2024-01-01T12:00:00Z") == "2024-01-01 12:00:00"

    def test_datetime_format(self):
        assert _parse_date("2024-01-01 12:00:00") == "2024-01-01 12:00:00"

    def test_empty_returns_empty(self):
        assert _parse_date("") == ""

    def test_invalid_returns_first_19(self):
        assert _parse_date("not-a-date 1234567890") == "not-a-date 12345678"


class TestText:
    def test_text_found(self):
        xml = "<parent><title>Hello</title></parent>"
        parent = ElementTree.fromstring(xml)
        assert _text(parent, "title") == "Hello"

    def test_text_not_found(self):
        xml = "<parent><title>Hello</title></parent>"
        parent = ElementTree.fromstring(xml)
        assert _text(parent, "nonexistent") == ""

    def test_text_with_namespace(self):
        xml = (
            '<parent xmlns:dc="http://purl.org/dc/elements/1.1/">'
            "<dc:creator>Author Name</dc:creator>"
            "</parent>"
        )
        parent = ElementTree.fromstring(xml)
        assert _text(parent, "dc:creator", NS) == "Author Name"


class TestParseRss:
    RSS_XML = """\
<rss version="2.0">
  <channel>
    <item>
      <title>Article 1</title>
      <link>https://example.com/1</link>
      <description>Preview text</description>
      <pubDate>Mon, 01 Jan 2024 12:00:00 +0000</pubDate>
      <category>POL</category>
    </item>
    <item>
      <title>Article 2</title>
      <link>https://example.com/2</link>
    </item>
  </channel>
</rss>"""

    def test_parse_rss_basic(self):
        root = ElementTree.fromstring(self.RSS_XML)
        items = _parse_rss(root)
        assert len(items) == 2

        assert items[0]["title"] == "Article 1"
        assert items[0]["link"] == "https://example.com/1"
        assert items[0]["preview"] == "Preview text"
        assert items[0]["published_at"] == "2024-01-01 12:00:00"
        assert items[0]["category"] == "POL"

        assert items[1]["title"] == "Article 2"
        assert items[1]["link"] == "https://example.com/2"
        assert items[1]["preview"] == ""
        assert items[1]["published_at"] == ""

    def test_parse_rss_empty_channel(self):
        root = ElementTree.fromstring("<rss><channel></channel></rss>")
        assert _parse_rss(root) == []


class TestParseAtom:
    ATOM_XML = """\
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Atom Article</title>
    <link href="https://example.com/atom1"/>
    <summary>Atom preview</summary>
    <published>2024-01-01T12:00:00Z</published>
    <category term="POL"/>
  </entry>
</feed>"""

    def test_parse_atom_basic(self):
        root = ElementTree.fromstring(self.ATOM_XML)
        items = _parse_atom(root)
        assert len(items) == 1

        assert items[0]["title"] == "Atom Article"
        assert items[0]["link"] == "https://example.com/atom1"
        assert items[0]["preview"] == "Atom preview"
        assert items[0]["published_at"] == "2024-01-01 12:00:00"
        assert items[0]["category"] == "POL"

    def test_parse_atom_without_ns(self):
        xml = """\
<feed>
  <entry>
    <title>No NS Article</title>
    <link href="https://example.com/nons"/>
    <summary>No NS preview</summary>
    <published>2024-01-01T12:00:00Z</published>
    <category term="TEC"/>
  </entry>
</feed>"""
        root = ElementTree.fromstring(xml)
        items = _parse_atom(root)
        assert len(items) == 1
        assert items[0]["title"] == "No NS Article"
        assert items[0]["link"] == "https://example.com/nons"
        assert items[0]["preview"] == "No NS preview"
        assert items[0]["published_at"] == "2024-01-01 12:00:00"
        assert items[0]["category"] == "TEC"


class TestRssGenericSource:
    def test_init(self):
        source = RssGenericSource("TEST", {"rss_url": "http://test.com/feed"})
        assert source.source_key == "TEST"
        assert source.config == {"rss_url": "http://test.com/feed"}

    def test_scrape_success(self, monkeypatch):
        class MockResponse:
            status_code = 200
            content = (
                b"<rss><channel><item>"
                b"<title>T</title><link>http://x.com</link>"
                b"</item></channel></rss>"
            )

            def raise_for_status(self):
                pass

        def mock_get(*args, **kwargs):
            return MockResponse()

        monkeypatch.setattr("requests.get", mock_get)

        source = RssGenericSource("TEST", {"rss_url": "http://test.com/feed"})
        results = source.scrape()
        assert len(results) == 1
        assert results[0]["title"] == "T"

    def test_scrape_no_rss_url(self):
        source = RssGenericSource("TEST", {})
        assert source.scrape() == []

    def test_scrape_http_error(self, monkeypatch):
        def mock_get(*args, **kwargs):
            raise RuntimeError("Connection error")

        monkeypatch.setattr("requests.get", mock_get)

        source = RssGenericSource("TEST", {"rss_url": "http://test.com/feed"})
        assert source.scrape() == []

    def test_scrape_unknown_format(self, monkeypatch):
        class MockResponse:
            status_code = 200
            content = b"<html><body>not a feed</body></html>"

            def raise_for_status(self):
                pass

        def mock_get(*args, **kwargs):
            return MockResponse()

        monkeypatch.setattr("requests.get", mock_get)

        source = RssGenericSource("TEST", {"rss_url": "http://test.com/feed"})
        assert source.scrape() == []
