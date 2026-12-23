"""Runs the Node tests for functions/api/activate.js. Skipped when Node is not installed."""

import shutil
import subprocess
from pathlib import Path

import pytest

from core.firstrun import classify_activation

NODE = shutil.which("node")
ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(NODE is None, reason="Node is not installed")
def test_the_node_suite_passes():
    result = subprocess.run(
        [NODE, "--test", "tests/activate.test.mjs"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_cancelled_message_is_not_counted_as_another_problem():
    message = "This key has been cancelled. Please contact hello@voxscribe.dev."
    assert classify_activation(False, message) == "other"
