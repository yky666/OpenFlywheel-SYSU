import json
from types import SimpleNamespace

import numpy as np

from scripts.datagen.plugins.g1d_folder_return import profile_matches
from scripts.g1d.folder_runtime import expert


def test_folder_privileged_round_trip_keeps_native_numeric_geometry(tmp_path):
    urdf = tmp_path / "robot.urdf"
    urdf.write_text("nominal model fixture")
    episode = expert.Episode.__new__(expert.Episode)
    points = np.arange(24, dtype=float).reshape(8, 3)
    episode.env = SimpleNamespace(rsr_telemetry=SimpleNamespace(profile=dict(id="fixture", points=points)))
    episode.controller = SimpleNamespace(
        frames=[dict(step=np.int64(0))],
        world={},
        reset={},
        g=SimpleNamespace(urdf=urdf),
        arm=SimpleNamespace(robot=SimpleNamespace(asset_name="g1d")),
    )
    payload = episode.privileged()["native_trace_json"]
    trace = json.loads(payload.tobytes())
    assert trace["profile"]["points"] == points.tolist()
    assert trace["frames"] == [dict(step=0)]


def test_profile_binding_checks_exact_geometry_and_asset_identity():
    expected = dict(id="fixture", sha256="geometry", source_object_sha256="usd", points=np.arange(24).reshape(8, 3))
    actual = dict(expected, points=expected["points"].tolist())
    assert profile_matches(actual, expected)
    actual["points"][0][0] = 1e-12
    assert not profile_matches(actual, expected)
    assert not profile_matches(dict(expected, source_object_sha256="other"), expected)


def test_folder_replay_initialization_never_plans_or_creates_expert_run(tmp_path, monkeypatch):
    calls = []

    def forbidden(*args):
        raise AssertionError("Replay attempted expert planning or run generation")

    monkeypatch.setattr(expert, "prepare", forbidden)
    monkeypatch.setattr(expert, "prepare_observer", lambda env, out: calls.append("observer reset"))
    controller = SimpleNamespace(run=forbidden)
    monkeypatch.setattr(expert, "adapted", lambda: SimpleNamespace(DesktopFolder=lambda env, out: controller))
    env = SimpleNamespace(ensure_folder_measurements=lambda: None, folder_output=tmp_path)
    replay = expert.ReplayEpisode(env)
    assert calls == ["observer reset"]
    assert replay.generator is None and replay.controller is controller
