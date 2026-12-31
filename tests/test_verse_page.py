"""The Verse page's atmosphere must hold still for visitors who ask for reduced motion."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "space/site/verse/index.html"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def run(reduced, weather):
    out = subprocess.run([NODE, str(ROOT / "tests/atmosphere_harness.js"), str(PAGE), str(reduced).lower(), weather],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.parametrize("weather", ["rain", "storm", "snow", "embers", "fog", "aurora", "clear"])
def test_reduced_motion_draws_a_still_atmosphere(weather):
    seen = run(True, weather)
    assert seen["particles"] == 0            # nothing falls or rises
    assert seen["drewEllipse"] is False      # no expanding ripple
    assert seen["ripples"] == 0              # and none queue up for later
    assert seen["framesIdentical"] is True   # fog, aurora and stars do not drift or twinkle


@pytest.mark.parametrize("weather", ["rain", "snow", "embers"])
def test_full_motion_still_animates(weather):
    seen = run(False, weather)
    assert seen["particles"] > 0 and seen["framesIdentical"] is False


def test_full_motion_still_shows_the_visitor_ripple():
    assert run(False, "clear")["drewEllipse"] is True
