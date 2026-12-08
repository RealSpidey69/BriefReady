import ipaddress
import socket
import time
from queue import Empty, Queue
from threading import BoundedSemaphore, Thread
from urllib.parse import urlsplit

from app.services.analysis import SUSPICIOUS

ALLOWED_HOSTS = frozenset(
    {
        "developer.mozilla.org",
        "developer.android.com",
        "www.w3.org",
        "developers.google.com",
        "www.gov.uk",
    }
)
MAX_BYTES = 256 * 1024
MAX_SECONDS = 5
DNS_TIMEOUT = 2
DNS_SLOTS = BoundedSemaphore(4)


class WebReferenceError(ValueError):
    pass


def _lookup(host: str) -> list:
    # The OS resolver has its own retry schedule. Limit both how long a
    # research request waits and how many timed-out lookups may linger.
    if not DNS_SLOTS.acquire(blocking=False):
        raise WebReferenceError("Reference lookup is busy")
    result = Queue(maxsize=1)

    def resolve():
        try:
            result.put(socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM))
        except OSError as error:
            result.put(error)
        finally:
            DNS_SLOTS.release()

    worker = Thread(target=resolve, daemon=True)
    try:
        worker.start()
    except RuntimeError:
        DNS_SLOTS.release()
        raise WebReferenceError("Reference lookup could not start") from None
    try:
        addresses = result.get(timeout=DNS_TIMEOUT)
    except Empty as error:
        raise WebReferenceError("Reference lookup timed out") from error
    if isinstance(addresses, OSError):
        raise WebReferenceError("Reference lookup failed") from addresses
    return addresses


def resolve_public_host(url: str) -> tuple[str, str]:
    target = urlsplit(url)
    host = target.hostname
    if (
        target.scheme != "https"
        or host not in ALLOWED_HOSTS
        or target.netloc != host
        or target.query
        or target.fragment
    ):
        raise WebReferenceError("Reference URL is outside the allow-list")
    addresses = sorted(
        {ipaddress.ip_address(result[4][0]) for result in _lookup(host)},
        key=lambda address: (address.version, str(address)),
    )
    if not addresses or any(
        not address.is_global
        or address.is_multicast
        or address.is_reserved
        or (
            isinstance(address, ipaddress.IPv6Address)
            and (address.ipv4_mapped or address.sixtofour or address.teredo)
        )
        for address in addresses
    ):
        raise WebReferenceError("Reference resolved to a non-public address")
    return host, str(addresses[0])


def extract_excerpt(body: bytes) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(body, "html.parser")
    for element in soup.select(
        "script, style, template, noscript, iframe, svg, form, nav, header, footer, "
        "[hidden], [aria-hidden=true]"
    ):
        element.decompose()
    main = soup.find("main") or soup.find("article") or soup
    paragraphs = [
        " ".join(element.get_text(" ", strip=True).split())
        for element in main.find_all("p", limit=30)
    ]
    excerpt = " ".join(
        paragraph
        for paragraph in paragraphs
        if len(paragraph) >= 35 and not SUSPICIOUS.search(paragraph)
    )
    return excerpt[:600].strip()


def fetch_reference(url: str) -> str:
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3 import HTTPSConnectionPool

    start = time.monotonic()
    host, address = resolve_public_host(url)
    remaining = MAX_SECONDS - (time.monotonic() - start)
    if remaining <= 0:
        raise WebReferenceError("Reference lookup timed out")

    # The socket connects to the checked address, with TLS verified against
    # the public hostname. The HTTP stack does not resolve the hostname again.
    pool = HTTPSConnectionPool(
        address,
        port=443,
        server_hostname=host,
        assert_hostname=host,
    )

    class PinnedAdapter(HTTPAdapter):
        def get_connection_with_tls_context(
            self, request, verify, proxies=None, cert=None
        ):
            return pool

    adapter = PinnedAdapter(max_retries=0)
    request = requests.Request(
        "GET", url, headers={"Host": host, "Accept-Encoding": "identity"}
    ).prepare()
    try:
        # Send once at the transport layer. Session redirect handling can
        # buffer the body while preparing a redirect, even with following off.
        with adapter.send(
            request,
            stream=True,
            timeout=(min(remaining, 2), min(remaining, 2)),
            verify=True,
            proxies={},
        ) as response:
            if response.status_code != 200:
                raise WebReferenceError("Reference returned a non-success response")
            headers = response.headers
            content_type = headers.get("Content-Type", "").split(";", 1)[0].lower()
            if (
                content_type != "text/html"
                or headers.get("Content-Encoding", "identity").lower() != "identity"
                or int(headers.get("Content-Length", "0")) > MAX_BYTES
            ):
                raise WebReferenceError("Unsupported or oversized reference")
            body = bytearray()
            for chunk in response.iter_content(chunk_size=8192):
                if len(body) + len(chunk) > MAX_BYTES:
                    raise WebReferenceError("Oversized reference")
                if time.monotonic() - start > MAX_SECONDS:
                    raise WebReferenceError("Reference fetch timed out")
                body.extend(chunk)
    except requests.RequestException as error:
        raise WebReferenceError("Reference request failed") from error
    finally:
        adapter.close()
        pool.close()
    excerpt = extract_excerpt(bytes(body))
    if not excerpt:
        raise WebReferenceError("Reference contains no usable paragraph")
    return excerpt
