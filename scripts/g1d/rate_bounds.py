"""One-control velocity intervals with room to brake before joint boundaries."""

import numpy as np


def braking_speed(distance, velocity=0.6, acceleration=1.8, hz=30):
    """Exact discrete stopping sum, including the next position-target step."""
    distance = np.asarray(distance, dtype=float)
    if not np.isfinite(distance).all() or velocity <= 0 or acceleration <= 0 or hz <= 0:
        raise ValueError("Invalid stopping-distance inputs")
    low, high = np.zeros_like(distance), np.full_like(distance, velocity)
    dv = acceleration / hz
    for _ in range(40):
        candidate = (low + high) / 2
        count = np.ceil(candidate / dv)
        stopping = (count * candidate - dv * count * (count - 1) / 2) / hz
        safe = stopping <= np.maximum(distance, 0)
        low, high = np.where(safe, candidate, low), np.where(safe, high, candidate)
    return low


def interval(position, previous_velocity, limits, velocity=0.6, acceleration=2.0, hz=30):
    position, previous_velocity, limits = map(
        lambda value: np.asarray(value, dtype=float), (position, previous_velocity, limits)
    )
    if limits.shape != position.shape + (2,) or previous_velocity.shape != position.shape:
        raise ValueError("Inconsistent native joint interval shapes")
    if not np.isfinite(np.r_[position.ravel(), previous_velocity.ravel(), limits.ravel()]).all():
        raise ValueError("Nonfinite native joint interval")
    if np.any(limits[..., 0] >= limits[..., 1]):
        raise ValueError("Empty native joint limits")
    # Keep braking headroom inside the existing planned acceleration bound.
    negative = braking_speed(position - limits[..., 0], velocity, 0.9 * acceleration, hz)
    positive = braking_speed(limits[..., 1] - position, velocity, 0.9 * acceleration, hz)
    lo = np.maximum(-negative, previous_velocity - acceleration / hz)
    hi = np.minimum(positive, previous_velocity + acceleration / hz)
    lower = np.maximum(limits[..., 0], position + lo / hz)
    upper = np.minimum(limits[..., 1], position + hi / hz)
    return lower, upper


def margin_entry(position, limits, margin=0.05, guard_margin=0.025, samples=30):
    """Slew an existing reset into the stricter command margin, without a jump."""
    position, limits = np.asarray(position, float), np.asarray(limits, float)
    if limits.shape != position.shape + (2,) or samples < 3:
        raise ValueError("Invalid margin-entry shape or duration")
    if not np.isfinite(np.r_[position, limits.ravel()]).all():
        raise ValueError("Nonfinite margin entry")
    if np.any(position < limits[:, 0] + guard_margin) or np.any(position > limits[:, 1] - guard_margin):
        raise ValueError("Reset outside the existing guarded joint margin")
    if margin < guard_margin or np.any(limits[:, 0] + margin >= limits[:, 1] - margin):
        raise ValueError("Invalid command joint margin")
    goal = np.clip(position, limits[:, 0] + margin, limits[:, 1] - margin)
    u = np.linspace(0, 1, samples)
    blend = u**3 * (10 + u * (-15 + 6 * u))
    path = position + blend[:, None] * (goal - position)
    velocity = np.diff(np.vstack([position, path, goal]), axis=0) * 30
    acceleration = np.diff(np.vstack([np.zeros_like(position), velocity]), axis=0) * 30
    if np.abs(velocity).max() > 0.6 or np.abs(acceleration).max() > 2.0:
        raise ValueError("Margin entry exceeds existing planned motion bounds")
    return path


def float32_interior(limits):
    """Representable planning bounds strictly inside the unchanged guard bounds."""
    limits = np.asarray(limits, dtype=float)
    if limits.ndim != 2 or limits.shape[1] != 2 or not np.isfinite(limits).all():
        raise ValueError("Invalid float32 planning bounds")
    lower = limits[:, 0].astype(np.float32)
    upper = limits[:, 1].astype(np.float32)
    lower = np.where(lower.astype(float) < limits[:, 0], np.nextafter(lower, np.float32(np.inf)), lower)
    upper = np.where(upper.astype(float) > limits[:, 1], np.nextafter(upper, np.float32(-np.inf)), upper)
    lower = np.nextafter(lower, np.float32(np.inf)).astype(float)
    upper = np.nextafter(upper, np.float32(-np.inf)).astype(float)
    if np.any(lower >= upper):
        raise ValueError("No representable float32 interior")
    return np.column_stack((lower, upper))
