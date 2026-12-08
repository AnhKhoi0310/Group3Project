"""Discover and extract a safe text snapshot of a Google Maps business website."""
from __future__ import annotations

import ipaddress
import socket
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx

from app.adapters.review_source import extract_business_identifier
from app.config import get_settings

SERPAPI_URL = "https://serpapi.com/search.json"
MAX_WEBSITE_BYTES = 1_000_000
MAX_WEBSITE_CHARS = 12_000


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden_depth = 0

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        if tag in {"script", "style", "noscript", "svg", "nav", "footer"}:
            self.hidden_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if (
            tag in {"script", "style", "noscript", "svg", "nav", "footer"}
            and self.hidden_depth
        ):
            self.hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self.hidden_depth:
            value = " ".join(data.split())
            if value:
                self.parts.append(value)


def _public_https_url(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2048:
        return None
    parsed = urlparse(value)
    try:
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or port not in (None, 443)
    ):
        return None
    host = parsed.hostname
    try:
        addresses = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addresses = {
                ipaddress.ip_address(item[4][0])
                for item in socket.getaddrinfo(
                    host, 443, type=socket.SOCK_STREAM
                )
            }
        except (OSError, ValueError):
            return None
    if not addresses or any(not address.is_global for address in addresses):
        return None
    return value


def _website_from_maps(source_url: str) -> str | None:
    identifier = extract_business_identifier(source_url)
    settings = get_settings()
    params = {
        "engine": "google_maps",
        "api_key": settings.review_provider_api_key.get_secret_value(),
        "hl": "en",
    }
    if identifier.startswith("ChIJ"):
        params["place_id"] = identifier
    else:
        params["data_id"] = identifier
    with httpx.Client(timeout=15.0, follow_redirects=False) as client:
        response = client.get(SERPAPI_URL, params=params)
        response.raise_for_status()
        payload = response.json()
    place = payload.get("place_results") if isinstance(payload, dict) else None
    if not isinstance(place, dict):
        return None
    return _public_https_url(place.get("website"))


def discover_website_context(source_url: str) -> tuple[str | None, str | None]:
    """Return URL and text, or (None, None) for unavailable or unsafe sites.

    Website discovery is deliberately best-effort: a website failure must never
    turn an otherwise successful review ingestion into a failed ingestion.
    """
    try:
        website_url = _website_from_maps(source_url)
        if not website_url:
            return None, None
        # Revalidate DNS immediately before requesting the external host.
        website_url = _public_https_url(website_url)
        if not website_url:
            return None, None
        with httpx.Client(
            timeout=12.0,
            follow_redirects=False,
            headers={"User-Agent": "ReviewLensBot/1.0"},
        ) as client:
            with client.stream("GET", website_url) as response:
                content_type = response.headers.get("content-type", "").lower()
                if response.status_code >= 400 or "text/html" not in content_type:
                    return None, None
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > MAX_WEBSITE_BYTES:
                        break
                    chunks.append(chunk)
        parser = _TextExtractor()
        parser.feed(b"".join(chunks).decode("utf-8", errors="replace"))
        text = " ".join(parser.parts)[:MAX_WEBSITE_CHARS].strip()
        return (website_url, text) if text else (None, None)
    except Exception:
        # Provider or website outages are non-fatal to the core review workflow.
        return None, None
