from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_VIDEO_BYTES = 50 * 1024 * 1024
MAX_EDGE = 2000
# Checked from the file header, before any pixels are decoded, so a tiny file claiming
# enormous dimensions can't exhaust the server's memory.
MAX_PIXELS = 50_000_000
ALLOWED_FORMATS = ("JPEG", "PNG", "WEBP", "AVIF")
BAD_IMAGE = "This file is not a valid image. Use a JPG, PNG, WebP or AVIF image."


def process_image(file) -> ContentFile:
    if not file.size:
        raise ValidationError("This file is empty.")
    if file.size > MAX_IMAGE_BYTES:
        raise ValidationError("File is too large (max 8 MB).")
    try:
        img = Image.open(file, formats=ALLOWED_FORMATS)
        if img.width * img.height > MAX_PIXELS:
            raise ValidationError("Image dimensions are too large.")
        img.load()
        img = ImageOps.exif_transpose(img)
        img.thumbnail((MAX_EDGE, MAX_EDGE))
        has_alpha = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
        img = img.convert("RGBA" if has_alpha else "RGB")
        out = BytesIO()
        img.save(out, "WEBP", quality=92, method=6)  # high quality: Next re-encodes it again when serving
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, RuntimeError, Image.DecompressionBombError) as exc:
        raise ValidationError(BAD_IMAGE) from exc
    return ContentFile(out.getvalue())


def check_video(file) -> str:
    """Validates a video by its file signature and returns the extension to store it under."""
    if not file.size:
        raise ValidationError("This file is empty.")
    if file.size > MAX_VIDEO_BYTES:
        raise ValidationError("File is too large (max 50 MB).")
    head = file.read(12)
    file.seek(0)
    if head[4:8] == b"ftyp":
        return "mp4"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    raise ValidationError("This file is not a valid video. Use an MP4 or WebM video.")
