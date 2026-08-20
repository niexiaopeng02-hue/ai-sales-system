import ipaddress
import re
import socket
from urllib.parse import urljoin, urlsplit, urlunsplit


class UnsafeURLError(ValueError):
    pass


def normalize_url(value: str) -> str:
    raw = value.strip()
    scheme_match = re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", raw)
    if scheme_match and not raw.lower().startswith(("http://", "https://")):
        raise UnsafeURLError("只允许公开 HTTP/HTTPS URL")
    if "://" not in raw:
        raw = f"https://{raw}"
    parsed = urlsplit(raw)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise UnsafeURLError("只允许公开 HTTP/HTTPS URL")
    host = parsed.hostname.rstrip(".").encode("idna").decode("ascii").lower()
    port = f":{parsed.port}" if parsed.port and parsed.port not in {80, 443} else ""
    return urlunsplit((parsed.scheme.lower(), host + port, parsed.path or "/", "", ""))


def normalized_domain(value: str | None) -> str | None:
    if not value:
        return None
    try:
        host = urlsplit(normalize_url(value)).hostname or ""
    except (UnsafeURLError, ValueError, UnicodeError):
        return None
    return host.removeprefix("www.") or None


def same_site(left: str, right: str) -> bool:
    return normalized_domain(left) == normalized_domain(right)


def absolute_url(base: str, href: str) -> str | None:
    try:
        return normalize_url(urljoin(base, href))
    except (UnsafeURLError, ValueError, UnicodeError):
        return None


def assert_public_url(url: str, resolver=socket.getaddrinfo) -> str:
    normalized = normalize_url(url)
    host = urlsplit(normalized).hostname
    if not host:
        raise UnsafeURLError("URL 缺少主机名")
    try:
        rows = resolver(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeURLError("域名无法解析") from exc
    addresses = {row[4][0].split("%", 1)[0] for row in rows}
    if not addresses:
        raise UnsafeURLError("域名没有可用 IP")
    for value in addresses:
        ip = ipaddress.ip_address(value)
        if not ip.is_global:
            raise UnsafeURLError(f"拒绝非公网地址：{ip.compressed}")
    return normalized
