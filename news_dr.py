#!/usr/bin/env python3
"""Fetch the most recent Dominican Republic news from major newspapers.

The script prefers RSS/Atom feeds because they are lighter and usually contain
publication timestamps. If a site cannot be fetched or parsed, the error is
reported without stopping the other sources.
"""

from __future__ import annotations

import argparse
import email.utils
import json
import re
import ssl
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)
DEFAULT_TIMEOUT = 20

# Chosen as widely read DR newspapers; endpoints are configurable via CLI if a
# publisher changes its feed URL.
DEFAULT_SOURCES = [
    {
        "name": "Diario Libre",
        "url": "https://www.diariolibre.com/rss/portada.xml",
        "kind": "rss",
    },
    {
        "name": "Listín Diario",
        "url": "https://listindiario.com/rss/lo-ultimo",
        "kind": "rss",
    },
    {
        "name": "Hoy",
        "url": "https://hoy.com.do/feed/",
        "kind": "rss",
    },
    {
        "name": "El Nacional",
        "url": "https://elnacional.com.do/feed/",
        "kind": "rss",
    },
    {
        "name": "El Caribe",
        "url": "https://www.elcaribe.com.do/feed/",
        "kind": "rss",
    },
]

DATE_FORMATS = [
    "%a, %d %b %Y %H:%M:%S %z",
    "%a, %d %b %Y %H:%M:%S GMT",
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%d %H:%M:%S",
]


@dataclass(slots=True)
class Article:
    source: str
    title: str
    link: str
    published_at: datetime | None
    summary: str = ""

    def to_payload(self) -> dict[str, str | None]:
        payload = asdict(self)
        payload["published_at"] = (
            self.published_at.astimezone(timezone.utc).isoformat()
            if self.published_at
            else None
        )
        return payload


class LinkHeadlineParser(HTMLParser):
    """Tiny fallback parser for extracting candidate headlines from HTML pages."""

    def __init__(self) -> None:
        super().__init__()
        self._current_href: str | None = None
        self._text_parts: list[str] = []
        self.links: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        attributes = dict(attrs)
        href = attributes.get("href")
        if href:
            self._current_href = href
            self._text_parts = []

    def handle_data(self, data: str) -> None:
        if self._current_href is not None:
            self._text_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._current_href is not None:
            text = clean_text(" ".join(self._text_parts))
            if text and len(text) > 24:
                self.links.append((text, self._current_href))
            self._current_href = None
            self._text_parts = []


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", unescape(value)).strip()


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None

    value = clean_text(value)
    try:
        parsed = email.utils.parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except (TypeError, ValueError, IndexError, OverflowError):
        pass

    normalized = re.sub(r"([+-]\d\d):(\d\d)$", r"\1\2", value)
    for fmt in DATE_FORMATS:
        try:
            parsed = datetime.strptime(normalized, fmt)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed
        except ValueError:
            continue
    return None


def request_url(url: str, timeout: int = DEFAULT_TIMEOUT) -> bytes:
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, text/xml, text/html",
        },
    )
    context = ssl.create_default_context()
    with urlopen(request, timeout=timeout, context=context) as response:
        return response.read()


def child_text(element: ET.Element, *names: str) -> str:
    for name in names:
        node = element.find(name)
        if node is not None and node.text:
            return clean_text(node.text)
    return ""


def parse_rss(xml_bytes: bytes, source_name: str) -> list[Article]:
    root = ET.fromstring(xml_bytes)
    articles: list[Article] = []

    if root.tag.endswith("feed"):
        namespace = "{http://www.w3.org/2005/Atom}"
        for entry in root.findall(f"{namespace}entry"):
            title = child_text(entry, f"{namespace}title", "title")
            link = ""
            for link_node in entry.findall(f"{namespace}link") + entry.findall("link"):
                href = link_node.attrib.get("href")
                if href:
                    link = href
                    break
            published = child_text(
                entry,
                f"{namespace}published",
                f"{namespace}updated",
                "published",
                "updated",
            )
            summary = child_text(entry, f"{namespace}summary", f"{namespace}content", "summary")
            if title and link:
                articles.append(
                    Article(source=source_name, title=title, link=link, published_at=parse_date(published), summary=summary)
                )
        return articles

    items = root.findall(".//item")
    for item in items:
        title = child_text(item, "title")
        link = child_text(item, "link")
        published = child_text(item, "pubDate", "published", "dc:date")
        summary = child_text(item, "description")
        if title and link:
            articles.append(
                Article(source=source_name, title=title, link=link, published_at=parse_date(published), summary=summary)
            )
    return articles


def parse_html_listing(html_bytes: bytes, source_name: str, source_url: str) -> list[Article]:
    parser = LinkHeadlineParser()
    parser.feed(html_bytes.decode("utf-8", errors="ignore"))

    articles: list[Article] = []
    seen: set[str] = set()
    for title, link in parser.links:
        if link.startswith("/"):
            link = source_url.rstrip("/") + link
        if link in seen:
            continue
        seen.add(link)
        articles.append(Article(source=source_name, title=title, link=link, published_at=None))
        if len(articles) >= 15:
            break
    return articles


def fetch_articles(source: dict[str, str]) -> tuple[list[Article], str | None]:
    name = source["name"]
    url = source["url"]
    kind = source.get("kind", "rss")

    try:
        payload = request_url(url)
        if kind == "html":
            return parse_html_listing(payload, name, url), None
        return parse_rss(payload, name), None
    except (HTTPError, URLError, TimeoutError, ET.ParseError, ssl.SSLError, ValueError) as exc:
        return [], f"{name}: {exc}"


def sort_articles(articles: Iterable[Article]) -> list[Article]:
    return sorted(
        articles,
        key=lambda item: item.published_at or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )


def build_sources(source_file: str | None) -> list[dict[str, str]]:
    if source_file is None:
        return DEFAULT_SOURCES
    with open(source_file, "r", encoding="utf-8") as handle:
        return json.load(handle)


def print_table(articles: list[Article], limit_per_source: int, combined_limit: int | None) -> None:
    grouped: dict[str, list[Article]] = {}
    for article in articles:
        grouped.setdefault(article.source, []).append(article)

    for source, source_articles in grouped.items():
        print(f"\n## {source}")
        for article in source_articles[:limit_per_source]:
            when = article.published_at.astimezone(timezone.utc).isoformat() if article.published_at else "unknown-date"
            print(f"- [{when}] {article.title}\n  {article.link}")

    if combined_limit:
        print("\n## Combined most recent")
        for article in articles[:combined_limit]:
            when = article.published_at.astimezone(timezone.utc).isoformat() if article.published_at else "unknown-date"
            print(f"- {when} | {article.source} | {article.title}\n  {article.link}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-file", help="JSON file with custom newspaper sources")
    parser.add_argument("--limit-per-source", type=int, default=5, help="How many articles to print per newspaper")
    parser.add_argument("--combined-limit", type=int, default=10, help="How many articles to print in the combined ranking")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON instead of a table")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    sources = build_sources(args.source_file)

    all_articles: list[Article] = []
    errors: list[str] = []
    for source in sources:
        articles, error = fetch_articles(source)
        if error:
            errors.append(error)
        all_articles.extend(articles)

    all_articles = sort_articles(all_articles)

    if args.json:
        payload = {
            "sources": sources,
            "articles": [article.to_payload() for article in all_articles],
            "errors": errors,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
        print()
    else:
        if errors:
            print("Warnings:", file=sys.stderr)
            for error in errors:
                print(f"- {error}", file=sys.stderr)
        print_table(all_articles, args.limit_per_source, args.combined_limit)

    return 0 if all_articles or not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
