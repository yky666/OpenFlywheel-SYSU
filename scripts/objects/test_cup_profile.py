"""CPU checks of the cup profiles and pool (no Isaac): python -m pytest scripts/objects/test_cup_profile.py"""

import unittest

import numpy as np

from scripts.objects import cup_pool, cup_profile

R_OUT, R_IN, HEIGHT, FLOOR = 0.035, 0.032, 0.09, 0.004  # a straight cup, root at its centre


def straight_cup(handle=False):
    """Height map of a straight cup as check_cup_holds_beans.py measures it (1 mm cells)."""
    xs = ys = np.arange(-0.06, 0.0605, 0.001)
    gx, gy = np.meshgrid(xs, ys, indexing="ij")
    d = np.hypot(gx, gy)
    bottom, top = -HEIGHT / 2, HEIGHT / 2
    height = np.full(d.shape, np.nan)
    height[d <= R_OUT] = top
    cavity = d < R_IN
    height[cavity] = bottom + FLOOR
    if handle:
        height[(gx > R_OUT) & (gx < 0.055) & (np.abs(gy) < 0.006)] = top - 0.02
    level = np.full(d.shape, top)
    return cup_profile.profile(xs, ys, height, level, cavity, bottom)


def flared_cup(r_floor=0.02, r_rim=0.04, wall=0.003):
    """Height map of a cup flaring from r_floor to r_rim: from above only its rim and the inside are seen."""
    xs = ys = np.arange(-0.06, 0.0605, 0.001)
    gx, gy = np.meshgrid(xs, ys, indexing="ij")
    d = np.hypot(gx, gy)
    bottom, top = -HEIGHT / 2, HEIGHT / 2
    height = np.full(d.shape, np.nan)
    height[d <= r_rim + wall] = top
    cavity = d < r_rim
    rise = np.clip((d - r_floor) / (r_rim - r_floor), 0, 1) * (HEIGHT - FLOOR)
    height[cavity] = (bottom + FLOOR + rise)[cavity]
    level = np.full(d.shape, top)
    return cup_profile.profile(xs, ys, height, level, cavity, bottom), (r_floor, r_rim, wall)


class CupProfileTest(unittest.TestCase):
    def test_a_flared_body_follows_its_wall_under_the_rim(self):
        cup, (r_floor, r_rim, wall) = flared_cup()
        mid = (r_floor + r_rim) / 2 + wall  # the outer wall halfway up, which the rays from above do not see
        self.assertAlmostEqual(cup_profile.body_radius(cup, 0.0), mid, delta=0.002)
        self.assertAlmostEqual(cup_profile.body_radius(cup, cup["top"]), r_rim + wall, delta=0.0015)
        straight = straight_cup()
        self.assertAlmostEqual(cup_profile.body_radius(straight, -0.03), R_OUT, delta=0.0015)
        spawned = cup_profile.column(cup, 200)
        self.assertTrue(cup_profile.in_cavity(spawned, [0, 0, 0], [1, 0, 0, 0], cup).all())

    def test_profile_of_a_straight_cup(self):
        cup = straight_cup()
        self.assertLess(np.abs(cup["axis"]).max(), 0.0011)
        self.assertAlmostEqual(cup["z"][0], -HEIGHT / 2 + FLOOR, places=4)
        self.assertAlmostEqual(cup["z"][-1], HEIGHT / 2, places=4)
        self.assertAlmostEqual(np.median(cup["r"]), R_IN, delta=0.0015)
        self.assertAlmostEqual(cup_profile.body_radius(cup, 0.0), R_OUT, delta=0.0015)
        self.assertIsNone(cup["handle"])
        volume = np.pi * R_IN**2 * (HEIGHT - FLOOR)
        self.assertAlmostEqual(cup_profile.volume(cup) / volume, 1.0, delta=0.08)
        self.assertAlmostEqual(cup_profile.volume(cup, 0.5) / cup_profile.volume(cup), 0.125, places=6)

    def test_handle_is_found_and_left_out_of_the_body(self):
        cup = straight_cup(handle=True)
        self.assertIsNotNone(cup["handle"])
        self.assertLess(min(cup["handle"], 360 - cup["handle"]), 15)  # along +x
        self.assertAlmostEqual(cup_profile.body_radius(cup, 0.0), R_OUT, delta=0.0015)

    def test_cavity_and_column(self):
        cup = straight_cup()
        position, upright = np.array([0.1, -0.3, 0.8]), [1.0, 0.0, 0.0, 0.0]
        beans = cup_profile.column(cup, 400)
        self.assertEqual(beans.shape, (400, 3))
        self.assertTrue(cup_profile.in_cavity(beans + position, position, upright, cup).all())
        self.assertLess(beans[:, 2].max(), cup["z"][-1])
        outside = position + [[0.05, 0, 0], [0, 0, 0.06], [0, 0, -0.05]]
        self.assertFalse(cup_profile.in_cavity(outside, position, upright, cup).any())
        self.assertFalse(cup_profile.in_cavity(beans + position, position + [0.08, 0, 0], upright, cup).any())
        bigger = cup_profile.column(cup, 400, scale=1.2)
        self.assertTrue(cup_profile.in_cavity(bigger + position, position, upright, cup, 1.2).all())

    def test_touching(self):
        cup = straight_cup()
        upright = [1.0, 0.0, 0.0, 0.0]
        a = (np.array([0.0, 0.0, 0.0]), upright)
        self.assertTrue(cup_profile.touching(a, cup, (np.array([0.069, 0, 0]), upright), cup))
        self.assertFalse(cup_profile.touching(a, cup, (np.array([0.073, 0, 0]), upright), cup))
        self.assertFalse(cup_profile.touching(a, cup, (np.array([0.0, 0, 0.1]), upright), cup))


class CupPoolTest(unittest.TestCase):
    def test_eval_split_takes_whole_families_and_a_share_of_the_rest(self):
        cups = {}
        for family, n in (("mug", 20), ("plastic_cup", 10), ("wave_curve_cup", 4), ("simready_glass", 4), ("x", 2)):
            for i in range(n):
                cups[f"Real2Sim/Rigid/{family}/{i:05d}"] = {"family": family}
        cups[cup_pool.TWIN] = {"family": "plastic_cup"}
        held = cup_pool.choose_eval(cups)
        families = [cups[c]["family"] for c in held]
        self.assertEqual(families.count("wave_curve_cup"), 4)
        self.assertEqual(families.count("simready_glass"), 4)
        self.assertEqual(families.count("x"), 0)  # too few to give any away
        self.assertNotIn(cup_pool.TWIN, held)
        self.assertEqual(len(held), round(cup_pool.SHARE * len(cups)))
        self.assertEqual(held, cup_pool.choose_eval(cups))


if __name__ == "__main__":
    unittest.main()
