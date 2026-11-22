"""Independent particle evidence rejects insufficient flow and filtering abuse."""

import json
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.dexhands.bench.pour_transfer_audit import PARAMETERS, audit_file, transfer_metrics


def snapshot(source=40, target=60, outside=0, angle=0):
    world = np.array(
        [[0, 0, 0.05]] * source + [[1, 0, 0.05]] * target + [[3 + i * 0.1, 0, 0.05] for i in range(outside)]
    )
    # The fluid frame is deliberately translated and rotated, not world aligned.
    turn = Rotation.from_euler("z", 90, degrees=True)
    origin = np.array([2, 3, 0])
    q = turn.as_quat()[[3, 0, 1, 2]]
    sq = Rotation.from_euler("y", angle, degrees=True).as_quat()[[3, 0, 1, 2]]
    return dict(
        stage="returned_upright",
        control_step=100,
        particles_local=turn.inv().apply(world - origin).tolist(),
        fluid_position=origin.tolist(),
        fluid_rotation_wxyz=q.tolist(),
        check=["is_A_fluid_in_B", dict(PARAMETERS)],
        cups={
            label: dict(
                position=[x, 0, 0],
                rotation_wxyz=(sq.tolist() if label == "source_cup" else [1, 0, 0, 0]),
                local_bbox=[[-0.04, -0.04, 0], [0.04, 0.04, 0.1]],
            )
            for label, x in [("source_cup", 0), ("target_cup", 1)]
        },
    )


def test_transfer_requires_sixty_percent_departure():
    assert transfer_metrics(snapshot())["passed"]
    assert not transfer_metrics(snapshot(source=41, target=59))["passed"]


def test_outside_artifacts_remain_bounded_at_two_percent():
    accepted = transfer_metrics(snapshot(source=38, target=60, outside=2))
    assert accepted["passed"] and accepted["ignored"] == 2
    assert not transfer_metrics(snapshot(source=30, target=67, outside=3))["passed"]


def test_loosened_native_parameters_and_nonfinite_evidence_rejected():
    row = snapshot()
    row["check"][1]["percentage_threshold"] = 0.5
    with pytest.raises(ValueError):
        transfer_metrics(row)
    row = snapshot()
    row["particles_local"][0][0] = float("nan")
    with pytest.raises(ValueError):
        transfer_metrics(row)


def test_tilted_or_partial_evidence_cannot_pass_upright_gate(tmp_path):
    row = snapshot(source=0, target=100, angle=95)
    assert transfer_metrics(row)["transfer_passed"]
    assert not transfer_metrics(row)["passed"]
    row = snapshot()
    row["stage"] = "pour_hold"
    p = tmp_path / "evidence.json"
    p.write_text(json.dumps(dict(schema=1, snapshots=[row])))
    assert not audit_file(p)["passed"]
    row["stage"] = "returned_upright"
    p.write_text(json.dumps(dict(schema=1, snapshots=[row])))
    result = audit_file(p)
    assert result["passed"] and result["standard_qa_passed"] is False


def test_independent_reconstruction_agrees_with_original_native_predicate():
    import ast
    from copy import deepcopy
    from types import SimpleNamespace

    from scripts.dexhands.bench.pour_transfer_audit import rotation

    source = Path(__file__).resolve().parents[3] / "env/reward_manager/func_parser.py"
    node = next(
        n
        for n in ast.walk(ast.parse(source.read_text()))
        if isinstance(n, ast.FunctionDef) and n.name == "is_A_fluid_in_B"
    )
    namespace = dict(
        np=np,
        deepcopy=deepcopy,
        check_1d=lambda x: isinstance(x, list | tuple),
        t3d=SimpleNamespace(quaternions=SimpleNamespace(quat2mat=lambda q: rotation(q).as_matrix())),
    )
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), namespace)
    for nsource, ntarget, noutside in [(40, 60, 0), (41, 59, 0), (38, 60, 2), (30, 67, 3), (0, 100, 0)]:
        row = snapshot(nsource, ntarget, noutside)
        fluid = SimpleNamespace(
            init_pos=row["fluid_position"],
            init_ori=row["fluid_rotation_wxyz"],
            get_particle_positions=lambda: [row["particles_local"]],
        )
        lm = SimpleNamespace(
            get_instance_name=lambda label, env_idx: label,
            get_instance_pose=lambda inst_name, env_idx: (
                row["cups"][inst_name]["position"],
                row["cups"][inst_name]["rotation_wxyz"],
            ),
            get_instance_bbox_vertices=lambda inst_name, env_idx: row["cups"][inst_name]["local_bbox"],
            get_scene_object=lambda inst_name, env_idx: fluid,
        )
        parser = SimpleNamespace(
            num_envs=1, layout_manager=lm, env=SimpleNamespace(scene_manager=SimpleNamespace(env_origins=[[0, 0, 0]]))
        )
        native = namespace["is_A_fluid_in_B"](parser, dict(PARAMETERS, env_idx=0))
        assert transfer_metrics(row)["transfer_passed"] == bool(native)
