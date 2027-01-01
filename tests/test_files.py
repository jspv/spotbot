"""A failed or interrupted save must never cost us a good config file."""
import os

import pytest

from spotbot.files import save_yaml


def test_save_keeps_the_previous_version(tmp_path):
    path = tmp_path / "x.yml"
    path.write_text("a: 1\n")
    save_yaml(path, {"a": 2})
    assert path.read_text() == "a: 2\n"
    assert (tmp_path / "x.yml.bak").read_text() == "a: 1\n"


def test_first_save_needs_no_previous_version(tmp_path):
    save_yaml(tmp_path / "x.yml", {"a": 1})
    assert [p.name for p in tmp_path.iterdir()] == ["x.yml"]


def test_failed_save_leaves_the_file_alone(tmp_path, monkeypatch):
    path = tmp_path / "x.yml"
    path.write_text("a: 1\n")

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        save_yaml(path, {"a": 2})
    assert path.read_text() == "a: 1\n"
    assert not list(tmp_path.glob("*.tmp"))
