"""Bounded tracking-bias estimate and per-digit native-contact closure latch."""

import numpy as np


def tracking_bias(previous, commanded, measured):
    # Estimate the position-servo load error, never change the actuator itself.
    residual = np.asarray(commanded) - np.asarray(measured)
    if not np.isfinite(residual).all():
        raise ValueError("Nonfinite native joint tracking error")
    return np.clip(0.8 * np.asarray(previous) + 0.2 * residual, -0.22, 0.22)


def digit_indices(names):
    result = {}
    for digit in ["thumb", "index", "middle", "ring", "little"]:
        aliases = [digit] if digit != "little" else ["little", "pinky"]
        result[digit] = [i for i, name in enumerate(names) if any(alias in name.lower() for alias in aliases)]
    if set(sum(result.values(), [])) != set(range(len(names))):
        raise ValueError("Every native hand joint must map to one physical digit")
    return result


class ContactClosure:
    def __init__(self, names, preload_rad=0.0):
        if not np.isfinite(preload_rad) or not 0 <= preload_rad <= 0.08:
            raise ValueError("Bounded closure preload required")
        self.preload_rad = float(preload_rad)
        self.indices = digit_indices(names)
        self.counts = {digit: 0 for digit in self.indices}
        self.latched = {}

    def update(self, requested, previous, fingers, sensor_error=None):
        if sensor_error:
            raise RuntimeError("Native contact sensor unavailable during closure")
        target = np.asarray(requested, float).copy()
        for digit, indices in self.indices.items():
            self.counts[digit] = self.counts[digit] + 1 if digit in fingers else 0
            if self.counts[digit] >= 2 and digit not in self.latched:
                self.latched[digit] = np.asarray(previous)[indices].copy()
            if digit in self.latched:
                target[indices] = self.latched[digit] + np.clip(
                    target[indices] - self.latched[digit], -self.preload_rad, self.preload_rad
                )
        return target
