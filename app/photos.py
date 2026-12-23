from io import BytesIO

from PIL import Image, ImageOps


def _webp(image: Image.Image, max_side: int, quality: int) -> bytes:
    small = image.copy()
    small.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    out = BytesIO()
    small.save(out, "WEBP", quality=quality, method=6)
    return out.getvalue()


def shrink(data: bytes) -> tuple[bytes, bytes]:
    """Turn any photo into a large and a small WebP, without location or other metadata."""
    with Image.open(BytesIO(data)) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
    return _webp(image, 1600, 82), _webp(image, 600, 78)
