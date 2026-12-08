"""Smoothing and circadian behavior tests (legacy parity, D-2026-08)."""

from datetime import datetime

from custom_components.dynamic_environment.engine.circadian import (
    circadian_for,
    day_factor,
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
    dark = s.update(700.0)  # -30 %: moderate dimming 70/30
    assert dark is not None and 880 < dark < 920
    storm = LuxSmoother(value=1000.0).update(300.0)  # -70 %: storm 30/70
    assert storm is not None and 480 < storm < 540


def test_lux_smoother_brightens_slowly_with_deadband():
    s = LuxSmoother(value=100.0)
    assert s.update(103.0) == 100.0  # 3 % noise -> discarded
    v1 = s.update(200.0)  # +100 % raw -> 5 % glare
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
    night_lights = circadian_for(_h(2))
    noon = circadian_for(_h(12))
    reading = circadian_for(_h(9))
    assert night_lights.color_temp_k == 1800 and night_lights.brightness_pct == 60
    assert noon.color_temp_k == 6000 and noon.brightness_pct == 100
    assert 1800 < reading.color_temp_k < 6000
    assert noon.ambient_brightness_pct == 50
    assert night_lights.ambient_saturation == 70
    assert circadian_for(_h(15)).ambient_saturation == 30
    assert day_factor(22.0) == 0.0  # after 21:30


def test_circadian_legacy_table():
    """Pin the values against the legacy scripts.yaml formulas.

    Legacy (scripts.yaml, verbatim): min_k 1800 / max_k 6000, min_b 60 /
    max_b 100; ramp (t-6)/6 for 06:00-12:00; descent 1-(t-12)/10 until the
    21:30 hard cutoff; ambient sat 70 → 70-((t-7)/5*40) → 30 → +((t-18)/4*40)
    → 70. Two intentional deviations (D-2026-08 addendum): the descent
    reaches 0 exactly at 21:30 (legacy left a 5 % step at the cutoff) and
    the morning saturation is clamped to 70 (legacy overshot to 78 at 06:00).
    """
    from pytest import approx

    night_lights = circadian_for(_h(0))
    assert (night_lights.brightness_pct, night_lights.color_temp_k) == approx(
        (60, 1800)
    )
    assert (
        night_lights.ambient_brightness_pct,
        night_lights.ambient_saturation,
    ) == approx((5, 70))

    morning = circadian_for(_h(9))
    assert (morning.brightness_pct, morning.color_temp_k) == approx((80, 3900))
    assert morning.ambient_saturation == approx(54)  # legacy: 70-16

    mittag = circadian_for(_h(12))
    assert (mittag.brightness_pct, mittag.color_temp_k) == approx((100, 6000))

    abend = circadian_for(_h(18))
    assert abend.color_temp_k == approx(1800 + 4200 * (1 - 6 / 9.5))  # ≈ 3493 K
    assert abend.ambient_saturation == 30  # legacy: 30

    pre_bedtime = circadian_for(_h(21, 30))
    assert (pre_bedtime.color_temp_k, pre_bedtime.ambient_saturation) == approx(
        (1800, 70)
    )
