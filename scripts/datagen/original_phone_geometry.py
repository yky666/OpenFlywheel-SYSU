"""Asset-bound geometry for the registered phone and plastic box, independent of scenes."""

import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent
PHONE_ID = "Rigid/iphone_17_pro_max/00000"
BOX_ID = "Rigid/plastic_box/00003"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rotation(wxyz):
    q = np.asarray(wxyz, dtype=float)
    if q.shape != (4,) or not np.isfinite(q).all() or abs(np.linalg.norm(q) - 1) > 1e-3:
        raise ValueError("Invalid recorded wxyz quaternion")
    return Rotation.from_quat(q[[1, 2, 3, 0]])


def profiles():
    phone = json.loads((HERE / "original_phone_geometry_profile.json").read_text())
    box = json.loads((HERE / "original_phone_box_profile.json").read_text())
    return phone, box


def validate_assets(phone_path, box_path):
    phone, box = profiles()
    if sha256(phone_path) != phone["source_object_sha256"]:
        raise ValueError("Registered phone USD differs from measured geometry")
    if sha256(box_path) != box["object_sha256"]:
        raise ValueError("Registered plastic-box USD differs from measured cavity")
    return dict(phone=sha256(phone_path), box=sha256(box_path))


def cloud(points, pose):
    pose = np.asarray(pose, dtype=float)
    if pose.shape != (7,) or not np.isfinite(pose).all():
        raise ValueError("Invalid recorded rigid pose")
    return rotation(pose[3:]).apply(points) + pose[:3]


def geometry_metrics(phone_pose, box_pose, phone=None, box=None):
    if phone is None or box is None:
        phone, box = profiles()
    points = np.asarray(phone["points_local"], dtype=float)
    world = cloud(points, phone_pose)
    local = rotation(np.asarray(box_pose)[3:]).inv().apply(world - np.asarray(box_pose)[:3])
    halfplanes = np.asarray(box["floor_halfplanes"], dtype=float)
    distances = local[:, :2] @ halfplanes[:, :2].T + halfplanes[:, 2]
    xy_margin = float(-distances.max())
    bottom = float(local[:, 2].min())
    top = float(local[:, 2].max())
    centre = rotation(np.asarray(box_pose)[3:]).inv().apply(np.asarray(phone_pose)[:3] - np.asarray(box_pose)[:3])
    box_tilt = float(np.degrees(np.arccos(np.clip(rotation(np.asarray(box_pose)[3:]).as_matrix()[2, 2], -1, 1))))
    flat = rotation(np.asarray(phone_pose)[3:]).apply(phone["flat_axis_local"])
    phone_tilt = float(np.degrees(np.arccos(np.clip(abs(flat[2]), -1, 1))))
    floor_gap = bottom - float(box["floor_top_m"])
    return dict(
        inside=bool(
            xy_margin >= box["xy_margin_m"]
            and floor_gap >= -box["floor_contact_tolerance_m"]
            and top <= box["rim_top_m"]
        ),
        centre_xy_error_m=float(np.linalg.norm(centre[:2])),
        cavity_xy_margin_m=xy_margin,
        floor_gap_m=floor_gap,
        phone_bottom_world_m=float(world[:, 2].min()),
        phone_tilt_degrees=phone_tilt,
        box_tilt_degrees=box_tilt,
    )


def resting_support(points, max_tilt_deg=5.0, center_of_mass=(0.0, 0.0, 0.0)):
    """Find a back-side support facet with COM projection inside its triangle.

    This is an offline placement-orientation proposal, never native success.
    Points and the measured COM use the native rigid-body frame. The caller
    supplies actual collision vertices; no mesh, mass or contact changes.
    """
    from scipy.spatial import ConvexHull

    points = np.asarray(points, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3 or len(points) < 4 or not np.isfinite(points).all():
        raise ValueError("Invalid phone support geometry")
    com = np.asarray(center_of_mass, dtype=float).reshape(3)
    if not np.isfinite(com).all():
        raise ValueError("Nonfinite native center of mass")
    hull = ConvexHull(points)
    candidates = []
    for face, equation in zip(hull.simplices, hull.equations):
        normal = equation[:3]
        tilt = float(np.degrees(np.arccos(np.clip(-normal[2], -1, 1))))
        if tilt > max_tilt_deg:
            continue
        triangle = points[face]
        projected = com - (float(normal @ com) + equation[3]) * normal
        uv = np.linalg.lstsq(
            np.column_stack((triangle[1] - triangle[0], triangle[2] - triangle[0])), projected - triangle[0], rcond=None
        )[0]
        barycentric = np.r_[1 - uv.sum(), uv]
        if barycentric.min() < -1e-7:
            continue
        align, _ = Rotation.align_vectors(np.array([[0.0, 0.0, -1.0]]), normal[None])
        candidates.append((float(barycentric.min()), -tilt, align, face.tolist()))
    if not candidates:
        raise ValueError("No statically supported back-side facet within the allowed tilt")
    margin, negative_tilt, align, face = max(candidates, key=lambda row: (row[0], row[1]))
    return align, dict(
        scope="geometric placement proposal only",
        tilt_deg=-negative_tilt,
        support_face=face,
        com_barycentric_margin=margin,
        center_of_mass_local_m=com.tolist(),
        native_validated=False,
    )
