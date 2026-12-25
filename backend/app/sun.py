"""Sunrise and sunset, by the equations of the NOAA solar calculator.

Good to about a minute between the polar circles, which is what a blind needs.
https://gml.noaa.gov/grad/solcalc/calcdetails.html
"""

from datetime import UTC, date, datetime, timedelta
from math import acos, asin, cos, degrees, radians, sin, tan

# The upper edge of the sun at the horizon, with the usual bending of light in the air.
ZENITH = radians(90.833)
J2000 = datetime(2000, 1, 1, 12, tzinfo=UTC)


def _position(moment: datetime) -> tuple[float, float]:
    """Declination in radians, and by how many minutes a sundial is ahead of a clock."""
    century = (moment - J2000) / timedelta(days=36525)
    longitude = radians((280.46646 + century * (36000.76983 + century * 0.0003032)) % 360)
    anomaly = radians(357.52911 + century * (35999.05029 - 0.0001537 * century))
    eccentricity = 0.016708634 - century * (0.000042037 + 0.0000001267 * century)
    center = (
        sin(anomaly) * (1.914602 - century * (0.004817 + 0.000014 * century))
        + sin(2 * anomaly) * (0.019993 - 0.000101 * century)
        + sin(3 * anomaly) * 0.000289
    )
    node = radians(125.04 - 1934.136 * century)
    apparent = longitude + radians(center - 0.00569 - 0.00478 * sin(node))
    tilt = radians(23.4392911 - 0.0130042 * century + 0.00256 * cos(node))
    declination = asin(sin(tilt) * sin(apparent))
    y = tan(tilt / 2) ** 2
    equation = 4 * degrees(
        y * sin(2 * longitude)
        - 2 * eccentricity * sin(anomaly)
        + 4 * eccentricity * y * sin(anomaly) * cos(2 * longitude)
        - 0.5 * y * y * sin(4 * longitude)
        - 1.25 * eccentricity * eccentricity * sin(2 * anomaly)
    )
    return declination, equation


def sun_event(day: date, latitude: float, longitude: float, rising: bool) -> datetime | None:
    """On this day at that place, to the minute. None if the sun stays up or down."""
    noon = datetime(day.year, day.month, day.day, 12, tzinfo=UTC) - timedelta(minutes=4 * longitude)
    moment, wide = noon, radians(latitude)
    for _ in range(3):  # the sun moves on between noon and the event
        declination, equation = _position(moment)
        angle = cos(ZENITH) / (cos(wide) * cos(declination)) - tan(wide) * tan(declination)
        if not -1 <= angle <= 1:
            return None
        minutes = 4 * degrees(acos(angle))
        moment = noon + timedelta(minutes=(-minutes if rising else minutes) - equation)
    return (moment + timedelta(seconds=30)).replace(second=0, microsecond=0)
