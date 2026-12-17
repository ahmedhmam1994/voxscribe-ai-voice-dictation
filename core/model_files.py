"""Where the optional model files come from, and the checks on every download.

The files are first asked for on VoxScribe's own release page, then on the page
of the project that publishes them. The publisher sometimes replaces a file
under the same name (Parakeet v3 and the speaker label model in late 2026), and
then the pinned checksum no longer matches and every download fails. A copy of
our own cannot change like that.

Both places must give exactly the pinned file, so a copy is never trusted more
than the original. scripts/check_model_files.py checks all of them every day.
"""

from __future__ import annotations

import hashlib
import http.client
import urllib.request
from collections.abc import Callable

MIRROR = (
    "https://github.com/ahmedhmam1994/voxscribe-ai-voice-dictation/releases/download/models-3"
)

_CHUNK = 64 * 1024  # small, so progress moves and Cancel works on slow internet


def sources(url: str) -> tuple[str, str]:
    """Our copy, then the publisher's. The file name is the same in both."""
    return f"{MIRROR}/{url.rsplit('/', 1)[-1]}", url


def _fetch_one(
    url: str,
    size: int,
    sha256: str,
    label: str,
    start: Callable[[], Callable[[bytes], object]],
    on_bytes: Callable[[int], object] | None,
) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "VoxScribe"})
    digest = hashlib.sha256()
    received = 0
    if on_bytes:
        on_bytes(0)
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 -- fixed github URL
        announced = (getattr(response, "headers", None) or {}).get("Content-Length")
        if announced and int(announced) != size:
            # Another file under the same name: downloading it again cannot help.
            raise _changed(label)
        write = start()
        while chunk := response.read(_CHUNK):
            write(chunk)
            digest.update(chunk)
            received += len(chunk)
            if on_bytes:
                on_bytes(received)
    if received != size:
        raise OSError(f"The {label} download was incomplete. Try again.")
    if digest.hexdigest() != sha256:
        raise _changed(label)


def _changed(label: str) -> OSError:
    return OSError(
        f"The {label} download did not match its checksum: the file online has changed. "
        "Update VoxScribe to the newest version, then try again."
    )


def fetch(
    url: str,
    size: int,
    sha256: str,
    label: str,
    start: Callable[[], Callable[[bytes], object]],
    on_bytes: Callable[[int], object] | None = None,
) -> None:
    """Downloads `url`, or our copy of it, and checks size and checksum.

    `start` is called at the beginning of each attempt and returns the function
    that takes the bytes, so a second attempt never adds to a half-written first
    one. `on_bytes` gets the bytes received so far, and may raise to stop. Raises
    the publisher's error when neither place works."""
    ours, theirs = sources(url)
    try:
        _fetch_one(ours, size, sha256, label, start, on_bytes)
        return
    except (OSError, http.client.HTTPException):
        pass  # not there, or cut short: the publisher's page is next
    try:
        _fetch_one(theirs, size, sha256, label, start, on_bytes)
    except http.client.HTTPException as exc:
        raise OSError(f"The {label} download was incomplete. Try again.") from exc
