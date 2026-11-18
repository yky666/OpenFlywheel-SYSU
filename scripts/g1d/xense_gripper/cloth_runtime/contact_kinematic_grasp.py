"""Contact-qualified kinematic cloth boundary; a documented no-slip approximation.

Never projects acquisition positions. In-contact constrained vertices are placed
at their measured pad-local offsets; all other particles stay in the solver.
"""

import json
import os

import numpy as np
from scipy.spatial import ConvexHull
import torch

from .access import _quat_apply, _quat_apply_inverse
from .convex_contact import convex_surface_distance


def largest_material_contact_patch(ids, rest, spacing):
    """Keep a connected, finite-area patch on the candidate's regular cloth grid."""
    from scipy.spatial import cKDTree

    ids = np.asarray(ids, dtype=np.int64)
    if len(ids) < 4:
        return np.empty(0, dtype=np.int64)
    coords = rest[ids, :2]
    neighbors = cKDTree(coords).query_ball_point(coords, spacing * 1.45)
    remaining = set(range(len(ids)))
    best = []
    while remaining:
        stack = [remaining.pop()]
        component = []
        while stack:
            j = stack.pop()
            component.append(j)
            for k in neighbors[j]:
                if k in remaining:
                    remaining.remove(k)
                    stack.append(k)
        if len(component) > len(best):
            best = component
    if len(best) < 4 or np.min(np.ptp(coords[best], axis=0)) < spacing * 0.5:
        return np.empty(0, dtype=np.int64)
    return ids[best]


