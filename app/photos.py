"""Downloading and shrinking photos. The address comes from an agent that read it on some
web page, so it is not trusted: it must lead to a public server and to a real image."""

import ipaddress
import socket
import time
import warnings
from io import BytesIO
from urllib.parse import urljoin

import httpx
from PIL import Image, ImageOps

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 50_000_000
MAX_REDIRECTS = 5
MAX_SECONDS = 25
FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "AVIF", "MPO")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; recipe-photo/1.0)",
    "Accept": "image/webp,image/jpeg,image/png,image/*;q=0.8",
}


class PhotoError(Exception):
    """The message is meant for the agent."""


def _public_address(host: str, port: int) -> str:
    """Resolve the name once and return an address that is safe to connect to."""
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise PhotoError(f"server {host} was not found") from error
    addresses = [ipaddress.ip_address(entry[4][0]) for entry in found]
    for address in addresses:
        inner = getattr(address, "ipv4_mapped", None) or address
        if not inner.is_global or inner.is_multicast:
            raise PhotoError("the address does not lead to a public server")
    # Prefer IPv4: some hosting has no outgoing IPv6.
    return str(min(addresses, key=lambda address: address.version))


def download(url: str) -> bytes:
    deadline = time.monotonic() + MAX_SECONDS
    # trust_env=False: ignore proxy settings, they would bypass the address check.
    with httpx.Client(timeout=10, trust_env=False, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            try:
                target = httpx.URL(url)
                if target.scheme not in ("http", "https") or not target.host:
                    raise PhotoError("the address must start with http:// or https://")
                port = target.port or (443 if target.scheme == "https" else 80)
                address = _public_address(target.host, port)
                # Connect to the address that was just checked, so the name cannot be switched
                # to a private one in between. The certificate is still checked for the name.
                request = client.build_request(
                    "GET",
                    target.copy_with(host=address),
                    headers={**HEADERS, "Host": target.netloc.decode("ascii").rpartition("@")[2]},
                    extensions={"sni_hostname": target.raw_host.decode("ascii")},
                )
                response = client.send(request, stream=True)
                try:
                    if response.is_redirect:
                        url = urljoin(url, response.headers["location"])
                        continue
                    if response.status_code != 200:
                        raise PhotoError(f"the server answered with {response.status_code}")
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        data += chunk
                        if len(data) > MAX_BYTES:
                            raise PhotoError("the file is larger than 15 MB")
                        if time.monotonic() > deadline:
                            raise PhotoError("the download took too long")
                    return bytes(data)
                finally:
                    response.close()
            except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as error:
                raise PhotoError(f"the download failed ({type(error).__name__})") from error
        raise PhotoError("too many redirects")


def _webp(image: Image.Image, max_side: int, quality: int) -> bytes:
    small = image.copy()
    small.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    out = BytesIO()
    small.save(out, "WEBP", quality=quality, method=4)
    return out.getvalue()


def reuse(data: bytes) -> tuple[bytes, bytes]:
    """For a photo from a backup: it was shrunk before, so do not lose quality again."""
    large, thumb = shrink(data)
    with Image.open(BytesIO(data), formats=FORMATS) as image:
        if image.format == "WEBP" and max(image.size) <= 1600:
            large = data
    return large, thumb


def shrink(data: bytes) -> tuple[bytes, bytes]:
    """Turn any photo into a large and a small WebP, without location or other metadata."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data), formats=FORMATS) as original:
                if original.width * original.height > MAX_PIXELS:
                    raise PhotoError("the image has too many pixels")
                original.draft("RGB", (1600, 1600))  # saves memory on large JPEGs
                image = ImageOps.exif_transpose(original).convert("RGB")
        return _webp(image, 1600, 82), _webp(image, 600, 78)
    except PhotoError:
        raise
    except Exception as error:  # damaged files make Pillow raise almost anything
        raise PhotoError("the file is not a usable image") from error
