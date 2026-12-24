"""Keep browsers on the current version of the page.

Without this, a browser may keep using an old copy of the page's scripts for a while, and a tab left open
keeps its old code even after the server restarts. So pages and files are sent with
"Cache-Control: no-cache" (the browser checks for a newer copy each time; unchanged files
still come from its cache), and every update carries a version the page compares with its own.

The site is hosted behind Cloudflare. A file asked for by the current version (?v=<version>) may be kept, by
Cloudflare and the browser: any change to the files makes a new version, so a new address.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from urllib.parse import parse_qs

from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

NO_CACHE = {"Cache-Control": "no-cache"}
# The lessons' recordings are named after their words (tools/record_lessons.py), so a file never changes
# and can be kept for a year without checking.
KEEP = {"Cache-Control": "public, max-age=31536000, immutable"}


def build_version(*folders: Path) -> str:
    """A short fingerprint of the page's files: changes whenever any of them does."""
    digest = hashlib.sha1()
    for folder in folders:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                digest.update(path.relative_to(folder).as_posix().encode())
                digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


class FreshStaticFiles(StaticFiles):
    """Static files the browser re-checks on every load, except those whose address changes when they do:
    recordings, and files asked for by ``version``, the current one."""

    def __init__(self, *args, version: str | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.version = version

    def file_response(self, full_path, stat_result, scope, status_code=200):
        response = super().file_response(full_path, stat_result, scope, status_code)
        # Only the current version: a page from before or after an update may ask for another one, and
        # this copy must not be kept under that address.
        asked = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("v")
        current = self.version is not None and asked == [self.version]
        response.headers.update(KEEP if current or str(full_path).endswith(".mp3") else NO_CACHE)
        return response


def fresh_file(path: Path) -> FileResponse:
    return FileResponse(path, headers=NO_CACHE)


def versioned_page(path: Path, version: str, preview_themes: bool = False) -> HTMLResponse:
    """The page with its own files linked as /static/js/main.js?v=<version> and so on.

    A new version is then a new address, so no cache in between (the browser's, or a proxy such
    as Cloudflare set to cache everything) can hand out an old copy.
    """
    html = path.read_text(encoding="utf-8")
    html = re.sub(r'((?:src|href)="/static/[^"?]+)"', rf'\1?v={version}"', html)
    if preview_themes:  # show themes before their day (theme.js)
        html = html.replace("<html ", "<html data-preview-themes ", 1)
    return HTMLResponse(html, headers=NO_CACHE)
