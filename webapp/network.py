"""Bounded HTTP access for the local workspace; no public arbitrary URL fetching."""
import ipaddress
import os
import socket
from urllib.parse import urlsplit, urljoin
import requests

DEFAULT_HOSTS = "www.eventbrite.com,eventbrite.com,www.meetup.com,meetup.com,www.amherstma.gov,amherstma.gov"

def allowed_hosts():
    return {host.strip().lower() for host in os.getenv("EVENTLENS_ALLOWED_HOSTS", DEFAULT_HOSTS).split(",") if host.strip()}

def check_url(url, hosts):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.port not in (None, 443) or parsed.hostname.lower() not in hosts):
        raise ValueError("Only HTTPS URLs on configured event websites are permitted.")
    addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise ValueError("The event website resolves to a nonpublic address.")
    return url

class EventSession(requests.Session):
    """Also used by extraction.scraper.fetch for detail requests."""
    def __init__(self, hosts):
        super().__init__()
        self.hosts = hosts
        self.headers.update({"User-Agent": "EventLens/1.0 (community event research)"})

    def get(self, url, **kwargs):
        # Validate each redirect. Bound downloaded HTML and avoid stale sessions.
        kwargs.pop("allow_redirects", None)
        kwargs.pop("stream", None)
        kwargs.pop("timeout", None)
        for _ in range(6):
            check_url(url, self.hosts)
            with super().get(url, allow_redirects=False, stream=True, timeout=(10, 20), **kwargs) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers["Location"])
                    continue
                response.raise_for_status()
                data = bytearray()
                for chunk in response.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > 8 * 1024 * 1024:
                        raise ValueError("The event page is too large.")
                response._content = bytes(data)
                response._content_consumed = True
                return response
        raise ValueError("Too many redirects.")
