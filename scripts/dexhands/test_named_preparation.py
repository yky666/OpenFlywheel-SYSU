"""The fixed calibration must be reproducible and retain standard object physics."""

import json
import sys

import pytest

from scripts.dexhands.prepare_named_blocks import main


def test_frozen_cube_preparation_and_overwrite_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["prepare", "--assets", str(tmp_path), "--seed", "1", "--cube-calibration"])
    main()
    contents = []
    for short in ("sharpa", "wuji21", "wuji22"):
        root = tmp_path / "Eval_Layout/RoboDojo" / f"g1d_{short}_pick_named_block/1"
        path = root / f"g1d_{short}_pick_named_block_0.json"
        contents.append(path.read_bytes())
        scene = json.loads(contents[-1])
        target = scene["Rigid"]["wood_block_cube"][0]
        assert target["physics"]["mass"] == 0.0201
        assert target["physics"]["size"] == [0.03] * 3
        assert scene["Room"]["table_height"] == 0.715
        assert json.loads((root / "dexhand_manifest.json").read_text())["mode"] == "cube_calibration"
    assert len(set(contents)) == 1
    with pytest.raises(FileExistsError):
        main()
