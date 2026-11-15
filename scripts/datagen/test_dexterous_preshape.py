"""Query IK is bounded and must never assert physical grasp/collision success."""

from scripts.g1d.dexterous_preshape import propose


def test_preshape_preserves_inactive_joints_and_reports_unverified_physics(tmp_path):
    urdf = tmp_path / "hand.urdf"
    urdf.write_text(
        """<robot>
<link name="left_root"/>
<link name="left_thumb_tip"/>
<link name="left_index_tip"/>
<joint name="left_thumb_slide" type="prismatic">
<parent link="left_root"/>
<child link="left_thumb_tip"/>
<axis xyz="1 0 0"/></joint>
<joint name="left_index_slide" type="prismatic">
<parent link="left_root"/>
<child link="left_index_tip"/>
<axis xyz="1 0 0"/></joint></robot>"""
    )
    names = ["left_thumb_slide", "left_index_slide", "left_unused"]
    hand = dict(root="left_root", joints=names, limits={name: dict(lower=-0.1, upper=0.1) for name in names})
    result = propose(urdf, hand, [-0.03, 0.03, 0.05], 0.02)
    assert result["positions_rad"][2] == 0.05
    assert result["in_manufacturer_joint_limits"]
    assert max(result["endpoint_errors_m"]) < 1e-3
    assert result["native_grasp_validated"] is False
    assert result["collision_validated"] is False
