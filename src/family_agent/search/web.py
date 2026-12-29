from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from family_agent.config.settings import Settings


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def search_ok(results: list[dict[str, Any]]) -> dict[str, Any]:
    cleaned = {}
    for item in results:
        url = normalize_result_url(str(item.get("url") or "")).split("#", 1)[0]
        if url and url not in cleaned:
            cleaned[url] = {**item, "url": url, "position": len(cleaned) + 1}
    if not cleaned:
        return search_fail("Поиск не вернул прямых ссылок")
    return {"success": True, "data": {"web": list(cleaned.values())}}


def search_fail(error: str) -> dict[str, Any]:
    return {"success": False, "error": error}


class WebSearchProvider:
    name = "base"

    def is_available(self) -> bool:
        return False

    def supports_search(self) -> bool:
        return True

    def supports_extract(self) -> bool:
        return False

    def search(self, query: str, limit: int = 5) -> dict[str, Any]:
        raise NotImplementedError

    def extract(self, urls: list[str]) -> list[dict[str, Any]]:
        raise NotImplementedError


DDGS_TIMEOUT_SEC = 30
_DDGS_WORKER = r"""
import json, sys
from ddgs import DDGS
req = json.loads(sys.stdin.read())
results = []
try:
    with DDGS(timeout=10) as client:
        hits = client.text(req["query"], max_results=req["limit"], region="ru-ru", backend=req["backend"])
        for index, hit in enumerate(hits):
            if index >= req["limit"]:
                break
            results.append({
                "title": str(hit.get("title") or ""),
                "url": str(hit.get("href") or hit.get("url") or ""),
                "description": str(hit.get("body") or ""),
                "position": index + 1,
            })
    print(json.dumps({"ok": True, "results": results}, ensure_ascii=False))
except Exception as exc:
    print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
    sys.exit(1)
"""


def normalize_result_url(url: str) -> str:
    raw = (url or "").strip()
    if raw.startswith("//"):
        raw = "https:" + raw
    # DDGS combines engines. A relative path alone has no known origin.
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").lower()
        if parsed.path in {"/l", "/l/"} and (
            host == "duckduckgo.com" or host.endswith(".duckduckgo.com") or raw.startswith("/l")
        ):
            raw = parse_qs(parsed.query).get("uddg", [""])[0]
            parsed = urlparse(raw)
            host = (parsed.hostname or "").lower()
        if parsed.port == 0:
            return ""
        if not host or parsed.scheme not in {"http", "https"} or parsed.username is not None:
            return ""
        if (host == "bing.com" or host.endswith(".bing.com")) and parsed.path in {"/aclick", "/ck/a"}:
            return ""
        if (host == "duckduckgo.com" or host.endswith(".duckduckgo.com")) and parsed.path.startswith(
            ("/go/", "/y.js", "/l/")
        ):
            return ""
        if len(raw) > 1024 or any(c.isspace() or c in "<>\\" or ord(c) < 32 for c in raw):
            return ""
        return raw
    except ValueError:
        return ""


