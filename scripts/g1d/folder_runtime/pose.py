import numpy as np

from scripts.g1d import scripted_demo as demo


class Telemetry:
    def pose(self, label):
        p, q = self.env.scene_manager.layout_manager.get_instance_pose(0, label=label)
        return np.r_[demo.as_np(p), demo.as_np(q)]
