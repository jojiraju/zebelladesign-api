"""Reels: converted to a phone-friendly 1080p MP4 (H.264, starts playing at once); the original upload is kept beside it.

Converted files end in `_v1080.mp4`, so a reel is never converted twice. The original lives in an `originals/`
folder next to it, so a different quality can be made later without asking the client to upload again.
If the conversion fails (or ffmpeg is missing), the upload is stored exactly as it was sent.
"""
import logging
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.files.storage import default_storage

log = logging.getLogger(__name__)

SUFFIX = "_v1080"
MAX_SHORT_SIDE = 1080
TIMEOUT_S = 240


class ConvertError(Exception):
    pass


def ffmpeg_args(src: Path, dst: Path) -> list[str]:
    # Shorter side capped at 1080 (a 9:16 reel becomes 1080x1920); smaller videos are not enlarged.
    scale = (f"scale='if(gte(iw,ih),-2,min({MAX_SHORT_SIDE},iw))':"
             f"'if(gte(iw,ih),min({MAX_SHORT_SIDE},ih),-2)'")
    return [
        getattr(settings, "FFMPEG_BIN", "ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
        "-map", "0:v:0", "-map", "0:a:0?", "-vf", scale,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-maxrate", "5M", "-bufsize", "10M",
        "-profile:v", "high", "-pix_fmt", "yuv420p", "-threads", "2",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(dst),
    ]


def transcode(src: Path, dst: Path) -> None:
    try:
        done = subprocess.run(ffmpeg_args(src, dst), capture_output=True, timeout=TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ConvertError(str(exc)) from exc
    if done.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
        raise ConvertError(done.stderr.decode("utf-8", "replace")[-500:])


def is_converted(path: str) -> bool:
    return Path(path).stem.endswith(SUFFIX)


def original_path(converted: str, ext: str) -> str:
    """Where the original of `products/x/abc_v1080.mp4` is kept: `products/x/originals/abc.<ext>`."""
    p = Path(converted)
    return f"{p.parent.as_posix()}/originals/{p.stem.removesuffix(SUFFIX)}.{ext}"


def originals_of(converted: str) -> list[str]:
    return [original_path(converted, ext) for ext in ("mp4", "webm")] if is_converted(converted) else []


def _convert_file(src: Path, folder: str, stem: str, ext: str) -> str:
    """Converts `src` and stores both files. Returns the converted path; raises ConvertError if it can't."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out.mp4"
        transcode(src, out)
        with out.open("rb") as fh:
            path = default_storage.save(f"{folder}/{stem}{SUFFIX}.mp4", File(fh)).replace("\\", "/")
    with src.open("rb") as fh:
        default_storage.save(original_path(path, ext), File(fh))
    return path


def store_upload(file, folder: str, ext: str) -> str:
    """Saves an uploaded video, converted when possible. Returns its storage path."""
    stem = uuid.uuid4().hex
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / f"in.{ext}"
        with src.open("wb") as out:
            for chunk in file.chunks():
                out.write(chunk)
        try:
            return _convert_file(src, folder, stem, ext)
        except ConvertError as exc:
            log.warning("Video kept as uploaded; conversion failed: %s", exc)
    file.seek(0)
    return default_storage.save(f"{folder}/{stem}.{ext}", file).replace("\\", "/")


def convert_stored(path: str) -> str:
    """Converts a video already in storage. Returns the new path; a copy of the old file goes to `originals/`.

    The old file itself is left in place so pages cached before the switch keep playing until they refresh.
    """
    p = Path(path)
    ext = p.suffix.lstrip(".").lower()
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / f"in.{ext}"
        with default_storage.open(path) as fh, src.open("wb") as out:
            shutil.copyfileobj(fh, out)
        return _convert_file(src, p.parent.as_posix(), p.stem, ext)
