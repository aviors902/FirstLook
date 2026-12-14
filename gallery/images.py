"""Turning an uploaded file into safe, web-friendly images."""
import io
import os
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

# Refuse "decompression bomb" images (tiny files that expand to huge bitmaps).
Image.MAX_IMAGE_PIXELS = 80_000_000

ALLOWED_FORMATS = {"JPEG", "MPO", "PNG", "GIF", "WEBP", "HEIF", "HEIC", "AVIF"}
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".avif"}
ACCEPT_ATTR = "image/*," + ",".join(sorted(ALLOWED_EXTENSIONS))


class InvalidImage(ValueError):
    pass


def _open(fileobj):
    try:
        fileobj.seek(0)
        img = Image.open(fileobj)
        if img.format not in ALLOWED_FORMATS:
            raise InvalidImage("That file type isn't supported.")
        img.load()
        return img
    except InvalidImage:
        raise
    except Image.DecompressionBombError as exc:
        raise InvalidImage("That image is too large.") from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise InvalidImage("That file isn't a readable image.") from exc


def _to_rgb(img):
    """Flatten transparency onto white and normalise the colour mode."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        img = img.convert("RGBA")
        background = Image.new("RGB", img.size, (255, 255, 255))
        background.paste(img, mask=img.getchannel("A"))
        return background
    return img.convert("RGB")


def _jpeg(img, max_size, quality):
    copy = img.copy()
    copy.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    # No exif= argument, so location and camera metadata are stripped.
    copy.save(buf, "JPEG", quality=quality, progressive=True)
    return buf.getvalue()


def process_photo(uploaded):
    """
    Validate an uploaded photo and return the files to store.

    Returns a dict with ContentFiles for `image` (display size), `thumbnail`
    and `original`, plus the original file name.
    """
    name = os.path.basename(getattr(uploaded, "name", "") or "photo")
    ext = os.path.splitext(name)[1].lower()
    if ext and ext not in ALLOWED_EXTENSIONS:
        raise InvalidImage("That file type isn't supported.")

    img = _open(uploaded)
    img = ImageOps.exif_transpose(img)  # respect phone rotation
    img = _to_rgb(img)

    stem = uuid.uuid4().hex
    uploaded.seek(0)
    original_ext = ext or ".jpg"
    return {
        "original_name": name[:255],
        "image": ContentFile(_jpeg(img, settings.DISPLAY_IMAGE_SIZE, 86), name=f"{stem}.jpg"),
        "thumbnail": ContentFile(_jpeg(img, settings.THUMBNAIL_SIZE, 80), name=f"{stem}.jpg"),
        "original": ContentFile(uploaded.read(), name=f"{stem}{original_ext}"),
    }


def process_background(uploaded):
    """Resize a wallpaper so pages stay fast on phones."""
    img = _to_rgb(ImageOps.exif_transpose(_open(uploaded)))
    return ContentFile(_jpeg(img, 2560, 82), name=f"{uuid.uuid4().hex}.jpg")
