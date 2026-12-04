from app.version import __version__
from app.whats_new import WHATS_NEW


def test_current_version_has_an_entry():
    assert __version__ in WHATS_NEW


def test_entries_are_bullet_lines():
    for text in WHATS_NEW.values():
        assert all(line.startswith("- ") for line in text.split("\n"))
