"""Offline mouse sensitivity calculations; no game or provider access.

Published Y5S3 FOV baseline, not an assertion of measured Siege X behavior.
"""
from dataclasses import dataclass
import math

DEFAULT_MULT = 0.02
YAW = 0.005729577951308232  # community-measured degrees/count per slider step
OPTICS = {"1.0x": 0.90, "2.5x": 0.42}
ASPECTS = {"4:3": 4/3, "16:9": 16/9, "16:10": 16/10, "5:4": 5/4, "21:9": 21/9}


def positive(value, name):
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and positive.")
    return value


def cm360(dpi, sens, mouse_multiplier=DEFAULT_MULT):
    return 914.4 / (positive(dpi, "DPI") * positive(sens, "Sensitivity")
                    * YAW * positive(mouse_multiplier, "Mouse multiplier") / DEFAULT_MULT)


def convert_hipfire(dpi, sens, new_dpi, mouse_multiplier=DEFAULT_MULT, new_multiplier=DEFAULT_MULT):
    return (positive(dpi, "DPI") * positive(sens, "Sensitivity") *
            positive(mouse_multiplier, "Mouse multiplier") /
            (positive(new_dpi, "New DPI") * positive(new_multiplier, "New multiplier")))


def horizontal_fov(vfov, aspect):
    vfov = float(vfov)
    if not math.isfinite(vfov) or not 0 < vfov < 180:
        raise ValueError("Vertical FOV must be between 0 and 180 degrees.")
    return math.degrees(2 * math.atan(math.tan(math.radians(vfov/2)) * positive(aspect, "Aspect ratio")))


def monitor_ratio(hip_vfov, ads_vfov, aspect, distance):
    """Relative angular movement needed to hit a fraction of screen half-width."""
    if not 0 <= distance <= 1:
        raise ValueError("Monitor match must be 0–100%.")
    hip = math.tan(math.radians(horizontal_fov(hip_vfov, aspect)/2))
    ads = math.tan(math.radians(horizontal_fov(ads_vfov, aspect)/2))
    if distance == 0:
        return ads / hip
    return math.atan(distance * ads) / math.atan(distance * hip)


def measured_gain(hip_cm, ads_cm, reference_ads, ads_multiplier=DEFAULT_MULT):
    """Infer angular gain at ADS slider x multiplier = 1 from manual measurements."""
    return positive(hip_cm, "Hipfire cm") / (
        positive(ads_cm, "ADS cm") * positive(reference_ads, "Reference ADS") *
        positive(ads_multiplier, "ADS multiplier"))


@dataclass(frozen=True)
class OpticResult:
    scope: str
    ads_fov: float
    visual: float
    edge: float
    angular: float
    visual_cm: float


def calculate(dpi, horizontal, vertical, vfov, aspect, mouse_multiplier=DEFAULT_MULT,
              ads_multiplier=DEFAULT_MULT, calibrated_gains=None):
    if not 60 <= float(vfov) <= 90:
        raise ValueError("Siege vertical FOV must be 60–90.")
    if aspect not in ASPECTS:
        raise ValueError("Choose 4:3, 16:9, 16:10, 5:4 or 21:9.")
    if not (1 <= float(horizontal) <= 100 and 1 <= float(vertical) <= 100):
        raise ValueError("Hipfire sliders must be between 1 and 100.")
    vfov = float(vfov)
    mult = positive(ads_multiplier, "ADS multiplier")
    hip = cm360(dpi, horizontal, mouse_multiplier)
    pitch = cm360(dpi, vertical, mouse_multiplier)
    results = []
    for scope, fov_factor in OPTICS.items():
        ads_fov = vfov * fov_factor
        neutral_gain = monitor_ratio(vfov, ads_fov, ASPECTS[aspect], 0)
        gain = positive((calibrated_gains or {}).get(scope, neutral_gain), "Calibrated gain")
        visual = neutral_gain / (gain * mult)
        edge = monitor_ratio(vfov, ads_fov, ASPECTS[aspect], 1) / (gain * mult)
        angular = 1 / (gain * mult)
        results.append(OpticResult(scope, ads_fov, visual, edge, angular, hip / neutral_gain))
    return hip, pitch, horizontal_fov(vfov, ASPECTS[aspect]), results


def slider(value):
    """Show theoretical decimal and nearest integer; never silently clamp."""
    return f"{value:.2f} (nearest {math.floor(value + 0.5)})"
