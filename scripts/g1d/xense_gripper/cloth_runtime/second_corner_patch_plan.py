"""Corner-specific two-layer patches on the moving outer edge."""

import numpy as np

from .stack_grasp import choose_stack_patch


def select_pair(rest, now, faces, near, far, required_span, corner_x, far_corner_x=None):
    far_corner_x = corner_x if far_corner_x is None else far_corner_x
    attempts = []
    for outward in [0.0, 0.0025, 0.005, 0.008]:
        try:
            right, rr = choose_stack_patch(
                rest,
                now,
                faces,
                np.asarray(far) + [0.0, outward],
                rest_x_target=far_corner_x,
                min_normal_z=0.6,
                min_layer_rest_y=0.010,
            )
            left, lr = choose_stack_patch(
                rest,
                now,
                faces,
                near,
                max_y=right[1] - required_span,
                rest_x_target=corner_x,
                min_normal_z=0.6,
                min_layer_rest_y=0.010,
            )
            if right[1] - left[1] < required_span - 1e-9:
                raise RuntimeError("Corner pair span below full-stroke clearance")
            return left, right, lr, rr, attempts
        except RuntimeError as error:
            attempts.append(dict(far_offset_m=outward, reason=str(error)))
    raise RuntimeError("No opposed outer-corner patch pair " + str(attempts))
