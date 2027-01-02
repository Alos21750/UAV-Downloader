"""Shared editable bandwidth control; invalid input never disables a cap."""
import math

from uav_downloader.core import config
from uav_downloader.ui.settings_view import NativeBandwidthControl
from uav_downloader.ui.theme import BG_CARD


def parse_bandwidth(value):
    try:
        number = float(str(value).strip())
    except (ValueError, TypeError):
        raise ValueError('Enter a finite download limit') from None
    if not math.isfinite(number) or not 0 <= number <= config.MAX_SPEED_LIMIT_MBPS:
        raise ValueError('Download limit is out of range')
    if 0 < number < 0.01:
        raise ValueError('Minimum nonzero limit is 0.01 MB/s')
    return number


class BandwidthControl(NativeBandwidthControl):
    """Native-Tk bandwidth editor used by both desktop apps."""

    def __init__(self, master, *, value, command, bg_token=BG_CARD):
        super().__init__(master, value=value, command=command, bg_token=bg_token)


def commit_bandwidth_controls(app):
    for name in ('_bandwidth_control', '_toolbar_bandwidth'):
        control = getattr(app, name, None)
        if control is not None:
            control.commit()