def sample_contact_patches(contacts, rest_y, require_layers, retain_full=False):
    """Keep qualified legacy boundaries and restore full contact patches after layer loss."""
    if require_layers and retain_full:
        return contacts
    sampled = []
    for available in contacts:
        ids = available[:: max(1, len(available) // 12)][:12]
        if require_layers:
            ids = torch.unique(
                torch.cat(
                    [
                        ids,
                        available[torch.argmin(rest_y[available])][None],
                        available[torch.argmax(rest_y[available])][None],
                    ]
                )
            )
            for sign in [-1, 1]:
                eligible = available[rest_y[available] * sign > 0.001]
                if len(eligible) and not bool((rest_y[ids] * sign > 0.001).any()):
                    ids = torch.cat([ids, eligible[:1]])
        sampled.append(ids)
    if require_layers:
        retained = torch.unique(torch.cat(sampled))
        counts = [int((rest_y[retained] * sign > 0.008).sum()) for sign in [-1, 1]]
        if min(counts) < 4:
            return contacts
    return sampled


class ContactKinematicGrasp:
    def __init__(self, env, probe, dest):
        self.env = env
        self.access = env.grasp
        self.dest = dest
        self.ids = [[], []]
        self.pins = [None, None]
        self.cap_open = [None, None]
        self.cap_q = [None, None]
        self.armed = [True, True]
        self.allow_capture = True
        self.events = []
        self.tick = 0
        self.view = self.access.view(0)[0]
        assert self.view is not None
        self.capture_distance = 0.0011  # 1mm nominal particle rest radius + 0.1mm acquisition tolerance
        self.want_close = [False, False]
        self.last_attempt = [None, None]
        self.boundary_errors = []
        self.max_boundary_drift = 0.0
        self.max_retention_drift = 0.0
        from .scene_runtime import profile

        self.full_layer_patch_hands = set(profile().get("second_corner", {}).get("retain_full_layer_patches", []))
        if not self.full_layer_patch_hands.issubset({"left", "right"}):
            raise ValueError("Full layer contact patches require registered left/right hand names")
        from pathlib import Path

        rest = np.load(Path(self.access.view(0)[1].usd_path).parent / "mesh.npz")["points"]
        self.rest = rest
        self.grid_spacing = float(np.min(np.diff(np.unique(np.round(rest[:, 0], 6)))))
        self.rest_y = torch.tensor(rest[:, 1], device=self.access.hands[0]["key"].data.joint_pos.device)
        self.zero_mass = False
        self.anchor_weight = 1.0
        self.native_proxy = None
        if True:
            from .native_proxy_boundary import NativeProxyBoundary

            self.native_proxy = NativeProxyBoundary(self.access, dest)
        self.original_masses = self.view.get_masses().clone()
        self.index = torch.zeros(1, device=self.original_masses.device, dtype=torch.int32)
        hulls = json.loads((dest / "live_hulls.json").read_text())
        self.hulls = []
        for hand in self.access.hands:
            key = hand["key"]
            tips = []
            for i in hand["tips"]:
                name = key.body_names[i]
                entries = [h for h in hulls if h["body"] == name]
                if not entries:
                    raise RuntimeError("missing compound fingertip: " + name)
                parts = []
                for h in entries:
                    vertices = np.asarray(h["vertices"])
                    hull = ConvexHull(vertices)
                    device = key.data.joint_pos.device
                    parts.append(
                        dict(
                            vertices=torch.tensor(vertices, device=device, dtype=torch.float32),
                            equations=torch.tensor(h["equations"], device=device, dtype=torch.float32),
                            triangles=torch.tensor(vertices[hull.simplices], device=device, dtype=torch.float32),
                            facet_normals=torch.tensor(hull.equations[:, :3], device=device, dtype=torch.float32),
                        )
                    )
                tips.append(dict(index=i, parts=parts))
            self.hulls.append(tips)

    def held_nodes(self, env_idx):
        return self.ids

    def command(self, action, arms):
        for k, arm in enumerate(arms):
            requested = float(action[arm.grip_key][0])
            self.want_close[k] = requested < 0.30
            if self.pins[k] is not None and requested > self.cap_open[k] + 0.025:
                self.want_close[k] = False
            if self.pins[k] is not None and self.want_close[k]:
                action[arm.grip_key] = [self.cap_open[k]]
        return action

    def update(self):
        self.tick += 1
        if self.native_proxy and (any(pin is not None for pin in self.pins) or self.native_proxy.tick < 8):
            self.native_proxy.follow_all()
        if not any(p is not None for p in self.pins) and not any(self.want_close):
            return
        nodes = self.view.get_positions().reshape(-1, 3)
        for k, hand in enumerate(self.access.hands):
            data = hand["key"].data
            opening = float(self.access._openness(hand)[0])
            if self.pins[k] is not None:
                if self.want_close[k]:
                    hand["key"].set_joint_position_target(self.cap_q[k][None], joint_ids=hand["fingers"])
                if not self.want_close[k] and opening > self.cap_open[k] + 0.025:
                    self.events.append(
                        dict(event="release", tick=self.tick, hand=k, restored_particles=len(self.ids[k]))
                    )
                    if self.native_proxy:
                        self.native_proxy.release(k)
                    self.pins[k] = None
                    self.ids[k] = []
                    self.armed[k] = False
                    continue
            else:
                if opening > 0.3:
                    self.armed[k] = True
                if not self.allow_capture or not self.armed[k] or opening > 0.30 or not self.want_close[k]:
                    continue
                attempt = dict(
                    tick=self.tick,
                    opening=opening,
                    tip_components=[len(h["parts"]) for h in self.hulls[k]],
                    reason="roi",
                )
                self.last_attempt[k] = attempt
                pose = data.body_link_pose_w[0, hand["base"]]
                local = _quat_apply_inverse(pose[3:].expand(len(nodes), 4), nodes - pose[:3])
                tipdata, tip_vertices = [], []
                for entry in self.hulls[k]:
                    p = data.body_link_pose_w[0, entry["index"]]
                    v = torch.cat([part["vertices"] for part in entry["parts"]])
                    world = p[:3] + _quat_apply(p[3:].expand(len(v), 4), v)
                    v = _quat_apply_inverse(pose[3:].expand(len(v), 4), world - pose[:3])
                    tip_vertices.append(v)
                    tipdata.append((float(v[:, 1].mean()), float(v[:, 1].min()), float(v[:, 1].max()), entry, p))
                tipdata.sort(key=lambda x: x[0])
                low, high = tipdata
                require_layers = bool(getattr(self.env, "require_two_layers", False))
                max_gap = float(os.environ.get("GRASP_MAX_GAP", ".008" if require_layers else ".006"))
                # Broad phase only. Actual surface normals reject points beyond the fingertip.
                surface_vertices = torch.cat(tip_vertices)
                lower, upper = surface_vertices.min(dim=0).values, surface_vertices.max(dim=0).values
                footprint = (
                    (local[:, 0] >= lower[0] - self.capture_distance)
                    & (local[:, 0] <= upper[0] + self.capture_distance)
                    & (local[:, 2] >= lower[2] - self.capture_distance)
                    & (local[:, 2] <= upper[2] + self.capture_distance)
                )
                roi = torch.nonzero(footprint).flatten()
                attempt["roi_nodes"] = len(roi)
                if len(roi) < 4:
                    continue
                fields = []
                for sign, entry, p in [(1, low[3], low[4]), (-1, high[3], high[4])]:
                    body_local = _quat_apply_inverse(p[3:].expand(len(roi), 4), nodes[roi] - p[:3])
                    distances = []
                    normals = []
                    for part in entry["parts"]:
                        eq = part["equations"]
                        distance, index = (body_local @ eq[:, :3].T + eq[:, 3]).max(dim=1)
                        normal = eq[index, :3].clone()
                        potential = (distance >= 0) & (distance < self.capture_distance)
                        if bool(potential.any()):
                            exact, contact_normal = convex_surface_distance(
                                body_local[potential], part["triangles"], part["facet_normals"]
                            )
                            distance[potential] = exact
                            normal[potential] = contact_normal
                        distances.append(distance)
                        normals.append(normal)
                    distance, part_index = torch.stack(distances, dim=1).min(dim=1)
                    normal = torch.stack(normals, dim=1)[torch.arange(len(roi), device=nodes.device), part_index]
                    normal_world = _quat_apply(p[3:].expand(len(roi), 4), normal)
                    normal_hand = _quat_apply_inverse(pose[3:].expand(len(roi), 4), normal_world)
                    fields.append((sign, distance, normal_hand))
                # A node inside ANY piece of either fingertip is never a valid acquisition.
                clear = (fields[0][1] >= 0.0) & (fields[1][1] >= 0.0)
                contacts = []
                contact_dist = []
                face_y = []
                for sign, distance, normal_hand in fields:
                    hit = clear & (distance < self.capture_distance) & (normal_hand[:, 1] * sign > 0.85)
                    contacts.append(roi[hit])
                    contact_dist.append(distance[hit])
                    face_y.append(local[roi[hit], 1] - distance[hit] / normal_hand[hit, 1])
                attempt.update(pad_contact_counts=list(map(len, contacts)), reason="both_pad_contact")
                if min(map(len, contacts)) < 2:
                    continue
                gap = float(face_y[1].median() - face_y[0].median())
                attempt.update(gap_m=gap, max_gap_m=max_gap, reason="aperture")
                if not 0.0 < gap < max_gap:
                    continue
                neg, pos = contacts
                if len(neg) < 2 or len(pos) < 2:
                    continue
                candidate_ids = torch.unique(torch.cat(contacts))
                require_layers = bool(getattr(self.env, "require_two_layers", False))
                attempt.update(
                    independent_layer_counts=[
                        int((self.rest_y[candidate_ids] < -0.001).sum()),
                        int((self.rest_y[candidate_ids] > 0.001).sum()),
                    ],
                    reason="independent_layers",
                )
                rest_span = float(self.rest_y[candidate_ids].max() - self.rest_y[candidate_ids].min())
                attempt["layer_rest_y_separation_m"] = rest_span
                if require_layers and (
                    rest_span <= 0.008
                    or not (
                        bool((self.rest_y[candidate_ids] < -0.001).any())
                        and bool((self.rest_y[candidate_ids] > 0.001).any())
                    )
                ):
                    continue
                if require_layers:
                    patches = []
                    for sign in [-1, 1]:
                        subset = candidate_ids[self.rest_y[candidate_ids] * sign > 0.001].cpu().numpy()
                        patches.append(largest_material_contact_patch(subset, self.rest, self.grid_spacing))
                    attempt["connected_finite_area_layer_counts"] = list(map(len, patches))
                    attempt["reason"] = "finite_area_layer_contact"
                    if min(map(len, patches)) < 4:
                        continue
                    qualified = torch.as_tensor(np.concatenate(patches), device=nodes.device)
                    neg = neg[torch.isin(neg, qualified)]
                    pos = pos[torch.isin(pos, qualified)]
                    if min(len(neg), len(pos)) < 2:
                        continue
                groups = []
                used = []
                retain_full = ("left", "right")[k] in self.full_layer_patch_hands
                sampled = sample_contact_patches([neg, pos], self.rest_y, require_layers, retain_full=retain_full)
                for ids, entry, p in [(sampled[0], low[3], low[4]), (sampled[1], high[3], high[4])]:
                    if used:
                        ids = ids[~torch.isin(ids, torch.cat(used))]
                    if not len(ids):
                        continue
                    offset = _quat_apply_inverse(p[3:].expand(len(ids), 4), nodes[ids] - p[:3])
                    groups.append((ids, offset, entry["index"]))
                    used.append(ids)
                ids = torch.cat(used)
                independent_counts = [
                    int((self.rest_y[ids] < -0.008).sum()),
                    int((self.rest_y[ids] > 0.008).sum()),
                ]
                if require_layers and min(independent_counts) < 4:
                    attempt.update(retained_independent_layer_counts=independent_counts, reason="retained_layer_area")
                    continue
                self.ids[k] = ids.cpu().tolist()
                self.pins[k] = groups
                self.cap_open[k] = opening
                self.cap_q[k] = data.joint_pos[0, hand["fingers"]].clone()
                self.events.append(
                    dict(
                        pin_groups=[
                            dict(body=hand["key"].body_names[b], ids=i.cpu().tolist(), offsets=o.cpu().tolist())
                            for i, o, b in groups
                        ],
                        event="capture",
                        contact_patch_policy="full_qualified_patch"
                        if require_layers and retain_full
                        else "adaptive_qualified_boundary",
                        tick=self.tick,
                        hand=k,
                        opening=opening,
                        gap_m=gap,
                        both_pad_contact_counts=[len(neg), len(pos)],
                        ids=self.ids[k],
                        pad_local_coordinates=local[ids].cpu().tolist(),
                        acquisition_displacement_m=0.0,
                        capture_distance_limit_m=self.capture_distance,
                        contact_signed_distance_m=[
                            float(torch.cat(contact_dist).min()),
                            float(torch.cat(contact_dist).max()),
                        ],
                        material_layers=[int((self.rest_y[ids] < -0.001).sum()), int((self.rest_y[ids] > 0.001).sum())],
                        independent_layer_counts=independent_counts,
                        model=(
                            "contact-qualified native fixture no-slip constraint"
                            if self.native_proxy
                            else "contact-qualified infinite-mass no-slip boundary"
                            if self.zero_mass
                            else "contact-qualified projected boundary"
                        ),
                        mass_preserved=(not self.zero_mass and self.anchor_weight == 1),
                        anchor_weight_multiplier=self.anchor_weight,
                    )
                )
                attempt["reason"] = "captured"
                # Stop the closing motor at the actual contact aperture.
                hand["key"].set_joint_position_target(
                    data.joint_pos[0, hand["fingers"]][None].clone(), joint_ids=hand["fingers"]
                )
                if self.native_proxy:
                    self.native_proxy.capture(k, groups, self.rest)
                continue  # Acquisition records measured offsets; do not rewrite this frame's state.

    def check_retention(self, tolerance=0.003):
        nodes = self.view.get_positions().reshape(-1, 3)
        for hand, groups in zip(self.access.hands, self.pins):
            if groups is None:
                continue
            for ids, offset, body in groups:
                p = hand["key"].data.body_link_pose_w[0, body]
                expected = p[:3] + _quat_apply(p[3:].expand(len(ids), 4), offset)
                error = float(torch.linalg.norm(nodes[ids] - expected, dim=-1).max())
                self.max_retention_drift = max(self.max_retention_drift, error)
                if error > tolerance:
                    failure = dict(
                        tick=self.tick,
                        body=hand["key"].body_names[body],
                        max_drift_after_solver_m=error,
                        allowed_m=tolerance,
                    )
                    (self.dest / "grasp_retention_failure.json").write_text(json.dumps(failure, indent=2))
                    raise RuntimeError(f"Cloth left actual gripping pad: {error:.6f}m after solver")

    def save(self):
        if self.native_proxy:
            self.native_proxy.save()
        (self.dest / "boundary_drift.json").write_text(
            json.dumps(
                dict(
                    max_drift_before_projection_m=(None if self.native_proxy else self.max_boundary_drift),
                    max_drift_after_solver_m=self.max_retention_drift,
                    native_proxy=(self.native_proxy is not None),
                    zero_inverse_mass_boundary=self.zero_mass,
                    anchor_weight_multiplier=self.anchor_weight,
                    rows=self.boundary_errors,
                ),
                indent=2,
            )
        )
        (self.dest / "kinematic_events.json").write_text(json.dumps(self.events, indent=2))
        (self.dest / "acquisition_diagnostics.json").write_text(json.dumps(self.last_attempt, indent=2))
        np.save(self.dest / "final_masses.npy", self.view.get_masses().cpu().numpy())
