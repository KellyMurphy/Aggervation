"""Keep browsers on the current version of the page.

Without this, a browser may keep using an old copy of the page's scripts for a while, and a tab left open
keeps its old code even after the server restarts. So pages and files are sent with
"Cache-Control: no-cache" (the browser checks for a newer copy each time; unchanged files
still come from its cache), and every update carries a version the page compares with its own.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import re

from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

NO_CACHE = {"Cache-Control": "no-cache"}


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
    """Static files the browser re-checks on every load."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.update(NO_CACHE)
        return response


def fresh_file(path: Path) -> FileResponse:
    return FileResponse(path, headers=NO_CACHE)


def versioned_page(path: Path, version: str) -> HTMLResponse:
    """The page with its own files linked as /static/js/main.js?v=<version> and so on.

    A new version is then a new address, so no cache in between (the browser's, or a proxy such
    as Cloudflare set to cache everything) can hand out an old copy.
    """
    html = path.read_text(encoding="utf-8")
    html = re.sub(r'((?:src|href)="/static/[^"?]+)"', rf'\1?v={version}"', html)
    return HTMLResponse(html, headers=NO_CACHE)
