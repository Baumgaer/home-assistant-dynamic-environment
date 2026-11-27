"""Smoothing and circadian behavior tests (legacy parity, D-2026-08)."""

from datetime import datetime

from custom_components.dynamic_environment.engine.circadian import (
    circadian_for,
    tages_faktor,
)
from custom_components.dynamic_environment.engine.smoothing import (
    LuxSmoother,
    median,
)


def test_median():
    assert median([]) is None
    assert median([3, 1, 2]) == 2
    assert median([1, 2, 3, 4]) == 2.5


def test_lux_smoother_reacts_fast_to_darkness_and_storms():
    s = LuxSmoother(value=1000.0)
    dunkel = s.update(700.0)  # -30 %: moderate dimming 70/30
    assert dunkel is not None and 880 < dunkel < 920
    sturm = LuxSmoother(value=1000.0).update(300.0)  # -70 %: storm 30/70
    assert sturm is not None and 480 < sturm < 540


def test_lux_smoother_brightens_slowly_with_deadband():
    s = LuxSmoother(value=100.0)
    assert s.update(103.0) == 100.0  # 3 % noise -> discarded
    v1 = s.update(200.0)  # +100 % raw -> 5 % blend
    assert v1 is not None and 104 < v1 < 106
    v2 = s.update(200.0)  # keeps creeping toward the raw value
    assert v2 is not None and v1 < v2 < 111


def test_lux_smoother_first_and_empty_values():
    s = LuxSmoother()
    assert s.update(None) is None
    assert s.update(50.0) == 50.0


def _h(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, 27, hour, minute)


def test_circadian_curve_shape():
    nacht = circadian_for(_h(2))
    noon = circadian_for(_h(12))
    daemme = circadian_for(_h(9))
    assert nacht.color_temp_k == 1800 and nacht.brightness_pct == 60
    assert noon.color_temp_k == 6000 and noon.brightness_pct == 100
    assert 1800 < daemme.color_temp_k < 6000
    assert noon.ambient_brightness_pct == 50
    assert nacht.ambient_saturation == 70
    assert circadian_for(_h(15)).ambient_saturation == 30
    assert tages_faktor(22.0) == 0.0  # after 21:30
