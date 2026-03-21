# DR latest news fetcher

This repository contains a small Python script that gathers the most recent headlines from five major Dominican Republic newspapers:

- Diario Libre
- Listín Diario
- Hoy
- El Nacional
- El Caribe

The script prefers RSS/Atom feeds because they usually include timestamps and are less fragile than scraping raw HTML. If a source fails, the script logs a warning and continues with the remaining newspapers.

## Requirements

- Python 3.11+
- No third-party packages are required

## Usage

```bash
python news_dr.py
```

Print JSON instead of a human-readable table:

```bash
python news_dr.py --json
```

Use a custom list of sources:

```bash
python news_dr.py --source-file sources.json
```

The source file must contain a JSON array like this:

```json
[
  {
    "name": "Newspaper name",
    "url": "https://example.com/feed/",
    "kind": "rss"
  }
]
```

## Notes

- The selected newspapers are configurable because publishers sometimes change their feed URLs.
- Some environments block outbound requests to news sites. In that case, the script will report warnings for the blocked newspapers instead of crashing.
- For HTML-only sources, you can set `"kind": "html"` and the script will fall back to headline link extraction.

## Testing

```bash
python -m unittest discover -s tests -v
```
