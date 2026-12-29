"""Public venue and event searches. Search URLs are navigation, never evidence."""

import re
from urllib.parse import urlencode, urlparse

from family_agent.search.web import normalize_result_url

SITES = {
    "afisha": ("afisha.ru", "afisha.yandex.ru"),
    "maps": ("yandex.ru/maps/org", "google.com/maps/place"),
}


def map_links(query):
    return [
        ("Яндекс Карты", "https://yandex.ru/maps/?" + urlencode({"text": query})),
        (
            "Google Maps",
            "https://www.google.com/maps/search/?"
            + urlencode({"api": 1, "query": query}),
        ),
    ]


def card_url(raw, site):
    url = normalize_result_url(raw)
    if not url:
        return ""
    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")
    domain, _, path = site.partition("/")
    if host != domain or not parsed.path.strip("/"):
        return ""
    if path and not parsed.path.startswith("/" + path + "/"):
        return ""
    if site == "yandex.ru/maps/org":
        match = re.match(r"/maps/org/[^/]+/\d+(?:/|$)", parsed.path)
        return "https://yandex.ru" + match[0].rstrip("/") + "/" if match else ""
    if site == "google.com/maps/place":
        return url if parsed.path.removeprefix("/maps/place/").strip("/") else ""
    return parsed._replace(query="", fragment="").geturl()


def card_title(title):
    # Some engines concatenate neighbouring headings in a single result.
    return re.split(r"\s+[–—-]\s+(?:Яндекс|Афиша)", title, maxsplit=1)[0][:110]


def scoped_queries(scope, queries):
    if not scope:
        return [(q, "") for q in queries]
    sites = SITES[scope]
    return [
        (queries[i % len(queries)], sites[i % 2]) for i in range(max(2, len(queries)))
    ]


def scoped_hits(fetch, scope, queries):
    hits = {}
    for query, site in scoped_queries(scope, queries):
        args = {"query": query, "limit": 5}
        if site:
            args["site"] = site
        response = fetch("web_search", args)
        for item in response.get("data", {}).get("web", [])[:5]:
            url = item["url"]
            hits.setdefault(url, item)
    return list(hits.values())
