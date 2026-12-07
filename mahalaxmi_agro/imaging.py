"""Prepare a product photo for the shop's storage: check it really is a picture, fix the phone's
rotation, shrink it, and save it as a small JPEG (or WEBP when it has transparency)."""

from __future__ import annotations

import io

from PIL import Image, ImageOps

MAX_SIDE = 1600
MAX_INPUT_BYTES = 12 * 1024 * 1024
MAX_OUTPUT_BYTES = 3 * 1024 * 1024  # the storage bucket's own limit
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
Image.MAX_IMAGE_PIXELS = 60_000_000


class PhotoError(ValueError):
    """`code` is one of: too_big, not_image, bad_format, too_large_after."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def prepare_photo(data: bytes) -> tuple[bytes, str, str]:
    """Returns (bytes, file extension, content type)."""
    if len(data) > MAX_INPUT_BYTES:
        raise PhotoError("too_big")
    try:
        img = Image.open(io.BytesIO(data))
        fmt = (img.format or "").upper()
        img.load()  # decode fully so a broken or fake file fails here
    except Exception as exc:  # noqa: BLE001 - PIL raises many types
        raise PhotoError("not_image") from exc
    if fmt not in ALLOWED_FORMATS:
        raise PhotoError("bad_format")
    img = ImageOps.exif_transpose(img)
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
    quality = 82
    while True:
        buf = io.BytesIO()
        if has_alpha:
            img.convert("RGBA").save(buf, "WEBP", quality=quality + 3, method=4)
            ext, ctype = "webp", "image/webp"
        else:
            img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
            ext, ctype = "jpg", "image/jpeg"
        if buf.tell() <= MAX_OUTPUT_BYTES:
            return buf.getvalue(), ext, ctype
        if quality <= 40:
            raise PhotoError("too_large_after")
        quality -= 12
        img.thumbnail((int(max(img.size) * 0.8),) * 2, Image.LANCZOS)


GALLERY_SIDE = 1920
THUMB_SIDE = 480
GALLERY_MAX_OUTPUT = 4_500_000  # the gallery bucket's own limit is 5 MB


def prepare_gallery(data: bytes) -> dict:
    """A gallery photo as a full-size picture plus a small one for the grid.
    Returns {full, thumb, ext, ctype, width, height, bytes}."""
    if len(data) > MAX_INPUT_BYTES:
        raise PhotoError("too_big")
    try:
        img = Image.open(io.BytesIO(data))
        fmt = (img.format or "").upper()
        img.load()
    except Exception as exc:  # noqa: BLE001
        raise PhotoError("not_image") from exc
    if fmt not in ALLOWED_FORMATS:
        raise PhotoError("bad_format")
    img = ImageOps.exif_transpose(img)
    has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
    ext, ctype = ("webp", "image/webp") if has_alpha else ("jpg", "image/jpeg")

    def encode(picture: Image.Image, quality: int) -> bytes:
        buf = io.BytesIO()
        if has_alpha:
            picture.convert("RGBA").save(buf, "WEBP", quality=quality + 3, method=4)
        else:
            picture.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
        return buf.getvalue()

    full_img = img.copy()
    full_img.thumbnail((GALLERY_SIDE, GALLERY_SIDE), Image.LANCZOS)
    quality = 84
    while True:
        full = encode(full_img, quality)
        if len(full) <= GALLERY_MAX_OUTPUT:
            break
        if quality <= 40:
            raise PhotoError("too_large_after")
        quality -= 12
        full_img.thumbnail((int(max(full_img.size) * 0.85),) * 2, Image.LANCZOS)
    thumb_img = img.copy()
    thumb_img.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.LANCZOS)
    return {
        "full": full, "thumb": encode(thumb_img, 74), "ext": ext, "ctype": ctype,
        "width": full_img.width, "height": full_img.height, "bytes": len(full),
    }
