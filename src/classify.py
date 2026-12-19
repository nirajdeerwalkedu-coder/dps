"""Turns a water reading into a percent and NORMAL / WARNING / DANGER."""

import db as config


class FloodClassifier:
    """
    Works out NORMAL / WARNING / DANGER from the water percent when the
    Arduino doesn't send a status itself. Same false-alarm protection as
    before: a new level must repeat a few readings in a row, and the water
    must drop clearly below a line before the level goes down.
    """

    def __init__(self):
        self.status = "NORMAL"
        self.candidate = "NORMAL"
        self.count = 0

    def update(self, percent):
        warning = config.FLOOD_WARNING_PERCENT
        danger = config.FLOOD_DANGER_PERCENT
        gap = config.FLOOD_HYSTERESIS_PERCENT

        target = "NORMAL"
        if percent >= danger:
            target = "DANGER"
        elif percent >= warning:
            target = "WARNING"

        # hysteresis
        if self.status == "DANGER" and target != "DANGER" and percent >= danger - gap:
            target = "DANGER"
        if self.status != "NORMAL" and target == "NORMAL" and percent >= warning - gap:
            target = "WARNING"

        if target == self.status:
            self.count = 0
            return self.status

        if target == self.candidate:
            self.count += 1
        else:
            self.candidate = target
            self.count = 1

        if self.count >= config.CONFIRM_READINGS:
            self.status = target
            self.count = 0
        return self.status


def raw_to_percent(raw):
    dry, full = config.WATER_RAW_DRY, config.WATER_RAW_FULL
    if full == dry:
        return 0
    percent = (raw - dry) * 100 / (full - dry)
    return int(round(max(0, min(100, percent))))
