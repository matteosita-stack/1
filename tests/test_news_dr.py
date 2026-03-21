import json
import unittest
from datetime import timezone

import news_dr


RSS_SAMPLE = b"""<?xml version='1.0' encoding='UTF-8'?>
<rss version='2.0'>
  <channel>
    <title>Demo Feed</title>
    <item>
      <title>Headline A</title>
      <link>https://example.com/a</link>
      <pubDate>Fri, 21 Mar 2026 12:34:56 +0000</pubDate>
      <description>Summary A</description>
    </item>
    <item>
      <title>Headline B</title>
      <link>https://example.com/b</link>
      <pubDate>Fri, 20 Mar 2026 10:34:56 +0000</pubDate>
      <description>Summary B</description>
    </item>
  </channel>
</rss>
"""

ATOM_SAMPLE = b"""<?xml version='1.0' encoding='utf-8'?>
<feed xmlns='http://www.w3.org/2005/Atom'>
  <entry>
    <title>Atom Headline</title>
    <link href='https://example.com/atom'/>
    <updated>2026-03-21T12:00:00Z</updated>
    <summary>Atom summary</summary>
  </entry>
</feed>
"""

HTML_SAMPLE = b"""
<html><body>
<a href='/story-1'>Breaking story from the homepage that is long enough</a>
<a href='https://example.com/story-2'>Another notable article from the site front page</a>
</body></html>
"""


class NewsDRTests(unittest.TestCase):
    def test_parse_rss_extracts_articles(self):
        articles = news_dr.parse_rss(RSS_SAMPLE, "Demo")
        self.assertEqual(len(articles), 2)
        self.assertEqual(articles[0].title, "Headline A")
        self.assertEqual(articles[0].published_at.tzinfo, timezone.utc)

    def test_parse_atom_extracts_articles(self):
        articles = news_dr.parse_rss(ATOM_SAMPLE, "Atom")
        self.assertEqual(len(articles), 1)
        self.assertEqual(articles[0].link, "https://example.com/atom")

    def test_parse_html_listing_extracts_headlines(self):
        articles = news_dr.parse_html_listing(HTML_SAMPLE, "HTML Demo", "https://example.com")
        self.assertEqual(len(articles), 2)
        self.assertEqual(articles[0].link, "https://example.com/story-1")

    def test_json_payload_serializes(self):
        article = news_dr.Article(
            source="Demo",
            title="Headline",
            link="https://example.com",
            published_at=news_dr.parse_date("Fri, 21 Mar 2026 12:34:56 +0000"),
        )
        payload = article.to_payload()
        text = json.dumps(payload)
        self.assertIn("2026-03-21T12:34:56+00:00", text)


if __name__ == "__main__":
    unittest.main()
