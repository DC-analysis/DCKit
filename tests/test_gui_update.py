import encodings.idna  # noqa: F401
import os
import socket

import pytest
from dckit import update


with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
    try:
        s.connect(("www.python.org", 80))
        NET_AVAILABLE = True
    except socket.gaierror:
        # no internet
        NET_AVAILABLE = False


@pytest.mark.xfail(os.getenv("APPVEYOR") in ["true", "True"],
                   reason="does not always run on Appveyor")
@pytest.mark.xfail(os.getenv("CI") == "true",
                   reason="does not always run on travisCI")
@pytest.mark.skipif(not NET_AVAILABLE, reason="No network connection!")
def test_update_basic():
    mdict = update.check_release(ghrepo="DC-analysis/DCKit",
                                 version="0.10.0")
    assert mdict["errors"] is None
    assert mdict["update available"]
    mdict = update.check_release(ghrepo="DC-analysis/DCKit",
                                 version="8472.0.0")
    assert mdict["errors"] is None
    assert not mdict["update available"]


def test_update_github_token_header(monkeypatch):
    """The GitHub token is sent as a bearer token"""
    headers = {}

    def urlopen(req, timeout):
        headers.update(req.header_items())
        raise OSError("no network access in this test")

    monkeypatch.setenv("GITHUB_TOKEN", "abc123")
    monkeypatch.setattr(update.urllib.request, "urlopen", urlopen)
    mdict = update.check_release(ghrepo="DC-analysis/DCKit",
                                 version="0.10.0")
    assert mdict["errors"] is not None
    assert headers["Authorization"] == "Bearer abc123"