class DdgsProvider(WebSearchProvider):
    name = "ddgs"

    def is_available(self) -> bool:
        try:
            import ddgs  # noqa: F401

            return True
        except ImportError:
            return False

    def search(self, query: str, limit: int = 5) -> dict[str, Any]:
        if not self.is_available():
            return search_fail("Пакет ddgs не установлен")
        last_error = "поиск не удался"
        for backend in ("auto", "brave,yahoo,duckduckgo,mojeek", "auto"):
            try:
                completed = subprocess.run(
                    [sys.executable, "-c", _DDGS_WORKER],
                    input=json.dumps({"query": query, "limit": limit + 3, "backend": backend}),
                    capture_output=True,
                    text=True,
                    timeout=DDGS_TIMEOUT_SEC,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return search_fail(f"Поиск DDGS не уложился в {DDGS_TIMEOUT_SEC} с")
            raw = (completed.stdout or "").strip()
            try:
                payload = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                payload = {}
            if payload.get("ok"):
                result = search_ok(payload.get("results") or [])
                if result["success"]:
                    result["data"]["web"] = result["data"]["web"][:limit]
                    return result
                last_error = "Поиск не вернул прямых ссылок"
                continue
            last_error = str(payload.get("error") or completed.stderr or "ошибка ddgs").strip()[:400]
        return search_fail(last_error)


class SearxngProvider(WebSearchProvider):
    name = "searxng"

    def is_available(self) -> bool:
        return bool(_env("SEARXNG_URL"))

    def search(self, query: str, limit: int = 5) -> dict[str, Any]:
        base = _env("SEARXNG_URL").rstrip("/")
        response = httpx.get(
            f"{base}/search",
            params={"q": query, "format": "json"},
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
        results = []
        for index, hit in enumerate(payload.get("results") or []):
            if index >= limit:
                break
            results.append(
                {
                    "title": str(hit.get("title") or ""),
                    "url": str(hit.get("url") or ""),
                    "description": str(hit.get("content") or ""),
                    "position": index + 1,
                }
            )
        return search_ok(results)


class BraveProvider(WebSearchProvider):
    name = "brave-free"

    def is_available(self) -> bool:
        return bool(_env("BRAVE_SEARCH_API_KEY"))

    def search(self, query: str, limit: int = 5) -> dict[str, Any]:
        response = httpx.get(
            "https://api.search.brave.com/res/v1/web/search",
            params={"q": query, "count": limit},
            headers={"X-Subscription-Token": _env("BRAVE_SEARCH_API_KEY"), "Accept": "application/json"},
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
        results = []
        for index, hit in enumerate((payload.get("web") or {}).get("results") or []):
            if index >= limit:
                break
            results.append(
                {
                    "title": str(hit.get("title") or ""),
                    "url": str(hit.get("url") or ""),
                    "description": str(hit.get("description") or ""),
                    "position": index + 1,
                }
            )
        return search_ok(results)


class TavilyProvider(WebSearchProvider):
    name = "tavily"

    def is_available(self) -> bool:
        return bool(_env("TAVILY_API_KEY"))

    def supports_extract(self) -> bool:
        return True

    def search(self, query: str, limit: int = 5) -> dict[str, Any]:
        response = httpx.post(
            "https://api.tavily.com/search",
            json={"api_key": _env("TAVILY_API_KEY"), "query": query, "max_results": limit},
            timeout=25,
        )
        response.raise_for_status()
        payload = response.json()
        results = []
        for index, hit in enumerate(payload.get("results") or []):
            results.append(
                {
                    "title": str(hit.get("title") or ""),
                    "url": str(hit.get("url") or ""),
                    "description": str(hit.get("content") or ""),
                    "position": index + 1,
                }
            )
        return search_ok(results)

    def extract(self, urls: list[str]) -> list[dict[str, Any]]:
        response = httpx.post(
            "https://api.tavily.com/extract",
            json={"api_key": _env("TAVILY_API_KEY"), "urls": urls},
            timeout=40,
        )
        response.raise_for_status()
        payload = response.json()
        pages = []
        for item in payload.get("results") or []:
            pages.append(
                {
                    "url": item.get("url"),
                    "title": item.get("title") or "",
                    "content": item.get("raw_content") or item.get("content") or "",
                }
            )
        return pages


class FirecrawlProvider(WebSearchProvider):
    name = "firecrawl"

    def is_available(self) -> bool:
        return bool(_env("FIRECRAWL_API_KEY") or _env("FIRECRAWL_API_URL"))

    def supports_extract(self) -> bool:
        return True

    def _base(self) -> str:
        return (_env("FIRECRAWL_API_URL") or "https://api.firecrawl.dev").rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if _env("FIRECRAWL_API_KEY"):
            headers["Authorization"] = f"Bearer {_env('FIRECRAWL_API_KEY')}"
        return headers

    def search(self, query: str, limit: int = 5) -> dict[str, Any]:
        response = httpx.post(
            f"{self._base()}/v1/search",
            json={"query": query, "limit": limit},
            headers=self._headers(),
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        results = []
        for index, hit in enumerate(payload.get("data") or payload.get("web") or []):
            results.append(
                {
                    "title": str(hit.get("title") or ""),
                    "url": str(hit.get("url") or ""),
                    "description": str(hit.get("description") or hit.get("markdown") or "")[:500],
                    "position": index + 1,
                }
            )
        return search_ok(results)

    def extract(self, urls: list[str]) -> list[dict[str, Any]]:
        pages = []
        for url in urls:
            response = httpx.post(
                f"{self._base()}/v1/scrape",
                json={"url": url, "formats": ["markdown"]},
                headers=self._headers(),
                timeout=40,
            )
            if response.status_code >= 400:
                pages.append({"url": url, "title": "", "content": "", "error": response.text[:300]})
                continue
            data = (response.json() or {}).get("data") or {}
            pages.append(
                {
                    "url": url,
                    "title": (data.get("metadata") or {}).get("title") or "",
                    "content": data.get("markdown") or data.get("content") or "",
                }
            )
        return pages


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self.parts: list[str] = []
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style", "noscript"}:
            self._skip += 1
        if tag == "title":
            self._in_title = True
        if tag in {"p", "div", "br", "li", "h1", "h2", "h3", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        text = data.strip()
        if not text:
            return
        if self._in_title and not self.title:
            self.title = text
        self.parts.append(text + " ")


class LocalExtractProvider(WebSearchProvider):
    name = "local"

    def is_available(self) -> bool:
        return True

    def supports_search(self) -> bool:
        return False

    def supports_extract(self) -> bool:
        return True

    def extract(self, urls: list[str]) -> list[dict[str, Any]]:
        pages = []
        for url in urls:
            try:
                target = url
                for _ in range(6):
                    if not is_safe_url(target):
                        raise ValueError("Недоступный адрес")
                    response = httpx.get(target, timeout=20, follow_redirects=False, headers={"User-Agent": "family-agent"})
                    if not response.has_redirect_location:
                        break
                    target = str(response.url.join(response.headers["location"]))
                else:
                    raise ValueError("Слишком много перенаправлений")
                if not is_safe_url(str(response.url)):
                    pages.append({"url": url, "title": "", "content": "", "error": "редирект во внутреннюю сеть"})
                    continue
                response.raise_for_status()
                content_type = response.headers.get("content-type", "")
                if "html" in content_type or response.text.lstrip().startswith("<"):
                    parser = _TextExtractor()
                    parser.feed(response.text)
                    content = re.sub(r"\n{3,}", "\n\n", "".join(parser.parts)).strip()
                    pages.append({"url": url, "title": parser.title, "content": content})
                else:
                    pages.append({"url": url, "title": "", "content": response.text})
            except Exception as exc:  # noqa: BLE001
                pages.append({"url": url, "title": "", "content": "", "error": str(exc)})
        return pages


PROVIDERS: dict[str, WebSearchProvider] = {
    "ddgs": DdgsProvider(),
    "searxng": SearxngProvider(),
    "brave-free": BraveProvider(),
    "tavily": TavilyProvider(),
    "firecrawl": FirecrawlProvider(),
    "local": LocalExtractProvider(),
}

AUTODETECT = ("tavily", "firecrawl", "searxng", "brave-free", "ddgs")


class SearchCache:
    def __init__(self, ttl_sec: int):
        self.ttl_sec = ttl_sec
        self._data: dict[str, tuple[float, int, dict[str, Any]]] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _key(self, provider: str, query: str, limit: int) -> str:
        bucket = 5 if limit <= 5 else 10 if limit <= 10 else 20 if limit <= 20 else 100
        return f"{provider}|{query.strip().lower()}|{bucket}"

    def lookup(self, provider: str, query: str, limit: int) -> dict[str, Any] | None:
        key = self._key(provider, query, limit)
        item = self._data.get(key)
        if not item:
            return None
        stored_at, requested, payload = item
        if time.time() - stored_at > self.ttl_sec:
            self._data.pop(key, None)
            return None
        # A smaller request in the same bucket may have fetched too few hits.
        if requested < limit:
            return None
        sliced = json.loads(json.dumps(payload))
        web = ((sliced.get("data") or {}).get("web") or [])[:limit]
        if "data" in sliced:
            sliced["data"]["web"] = web
        return sliced

    def store(self, provider: str, query: str, limit: int, payload: dict[str, Any]) -> None:
        if payload.get("success"):
            self._data[self._key(provider, query, limit)] = (time.time(), limit, payload)

    def flight_lock(self, provider: str, query: str, limit: int) -> threading.Lock:
        key = self._key(provider, query, limit)
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())


_BLOCKED_HOSTS = {"localhost", "metadata.google.internal", "metadata.goog"}
_METADATA_IPS = {
    ipaddress.ip_address("169.254.169.254"),
    ipaddress.ip_address("169.254.170.2"),
    ipaddress.ip_address("100.100.100.200"),
}


def _blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return bool(
        ip in _METADATA_IPS
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def is_safe_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname.lower().rstrip(".")
    if host in _BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".localhost"):
        return False
    try:
        literal = ipaddress.ip_address(host)
        return not _blocked_ip(literal)
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror:
        return False
    for info in infos:
        if _blocked_ip(ipaddress.ip_address(info[4][0])):
            return False
    return True


def truncate_page(content: str, char_limit: int) -> tuple[str, bool]:
    if len(content) <= char_limit:
        return content, False
    head = char_limit * 2 // 3
    tail = char_limit - head
    omitted = len(content) - char_limit
    text = (
        content[:head]
        + f"\n\n… обрезано {omitted} символов, ниже конец страницы …\n\n"
        + content[-tail:]
    )
    return text, True


class WebToolkit:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.cache = SearchCache(settings.web_cache_ttl_sec)
        self.extract_dir = Path(settings.data_dir) / "web_cache"

    def _store_extract(self, url: str, content: str) -> str:
        self.extract_dir.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha1(url.encode()).hexdigest()[:12]
        path = self.extract_dir / f"{digest}.md"
        path.write_text(content[:2_000_000], encoding="utf-8")
        return str(path)

    def _configured(self, key: str) -> str:
        return (getattr(self.settings, key, "") or "").strip().lower()

    def _autodetect_search(self) -> str:
        for name in AUTODETECT:
            provider = PROVIDERS[name]
            if provider.is_available() and provider.supports_search():
                return name
        return "ddgs"

    def search_backend(self) -> str:
        return self._configured("web_search_backend") or self._configured("web_backend") or self._autodetect_search()

    def extract_backend(self) -> str:
        pinned = self._configured("web_extract_backend") or self._configured("web_backend")
        if pinned:
            provider = PROVIDERS.get(pinned)
            if provider and provider.supports_extract():
                return pinned
        for name in ("tavily", "firecrawl"):
            if PROVIDERS[name].is_available():
                return name
        return "local"

    def search(self, query: str, limit: int = 5) -> dict[str, Any]:
        if not isinstance(query, str) or not query.strip():
            return search_fail("web_search нужен непустой query")
        try:
            limit = min(max(int(limit), 1), 20)
        except (TypeError, ValueError):
            limit = 5
        backend = self.search_backend()
        provider = PROVIDERS.get(backend)
        if provider is None or not provider.supports_search():
            return search_fail(f"Провайдер поиска недоступен: {backend}")
        cached = self.cache.lookup(provider.name, query, limit)
        if cached is not None:
            return cached
        with self.cache.flight_lock(provider.name, query, limit):
            cached = self.cache.lookup(provider.name, query, limit)
            if cached is not None:
                return cached
            try:
                result = provider.search(query.strip(), limit)
            except Exception as exc:  # noqa: BLE001
                result = search_fail(str(exc))
            rescued = False
            if not result.get("success") and provider.name != "ddgs" and PROVIDERS["ddgs"].is_available():
                try:
                    result = PROVIDERS["ddgs"].search(query.strip(), limit)
                    rescued = True
                    if result.get("success"):
                        result["rescued_from"] = provider.name
                except Exception as exc:  # noqa: BLE001
                    result = search_fail(str(exc))
            if not rescued:
                self.cache.store(provider.name, query, limit, result)
            return result

    def extract(self, urls: list[Any], char_limit: int | None = None, *, store=True) -> dict[str, Any]:
        if not isinstance(urls, list) or not urls:
            return {"success": False, "error": "web_extract нужен список urls"}
        try:
            limit = int(char_limit or self.settings.web_extract_char_limit)
        except (TypeError, ValueError):
            limit = self.settings.web_extract_char_limit
        limit = min(max(limit, 2000), 500000)
        chosen = []
        results: list[dict[str, Any] | None] = []
        for raw in urls[:5]:
            url = str(raw)
            if not is_safe_url(url):
                results.append({"url": url, "error": "URL ведёт во внутреннюю или запрещённую сеть"})
            else:
                results.append(None)
                chosen.append(url)
        pages = []
        if chosen:
            backend = self.extract_backend()
            provider = PROVIDERS[backend]
            try:
                pages = provider.extract(chosen)
            except Exception as exc:  # noqa: BLE001
                pages = [{"url": url, "error": str(exc), "content": ""} for url in chosen]
            if backend != "local" and pages and all(item.get("error") for item in pages):
                try:
                    rescued = PROVIDERS["local"].extract(chosen)
                    if rescued and not all(item.get("error") for item in rescued):
                        pages = rescued
                except Exception:
                    pass
        page_iter = iter(pages)
        final = []
        for item in results:
            if item is not None:
                final.append(item)
                continue
            page = next(page_iter, {"url": "", "content": "", "error": "нет ответа"})
            content, truncated = truncate_page(str(page.get("content") or ""), limit)
            entry = {
                "url": page.get("url"),
                "title": page.get("title") or "",
                "content": content,
                "truncated": truncated,
            }
            if page.get("error"):
                entry["error"] = page["error"]
            if truncated and store:
                stored = self._store_extract(str(page.get("url") or ""), str(page.get("content") or ""))
                entry["note"] = (
                    f"Страница обрезана. Полный текст сохранён в {stored}. "
                    "Можно запросить снова с большим char_limit."
                )
            final.append(entry)
        return {"success": True, "results": final}
