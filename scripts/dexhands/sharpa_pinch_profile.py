"""Source-matched simulation pinch candidates fitted to the actual Sharpa elastomer surfaces.

The 45 mm open objective is not exactly attainable with opposing normals; control uses the
measured FK aperture (about 37 mm), not the optimization objective. Native validation is required.
"""

from functools import lru_cache
import hashlib
from pathlib import Path

DATA = {
    "urdf_sha256": "1cc391ac6acc3e5161ddc1a87ac1c3cc1e078da017db46c8813cc6ecdbe8e796",
    "source_fitter_sha256": "e36bb8dfa1c795bd965c4e6db24c3364ff2079688f53f4daedd5815ca664c246",
    "collision_sha256": {
        "meshes/left/m_147da80c56a3_wrist_collision.STL": (
            "147da80c56a334d83b1ac882f3110b29" + "401d5806c94b993e77e9d763bdca2b54"
        ),
        "meshes/left/m_01e17ed8392d_left_hand_C_MC.STL": (
            "01e17ed8392d99e76d1c00a849749610" + "c3f7715f18ea12b107ba56eba3541fee"
        ),
        "meshes/left/m_3f15b81f22fe_left_thumb_MC.STL": (
            "3f15b81f22feec350ae2f60a7c69ca36" + "028bd580d6cf4722d4f759d401ea02f9"
        ),
        "meshes/left/m_2847673ad531_left_thumb_PP.STL": (
            "2847673ad531a6d1fe3d12b3433d0803" + "58727def9acade9f0319c18579676b13"
        ),
        "meshes/left/m_df2dcfc770ec_DP_HB1_TH.STL": "df2dcfc770ecf81e893a65d28994ff608556156f4e9a0b447086ab6de485cd75",
        "meshes/left/m_437f363ca7a4_elastomer_HB1_TH.STL": (
            "437f363ca7a40b6e9b9152ebb81db249" + "c51de71565cdb44b7df6e2cdf0da3312"
        ),
        "meshes/left/m_587e34505de3_MCP_VL.STL": "587e34505de3b4f5b7131e6554e0ab92a18a3c28d250ea46eaf728c4539bf77d",
        "meshes/left/m_6e4434712a5c_left_PP.STL": "6e4434712a5c668dbeda169e727629e95d4a9492fca431126543109451e2484f",
        "meshes/left/m_1f0a96877af9_left_MP.STL": "1f0a96877af9ec35f20941ae696e9e22cedc6e341703657b0c6d0ebc982897a9",
        "meshes/left/m_b28a529aadb4_DP_HB1_4F.STL": "b28a529aadb4a084912f3697b117ba43fd13c6f3136e48166b5dd1616d9f3eef",
        "meshes/left/m_88b214c5c614_elastomer_HB1_4F.STL": (
            "88b214c5c614b4b5f0c7cf195a90825b" + "41e20745b1b65442854b371ff065e858"
        ),
        "meshes/left/m_f7a7192ae246_left_pinky_MC.STL": (
            "f7a7192ae246a6b88f9096332216013c" + "8f6be507ee0dc9bfd4444518453b0c13"
        ),
        "meshes/right/m_147da80c56a3_wrist_collision.STL": (
            "147da80c56a334d83b1ac882f3110b29" + "401d5806c94b993e77e9d763bdca2b54"
        ),
        "meshes/right/m_8c52941db271_right_hand_C_MC.STL": (
            "8c52941db271e9331f0b32ec581c078a" + "f7f8cb372fb97f021d5b1dec2d2426ae"
        ),
        "meshes/right/m_deb6d97eb2d7_right_thumb_MC.STL": (
            "deb6d97eb2d7223d72c23ebb32f87464" + "4dcf78848389f14dcabe3016aae5dd6c"
        ),
        "meshes/right/m_795b35f943c4_right_thumb_PP.STL": (
            "795b35f943c4272314d5e72497aaea2e" + "f998458b0259a6609577d3694aeff869"
        ),
        "meshes/right/m_df2dcfc770ec_DP_HB1_TH.STL": "df2dcfc770ecf81e893a65d28994ff608556156f4e9a0b447086ab6de485cd75",
        "meshes/right/m_437f363ca7a4_elastomer_HB1_TH.STL": (
            "437f363ca7a40b6e9b9152ebb81db249" + "c51de71565cdb44b7df6e2cdf0da3312"
        ),
        "meshes/right/m_350f66d656fe_MCP_VL.STL": "350f66d656fef760a7f4f0c4a026951e9d831ca65a9c5e4e34825b694ed6b11a",
        "meshes/right/m_ed975b59e256_right_PP.STL": "ed975b59e2569759ff28a397dab71d84667161d3b90b41d625bc5e1f5ac6536c",
        "meshes/right/m_98ad7e6e990f_right_MP.STL": "98ad7e6e990f61857d6ad28860bba7e0dcba78761a513d60fdc527e9d56bbe8e",
        "meshes/right/m_b28a529aadb4_DP_HB1_4F.STL": "b28a529aadb4a084912f3697b117ba43fd13c6f3136e48166b5dd1616d9f3eef",
        "meshes/right/m_88b214c5c614_elastomer_HB1_4F.STL": (
            "88b214c5c614b4b5f0c7cf195a90825b" + "41e20745b1b65442854b371ff065e858"
        ),
        "meshes/right/m_1f8207aff0f2_right_pinky_MC.STL": (
            "1f8207aff0f2f6ca2f1de1a8bbbbcd41" + "83300bc3778d55821c2aae9b490b7dd3"
        ),
    },
    "hands": {
        "left": {
            "closed": [
                0.7264299777184078,
                -0.3340996446337661,
                0.757573886210252,
                0.3340999999922884,
                1.5941349367024227,
                1.2954440809774739,
                0.1339706502897078,
                0.5646507461759093,
                1.3812957971017072,
                1.4,
                0.0,
                1.5,
                1.2,
                1.4,
                0.0,
                1.5,
                1.2,
                0.0,
                1.4,
                0.0,
                1.5,
                1.2,
            ],
            "open": [
                0.6669588525066096,
                -0.33409999999999995,
                0.9275750071932997,
                0.33409999999999995,
                1.4570164425836718,
                1.3569121944204612,
                0.33409999999999995,
                0.34447706119516136,
                1.3813,
                1.4,
                0.0,
                1.5,
                1.2,
                1.4,
                0.0,
                1.5,
                1.2,
                0.0,
                1.4,
                0.0,
                1.5,
                1.2,
            ],
            "frame_matrix": [
                [0.09866021503746697, 0.482608618991922, -0.8702615025631496],
                [-0.09040963085980977, 0.8752585064891281, 0.4751301352958092],
                [0.9910056814249623, 0.03180357987917243, 0.12998565955641178],
            ],
            "pinch_point": [0.06454943191019324, -0.03332795473871498, 0.12155570876874403],
            "frame_roll_deg": -10,
            "hand_low_m": 0.015447916730822905,
            "fits": [
                {
                    "width_m": 0.024,
                    "actual_width_m": 0.023512584117850812,
                    "position_error_m": 0.00048812104956548474,
                    "thumb_opposition": 0.9999994244930437,
                    "index_opposition": 0.9997866919974601,
                },
                {
                    "width_m": 0.045,
                    "actual_width_m": 0.03676200202905729,
                    "position_error_m": 0.00826205454199615,
                    "thumb_opposition": 0.9999994244930436,
                    "index_opposition": 0.970585659472347,
                },
            ],
            "contact_offsets": [
                ["left_thumb_fingertip", [-0.0036134841153397943, -0.005434585828334115, 0.0013774019533405654]],
                ["left_index_fingertip", [0.004570459527894875, -0.00601925826631493, -0.017756407391045257]],
                ["left_middle_fingertip", [0.003649671887978824, -0.006449481192976302, -0.017390991756457738]],
            ],
            "contact_normals": [
                ["left_thumb_elastomer", [-0.7598065418978528, -0.64994719461047, -0.0162068845620055]],
                ["left_index_elastomer", [-0.8154320722061189, -0.12545490642062693, -0.5650943302428602]],
            ],
        },
        "right": {
            "closed": [
                0.7117629040417914,
                -0.3340999718390714,
                0.7750611252435206,
                0.33409999978278215,
                1.5594071666800353,
                1.2795996318506422,
                0.131699226425623,
                0.580115422980324,
                1.3812999999953512,
                1.4,
                0.0,
                1.5,
                1.2,
                1.4,
                0.0,
                1.5,
                1.2,
                0.0,
                1.4,
                0.0,
                1.5,
                1.2,
            ],
            "open": [
                0.6544074659253903,
                -0.33409999999999995,
                0.9432050951029202,
                0.33409999999999995,
                1.4225361933794898,
                1.343494841702892,
                0.33409999999999995,
                0.3550448787958165,
                1.3813,
                1.4,
                0.0,
                1.5,
                1.2,
                1.4,
                0.0,
                1.5,
                1.2,
                0.0,
                1.4,
                0.0,
                1.5,
                1.2,
            ],
            "frame_matrix": [
                [0.17316451485511647, -0.48739812028045104, -0.8558370891367557],
                [0.1353574898070532, 0.8724963131192522, -0.4694981720373842],
                [0.9755472314286611, -0.03454353688310885, 0.21705838687201112],
            ],
            "pinch_point": [0.06422314325715617, 0.033535055680107215, 0.12224044182387594],
            "frame_roll_deg": -5,
            "hand_low_m": 0.015206683306370244,
            "fits": [
                {
                    "width_m": 0.024,
                    "actual_width_m": 0.023802389980085062,
                    "position_error_m": 0.0001976913086872649,
                    "thumb_opposition": 0.9999997434607056,
                    "index_opposition": 0.9999657191465425,
                },
                {
                    "width_m": 0.045,
                    "actual_width_m": 0.037049722579864296,
                    "position_error_m": 0.007980556712590485,
                    "thumb_opposition": 0.9999997434607057,
                    "index_opposition": 0.9728856514398634,
                },
            ],
            "contact_offsets": [
                ["right_thumb_fingertip", [-0.003612994847592385, 0.005464590694810838, 0.0013386917717716433]],
                ["right_index_fingertip", [0.004621503322895698, 0.005994367248022105, -0.01778745063838788]],
                ["right_middle_fingertip", [0.003660580306313963, 0.0064531818963586614, -0.01739767287834362]],
            ],
            "contact_normals": [
                ["right_thumb_elastomer", [0.757792468058804, -0.6518981886722012, -0.02791642812484825]],
                ["right_index_elastomer", [0.806748240820295, -0.1270753688706239, -0.5770694295834379]],
            ],
        },
    },
}


@lru_cache(maxsize=8)
def verify_model(path):
    root = Path(path)
    if hashlib.sha256((root / "robot.urdf").read_bytes()).hexdigest() != DATA["urdf_sha256"]:
        raise ValueError("Sharpa pinch profile does not match this URDF")
    for relative, expected in DATA["collision_sha256"].items():
        if hashlib.sha256((root / relative).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Sharpa pinch profile collider changed: {relative}")


def hand_profile(robot):
    verify_model(str(Path(robot.robot_file).resolve()))
    return DATA["hands"][robot.config_key]
