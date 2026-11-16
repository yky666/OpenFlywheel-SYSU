"""Geometry/contact acceptance for the new rack mode, separate from original-pose return."""

import numpy as np

from scripts.objects.file_rack_geometry import placement_metrics


class RackPlacementJudge:
    """30 Hz controls. Contacts and robot safety must come from native telemetry.

    This judge does not itself assert that a rollout or a native physics test ran.
    """

    def __init__(self, slot=1):
        self.slot = slot
        self.lift_frames = 0
        self.lifted = False
        self.stable_frames = 0
        self.failed = False

    def update(
        self,
        *,
        corners_in_rack,
        bottom_lift_m,
        grasp_contact,
        rack_support_contact,
        hand_released,
        hand_clearance_m,
        linear_speed_m_s,
        angular_speed_rad_s,
        folder_upright_deg,
        rack_tilt_deg,
        robot_safe,
    ):
        values = [
            bottom_lift_m,
            hand_clearance_m,
            linear_speed_m_s,
            angular_speed_rad_s,
            folder_upright_deg,
            rack_tilt_deg,
        ]
        if not np.isfinite(values).all():
            self.failed = True
            self.stable_frames = 0
            return False
        geometry = placement_metrics(corners_in_rack, self.slot)
        self.failed = self.failed or not robot_safe or rack_tilt_deg > 5
        self.lift_frames = self.lift_frames + 1 if grasp_contact and bottom_lift_m >= 0.03 else 0
        self.lifted = self.lifted or self.lift_frames >= 15
        stable = (
            self.lifted
            and geometry["inside_slot"]
            and geometry["on_floor"]
            and rack_support_contact
            and hand_released
            and hand_clearance_m >= 0.03
            and 0 <= linear_speed_m_s < 0.02
            and 0 <= angular_speed_rad_s < 0.15
            and 0 <= folder_upright_deg <= 5
            and not self.failed
        )
        self.stable_frames = self.stable_frames + 1 if stable else 0
        return self.stable_frames >= 30
