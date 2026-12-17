"""Checks that every pinned download the app offers still matches, without downloading it.

A publisher replaced two files under the same name in late 2026, and new users could not
get Parakeet v3 or speaker labels until someone noticed. This runs daily in GitHub Actions
(.github/workflows/model-files-check.yml) and fails when a file is good nowhere.

    venv\\Scripts\\python.exe scripts\\check_model_files.py
"""

from __future__ import annotations

import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import assistant, diarize, engines, gpu, model_files  # noqa: E402

_GITHUB = re.compile(r"https://github\.com/([^/]+/[^/]+)/releases/download/([^/]+)/(.+)")
_assets: dict[tuple[str, str], dict[str, dict]] = {}


def pinned() -> list[tuple[str, tuple[str, ...], int, str]]:
    """(name, places it is downloaded from, size, sha256) of every pinned file."""
    files = [
        (m.label, model_files.sources(m.url), m.archive_bytes, m.sha256)
        for m in engines.MODELS.values()
    ]
    files.append(
        (
            "Speaker labels, voice finder",
            model_files.sources(diarize._SEGMENTATION_URL),
            diarize._SEGMENTATION_ARCHIVE_BYTES,
            diarize._SEGMENTATION_ARCHIVE_SHA256,
        )
    )
    files.append(
        (
            "Speaker labels, voice prints",
            model_files.sources(diarize._EMBEDDING_URL),
            diarize._EMBEDDING_BYTES,
            diarize._EMBEDDING_SHA256,
        )
    )
    for item in [*assistant.RUNTIMES.values(), *assistant.MODELS.values()]:
        files.append((item.label, (item.url,), item.size, item.sha256))
    for wheel in gpu._WHEELS:
        files.append((wheel.name, (wheel.url,), wheel.size, wheel.sha256))
    return files


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: ANN002, ANN003, ANN201
        return None


def _get_json(url: str) -> object:
    headers = {"User-Agent": "VoxScribe-check", "Accept": "application/vnd.github+json"}
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=60) as reply:  # noqa: S310
                return json.load(reply)
        except urllib.error.HTTPError as exc:
            if exc.code < 500 or attempt == 3:
                raise
        except (OSError, http.client.HTTPException):
            if attempt == 3:
                raise
        time.sleep(3 * (attempt + 1))
    raise AssertionError("unreachable")


def _release_assets(repo: str, tag: str) -> dict[str, dict]:
    if (repo, tag) not in _assets:
        found: dict[str, dict] = {}
        try:
            release = _get_json(f"https://api.github.com/repos/{repo}/releases/tags/{tag}")
            page = 1
            while batch := _get_json(
                f"https://api.github.com/repos/{repo}/releases/{release['id']}/assets"
                f"?per_page=100&page={page}"
            ):
                found.update({a["name"]: a for a in batch})
                page += 1
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
        _assets[(repo, tag)] = found
    return _assets[(repo, tag)]


def published(url: str) -> tuple[int | None, str | None]:
    """The size and SHA-256 the host reports now. None for what it does not say."""
    if match := _GITHUB.match(url):
        repo, tag, name = match.groups()
        asset = _release_assets(repo, tag).get(name)
        if asset is None:
            return None, None
        return asset["size"], (asset.get("digest") or "").removeprefix("sha256:") or None
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "VoxScribe-check"})
    hugging_face = url.startswith("https://huggingface.co/")
    try:
        # Hugging Face puts the file's real size and hash on its own redirect reply.
        opener = urllib.request.build_opener(*([_NoRedirect] if hugging_face else []))
        with opener.open(request, timeout=30) as reply:
            headers = reply.headers
    except urllib.error.HTTPError as exc:
        if not (hugging_face and exc.code in (302, 307)):
            return None, None
        headers = exc.headers
    size = headers.get("X-Linked-Size") or headers.get("Content-Length")
    etag = (headers.get("X-Linked-Etag") or "").strip('"')
    return int(size) if size else None, etag if len(etag) == 64 else None


def verdict(size: int, sha256: str, found: tuple[int | None, str | None]) -> str:
    found_size, found_sha = found
    if found_size is None and found_sha is None:
        return "missing"
    if found_size != size or (found_sha is not None and found_sha != sha256):
        return "changed"
    return "ok"


def main() -> int:
    broken = []
    for name, places, size, sha256 in pinned():
        results = [verdict(size, sha256, published(url)) for url in places]
        good = "ok" in results
        if not good:
            broken.append(name)
        where = ", ".join(
            f"{url.split('/')[2]}/{'/'.join(url.split('/')[3:5])}: {result}"
            for url, result in zip(places, results)
        )
        print(f"{'OK  ' if good else 'FAIL'} {name} [{where}]")
    if broken:
        print("\nNew users cannot download: " + "; ".join(broken))
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
