"""Photo addresses are untrusted: they must not reach anything inside the hosting."""

import socket
from io import BytesIO

import httpx
import pytest
from PIL import Image

from app import photos
from app.photos import PhotoError
from tests.conftest import jpeg


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://localhost:8000/health",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/",
        "http://192.168.1.1/",
        "http://100.64.0.1/",
        "http://0.0.0.0/",
        "http://2130706433/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[fd00::1]/",
        "file:///etc/passwd",
        "ftp://example.com/a.jpg",
        "http://",
        "nonsense",
    ],
)
def test_only_public_addresses(url, monkeypatch):
    def no_connection(*args, **kwargs):
        raise AssertionError("tried to connect")

    monkeypatch.setattr(httpx.Client, "send", no_connection)
    with pytest.raises(PhotoError):
        photos.download(url)


@pytest.fixture
def fake_web(monkeypatch):
    """evil.test is inside, everything else is outside. Records where the app connects."""
    visited = []
    real = httpx.Client

    def resolve(host, port, **kwargs):
        address = "10.0.0.5" if host == "evil.test" else "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]

    def use(handler):
        def record(request):
            visited.append((request.url.host, request.headers["host"], dict(request.extensions)))
            return handler(request)

        monkeypatch.setattr(
            photos.httpx,
            "Client",
            lambda **kwargs: real(transport=httpx.MockTransport(record), **kwargs),
        )
        return visited

    monkeypatch.setattr(photos.socket, "getaddrinfo", resolve)
    return use


def test_connects_to_the_address_that_was_checked(fake_web):
    visited = fake_web(lambda request: httpx.Response(200, content=b"photo"))
    assert photos.download("https://example.com/a.jpg") == b"photo"
    host, header, extensions = visited[0]
    assert (host, header) == ("93.184.216.34", "example.com")
    assert extensions["sni_hostname"] == "example.com"


def test_redirect_inside_is_refused(fake_web):
    visited = fake_web(lambda r: httpx.Response(302, headers={"location": "http://evil.test/x"}))
    with pytest.raises(PhotoError, match="public server"):
        photos.download("https://example.com/a.jpg")
    assert len(visited) == 1


def test_endless_redirects_and_errors(fake_web):
    fake_web(lambda r: httpx.Response(302, headers={"location": "/again"}))
    with pytest.raises(PhotoError, match="redirects"):
        photos.download("https://example.com/a.jpg")
    fake_web(lambda r: httpx.Response(403))
    with pytest.raises(PhotoError, match="403"):
        photos.download("https://example.com/a.jpg")


def test_huge_file_is_refused(fake_web, monkeypatch):
    monkeypatch.setattr(photos, "MAX_BYTES", 1000)
    fake_web(lambda request: httpx.Response(200, content=b"x" * 5000))
    with pytest.raises(PhotoError, match="larger"):
        photos.download("https://example.com/a.jpg")


def test_shrink():
    large, thumb = photos.shrink(jpeg(3000, 1500))
    assert Image.open(BytesIO(large)).size == (1600, 800)
    assert Image.open(BytesIO(thumb)).size == (600, 300)
    assert Image.open(BytesIO(large)).format == "WEBP"


@pytest.mark.parametrize("data", [b"", b"<svg></svg>", jpeg()[:200]])
def test_not_an_image(data):
    with pytest.raises(PhotoError):
        photos.shrink(data)


def test_too_many_pixels(monkeypatch):
    monkeypatch.setattr(photos, "MAX_PIXELS", 1000)
    with pytest.raises(PhotoError, match="pixels"):
        photos.shrink(jpeg(100, 100))
