"""Fail-closed phase gates based on native contact and measured object motion."""

from collections import deque

import numpy as np


class GraspFailure(RuntimeError):
    pass


class GraspGate:
    def __init__(
        self,
        hold_frames=15,
        min_lift=0.05,
        max_slip=0.01,
        max_upright_deg=15,
        required_digits=None,
        allowed_digits=None,
        held_contact_field="fingers",
        allow_finger_load_transfer=False,
    ):
        self.hold_frames, self.min_lift, self.max_slip = hold_frames, min_lift, max_slip
        self.max_upright_deg = max_upright_deg
        if held_contact_field not in ("fingers", "contact_fingers"):
            raise ValueError("Native loaded or persistent contact evidence required")
        self.held_contact_field = held_contact_field
        self.allow_finger_load_transfer = allow_finger_load_transfer
        if allow_finger_load_transfer and held_contact_field != "contact_fingers":
            raise ValueError("Load transfer requires native persistent contact evidence")
        self.required_digits = {label: set(digits) for label, digits in (required_digits or {}).items()}
        for digits in self.required_digits.values():
            if "thumb" not in digits or len(digits) < 2 or not digits <= {"thumb", "index", "middle", "ring", "little"}:
                raise ValueError("A thumb and registered opposing fingers are required")
        if allowed_digits is not None:
            for label, digits in self.required_digits.items():
                if not digits <= set(allowed_digits.get(label, [])):
                    raise ValueError("Required grasp digits must belong to intended contact groups")
        self.history = {}
        self.reference = {}
        self.acquired = set()
        self.lifted = set()
        self.last_step = {}

    @staticmethod
    def contact_ok(row):
        return not row.get("sensor_error") and "thumb" in row["fingers"] and len(row["fingers"]) >= 2

    def held_contact_ok(self, label, row):
        required = self.required_digits.get(label, set())
        contact = dict(row, fingers=row.get(self.held_contact_field, []))
        valid = self.contact_ok(contact) and required <= set(contact["fingers"])
        if self.allow_finger_load_transfer:
            loaded = set(row["fingers"])
            valid &= "thumb" in loaded and bool((required - {"thumb"}) & loaded)
        return valid

    def sample(self, label, step, row, stage):
        key = (label, stage)
        if self.last_step.get(key) == step:
            return len(self.history.get(key, [])) >= self.hold_frames
        self.last_step[key] = step
        valid = (
            self.contact_ok(row)
            and self.required_digits.get(label, set()) <= set(row["fingers"])
            and (self.max_upright_deg is None or row["upright_deg"] <= self.max_upright_deg)
        )
        if stage == "lift":
            if self.allow_finger_load_transfer:
                valid = self.held_contact_ok(label, row) and (
                    self.max_upright_deg is None or row["upright_deg"] <= self.max_upright_deg
                )
            valid &= label in self.acquired and row["height"] >= self.min_lift
        history = self.history.setdefault(key, deque(maxlen=self.hold_frames))
        if not valid:
            history.clear()
            return False
        relative = np.asarray(row["relative"], dtype=float)
        if not np.isfinite(relative).all():
            raise GraspFailure("nonfinite_measured_grasp_" + label)
        if history and np.linalg.norm(relative - history[0]) > self.max_slip:
            history.clear()
        history.append(relative.copy())
        if len(history) < self.hold_frames:
            return False
        self.reference[label] = np.mean(history, axis=0)
        (self.acquired if stage == "grip" else self.lifted).add(label)
        return True

    def require_present(self, label, row):
        # Before acquisition, never chase an object that has left the table.
        if not np.isfinite(row["height"]) or row["height"] < -0.02:
            raise GraspFailure("cup_fallen_or_nonfinite_" + label)
        if label not in self.acquired and row["upright_deg"] > 30:
            raise GraspFailure("unheld_cup_tipped_" + label)

    def require_held(self, label, row, airborne=False):
        if self.held_contact_field == "contact_fingers" and label not in self.acquired:
            raise GraspFailure("native_loaded_grasp_not_confirmed_" + label)
        # Acquisition still requires consecutive positive native impulses.
        # A persistent native contact can be unloaded while bodies are at rest.
        if not self.held_contact_ok(label, row):
            raise GraspFailure("native_finger_contact_lost_" + label)
        if np.linalg.norm(np.asarray(row["relative"]) - self.reference[label]) > self.max_slip:
            raise GraspFailure("measured_cup_slip_" + label)
        if airborne and row["height"] < self.min_lift:
            raise GraspFailure("measured_lift_lost_" + label)

    def require_pour(self, rows):
        if self.lifted != {"source_cup", "target_cup"}:
            raise GraspFailure("both_cups_not_verified_airborne")
        for label in self.lifted:
            self.require_held(label, rows[label], airborne=True)
