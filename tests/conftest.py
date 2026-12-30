"""Makes each slow video once for the whole run, and gives every test a copy."""
import shutil

import pytest

from merqa import repair, verify

REAL = verify.self_test


@pytest.fixture(scope="session")
def self_test_video(tmp_path_factory):
    folder = tmp_path_factory.mktemp("made-once") / "self-test"
    REAL(folder)
    return folder


@pytest.fixture(autouse=True)
def made_once(request, monkeypatch):
    copy = lambda folder: shutil.copytree(request.getfixturevalue("self_test_video"), folder)
    for m in (verify, repair):
        monkeypatch.setattr(m, "self_test", copy)
