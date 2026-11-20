"""Rebuild the registered Aurora body with the confirmed V7 CAD assembly."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

import numpy as np
import trimesh

from scripts.g1d.xense_gripper.build_from_cad import fixed_joint, frame_link, link_with_mesh, save_urdf

# V7's retained Inspire adapter has two proximal seating faces at CAD Z=25.5 mm.
# The actual G1 wrist-yaw mesh ends at X=41.5 mm. These are CAD seating planes.
WRIST_FACE_M = 0.0415
V7_PROXIMAL_FACE_M = 0.0255
V7_TO_GRIPPER_BASE_M = 0.008
NOMINAL_TOOL_MASS_KG = 0.615
MOUNT_X_M = WRIST_FACE_M + V7_PROXIMAL_FACE_M + V7_TO_GRIPPER_BASE_M
V7_RPY = (np.pi / 2, 0.0, -np.pi / 2)
GRIPPER_RPY = (-np.pi / 2, 0.0, -np.pi / 2)
BODY_SHA = "42b8e5465b04ad639dbc72f9e8ab3870d6fa33d3e5987f987f595ce1e5575ff3"
COVER_SHA = "b7bf488d357c7d4681e58fe850a9ebebfcc6ecd3fde1cbef9b5275552df05161"
ADAPTER_SHA = "1d1df42d565cd0231ff221e751fc7d55bb53fa70905c239c0c9ee1c2112f54a2"


def repair_adapter(mesh):
    """Repair the pinned CAD's two 15-micron slivers and planar missing face."""
    import mapbox_earcut
    import networkx as nx
    from scipy.spatial import cKDTree

    original_vertices = mesh.vertices.copy()
    original_faces = len(mesh.faces)
    adjustments = []
    tree = cKDTree(original_vertices)
    slivers = [(-8.576168060302734, 20.801185607910156, 14.5), (8.590177536010742, 20.795644760131836, 14.5)]
    for position in slivers:
        distance, index = tree.query(position)
        if distance > 1e-7:
            raise ValueError("Pinned adapter sliver coordinates changed")
        distances, indices = tree.query(original_vertices[index], k=2)
        if not 0 < distances[1] < 0.02:
            raise ValueError("Adapter sliver exceeds 20-micron repair allowance")
        mesh.faces[mesh.faces == index] = indices[1]
        adjustments.append(float(distances[1]))
    mesh.update_faces(mesh.unique_faces())
    mesh.update_faces(mesh.nondegenerate_faces())
    counts = np.bincount(mesh.edges_unique_inverse)
    if np.any(counts > 2):
        raise ValueError("Unexpected adapter nonmanifold edges after sliver removal")
    boundary = mesh.edges_unique[counts == 1]
    graph = nx.from_edgelist(boundary)
    cycles = nx.cycle_basis(graph)
    if len(cycles) != 1 or any(degree != 2 for _, degree in graph.degree()):
        raise ValueError("Adapter has an unexpected boundary topology")
    cycle = np.asarray(cycles[0], dtype=np.int64)
    points = mesh.vertices[cycle]
    if np.ptp(points[:, 2]) > 1e-7 or not np.allclose(points[:, 2], 14.5):
        raise ValueError("Adapter missing face differs from the diagnosed CAD defect")
    faces = mapbox_earcut.triangulate_float64(points[:, :2].copy(), np.array([len(cycle)], dtype=np.uint32))
    patch = cycle[faces.reshape(-1, 3)]
    mesh.faces = np.vstack([mesh.faces, patch])
    mesh.remove_unreferenced_vertices()
    mesh.fix_normals()
    if not mesh.is_watertight:
        raise ValueError("Adapter planar repair failed")
    return dict(
        duplicate_or_degenerate_faces_removed=original_faces - (len(mesh.faces) - len(patch)),
        planar_triangles_added=len(patch),
        repaired_plane_z_mm=14.5,
        sliver_vertices_collapsed=2,
        maximum_vertex_adjustment_mm=max(adjustments),
        watertight=True,
    )


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(source_asset, mount_source, output):
    if output.exists():
        raise FileExistsError(output)
    sources = [
        (
            "integrated_flange_camera_body",
            mount_source / "inspire_aurora_camera_v7/stl/integrated_flange_camera_body.stl",
            BODY_SHA,
            1270,
        ),
        (
            "camera_housing_cover",
            mount_source / "inspire_aurora_camera_v7/stl/camera_housing_cover.stl",
            COVER_SHA,
            1270,
        ),
        ("inspire_wrist_adapter", mount_source / "inspire_wrist_adapter_mm.stl", ADAPTER_SHA, 2700),
    ]
    for _, path, expected, _ in sources:
        if not path.is_file() or (expected is not None and digest(path) != expected):
            raise ValueError(f"Missing or changed V7 source {path}")
    source_urdf = source_asset / "g1d_aurora_lite_ws.urdf"
    root = ET.parse(source_urdf).getroot()
    if any("_v7_" in link.get("name", "") for link in root.findall("link")):
        raise ValueError("Source already contains a V7 assembly")
    shutil.copytree(source_asset, output, ignore=shutil.ignore_patterns("usd", "*.usd", "*.usda", "*.usdc"))
    mesh_dir = output / "meshes/v7"
    mesh_dir.mkdir()
    reports = {}
    nodes = []
    for name, path, _, density in sources:
        mesh = trimesh.load(path, force="mesh", process=True)
        repair = repair_adapter(mesh) if name == "inspire_wrist_adapter" else None
        mesh.apply_scale(0.001)
        if not np.isfinite(mesh.vertices).all() or len(mesh.faces) == 0:
            raise ValueError(f"Invalid V7 mesh {name}")
        if not mesh.is_watertight:
            raise ValueError(f"V7 mesh requires topology diagnosis {name}")
        if mesh.volume < 0:
            mesh.invert()
        visual_path = mesh_dir / f"{name}_visual.stl"
        mesh.export(visual_path)
        import coacd

        hulls = coacd.run_coacd(
            coacd.Mesh(mesh.vertices, mesh.faces),
            threshold=0.0008,
            real_metric=True,
            max_convex_hull=96,
            resolution=4000,
            mcts_iterations=100,
            seed=0,
            max_ch_vertex=128,
        )
        collisions = []
        for index, (vertices, faces) in enumerate(hulls):
            hull = trimesh.Trimesh(vertices=vertices, faces=faces, process=True)
            collision_path = mesh_dir / f"{name}_collision_{index:03d}.stl"
            hull.export(collision_path)
            collisions.append(str(collision_path.relative_to(output)))
        if not collisions:
            raise ValueError(f"Empty V7 collision decomposition {name}")
        mass = float(mesh.volume) * density
        inertia = mesh.moment_inertia * density
        if mass <= 0 or np.linalg.eigvalsh(inertia).min() <= 0:
            raise ValueError(f"Invalid V7 estimated inertial {name}")
        node = link_with_mesh(
            "aurora_v7_" + name + "_link",
            str(visual_path.relative_to(output)),
            collisions,
            mass,
            mesh.center_mass,
            inertia,
            (0.18, 0.32, 0.38, 1),
        )
        nodes.append(node)
        reports[name] = dict(
            source_sha256=digest(path),
            bounds_m=mesh.bounds.tolist(),
            volume_m3=float(mesh.volume),
            estimated_density_kg_m3=density,
            estimated_mass_kg=mass,
            collision_hulls=len(collisions),
            collision_requested_threshold_m=0.0008,
            source_watertight=repair is None,
            output_watertight=True,
            topology_repair=repair,
        )
    for side in ("left", "right"):
        joint = root.find(f"joint[@name='{side}_aurora_wrist_mount_joint']/origin")
        joint.set("xyz", f"{MOUNT_X_M:.12g} 0 0")
        cad_origin = root.find(f"joint[@name='{side}_aurora_cad_mount_joint']/origin")
        cad_origin.set("rpy", " ".join(str(value) for value in GRIPPER_RPY))
        assembly = side + "_aurora_v7_assembly_link"
        root.append(frame_link(assembly))
        root.append(
            fixed_joint(
                side + "_aurora_v7_assembly_fixed",
                side + "_aurora_mount_link",
                assembly,
                xyz=(-V7_TO_GRIPPER_BASE_M, 0, 0),
                rpy=V7_RPY,
            )
        )
        for template in nodes:
            node = ET.fromstring(ET.tostring(template))
            name = side + "_" + node.get("name")
            node.set("name", name)
            root.append(node)
            root.append(fixed_joint(name + "_fixed", assembly, name))
        camera = side + "_aurora_wrist_camera_mount_link"
        root.append(frame_link(camera))
        root.append(
            fixed_joint(
                camera + "_fixed",
                assembly,
                camera,
                xyz=(0, 0.078, -0.010),
                rpy=(np.deg2rad(5), 0, 0),
            )
        )
    save_urdf(root, output / source_urdf.name)
    contract_path = output / "model_contract.json"
    contract = json.loads(contract_path.read_text())
    contract["model_version"] = "20261116.v7-camera-up"
    contract["wrist_mount"].update(
        xyz_m=[MOUNT_X_M, 0, 0],
        status="V7 CAD seating-plane assembly; hardware metrology pending",
        wrist_seating_plane_x_m=WRIST_FACE_M,
        v7_proximal_seating_plane_z_m=V7_PROXIMAL_FACE_M,
    )
    contract["estimated_single_tool_assembly_mass_kg"] = NOMINAL_TOOL_MASS_KG + sum(
        part["estimated_mass_kg"] for part in reports.values()
    )
    contract["v7_mount"] = dict(
        hardware_revision_confirmed_by_user=True,
        camera_electronics_mass_included=False,
        tool_clocking_roll_from_previous_deg=180,
        parts=reports,
        source_urdf_sha256=digest(source_urdf),
        camera_optical_calibration="pending",
        additional_mass_basis="PETG 1270 and aluminium 2700 kg/m3 estimates; hardware mass unmeasured",
        inspire_source_brep_valid=False,
        camera_mount_frame_is_optical_frame=False,
        cad_tcp_shift_from_previous_wrist_m=[MOUNT_X_M - WRIST_FACE_M, 0, 0],
    )
    contract_path.write_text(json.dumps(contract, indent=2) + "\n")
    hashes = {
        str(p.relative_to(output)): digest(p)
        for p in sorted(output.rglob("*"))
        if p.is_file() and p.name != "sha256.json"
    }
    (output / "sha256.json").write_text(json.dumps(hashes, indent=2) + "\n")
    print(json.dumps(dict(output=str(output), mount_x_m=MOUNT_X_M, parts=reports)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-asset", type=Path, required=True)
    parser.add_argument("--mount-source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.source_asset.resolve(), args.mount_source.resolve(), args.out.resolve())


if __name__ == "__main__":
    main()
