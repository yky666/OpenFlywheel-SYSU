from env.robot_manager.robot_class.g1d import G1DLeft, G1DRight

# G1-D JiuHuaShan (robot_config/g1_d_jiuhuashan.py): the g1d arm classes; each arm reads its calibrated cameras from
# Assets/Robots/g1d_calib/<config_key>_robot_config.yml.
ASSET = "g1d_calib"


class G1DJiuHuaShanLeft(G1DLeft):
    asset_name = ASSET


class G1DJiuHuaShanRight(G1DRight):
    asset_name = ASSET
