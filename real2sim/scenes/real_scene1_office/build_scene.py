"""Build the real_scene1 simulation scene as modular USD layers.

Scene frame: Z up, meters. Origin on the floor below the white task-table center.
+X runs along the table long edge (toward the perpendicular orange desk), +Y points from the
robot side of the table toward the sofa / window wall. A robot facing +Y at y < -0.31 faces the table.
All placements come from the SfM reconstruction of the observation video (see PLAN.md); the
"src" notes in LAYOUT say which measurement each number comes from.
"""
import argparse
import json
import math
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np
import trimesh
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics, UsdShade, Vt
from shapely.geometry import box as sbox

HERE = Path(__file__).resolve().parent
OBS = HERE.parent
REPO = HERE.parents[2]
OUT = HERE / "usd"
TEX = OUT / "textures"

# Length, width and top height fitted to the table's edges in photos p0-p4 through the SfM cameras (fit_table.py,
# 2026-10-30; the priors were 1.20 x 0.62 x 0.68 m).
TABLE = dict(length=1.186, width=0.590, top_z=0.715, thickness=0.025, corner_r=0.05,
             column_x=0.42, foot_len=0.56)

# Object poses: base center (x, y) on the table top, yaw in degrees about +Z. The cups are the measured Real2Sim twins
# of these cups in the asset library (`asset`, under Assets/Object/Real2Sim; copied into usd/objects/lib so the package
# stays self-contained); the tissue pack and the plush have no twin there and are modelled here from the photos.
OBJECTS = {
    "blue_cup_a": dict(kind="cup", asset="Rigid/plastic_cup/00001", pos=(0.030, 0.028), yaw=0.0),
    "blue_cup_b": dict(kind="cup", asset="Rigid/plastic_cup/00001", pos=(-0.158, -0.175), yaw=0.0),
    "paper_cup": dict(kind="cup", asset="Clutter/paper_cup/00000", pos=(0.165, -0.168), yaw=0.0),
    "tissue_pack": dict(kind="tissue", pos=(-0.406, -0.086), yaw=130.0, size=(0.140, 0.110, 0.083),
                        mat="tissue", mass=0.090, friction=(0.45, 0.40)),
    "plush_toy": dict(kind="toy", pos=(-0.238, 0.110), yaw=0.0, size=(0.120, 0.080, 0.097),
                      mat="plush", mass=0.035, friction=(0.85, 0.80)),
}
LIBRARY = "Object/Real2Sim"

# Room and coarse furniture (meters, scene frame).
LAYOUT = dict(
    room=dict(x0=-3.05, x1=3.00, y0=-2.12, y1=1.98, height=2.80,
              src="W glass partition: point cloud x~-2.4..-2.7 and the door frame in v0160 gave -2.65, but the user "
                  "(2026-11-06) says the room is larger and the door far from the sofa; v0100 puts the door frame "
                  "at -3.0..-3.3, p0 beyond -3.6 (all far from their cameras), so -3.05; "
                  "E wall from E-window sill start (2.92,1.29) seen in 3 views; N wall from sofa back; "
                  "S wall from TV corner triangulation (y=-2.11)"),
    north_window=dict(x1=1.28, sill_z=1.09, band_top=1.49, mullion_pitch=1.30, seams=(-1.36, -0.38, 0.61),
                      src="sill front edge and band top back-projected in v0160, checked by projection into v0260/p4 "
                          "(the 1.00/1.45 of the first build land below the sill there); dado seams at x -1.36/-0.38/0.61 "
                          "from p4, -0.38 also in v0160/v0260"),
    ne_block=dict(x0=1.28, y0=1.29, src="solid corner block between N window end and E window start"),
    east_window=dict(y0=-1.55, y1=1.29, sill_z=1.09, band_top=1.49, src="E sill start (2.92,1.29); y0 estimate; "
                                                                        "heights as the N window"),
    door=dict(y0=0.95, y1=1.88, height=2.10, stile=0.05, rail_low=0.12, clear_z=(0.12, 0.26), handle=(0.98, 1.20),
              src="door-frame bottom back-projected near (-2.6,1.65); width est. The whole W wall (partition panes, "
                  "transom and door) is frosted film glass in a white frame; the door has a clear strip above its "
                  "bottom rail, a lever handle and a card reader on the north stile (v0160, v0100, p0); the beige wall "
                  "panel runs up to the north jamb (v0160); clear strip, handle and reader heights are estimates"),
    tv=dict(x0=-2.50, x1=-0.60, z0=1.03, z1=2.10, src="+X bottom corner triangulated (-0.60,-2.11,1.02); width est. (86in)"),
    south_wall=dict(board_x1=-0.12, board_top=2.40, rail=(0.83, 0.935), skirting=0.05, seam_x=-0.63, seam_pitch=0.53,
                    src="p3 (v0400 agrees): wall/floor line at y=-2.13; glass whiteboard from the wood rail up, +X edge "
                        "x=-0.11/-0.13; rail 0.83-0.935; dado seams x -0.63/-1.15/-1.68; x > -0.12 a full-height panel; "
                        "board top above every view (2.40 est.)"),
    cabinets=dict(x0=0.30, x_split=1.28, x1=2.00, front_y=-1.775, height=2.05, plinth=0.09, split_z=0.835,
                  shelves=(1.23, 1.64), handle_low=(0.65, 0.78), handle_up=(1.22, 1.36),
                  src="door face from the lower-door handle tops triangulated in v0340+v0400+p2 (y=-1.745, residual "
                      "<2 cm, handles 3 cm proud); glass unit x 0.28-0.33..1.18-1.33, glass from z 0.83 (v0400, p2); "
                      "tall wood unit centre seam x 1.55-1.62, -X end x 2.0-2.1 (v0340 floor line and door face); "
                      "shelf z 1.23 (v0400); top 2.05 est. (above every view)"),
    side_table=dict(x0=-0.30, x1=0.28, depth=0.55, height=0.44,
                    src="square side table behind the real robot, against the S wall beside the display unit: top z "
                        "0.42-0.44 in p2; width from the user's photo of 2026-11-06 (top spans the 0.42 m panel left "
                        "of the whiteboard plus a third of that again), depth est. (looks square); orange top on a "
                        "thin aluminium frame, a bromeliad in a beige pot on it"),
    pedestal=dict(x0=2.03, x1=2.53, y0=-1.87, y1=-1.49, height=0.575,
                  src="white drawer pedestal, drawer face toward -X: face x=2.03, y -1.87..-1.49 back-projected in p1 "
                      "and v0340; depth est. It is the -Y end of the low credenza along the window, three drawers up to "
                      "its top (user photo 2026-11-06)"),
    sofa=dict(x0=-1.66, x1=0.62, y0=1.10, y1=1.95, seat_z=0.44, back_z=0.81, arm_z=0.62,
              src="foot + arm back-projection in v0160, leather point extents"),
    plant=dict(x=0.93, y=1.45, pot_r=0.19, pot_h=0.75, top=1.45, src="foliage point centroid + rim triangulation"),
    desk_east=dict(x0=0.575, x1=2.99, y0=-0.55, y1=0.33, top=0.76,
                   src="front corners triangulated (0.60,0.33,0.77)/(0.59,-0.52); back edge v0300/v0340 at z=0.75; "
                       "it runs from the task table to the E window dado (v0300/v0340, the orchid stands at the "
                       "window end; confirmed by the user 2026-11-06), 1 cm off the wall; near edge 1.5 cm toward "
                       "the task table, where p0 (taken from above it) puts it"),
    desk_return=dict(x0=2.03, x1=2.99, y0=-1.87, y1=-0.55, top=0.60, split_y=-1.49,
                     src="L return along the E window from the desk's -Y edge: a low credenza, lower than the desk "
                         "(the user, 2026-11-06; top z 0.59 measured in v0340), a wood cabinet with an open niche "
                         "next to the desk and the white drawer pedestal at the -Y end, front flush with the "
                         "pedestal face (user photo 2026-11-06)"),
    basket=dict(asset="Rigid/basket/00000", pos=(0.71, 0.12), yaw=92.0,
                src="the desk basket is this library twin (the user, 2026-11-06); long side across the desk, its "
                    "near rim on the desk edge in p0 (camera above it) and v0340"),
    desk_props=dict(orchid=(2.80, 0.18), tissue=(2.72, -0.30), plant=(2.80, -0.80), book=-1.20,
                    src="user photo 2026-11-06: orchid in a moss-topped white pot at the window end of the desk, "
                        "a lavender tissue box beside it, a small rubber plant on the return, a book on the E sill"),
    desk_west=dict(x0=-1.95, x1=-1.22, y0=-2.10, y1=-0.30, top=0.75, src="legs back-projected (-1.23..-1.34, -0.26..-0.44); near corner (-1.16,-0.32) at z=0.75. "
                   "The coarse second desk at x -2.62..-2.02 was dropped on request (2026-10-29)"),
    chairs=dict(west_a=(-1.45, -0.84, 90, "task"), west_b=(-1.50, 0.01, -135, "task"), door=(-2.55, 1.51, -150, "task"),
                corner=(1.25, 0.80, 124, "exec"), woman=(1.23, -0.94, 0, "task"),
                src="first build: star-base centers back-projected to the floor (v0040/v0160/v0480). Rework: corner hub "
                    "triangulated in v0300+p1 (residual 4 mm), facing the v0260/v0300 cameras, then 4 cm toward -Y off the NE "
                    "corner block; door, woman and west_b "
                    "hubs back-projected at z=0.1 in two or three views each (v0160/v0100, v0300/p1, v0100/v0480/v0040); "
                    "the door chair moved 13 cm toward -Y so its back clears the N wall and 0.40 m west with the W wall "
                    "(2026-11-06); west_a kept "
                    "(its back top triangulates to (-1.07,-0.81) in v0480+p0, as the first build). "
                    "task: mesh-back chair with T arms and a black base (v0040, v0100, v0160, v0480); exec: the padded "
                    "high-back chair with chrome arms and base by the plant (v0260, v0300, p4)"),
)

SUN_TO = np.array([-0.166, 0.732, 0.660])

# Uniform correction of the SfM metric scale (1.0 = 0.151 m per SfM unit). Set via --scale-correction
# once a real length is measured, e.g. measured_table_length / 1.20.
SCALE = 1.0

def lin(srgb):
    c = np.asarray(srgb, float) / 255
    return tuple(np.round(np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4), 4))


# Walls, cabinets and chairs: sRGB medians of the photos (named in the comment), used as albedo.
CABINET_WOOD_SRGB = (126, 84, 44)
DESK_WOOD_SRGB = (206, 137, 63)  # the former flat desk colour, kept for the photo colour match; grain from user photo  # lower doors, p3 (sunlit) and v0400 (shade)
# sofa seat medians v0160 (151, 91, 71), v0260 (145, 86, 66); hue moved ~4 deg toward yellow because the warm sun
# and RTX tone mapping rendered the plain median visibly redder than the photos
LEATHER_SRGB = (152, 96, 62)

# name: (diffuse linear RGB, roughness, metallic, opacity)
MATERIALS = {
    "table_white": ((0.78, 0.78, 0.76), 0.45, 0.0, 1.0),
    "frame_white": ((0.80, 0.80, 0.79), 0.35, 0.0, 1.0),
    "cap_gray": ((0.35, 0.36, 0.37), 0.5, 0.0, 1.0),
    "tissue": ((0.66, 0.60, 0.80), 0.35, 0.0, 1.0),  # diffuse from textures/tissue_print.png
    "tissue_slot": (lin((120, 96, 160)), 0.5, 0.0, 1.0),
    "tissue_paper": ((0.88, 0.88, 0.90), 0.9, 0.0, 0.92),
    "plush": ((0.42, 0.14, 0.045), 1.0, 0.0, 1.0),  # diffuse from textures/plush_fur.png
    "plush_dark": (lin((40, 24, 16)), 0.25, 0.0, 1.0),  # eyes and nose
    "steel": ((0.6, 0.6, 0.62), 0.25, 1.0, 1.0),
    "carpet": ((1.0, 1.0, 1.0), 0.95, 0.0, 1.0),
    "wall_beige": (lin((143, 126, 120)), 0.8, 0.0, 1.0),  # window-wall dado, v0160/v0260
    "wall_light": (lin((147, 138, 128)), 0.8, 0.0, 1.0),  # full-height panel beside the cabinets, p3/v0400
    "wall_panel": (lin((141, 138, 138)), 0.7, 0.0, 1.0),  # dado under the wood rail, p3/v0400
    "whiteboard": (lin((172, 182, 177)), 0.12, 0.0, 1.0),  # glass whiteboard above the rail, p3/v0400
    "skirting": (lin((51, 34, 26)), 0.5, 0.0, 1.0),  # p3
    "seam": ((0.02, 0.02, 0.02), 0.9, 0.0, 1.0),
    "sill_white": (lin((180, 180, 184)), 0.4, 0.0, 1.0),  # v0160
    "spandrel": (lin((62, 61, 62)), 0.5, 0.0, 1.0),  # v0160/v0260
    "column_clad": (lin((209, 200, 185)), 0.6, 0.0, 1.0),  # NE corner column, v0260
    "mullion": ((0.06, 0.06, 0.065), 0.4, 0.3, 1.0),
    "leather": (lin(LEATHER_SRGB), 0.3, 0.0, 1.0),  # diffuse from textures/leather.png
    "leather_dark": (lin((96, 52, 34)), 0.4, 0.0, 1.0),  # buttons and piping, the shaded seams of v0160
    "pot_white": (lin((222, 220, 214)), 0.22, 0.0, 1.0),  # glazed pot
    "soil": (lin((25, 26, 14)), 1.0, 0.0, 1.0),  # v0260
    "stem": (lin((52, 74, 30)), 0.4, 0.0, 1.0),
    "leaf": (lin((45, 68, 24)), 0.3, 0.0, 1.0),  # glossy ZZ leaflets; v0160/v0260 medians (29-38, 40-46, 12-22) in shade
    "chair_black": (lin((25, 22, 23)), 0.45, 0.0, 1.0),  # padded high-back chair, v0260
    "chair_seat": (lin((39, 42, 53)), 0.9, 0.0, 1.0),  # task-chair seat fabric, v0480
    "chair_mesh": (lin((40, 41, 45)), 0.8, 0.0, 0.6),  # task-chair back mesh, lets the room through (v0100)
    "chair_nylon": ((0.02, 0.02, 0.022), 0.4, 0.0, 1.0),
    "chrome": ((0.55, 0.55, 0.57), 0.2, 1.0, 1.0),
    "desk_wood": (lin(DESK_WOOD_SRGB), 0.45, 0.0, 1.0),  # diffuse from textures/desk_wood.png
    "cabinet_wood": (lin(CABINET_WOOD_SRGB), 0.5, 0.0, 1.0),  # diffuse from textures/cabinet_wood.png
    "plinth": (lin((73, 49, 30)), 0.6, 0.0, 1.0),  # p3
    "handle_steel": ((0.55, 0.55, 0.56), 0.3, 1.0, 1.0),
    "pedestal_white": (lin((190, 190, 186)), 0.5, 0.0, 1.0),
    "glass": ((0.55, 0.60, 0.60), 0.05, 0.0, 0.25),
    "frosted": ((0.78, 0.80, 0.80), 0.6, 0.0, 0.8),  # whole W wall and door: milky film glass (v0160, p0, v0100)
    "tv_black": ((0.01, 0.01, 0.012), 0.15, 0.0, 1.0),
    "wood_strip": (lin((84, 56, 38)), 0.45, 0.0, 1.0),  # rail under the TV, p3
    "aluminium": ((0.62, 0.62, 0.63), 0.35, 1.0, 1.0),  # side-table frame, user photo 2026-11-06
    "pot_beige": (lin((196, 188, 172)), 0.5, 0.0, 1.0),
    "leaf_bright": (lin((78, 118, 44)), 0.35, 0.0, 1.0),  # bromeliad
    "bract_orange": (lin((222, 104, 48)), 0.5, 0.0, 1.0),
    "moss": (lin((70, 120, 40)), 1.0, 0.0, 1.0),
    "orchid_pink": (lin((176, 40, 150)), 0.6, 0.0, 1.0),
    "book_cover": (lin((150, 120, 80)), 0.6, 0.0, 1.0),
}

TEXTURED = {"carpet": "carpet_tile.png", "cabinet_wood": "cabinet_wood.png", "desk_wood": "desk_wood.png", "leather": "leather.png",
            "tissue": "tissue_print.png", "plush": "plush_fur.png"}
WOOD_TILE_M = 0.6  # cabinet_wood.png covers 0.6 x 0.6 m, grain along v

PHYS = {"default": (0.5, 0.45, 0.0), "table_white": (0.5, 0.45, 0.0), "carpet": (0.8, 0.7, 0.0)}


# ----------------------------------------------------------------------------- geometry helpers
def T(x=0.0, y=0.0, z=0.0, yaw=0.0):
    m = trimesh.transformations.rotation_matrix(math.radians(yaw), [0, 0, 1])
    m[:3, 3] = [x, y, z]
    return m


def box(cx, cy, z0, sx, sy, sz, yaw=0.0):
    return trimesh.creation.box(extents=[sx, sy, sz], transform=T(cx, cy, z0 + sz / 2, yaw))


def box_xyz(x0, x1, y0, y1, z0, z1):
    return box((x0 + x1) / 2, (y0 + y1) / 2, z0, x1 - x0, y1 - y0, z1 - z0)


def cyl(cx, cy, z0, r, h, sections=32):
    return trimesh.creation.cylinder(radius=r, height=h, sections=sections, transform=T(cx, cy, z0 + h / 2))


def ellipsoid(c, radii, subdiv=3):
    s = trimesh.creation.icosphere(subdivisions=subdiv)
    s.apply_scale(radii)
    s.apply_translation(c)
    return s


def quad(p0, p1, p2, p3):
    return trimesh.Trimesh(vertices=[p0, p1, p2, p3], faces=[[0, 1, 2], [0, 2, 3]], process=False)


def rounded_slab(length, width, r, z0, z1):
    poly = sbox(-length / 2 + r, -width / 2 + r, length / 2 - r, width / 2 - r).buffer(r, quad_segs=8)
    m = trimesh.creation.extrude_polygon(poly, z1 - z0)
    m.apply_translation([0, 0, z0])
    return m


def planar_uv(tile_m):
    """UV callback for Layer.mesh: each triangle projected on its dominant plane, `tile_m` metres per unit;
    vertical faces get v = z (wood grain runs up the doors)."""
    def uv(fv):
        tri = fv.reshape(-1, 3, 3)
        ax = np.repeat(np.abs(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])).argmax(1), 3)[:, None]
        return np.where(ax == 0, fv[:, [1, 2]], np.where(ax == 1, fv[:, [0, 2]], fv[:, [0, 1]])) / tile_m
    return uv


def sheet(f, nu, nv, thick):
    """Closed thin shell over the surface f(u, v) -> xyz, u, v in [0, 1], thickened by `thick` toward -Y."""
    U, V = np.meshgrid(np.linspace(0, 1, nu), np.linspace(0, 1, nv), indexing="ij")
    P = np.array([f(u, v) for u, v in zip(U.ravel(), V.ravel())])
    n = len(P)
    faces = []
    for i in range(nu - 1):
        for j in range(nv - 1):
            a, b, c, d = i * nv + j, (i + 1) * nv + j, (i + 1) * nv + j + 1, i * nv + j + 1
            faces += [[a, b, c], [a, c, d], [a + n, c + n, b + n], [a + n, d + n, c + n]]
    ring = ([i * nv for i in range(nu)] + [(nu - 1) * nv + j for j in range(1, nv)]
            + [i * nv + nv - 1 for i in range(nu - 2, -1, -1)] + [j for j in range(nv - 2, 0, -1)])
    for a, b in zip(ring, ring[1:] + ring[:1]):
        faces += [[a, b, b + n], [a, b + n, a + n]]
    m = trimesh.Trimesh(np.vstack([P, P + [0.0, -thick, 0.0]]), faces, process=False)
    m.fix_normals()
    return m, P[ring]


def tube(points, r, closed=False, sections=8):
    pts = list(points) + ([points[0]] if closed else [])
    return trimesh.util.concatenate([trimesh.creation.cylinder(radius=r, segment=[a, b], sections=sections)
                                     for a, b in zip(pts[:-1], pts[1:])])


def revolve(profile, sections=48):
    return trimesh.creation.revolve(profile, sections=sections)


# ----------------------------------------------------------------------------- USD helpers
class Layer:
    def __init__(self, path, root):
        self.path = path
        self.stage = Usd.Stage.CreateNew(str(path))
        UsdGeom.SetStageUpAxis(self.stage, UsdGeom.Tokens.z)
        UsdGeom.SetStageMetersPerUnit(self.stage, 1.0)
        UsdPhysics.SetStageKilogramsPerUnit(self.stage, 1.0)
        self.root = UsdGeom.Xform.Define(self.stage, f"/{root}")
        self.stage.SetDefaultPrim(self.root.GetPrim())
        self.rootpath = f"/{root}"
        self.mats = {}
        self.pmats = {}
        self.tex_rel = "./textures" if path.parent == OUT else "../textures"

    def material(self, key):
        if key in self.mats:
            return self.mats[key]
        color, rough, metal, opacity = MATERIALS[key]
        mat = UsdShade.Material.Define(self.stage, f"{self.rootpath}/Looks/{key}")
        sh = UsdShade.Shader.Define(self.stage, f"{self.rootpath}/Looks/{key}/Shader")
        sh.CreateIdAttr("UsdPreviewSurface")
        sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(rough)
        sh.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(metal)
        if opacity < 1.0:
            sh.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(opacity)
            sh.CreateInput("ior", Sdf.ValueTypeNames.Float).Set(1.49)
        tex_file = TEXTURED.get(key)
        if tex_file:
            st = UsdShade.Shader.Define(self.stage, f"{self.rootpath}/Looks/{key}/stReader")
            st.CreateIdAttr("UsdPrimvarReader_float2")
            st.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("st")
            st.CreateOutput("result", Sdf.ValueTypeNames.Float2)
            tx = UsdShade.Shader.Define(self.stage, f"{self.rootpath}/Looks/{key}/Texture")
            tx.CreateIdAttr("UsdUVTexture")
            tx.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(f"{self.tex_rel}/{tex_file}")
            tx.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("sRGB")
            tx.CreateInput("wrapS", Sdf.ValueTypeNames.Token).Set("repeat")
            tx.CreateInput("wrapT", Sdf.ValueTypeNames.Token).Set("repeat")
            tx.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(st.ConnectableAPI(), "result")
            tx.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
            sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(tx.ConnectableAPI(), "rgb")
        else:
            sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*color))
        mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
        self.mats[key] = mat
        return mat

    def phys_material(self, key, fr=None):
        tag = key if fr is None else f"{key}_{fr[0]:.2f}_{fr[1]:.2f}".replace(".", "p")
        if tag in self.pmats:
            return self.pmats[tag]
        sf, df, rs = PHYS.get(key, PHYS["default"]) if fr is None else (fr[0], fr[1], 0.0)
        pm = UsdShade.Material.Define(self.stage, f"{self.rootpath}/PhysicsMaterials/{tag}")
        api = UsdPhysics.MaterialAPI.Apply(pm.GetPrim())
        api.CreateStaticFrictionAttr(sf)
        api.CreateDynamicFrictionAttr(df)
        api.CreateRestitutionAttr(rs)
        self.pmats[tag] = pm
        return pm

    def mesh(self, path, m, mat=None, smooth=False, uv=None, guide=False):
        m = m.copy()
        if smooth:
            m.merge_vertices()
        um = UsdGeom.Mesh.Define(self.stage, f"{self.rootpath}/{path}")
        pts = (m.vertices * SCALE).astype(np.float32)
        um.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(pts))
        um.CreateFaceVertexCountsAttr(Vt.IntArray([3] * len(m.faces)))
        um.CreateFaceVertexIndicesAttr(Vt.IntArray(m.faces.reshape(-1).tolist()))
        um.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
        um.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(*map(float, pts.min(0))), Gf.Vec3f(*map(float, pts.max(0)))]))
        if smooth:
            um.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(m.vertex_normals.astype(np.float32)))
            um.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
        else:
            fn = np.repeat(m.face_normals, 3, axis=0).astype(np.float32)
            um.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(fn))
            um.SetNormalsInterpolation(UsdGeom.Tokens.faceVarying)
        if uv is not None:
            fv = m.vertices[m.faces.reshape(-1)]
            st = uv(fv).astype(np.float32)
            pv = UsdGeom.PrimvarsAPI(um).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray,
                                                       UsdGeom.Tokens.faceVarying)
            pv.Set(Vt.Vec2fArray.FromNumpy(st))
        if guide:
            um.CreatePurposeAttr(UsdGeom.Tokens.guide)
        elif mat:
            UsdShade.MaterialBindingAPI.Apply(um.GetPrim()).Bind(self.material(mat))
        return um

    def collider(self, path, m, approx="convexHull", pkey="default", fr=None):
        um = self.mesh(path, m, guide=True)
        prim = um.GetPrim()
        UsdPhysics.CollisionAPI.Apply(prim)
        UsdPhysics.MeshCollisionAPI.Apply(prim).CreateApproximationAttr(approx)
        UsdShade.MaterialBindingAPI.Apply(prim).Bind(self.phys_material(pkey, fr),
                                                     UsdShade.Tokens.weakerThanDescendants, "physics")
        return um

    def save(self):
        self.stage.GetRootLayer().Save()


# ----------------------------------------------------------------------------- textures
def wood_texture(mean_srgb, size=512, seed=7, grain_amp=0.035):
    """Tileable straight-grain veneer, sRGB mean = mean_srgb; grain along image rows' normal (v)."""
    rng = np.random.default_rng(seed)
    u = np.arange(size) / size
    grain = sum(rng.normal() / f * np.sin(2 * np.pi * (f * u + rng.uniform())) for f in range(6, 120))
    drift = sum(rng.normal() / f * np.sin(2 * np.pi * (f * u + rng.uniform())) for f in (1, 2))
    shift = (np.arange(size)[None, :] + 3 * drift[:, None]).astype(int) % size
    g = grain[shift]
    g = (g - g.mean()) / g.std()
    fine = cv2.GaussianBlur(np.pad(rng.normal(size=(size, size)), 32, mode="wrap"), (0, 0), sigmaX=0.7, sigmaY=8)
    fine = fine[32:-32, 32:-32]
    shade = 1 + grain_amp * g + 0.25 * fine
    rgb = np.asarray(mean_srgb, float)[None, None, :] * shade[..., None]
    rgb *= np.asarray(mean_srgb, float) / rgb.reshape(-1, 3).mean(0)
    return np.clip(rgb[..., ::-1], 0, 255).astype(np.uint8)


def leather_texture(mean_srgb, size=512, seed=11):
    """Tileable pebbled grain over a soft mottle, sRGB mean = mean_srgb."""
    rng = np.random.default_rng(seed)

    def wrap_blur(a, sx, sy=None):
        return cv2.GaussianBlur(np.pad(a, 48, mode="wrap"), (0, 0), sigmaX=sx, sigmaY=sy or sx)[48:-48, 48:-48]

    pebble = wrap_blur(rng.normal(size=(size, size)), 1.6)
    mottle = wrap_blur(rng.normal(size=(size, size)), 24)
    shade = 1 + 0.015 * pebble / pebble.std() + 0.02 * mottle / mottle.std()
    rgb = np.asarray(mean_srgb, float)[None, None, :] * shade[..., None]
    rgb *= np.asarray(mean_srgb, float) / rgb.reshape(-1, 3).mean(0)
    return np.clip(rgb[..., ::-1], 0, 255).astype(np.uint8)


TISSUE_LAVENDER_SRGB = (204, 184, 230)  # print medians in p0 / p2 (200-207, 182-186, 225-236)
TISSUE_LOGO_SRGB = (70, 78, 128)  # the dark oval brand mark, p0 / p2
PLUSH_SRGB = (172, 110, 64)  # between the shaded (144, 96, 57, p0) and sunlit (214, 139, 80, p2) fur medians


def tissue_print_texture(size=512, seed=5):
    """One side of the soft tissue pack: white film with a lavender floral print rising from the bottom, the dark
    oval brand mark in the middle; v > 0.85 stays white (the top faces map there, see tissue_uv)."""
    rng = np.random.default_rng(seed)
    img = np.full((size, size, 3), 240.0)
    v = 1 - np.arange(size)[:, None] / size  # image row 0 is v = 1
    u = np.arange(size)[None, :] / size
    wave = 0.66 + 0.07 * np.sin(2 * np.pi * (2 * u + 0.1)) + 0.03 * np.sin(2 * np.pi * (5 * u + 0.4))
    wash = np.clip((wave - v) / 0.10, 0, 1)[..., None] * (0.70 + 0.30 * np.clip((0.35 - v) / 0.35, 0, 1))[..., None]
    img = img * (1 - wash) + np.array(TISSUE_LAVENDER_SRGB, float) * wash
    for _ in range(70):
        cx, cy, r = rng.uniform(0, size), rng.uniform(0.15 * size, size), rng.uniform(6, 18)
        petal = (236, 214, 250) if rng.uniform() < 0.7 else (214, 176, 236)
        for k in range(5):
            a = 2 * np.pi * k / 5 + rng.uniform()
            cv2.ellipse(img, (int(cx + r * np.cos(a)), int(cy + r * np.sin(a))), (int(r * 0.7), int(r * 0.4)),
                        np.degrees(a), 0, 360, petal, -1, cv2.LINE_AA)
        cv2.circle(img, (int(cx), int(cy)), int(r * 0.3), (190, 150, 226), -1, cv2.LINE_AA)
    c = (int(size * 0.42), int(size * 0.47))
    cv2.ellipse(img, c, (int(size * 0.12), int(size * 0.085)), 0, 0, 360, TISSUE_LOGO_SRGB, -1, cv2.LINE_AA)
    cv2.ellipse(img, (c[0] - int(size * 0.03), c[1] - int(size * 0.02)), (int(size * 0.035), int(size * 0.022)), 0, 0,
                360, (240, 240, 248), -1, cv2.LINE_AA)
    cv2.line(img, (c[0] - int(size * 0.06), c[1] + int(size * 0.035)), (c[0] + int(size * 0.07), c[1] + int(size * 0.035)),
             (240, 240, 248), max(2, size // 128), cv2.LINE_AA)
    m = (int(size * 0.64), int(size * 0.46))
    cv2.circle(img, m, int(size * 0.075), (226, 196, 238), -1, cv2.LINE_AA)
    cv2.circle(img, m, int(size * 0.075), (150, 110, 196), max(2, size // 170), cv2.LINE_AA)
    for dx in (-1, 1):
        cv2.circle(img, (m[0] + dx * int(size * 0.025), m[1] - int(size * 0.01)), max(2, size // 100), (70, 60, 110), -1,
                   cv2.LINE_AA)
    img[: int(0.15 * size)] = 242.0
    return np.clip(cv2.GaussianBlur(img, (0, 0), 0.8)[..., ::-1], 0, 255).astype(np.uint8)


def fur_texture(mean_srgb, size=512, seed=13):
    """Tileable short pile: fine streaks along v over a soft mottle, sRGB mean = mean_srgb."""
    rng = np.random.default_rng(seed)

    def wrap_blur(a, sx, sy):
        return cv2.GaussianBlur(np.pad(a, 48, mode="wrap"), (0, 0), sigmaX=sx, sigmaY=sy)[48:-48, 48:-48]

    pile = wrap_blur(rng.normal(size=(size, size)), 0.8, 3.5)
    mottle = wrap_blur(rng.normal(size=(size, size)), 20, 20)
    shade = 1 + 0.16 * pile / pile.std() + 0.06 * mottle / mottle.std()
    rgb = np.asarray(mean_srgb, float)[None, None, :] * shade[..., None]
    rgb *= np.asarray(mean_srgb, float) / rgb.reshape(-1, 3).mean(0)
    return np.clip(rgb[..., ::-1], 0, 255).astype(np.uint8)


def build_textures():
    """Copy the packaged texture sources; regenerate them from the observation analysis only if missing."""
    TEX.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(TEX / "cabinet_wood.png"), wood_texture(CABINET_WOOD_SRGB))
    cv2.imwrite(str(TEX / "desk_wood.png"), wood_texture(DESK_WOOD_SRGB, seed=3, grain_amp=0.06))
    cv2.imwrite(str(TEX / "leather.png"), leather_texture(LEATHER_SRGB))
    cv2.imwrite(str(TEX / "tissue_print.png"), tissue_print_texture())
    cv2.imwrite(str(TEX / "plush_fur.png"), fur_texture(PLUSH_SRGB))
    src = HERE / "texture_src"
    if (src / "carpet_tile.png").exists():
        shutil.copy(src / "carpet_tile.png", TEX / "carpet_tile.png")
        return
    sys.path.insert(0, str(OBS / "work"))
    from carpet import rectify
    tile = rectify("v0040", -1.15, 0.70, 0.5, px=560).astype(np.float32)
    g = cv2.GaussianBlur(tile, (0, 0), 60)
    tile = tile / np.maximum(g, 1) * g.reshape(-1, 3).mean(0)
    blend = 48
    w = np.linspace(0, 1, blend)[None, :, None]
    out = tile[:, :-blend].copy()
    out[:, :blend] = tile[:, :blend] * w + tile[:, -blend:] * (1 - w)
    out = cv2.resize(out, (512, 512))
    cv2.imwrite(str(TEX / "carpet_tile.png"), np.clip(out, 0, 255).astype(np.uint8))


# ----------------------------------------------------------------------------- scene parts
def window_wall(L, name, axis, fixed, a0, a1, sill_z, band_top, H, pitch, inward, seams=()):
    """Window wall along `axis` ('x' or 'y') at coordinate `fixed`; inward = +1/-1 normal toward room."""
    def bx(u0, u1, d0, d1, z0, z1):
        if axis == "x":
            return box_xyz(u0, u1, fixed + inward * d1, fixed + inward * d0, z0, z1) if inward < 0 else \
                box_xyz(u0, u1, fixed + inward * d0, fixed + inward * d1, z0, z1)
        return box_xyz(fixed + inward * d1, fixed + inward * d0, u0, u1, z0, z1) if inward < 0 else \
            box_xyz(fixed + inward * d0, fixed + inward * d1, u0, u1, z0, z1)

    L.mesh(f"{name}/lower", bx(a0, a1, -0.12, 0.0, 0.0, sill_z - 0.04), "wall_beige", uv=planar_uv(1.0))
    for k, u in enumerate(seams):
        L.mesh(f"{name}/seam_{k}", bx(u - 0.002, u + 0.002, 0.0, 0.002, 0.0, sill_z - 0.04), "seam")
    L.mesh(f"{name}/sill", bx(a0, a1, -0.12, 0.10, sill_z - 0.04, sill_z), "sill_white")
    L.mesh(f"{name}/spandrel", bx(a0, a1, -0.10, -0.02, sill_z, band_top), "spandrel")
    for k, u in enumerate(np.arange(a0, a1 + 1e-6, pitch)):
        L.mesh(f"{name}/mullion_{k}", bx(max(a0, u - 0.03), min(a1, u + 0.03), -0.10, -0.02, band_top, H), "mullion")
    L.mesh(f"{name}/mullion_end", bx(a1 - 0.06, a1, -0.10, -0.02, band_top, H), "mullion")
    L.mesh(f"{name}/head", bx(a0, a1, -0.10, -0.02, H - 0.10, H), "mullion")


def add_room(L):
    r = LAYOUT["room"]
    X0, X1, Y0, Y1, H = r["x0"], r["x1"], r["y0"], r["y1"], r["height"]
    L.mesh("Floor", quad([X0, Y0, 0], [X1, Y0, 0], [X1, Y1, 0], [X0, Y1, 0]), "carpet",
           uv=lambda fv: fv[:, :2] / 0.5)
    L.collider("Colliders/floor", box_xyz(X0 - 1, X1 + 1, Y0 - 1, Y1 + 1, -0.10, 0.0), pkey="carpet")
    nw, ne, ew = LAYOUT["north_window"], LAYOUT["ne_block"], LAYOUT["east_window"]
    window_wall(L, "WallN", "x", Y1, X0, nw["x1"], nw["sill_z"], nw["band_top"], H, nw["mullion_pitch"], -1,
                nw["seams"])
    L.mesh("NECornerBlock", box_xyz(ne["x0"], X1 + 0.12, ne["y0"], Y1 + 0.12, 0.0, H), "column_clad")
    window_wall(L, "WallE", "y", X1, ew["y0"], ew["y1"], ew["sill_z"], ew["band_top"], H, 1.30, -1)
    L.mesh("WallE/solid_south", box_xyz(X1, X1 + 0.12, Y0, ew["y0"], 0.0, H), "wall_light", uv=planar_uv(1.0))
    tv, cb, sw = LAYOUT["tv"], LAYOUT["cabinets"], LAYOUT["south_wall"]
    bx1, (r0, r1), sk = sw["board_x1"], sw["rail"], sw["skirting"]
    L.mesh("WallS/wall", box_xyz(X0, X1, Y0 - 0.10, Y0, 0.0, H), "wall_light", uv=planar_uv(1.0))
    L.mesh("WallS/whiteboard", box_xyz(X0, bx1, Y0, Y0 + 0.008, r1, sw["board_top"]), "whiteboard")
    L.mesh("WallS/wood_strip", box_xyz(X0, bx1, Y0, Y0 + 0.025, r0, r1), "wood_strip")
    L.mesh("WallS/dado", box_xyz(X0, bx1, Y0, Y0 + 0.008, sk, r0), "wall_panel")
    for k, x in enumerate(np.arange(sw["seam_x"], X0, -sw["seam_pitch"])):
        L.mesh(f"WallS/dado_seam_{k}", box_xyz(x - 0.002, x + 0.002, Y0 + 0.008, Y0 + 0.010, sk, r0), "seam")
    L.mesh("WallS/skirting", box_xyz(X0, cb["x0"], Y0, Y0 + 0.012, 0.0, sk), "skirting")
    L.mesh("WallS/tv", box_xyz(tv["x0"], tv["x1"], Y0 + 0.01, Y0 + 0.06, tv["z0"], tv["z1"]), "tv_black")
    add_cabinets(L, Y0)
    d = LAYOUT["door"]
    add_west_wall(L, d, X0, Y0, Y1, H)
    bn, pd = LAYOUT["side_table"], LAYOUT["pedestal"]
    for nm, b in {"wallN": (X0, X1, Y1, Y1 + 0.12, 0.0, H), "wallS": (X0, X1, Y0 - 0.12, Y0, 0.0, H),
                  "wallE": (X1, X1 + 0.12, Y0, Y1, 0.0, H), "wallW": (X0 - 0.05, X0, Y0, Y1, 0.0, H),
                  "ne_block": (ne["x0"], X1, ne["y0"], Y1, 0.0, H),
                  "cabinets": (cb["x0"], cb["x1"], Y0, cb["front_y"], 0.0, cb["height"]),
                  "side_table": (bn["x0"], bn["x1"], Y0, Y0 + bn["depth"], 0.0, bn["height"]),
                  "pedestal": (pd["x0"], pd["x1"], pd["y0"], pd["y1"], 0.0, pd["height"])}.items():
        L.collider(f"Colliders/{nm}", box_xyz(*b))


def handle(x, y_face, z0, z1):
    """Bar pull standing 30 mm proud of a door face at y_face (doors face +Y)."""
    parts = [box_xyz(x - 0.006, x + 0.006, y_face + 0.018, y_face + 0.030, z0, z1)]
    for z in (z0 + 0.012, z1 - 0.027):
        parts.append(box_xyz(x - 0.005, x + 0.005, y_face, y_face + 0.018, z, z + 0.015))
    return trimesh.util.concatenate(parts)


def add_west_wall(L, d, X0, Y0, Y1, H):
    """Frosted partition, transom and white-framed frosted door with lever handle and card reader."""
    y0, y1, dh, st = d["y0"], d["y1"], d["height"], d["stile"]
    L.mesh("WallW/glass_south", box_xyz(X0 - 0.02, X0, Y0, y0, 0.0, H), "frosted")
    L.mesh("WallW/transom", box_xyz(X0 - 0.02, X0, y0, y1, dh, H), "frosted")
    L.mesh("WallW/corner_wall", box_xyz(X0 - 0.05, X0, y1, Y1, 0.0, H), "wall_light", uv=planar_uv(1.0))
    for k, y in enumerate([Y0 + 0.02, y0, y1]):
        L.mesh(f"WallW/post_{k}", box_xyz(X0 - 0.05, X0 + 0.01, y - 0.025, y + 0.025, 0.0, H), "frame_white")
    L.mesh("WallW/base", box_xyz(X0 - 0.05, X0 + 0.01, Y0, y0, 0.0, 0.08), "frame_white")
    L.mesh("WallW/head", box_xyz(X0 - 0.05, X0 + 0.01, y0, y1, dh, dh + 0.05), "frame_white")
    a, b = y0 + 0.04, y1 - 0.04  # door leaf
    xf0, xf1 = X0 - 0.04, X0 + 0.01
    z_clear0, z_clear1 = d["clear_z"]
    L.mesh("WallW/door_stile_s", box_xyz(xf0, xf1, a, a + st, 0.0, dh), "frame_white")
    L.mesh("WallW/door_stile_n", box_xyz(xf0, xf1, b - st, b, 0.0, dh), "frame_white")
    L.mesh("WallW/door_rail_top", box_xyz(xf0, xf1, a + st, b - st, dh - st, dh), "frame_white")
    L.mesh("WallW/door_rail_low", box_xyz(xf0, xf1, a + st, b - st, 0.0, d["rail_low"]), "frame_white")
    L.mesh("WallW/door_pane_clear", box_xyz(X0 - 0.025, X0 - 0.005, a + st, b - st, d["rail_low"], z_clear1), "glass")
    L.mesh("WallW/door_pane", box_xyz(X0 - 0.025, X0 - 0.005, a + st, b - st, z_clear1, dh - st), "frosted")
    yh, (zh, zr) = b - st / 2, d["handle"]
    L.mesh("WallW/door_handle", trimesh.util.concatenate([
        box_xyz(xf1, xf1 + 0.045, yh - 0.012, yh + 0.012, zh - 0.012, zh + 0.012),
        box_xyz(xf1 + 0.035, xf1 + 0.055, yh - 0.13, yh + 0.012, zh - 0.010, zh + 0.010)]), "handle_steel")
    L.mesh("WallW/door_reader", box_xyz(xf1, xf1 + 0.018, yh - 0.02, yh + 0.02, zr, zr + 0.10), "tv_black")


def add_cabinets(L, Y0):
    """South-wall storage: a display unit (glass upper doors, x0..x_split) and a tall wood unit (x_split..x1), both
    with wood lower doors and a recessed plinth; the side table behind the real robot; the white drawer pedestal
    past the tall unit's +X end, under the desk return."""
    c = LAYOUT["cabinets"]
    yf, yc = c["front_y"], c["front_y"] - 0.02  # door face, carcass front (20 mm doors)
    zp, zm, zt, t, gap = c["plinth"], c["split_z"], c["height"], 0.018, 0.003
    xg0, xg1, xt1 = c["x0"], c["x_split"], c["x1"]
    wood = dict(uv=planar_uv(WOOD_TILE_M))
    L.mesh("Cabinets/plinth", box_xyz(xg0 + 0.02, xt1 - 0.02, Y0, yf - 0.045, 0.0, zp), "plinth")
    L.mesh("Cabinets/tall/carcass", box_xyz(xg1, xt1, Y0, yc, zp, zt), "cabinet_wood", **wood)
    L.mesh("Cabinets/display/carcass_lower", box_xyz(xg0, xg1, Y0, yc, zp, zm), "cabinet_wood", **wood)
    shell = [box_xyz(xg0, xg1, Y0, Y0 + t, zm, zt), box_xyz(xg0, xg0 + t, Y0, yc, zm, zt),
             box_xyz(xg1 - t, xg1, Y0, yc, zm, zt), box_xyz(xg0, xg1, Y0, yc, zt - t, zt)]
    shell += [box_xyz(xg0 + t, xg1 - t, Y0 + t, yc - 0.03, z - t / 2, z + t / 2) for z in c["shelves"]]
    L.mesh("Cabinets/display/shell", trimesh.util.concatenate(shell), "cabinet_wood", **wood)

    def door(path, x0, x1, z0, z1):
        L.mesh(path, box_xyz(x0 + gap, x1 - gap, yc, yf, z0 + gap, z1 - gap), "cabinet_wood", **wood)

    handles, fw = [], 0.035
    for unit, (a, b) in {"display": (xg0, xg1), "tall": (xg1, xt1)}.items():
        m = (a + b) / 2
        for side, (u0, u1) in (("p", (a, m)), ("n", (m, b))):
            door(f"Cabinets/{unit}/door_low_{side}", u0, u1, zp, zm)
            if unit == "tall":
                door(f"Cabinets/{unit}/door_up_{side}", u0, u1, zm, zt)
            else:
                g0, g1, z0, z1 = u0 + gap, u1 - gap, zm + gap, zt - gap
                frame = [box_xyz(g0, g0 + fw, yc, yf, z0, z1), box_xyz(g1 - fw, g1, yc, yf, z0, z1),
                         box_xyz(g0, g1, yc, yf, z0, z0 + fw), box_xyz(g0, g1, yc, yf, z1 - fw, z1)]
                L.mesh(f"Cabinets/{unit}/door_frame_{side}", trimesh.util.concatenate(frame), "frame_white")
                L.mesh(f"Cabinets/{unit}/door_glass_{side}",
                       box_xyz(g0 + fw, g1 - fw, yc + 0.008, yc + 0.012, z0 + fw, z1 - fw), "glass")
        for s in (-1, 1):
            handles += [handle(m + s * 0.03, yf, *c["handle_low"]), handle(m + s * 0.03, yf, *c["handle_up"])]
    L.mesh("Cabinets/handles", trimesh.util.concatenate(handles), "handle_steel")

    add_side_table(L, Y0)

    pd = LAYOUT["pedestal"]
    x0, x1, py0, py1, h = pd["x0"], pd["x1"], pd["y0"], pd["y1"], pd["height"]
    L.mesh("Pedestal/body", box_xyz(x0 + 0.02, x1, py0, py1, 0.03, h - 0.02), "pedestal_white")
    fronts, knobs = [], []
    for z0, z1 in ((0.03, 0.25), (0.25, 0.42), (0.42, h - 0.02)):
        fronts.append(box_xyz(x0, x0 + 0.02, py0 + gap, py1 - gap, z0 + gap, z1 - gap))
        knobs.append(box_xyz(x0 - 0.02, x0, (py0 + py1) / 2 - 0.01, (py0 + py1) / 2 + 0.01, z1 - 0.06, z1 - 0.04))
    L.mesh("Pedestal/drawers", trimesh.util.concatenate(fronts), "pedestal_white")
    L.mesh("Pedestal/knobs", trimesh.util.concatenate(knobs), "chair_nylon")
    L.mesh("Pedestal/casters", trimesh.util.concatenate(
        [cyl(x, y, 0.0, 0.02, 0.03, 12) for x in (x0 + 0.05, x1 - 0.05) for y in (py0 + 0.05, py1 - 0.05)]),
        "chair_nylon")


def add_side_table(L, Y0):
    """Square side table: 35 mm orange top on an aluminium frame (25 mm legs, apron under the top), and a bromeliad
    (strap-leaf rosette with an orange centre) in a small beige pot."""
    st = LAYOUT["side_table"]
    x0, x1, y0, y1, h = st["x0"], st["x1"], Y0 + 0.01, Y0 + 0.01 + st["depth"], st["height"]
    L.mesh("SideTable/top", rbox(x0, x1, y0, y1, h - 0.035, h, 0.004), "desk_wood", uv=wood_uv(True))
    a, leg = 0.02, 0.025
    frame = [box_xyz(x, x + leg, y, y + leg, 0.0, h - 0.035) for x in (x0 + a, x1 - a - leg) for y in (y0 + a, y1 - a - leg)]
    frame += [box_xyz(x0 + a, x1 - a, y, y + 0.012, h - 0.065, h - 0.035) for y in (y0 + a, y1 - a - 0.012)]
    frame += [box_xyz(x, x + 0.012, y0 + a, y1 - a, h - 0.065, h - 0.035) for x in (x0 + a, x1 - a - 0.012)]
    L.mesh("SideTable/frame", trimesh.util.concatenate(frame), "aluminium")
    cx, cy = (x0 + x1) / 2 + 0.02, (y0 + y1) / 2 + 0.03
    pot = revolve(np.array([[0, 0], [0.055, 0], [0.068, 0.11], [0.062, 0.11], [0.058, 0.095], [0, 0.095]]), 32)
    pot.apply_translation([cx, cy, h])
    L.mesh("SideTable/pot", pot, "pot_beige", smooth=True)
    rng = np.random.default_rng(7)
    leaves, zc = [], h + 0.095
    for k in range(16):
        a = 2 * math.pi * k / 16 + rng.normal(0, 0.15)
        out = np.array([math.cos(a), math.sin(a), 0.0])
        rise = math.radians(rng.uniform(30, 65))
        lf = leaflet(rng.uniform(0.17, 0.24), 0.035, 9)
        leaves.append(placed(lf, math.cos(rise) * out + [0, 0, math.sin(rise)], np.array([0, 0, 1.0]) - out,
                             [cx, cy, zc]))
    L.mesh("SideTable/bromeliad", trimesh.util.concatenate(leaves), "leaf_bright")
    L.mesh("SideTable/bract", trimesh.util.concatenate(
        [ellipsoid([cx + 0.012 * math.cos(a), cy + 0.012 * math.sin(a), zc + 0.035], [0.012, 0.012, 0.03], 1)
         for a in np.linspace(0, 2 * math.pi, 6, endpoint=False)]), "bract_orange")


def add_desk_props(L, top, low_top):
    """Window-end desk props from the user's photo; visual only (out of the robot's reach, no colliders)."""
    dp, ew = LAYOUT["desk_props"], LAYOUT["east_window"]
    ox, oy = dp["orchid"]
    pot = revolve(np.array([[0, 0], [0.05, 0], [0.065, 0.10], [0.058, 0.10], [0, 0.09]]), 32)
    pot.apply_translation([ox, oy, top])
    L.mesh("DeskProps/orchid_pot", pot, "pot_white", smooth=True)
    L.mesh("DeskProps/orchid_moss", ellipsoid([ox, oy, top + 0.10], [0.06, 0.06, 0.025], 2), "moss")
    rng = np.random.default_rng(11)
    leaves = [placed(leaflet(0.16, 0.05, 9), np.array([math.cos(a), math.sin(a), 0.35]), np.array([0, 0, 1.0]),
                     [ox, oy, top + 0.11]) for a in np.linspace(0, 2 * math.pi, 5, endpoint=False) + 0.4]
    L.mesh("DeskProps/orchid_leaves", trimesh.util.concatenate(leaves), "leaf")
    stem = [np.array([ox, oy, top + 0.11]) + [0.0, -0.03 * u ** 2, 0.24 * u] for u in np.linspace(0, 1, 6)]
    stem += [stem[-1] + [0.02 * u, -0.10 * u, -0.06 * u ** 2] for u in np.linspace(0.2, 1, 4)]
    L.mesh("DeskProps/orchid_stem", tube(stem, 0.003, sections=6), "stem")
    flowers = [ellipsoid(c + rng.normal(0, 0.006, 3), [0.03, 0.03, 0.012], 1) for c in stem[4:]]
    L.mesh("DeskProps/orchid_flowers", trimesh.util.concatenate(flowers), "orchid_pink")
    tx, ty = dp["tissue"]
    L.mesh("DeskProps/tissue_box", rbox(tx - 0.11, tx + 0.11, ty - 0.06, ty + 0.06, top, top + 0.08, 0.02), "tissue_slot")
    px, py = dp["plant"]
    pot = revolve(np.array([[0, 0], [0.05, 0], [0.06, 0.10], [0, 0.09]]), 32)
    top = low_top
    pot.apply_translation([px, py, top])
    L.mesh("DeskProps/plant_pot", pot, "pot_white", smooth=True)
    leaves = []
    for k in range(9):
        a, u = rng.uniform(0, 2 * math.pi), k / 9
        base = np.array([px, py, top + 0.09 + 0.16 * u])
        leaves.append(placed(leaflet(0.11, 0.05, 7), np.array([math.cos(a), math.sin(a), 0.9 - u]),
                             np.array([0, 0, 1.0]), base))
    L.mesh("DeskProps/plant_leaves", trimesh.util.concatenate(leaves + [tube([[px, py, top + 0.08],
                                                                               [px, py, top + 0.26]], 0.005)]), "leaf")
    X1, z = LAYOUT["room"]["x1"], ew["sill_z"]
    L.mesh("DeskProps/book", box_xyz(X1 - 0.11, X1 - 0.01, dp["book"], dp["book"] + 0.24, z, z + 0.03), "book_cover")


def wood_uv(along_x):
    """planar_uv for the desk veneer, grain along the desk's long side (desk_wood.png's grain runs along v)."""
    uv = planar_uv(WOOD_TILE_M)
    return (lambda fv: uv(fv)[:, ::-1]) if along_x else uv


def add_credenza(L, dr):
    """Low credenza along the E window: veneer top, a wood carcass with an open niche from the desk to split_y, the
    drawer pedestal (add_cabinets) beyond it."""
    x0, x1, y0, y1, h, ys = dr["x0"], dr["x1"], dr["y0"], dr["y1"], dr["top"], dr["split_y"]
    L.mesh("DeskEast/return_top", box_xyz(x0, x1, y0, y1, h - 0.025, h), "desk_wood", uv=wood_uv(False))
    t, hb = 0.018, h - 0.025
    parts = [box_xyz(x0, x1, ys, y1, 0.03, 0.03 + t), box_xyz(x1 - t, x1, ys, y1, 0.03, hb),
             box_xyz(x0, x1, y1 - t, y1, 0.0, hb), box_xyz(x0, x1, ys, ys + t, 0.0, hb),
             box_xyz(x0 + 0.02, x1 - t, ys + t, y1 - t, 0.30, 0.30 + t)]
    L.mesh("DeskEast/credenza", trimesh.util.concatenate(parts), "cabinet_wood", uv=planar_uv(WOOD_TILE_M))
    L.mesh("DeskEast/credenza_plinth", box_xyz(x0 + 0.03, x1, ys, y1, 0.0, 0.03), "plinth")
    L.collider("Colliders/DeskEast_credenza", box_xyz(x0, x1, y0, y1, 0.0, h))


def add_library_prop(L, path, spec, top):
    """A library twin as static decoration: referenced from usd/objects/lib, rigid body switched off, so its own
    convex hulls collide like the rest of the background."""
    prim = L.stage.DefinePrim(f"{L.rootpath}/{path}")
    prim.GetReferences().AddReference(f"./objects/lib/{spec['asset']}/object.usdz")
    xf = UsdGeom.Xformable(prim)
    xf.ClearXformOpOrder()
    x, y = spec["pos"]
    xf.AddTranslateOp().Set(Gf.Vec3d(x * SCALE, y * SCALE, top * SCALE + spec["base_z"]))
    xf.AddRotateZOp().Set(spec["yaw"])
    UsdPhysics.RigidBodyAPI(prim).CreateRigidBodyEnabledAttr(False)


def add_desk(L, name, x0, x1, y0, y1, top=0.75):
    L.mesh(f"{name}/top", box_xyz(x0, x1, y0, y1, top - 0.025, top), "desk_wood", uv=wood_uv(x1 - x0 > y1 - y0))
    for k, (lx, ly) in enumerate([(x0 + 0.05, y0 + 0.05), (x1 - 0.05, y0 + 0.05), (x0 + 0.05, y1 - 0.05),
                                  (x1 - 0.05, y1 - 0.05)]):
        L.mesh(f"{name}/leg_{k}", box(lx, ly, 0.0, 0.05, 0.05, top - 0.025), "frame_white")
    L.collider(f"Colliders/{name}_top", box_xyz(x0, x1, y0, y1, top - 0.025, top))


def star_base(reach=0.31):
    """Five-spoke base with twin-wheel casters: (spokes and hub, casters)."""
    spokes, casters = [cyl(0, 0, 0.085, 0.045, 0.05, 20)], []
    for k in range(5):
        a = math.pi / 2 + 2 * math.pi * k / 5
        d, t = np.array([math.cos(a), math.sin(a), 0.0]), np.array([-math.sin(a), math.cos(a), 0.0])
        pts = [d * r + t * s * w + [0, 0, z] for r, w, zs in ((0.03, 0.025, (0.09, 0.13)), (reach, 0.017, (0.06, 0.085)))
               for s in (-1, 1) for z in zs]
        spokes.append(trimesh.convex.convex_hull(np.array(pts)))
        c = d * reach + [0, 0, 0.026]
        casters.append(trimesh.creation.cylinder(radius=0.026, segment=[c - t * 0.022, c + t * 0.022], sections=16))
        casters.append(box(*(d * reach)[:2], 0.045, 0.02, 0.02, 0.02))
    return spokes, casters


def chair_parts(kind):
    """Office chair meshes by material, base centre on the floor, local +Y = the way the sitter faces."""
    spokes, casters = star_base()
    if kind == "task":
        p = {"chair_nylon": spokes + casters + [cyl(0, 0, 0.13, 0.030, 0.13, 16), box(0, -0.01, 0.38, 0.22, 0.22, 0.05)],
             "chrome": [cyl(0, 0, 0.26, 0.022, 0.13, 16)], "chair_seat": [], "chair_mesh": []}
        seat = rounded_slab(0.50, 0.48, 0.08, 0.43, 0.50)
        seat.apply_translation([0, 0.02, 0])
        p["chair_seat"].append(seat)
        z0, z1 = 0.56, 1.02  # back top 0.97-1.02 triangulated (west_a, west_b, door)
        back, rim = sheet(lambda u, v: ((u - 0.5) * (0.47 - 0.05 * v), -0.25 - 0.16 * v + 0.55 * ((u - 0.5) * 0.47) ** 2,
                                        z0 + v * (z1 - z0)), 9, 7, 0.006)
        p["chair_mesh"].append(back)
        p["chair_nylon"] += [tube(rim, 0.013, closed=True), box(0, -0.25, 0.42, 0.07, 0.04, 0.15),
                             box(0, -0.30, 0.64, 0.30, 0.03, 0.08)]
        for s in (-1, 1):
            p["chair_nylon"] += [box(s * 0.18, -0.02, 0.40, 0.18, 0.05, 0.025), box(s * 0.27, -0.02, 0.40, 0.035, 0.06, 0.25)]
            p["chair_seat"].append(box(s * 0.27, 0.0, 0.65, 0.08, 0.25, 0.03))
        return p
    p = {"chrome": spokes + [cyl(0, 0, 0.13, 0.028, 0.26, 16)], "chair_nylon": casters + [box(0, 0, 0.38, 0.24, 0.24, 0.05)],
         "chair_black": []}
    seat = rounded_slab(0.52, 0.50, 0.10, 0.43, 0.53)
    seat.apply_translation([0, 0.02, 0])
    z0, z1 = 0.55, 1.19  # back top 1.18 triangulated in v0260+v0300+p4
    back, _ = sheet(lambda u, v: ((u - 0.5) * (0.52 - 0.06 * v), -0.22 - 0.20 * v + 0.45 * ((u - 0.5) * 0.52) ** 2,
                                  z0 + v * (z1 - z0)), 9, 7, 0.08)
    p["chair_black"] += [seat, back, box(0, -0.26, 0.42, 0.10, 0.06, 0.16)]
    for s in (-1, 1):
        x = s * 0.29
        p["chrome"].append(tube([(x, -0.17, 0.45), (x, -0.13, 0.66), (x, 0.16, 0.66), (x, 0.20, 0.45)], 0.011))
        p["chair_black"].append(box(x, 0.01, 0.665, 0.06, 0.24, 0.025))
    return p


def add_chair(L, name, x, y, yaw, kind):
    for mat, parts in chair_parts(kind).items():
        m = trimesh.util.concatenate(parts)
        m.apply_transform(T(x, y, 0, yaw))
        L.mesh(f"{name}/{mat}", m, mat)
    c = box(0, -0.02, 0.0, 0.62, 0.62, 1.04 if kind == "task" else 1.20)
    c.apply_transform(T(x, y, 0, yaw))
    L.collider(f"Colliders/{name}", c)


def rbox(x0, x1, y0, y1, z0, z1, r):
    """Box with every edge rounded by r (hull of corner spheres)."""
    s = trimesh.creation.icosphere(subdivisions=2, radius=r)
    pts = [s.vertices + [x, y, z] for x in (x0 + r, x1 - r) for y in (y0 + r, y1 - r) for z in (z0 + r, z1 - r)]
    return trimesh.convex.convex_hull(np.vstack(pts))


def add_sofa(L):
    """Three-seat leather sofa with track arms, one tufted bench cushion, one back cushion, piping and short legs.
    Outline from LAYOUT; the tier heights split the measured seat height the way v0160 shows them (legs : rail :
    cushion front = 13 : 28 : 28 px)."""
    s = LAYOUT["sofa"]
    x0, x1, y0, y1, zs, zb, za = s["x0"], s["x1"], s["y0"], s["y1"], s["seat_z"], s["back_z"], s["arm_z"]
    aw, leg, rail = 0.14, 0.07, 0.26  # arm width (v0160: 41 of 700 px across 2.28 m), leg height, rail top
    tex = dict(uv=planar_uv(0.3), smooth=True)
    L.mesh("Sofa/frame", rbox(x0 + aw - 0.02, x1 - aw + 0.02, y0 + 0.03, y1, leg, rail, 0.03), "leather", **tex)
    L.mesh("Sofa/back_frame", rbox(x0 + aw - 0.02, x1 - aw + 0.02, y1 - 0.14, y1, rail - 0.02, zb - 0.06, 0.04),
           "leather", **tex)
    L.mesh("Sofa/seat_cushion", rbox(x0 + aw, x1 - aw, y0, y1 - 0.20, rail - 0.01, zs, 0.05), "leather", **tex)
    L.mesh("Sofa/back_cushion", rbox(x0 + aw + 0.005, x1 - aw - 0.005, y1 - 0.30, y1 - 0.10, zs - 0.03, zb, 0.07),
           "leather", **tex)
    for side, (a0, a1) in (("l", (x0, x0 + aw)), ("r", (x1 - aw, x1))):
        L.mesh(f"Sofa/arm_{side}", rbox(a0, a1, y0 + 0.01, y1, leg, za, 0.045), "leather", **tex)
    yc = (y0 + y1 - 0.20) / 2
    buttons = [ellipsoid([x, yc, zs - 0.004], [0.012, 0.012, 0.006], 2) for x in np.linspace(x0 + aw + 0.20, x1 - aw - 0.20, 6)]
    piping = [tube([(x0 + aw + 0.03, y0 + 0.012, zs - 0.012), (x1 - aw - 0.03, y0 + 0.012, zs - 0.012)], 0.006)]
    for a in (x0 + 0.01, x1 - 0.01):
        piping.append(tube([(a, y0 + 0.05, za - 0.012), (a, y1 - 0.03, za - 0.012)], 0.006))
    L.mesh("Sofa/tufting", trimesh.util.concatenate(buttons + piping), "leather_dark", smooth=True)
    pillow = rbox(-0.26, 0.26, -0.11, 0.11, 0.0, 0.13, 0.05)
    pillow.apply_transform(trimesh.transformations.rotation_matrix(math.radians(18), [1, 0, 0]))
    pillow.apply_transform(T(x1 - aw - 0.22, y0 + 0.26, zs + 0.01, -35))
    L.mesh("Sofa/pillow", pillow, "leather", **tex)
    feet = [trimesh.creation.cylinder(radius=0.013, segment=[[lx, ly, 0.0], [lx, ly, leg]], sections=12)
            for lx in (x0 + 0.07, x1 - 0.07) for ly in (y0 + 0.08, y1 - 0.08)]
    L.mesh("Sofa/feet", trimesh.util.concatenate(feet), "chrome")
    L.collider("Colliders/sofa", box_xyz(x0, x1, y0, y1, 0.0, zb))


def leaflet(length, width, n=7):
    """Two-sided elliptic leaf in its local frame: midrib along +X from the origin, blade in XY, folded along the rib."""
    t = np.linspace(0, math.pi, n + 2)[1:-1]
    xs, ys = length * (1 - np.cos(t)) / 2, width / 2 * np.sin(t)
    verts = [(0, 0, 0), (length, 0, 0)] + [(x, 0, 0) for x in xs]
    for s in (1, -1):
        verts += [(x, s * y, 0.25 * y) for x, y in zip(xs, ys)]
    rib, rims = [0] + list(range(2, 2 + n)) + [1], [2 + n, 2 + 2 * n]
    faces = []
    for k, r0 in enumerate(rims):
        rim = [0] + list(range(r0, r0 + n)) + [1]
        for i in range(n + 1):
            a, b, c, d = rib[i], rim[i], rim[i + 1], rib[i + 1]
            tri = [[a, b, c], [a, c, d]] if k == 0 else [[a, c, b], [a, d, c]]
            faces += [f for f in tri if len(set(f)) == 3]
    faces += [f[::-1] for f in faces]
    return trimesh.Trimesh(verts, faces, process=False)


def placed(mesh, x_axis, up, origin):
    """mesh with its local X along x_axis and Z along the component of `up` orthogonal to it, at origin."""
    x_axis = x_axis / np.linalg.norm(x_axis)
    z = up - (up @ x_axis) * x_axis
    z /= np.linalg.norm(z)
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = x_axis, np.cross(z, x_axis), z, origin
    return mesh.copy().apply_transform(M)


def add_plant(L, seed=3):
    """Zamioculcas (ZZ plant) in a tall glazed pot: upright, slightly arching stems carrying opposite pairs of glossy
    leaflets from a third of the way up, as in v0160/v0260."""
    p = LAYOUT["plant"]
    px, py, r, h = p["x"], p["y"], p["pot_r"], p["pot_h"]
    pot = revolve(np.array([[0, 0], [r - 0.035, 0], [r - 0.01, h - 0.02], [r, h], [r - 0.012, h],
                            [r - 0.022, h - 0.05], [0, h - 0.05]]), 48)
    pot.apply_translation([px, py, 0])
    L.mesh("Plant/pot", pot, "pot_white", smooth=True)
    L.mesh("Plant/soil", cyl(px, py, h - 0.052, r - 0.022, 0.005, 32), "soil")
    rng = np.random.default_rng(seed)
    stems, leaves = [], []
    for _ in range(34):
        a, rr = rng.uniform(0, 2 * math.pi), 0.12 * math.sqrt(rng.uniform())
        base = np.array([px + rr * math.cos(a), py + rr * math.sin(a), h - 0.05])
        out = np.array([math.cos(a + rng.normal(0, 0.4)), math.sin(a + rng.normal(0, 0.4)), 0.0])
        tilt, height = math.radians(rng.uniform(3, 22)), rng.uniform(0.38, p["top"] - h)
        pts = [base + height * (u * math.cos(tilt) * np.array([0, 0, 1.0]) + u ** 1.6 * math.sin(tilt) * out)
               for u in np.linspace(0, 1, 6)]
        stems.append(tube(pts, 0.0055, sections=6))
        side = np.cross([0, 0, 1.0], out)  # leaflets of one leaf lie in one plane (pinnate)
        for u in np.linspace(0.35, 0.95, rng.integers(5, 9)):
            i = min(int(u * 5), 4)
            c = pts[i] + (pts[i + 1] - pts[i]) * (u * 5 - i)
            axis = (pts[i + 1] - pts[i]) / np.linalg.norm(pts[i + 1] - pts[i])
            size = rng.uniform(0.055, 0.085) * (1.1 - 0.4 * abs(u - 0.6))
            for s in (-1, 1):
                d = math.cos(math.radians(55)) * axis + math.sin(math.radians(55)) * s * side
                lf = leaflet(size, size * 0.38)
                lf.apply_transform(trimesh.transformations.rotation_matrix(rng.normal(0, 0.25), [1, 0, 0]))
                leaves.append(placed(lf, d, out + [0, 0, 0.6], c))
        axis = pts[-1] - pts[-2]
        leaves.append(placed(leaflet(0.07, 0.027), axis, out, pts[-1]))
    L.mesh("Plant/stems", trimesh.util.concatenate(stems), "stem", smooth=True)
    L.mesh("Plant/foliage", trimesh.util.concatenate(leaves), "leaf")
    L.collider("Colliders/plant", cyl(px, py, 0.0, r, h, 16))


def add_furniture(L):
    add_sofa(L)
    add_plant(L)
    de, dw = LAYOUT["desk_east"], LAYOUT["desk_west"]
    add_desk(L, "DeskEast", de["x0"], de["x1"], de["y0"], de["y1"], de["top"])
    add_library_prop(L, "DeskEast/basket", LAYOUT["basket"], de["top"])
    add_desk(L, "DeskWest", dw["x0"], dw["x1"], dw["y0"], dw["y1"], dw["top"])
    add_credenza(L, LAYOUT["desk_return"])
    add_desk_props(L, de["top"], LAYOUT["desk_return"]["top"])
    for nm, pose in LAYOUT["chairs"].items():
        if nm != "src":
            add_chair(L, f"Chair_{nm}", *pose)


def add_table(L):
    t = TABLE
    z1 = t["top_z"]
    z0 = z1 - t["thickness"]
    L.mesh("Top", rounded_slab(t["length"], t["width"], t["corner_r"], z0, z1), "table_white")
    L.mesh("Frame/beam", box(0, 0, z0 - 0.04, 2 * t["column_x"], 0.06, 0.04), "frame_white")
    for sx in (-1, 1):
        x = sx * t["column_x"]
        n = "p" if sx > 0 else "n"
        L.mesh(f"Frame/crossbar_{n}", box(x, 0, z0 - 0.03, 0.06, t["width"] - 0.10, 0.03), "frame_white")
        L.mesh(f"Frame/column_upper_{n}", box(x, 0, 0.33, 0.065, 0.05, z0 - 0.03 - 0.33), "frame_white")
        L.mesh(f"Frame/column_lower_{n}", box(x, 0, 0.035, 0.08, 0.06, 0.33), "frame_white")
        L.mesh(f"Frame/foot_{n}", box(x, 0, 0.0, 0.07, t["foot_len"] - 0.06, 0.035), "frame_white")
        for sy in (-1, 1):
            L.mesh(f"Frame/cap_{n}_{'p' if sy > 0 else 'n'}",
                   box(x, sy * (t["foot_len"] / 2 - 0.015), 0.0, 0.072, 0.03, 0.037), "cap_gray")
        L.collider(f"Colliders/column_{n}", box(x, 0, 0.0, 0.08, 0.06, z0 - 0.03))
        L.collider(f"Colliders/foot_{n}", box(x, 0, 0.0, 0.07, t["foot_len"], 0.037))
    L.collider("Colliders/top", box(0, 0, z0, t["length"], t["width"], t["thickness"]), pkey="table_white")


def tissue_uv(sx, sy, sz):
    """UV callback for the tissue pack: each side face covers tissue_print.png once (v up to 0.85), the top and the
    bottom map to its white band."""
    def uv(fv):
        tri = fv.reshape(-1, 3, 3)
        ax = np.repeat(np.abs(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])).argmax(1), 3)[:, None]
        x, y, z = (fv[:, 0] + sx / 2) / sx, (fv[:, 1] + sy / 2) / sy, fv[:, 2] / sz
        return np.where(ax == 0, np.c_[y, 0.85 * z], np.where(ax == 1, np.c_[x, 0.85 * z], np.c_[x, 0.86 + 0.13 * y]))
    return uv


def tissue_sheet(width, height, top, lean, phase):
    """A pulled-out tissue: a thin crumpled sheet rising from the slot, narrowing and leaning as it goes up."""
    def f(u, v):
        w = width * (1 - 0.45 * v)
        x = (u - 0.5) * w
        y = v * (0.010 * math.sin(3 * math.pi * u + phase) + lean * v + 0.004 * math.sin(9 * math.pi * u + 2 * phase))
        z = top + height * v - 0.012 * (2 * (u - 0.5)) ** 2 * v
        return (x, y, z)
    return sheet(f, 14, 10, 0.0008)[0]


def plush_parts(size):
    """Lying plush (capybara-like): body, head, snout, ears and paws blended as smooth-min ellipsoids, a short fur
    displacement, then fitted to the measured box; returns (fur mesh, eye and nose meshes, key ring)."""
    from skimage import measure

    h = 0.0018
    xs, ys, zs = np.arange(-0.08, 0.08, h), np.arange(-0.06, 0.06, h), np.arange(-0.01, 0.11, h)
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")

    def ell(c, r):
        return (np.sqrt(((X - c[0]) / r[0]) ** 2 + ((Y - c[1]) / r[1]) ** 2 + ((Z - c[2]) / r[2]) ** 2) - 1) * min(r)

    def smin(a, b, k=0.010):
        t = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
        return b * (1 - t) + a * t - k * t * (1 - t)

    parts = [ell((-0.015, 0, 0.033), (0.050, 0.036, 0.032)), ell((0.030, 0, 0.058), (0.030, 0.031, 0.030)),
             ell((0.054, 0, 0.050), (0.016, 0.019, 0.014))]
    parts += [ell((0.022, s * 0.019, 0.086), (0.010, 0.008, 0.011)) for s in (-1, 1)]
    parts += [ell((0.035, s * 0.020, 0.010), (0.016, 0.012, 0.010)) for s in (-1, 1)]
    parts += [ell((-0.045, s * 0.026, 0.014), (0.022, 0.012, 0.014)) for s in (-1, 1)]
    d = parts[0]
    for p in parts[1:]:
        d = smin(d, p)
    v, f, _, _ = measure.marching_cubes(d, 0.0, spacing=(h, h, h))
    fur = trimesh.Trimesh(v + [xs[0], ys[0], zs[0]], f[:, ::-1])
    fur.fix_normals()
    rng = np.random.default_rng(17)
    k = rng.normal(size=(24, 3)) * rng.uniform(250, 700, size=(24, 1))
    bump = np.sin(fur.vertices @ k.T + rng.uniform(0, 2 * np.pi, 24)).sum(1) / np.sqrt(24)
    fur.vertices += fur.vertex_normals * (0.0007 * bump)[:, None]
    lo, hi = fur.bounds
    fit = np.diag([*(np.asarray(size) / (hi - lo)), 1.0])
    fit[:3, 3] = -lo * np.diag(fit)[:3] - [np.asarray(size)[0] / 2, np.asarray(size)[1] / 2, 0]
    fur.apply_transform(fit)
    face = [ellipsoid((0.051, s * 0.015, 0.066), (0.004, 0.004, 0.004), 2) for s in (-1, 1)]
    face.append(ellipsoid((0.0695, 0.0, 0.053), (0.004, 0.008, 0.004), 2))
    face = trimesh.util.concatenate(face)
    face.apply_transform(fit)
    ring = trimesh.creation.torus(major_radius=0.012, minor_radius=0.0012, major_sections=24, minor_sections=6)
    ring.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, [1, 0, 0]))
    ring.apply_translation([fur.bounds[0][0] + 0.004, 0.0, 0.013])
    return fur, face, ring


def asset_info(usdz):
    """(mass, height, base_z) of a library object: base_z lifts its origin (the box centre) onto the table."""
    meta = json.loads((usdz.parent / "metadata.json").read_text())
    st, cache, zs = Usd.Stage.Open(str(usdz)), UsdGeom.XformCache(), []
    for prim in st.Traverse():
        if prim.IsA(UsdGeom.Mesh) and prim.HasAPI(UsdPhysics.CollisionAPI):
            pts = np.array(UsdGeom.Mesh(prim).GetPointsAttr().Get(), float)
            M = np.array(cache.GetLocalToWorldTransform(prim)).T
            zs.append((pts @ M[:3, :3].T + M[:3, 3])[:, 2].min())
    return meta["physics"]["mass"], meta["physics"]["size"][2], -float(min(zs))


def add_object(name, spec):
    L = Layer(OUT / "objects" / f"{name}.usda", name)
    prim = L.root.GetPrim()
    if "asset" in spec:
        prim.GetReferences().AddReference(f"./lib/{spec['asset']}/object.usdz")
        UsdPhysics.MassAPI.Apply(prim).CreateMassAttr(spec["mass"])
        L.save()
        return L.path
    UsdPhysics.RigidBodyAPI.Apply(prim)
    UsdPhysics.MassAPI.Apply(prim).CreateMassAttr(spec["mass"])
    fr = spec["friction"]
    if spec["kind"] == "tissue":
        sx, sy, sz = spec["size"]
        L.mesh("Visual/pack", rbox(-sx / 2, sx / 2, -sy / 2, sy / 2, 0.0, sz, 0.016), spec["mat"],
               uv=tissue_uv(sx, sy, sz))
        slot = trimesh.creation.cylinder(radius=1.0, height=0.0008, sections=32)
        slot.apply_scale([0.045, 0.011, 1.0])
        slot.apply_translation([0, 0, sz + 0.0004])
        L.mesh("Visual/slot", slot, "tissue_slot", smooth=True)
        sheets = [tissue_sheet(0.085, 0.066, sz, 0.016, 1.3), tissue_sheet(0.070, 0.052, sz, -0.010, 2.4)]
        sheets[1].apply_transform(T(0.004, 0.003, 0, 9))
        L.mesh("Visual/tissue", trimesh.util.concatenate(sheets), "tissue_paper", smooth=True)
        L.collider("Collision/box", box(0, 0, 0, sx, sy, sz), fr=fr)
    elif spec["kind"] == "toy":
        fur, face, ring = plush_parts(spec["size"])
        L.mesh("Visual/plush", fur, spec["mat"], smooth=True,
               uv=lambda fv: np.c_[3 * (np.arctan2(fv[:, 1], fv[:, 0]) / (2 * math.pi) + 0.5), 12 * fv[:, 2]])
        L.mesh("Visual/face", face, "plush_dark", smooth=True)
        L.mesh("Visual/key_ring", ring, "steel", smooth=True)
        L.collider("Collision/body", trimesh.convex.convex_hull(fur.vertices[::7]), fr=fr)
    L.save()
    return L.path


def add_lights(L):
    # Brightness and colour matched in RTX to photos p0-p4 (render_scenes.py --photos, 2026-10-30): median L* 37.5 vs
    # 33.3 in the photos, b* 1.0 vs 4.0. The first set (sun 3000, fills 400 / 250, dome 150, bluish fills and dome)
    # rendered L* 52.9, b* 0.2: carpet near white. The two released office bean datasets were rendered with it.
    sun = UsdLux.DistantLight.Define(L.stage, f"{L.rootpath}/Sun")
    sun.CreateIntensityAttr(450.0)
    sun.CreateAngleAttr(0.53)
    sun.CreateColorAttr(Gf.Vec3f(1.0, 0.88, 0.74))
    z = SUN_TO / np.linalg.norm(SUN_TO)
    x = np.cross([0, 0, 1], z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    rot = Gf.Matrix3d(*x, *y, *z)
    UsdGeom.Xformable(sun).AddOrientOp(UsdGeom.XformOp.PrecisionFloat).Set(Gf.Quatf(rot.ExtractRotation().GetQuat()))
    r, nw, ew = LAYOUT["room"], LAYOUT["north_window"], LAYOUT["east_window"]
    zc = (nw["band_top"] + r["height"]) / 2
    for nm, (pos, rotxyz, w, h, inten) in {
        "WindowFillNorth": (((r["x0"] + nw["x1"]) / 2, r["y1"] - 0.15, zc), (-90, 0, 0), nw["x1"] - r["x0"],
                            r["height"] - nw["band_top"], 60.0),
        "WindowFillEast": ((r["x1"] - 0.15, (ew["y0"] + ew["y1"]) / 2, zc), (-90, 0, -90), ew["y1"] - ew["y0"],
                           r["height"] - ew["band_top"], 37.5),
    }.items():
        rl = UsdLux.RectLight.Define(L.stage, f"{L.rootpath}/{nm}")
        rl.CreateWidthAttr(float(w))
        rl.CreateHeightAttr(float(h))
        rl.CreateIntensityAttr(inten)
        rl.CreateColorAttr(Gf.Vec3f(1.0, 0.94, 0.86))
        xf = UsdGeom.Xformable(rl)
        xf.AddTranslateOp().Set(Gf.Vec3d(*(float(v) * SCALE for v in pos)))
        xf.AddRotateXYZOp().Set(Gf.Vec3f(*rotxyz))
    for i, (cx, cy) in enumerate([(-1.2, 0.0), (1.0, 0.0)]):
        rl = UsdLux.RectLight.Define(L.stage, f"{L.rootpath}/CeilingPanel_{i}")
        rl.CreateWidthAttr(0.6)
        rl.CreateHeightAttr(0.6)
        rl.CreateIntensityAttr(0.0)
        UsdGeom.Xformable(rl).AddTranslateOp().Set(Gf.Vec3d(cx * SCALE, cy * SCALE, (r["height"] - 0.02) * SCALE))
    dome = UsdLux.DomeLight.Define(L.stage, f"{L.rootpath}/AmbientDome")
    dome.CreateIntensityAttr(150.0)  # also the sky seen through the windows: lower turns them brown
    dome.CreateColorAttr(Gf.Vec3f(1.0, 0.95, 0.88))


def scaled_params():
    k = SCALE
    table = {n: v * k for n, v in TABLE.items()}
    objects = {}
    for n, s in OBJECTS.items():
        o = dict(s)
        o["pos"] = (s["pos"][0] * k, s["pos"][1] * k)
        for key in ("height", "r_top", "r_bot", "wall"):
            if key in o:
                o[key] = s[key] * k
        if "size" in o:
            o["size"] = tuple(v * k for v in s["size"])
        objects[n] = o
    return table, objects


def main():
    global SCALE
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale-correction", type=float, default=1.0)
    ap.add_argument("--assets", type=Path, default=REPO / "Assets",
                    help="asset library root; the cups are copied from its Object/Real2Sim, else kept from the last build")
    args = ap.parse_args()
    SCALE = args.scale_correction
    lib = {}
    for s in list(OBJECTS.values()) + [LAYOUT["basket"]]:
        if "asset" in s and s["asset"] not in lib:
            for src in (args.assets / LIBRARY / s["asset"], OUT / "objects" / "lib" / s["asset"]):
                if (src / "object.usdz").is_file():
                    lib[s["asset"]] = {f: (src / f).read_bytes() for f in ("object.usdz", "metadata.json")}
                    break
            else:
                sys.exit(f"library object {s['asset']} not found under {args.assets / LIBRARY}")
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "objects").mkdir(parents=True)
    for asset, files in lib.items():
        d = OUT / "objects" / "lib" / asset
        d.mkdir(parents=True)
        for f, data in files.items():
            (d / f).write_bytes(data)
    for s in list(OBJECTS.values()) + [LAYOUT["basket"]]:
        if "asset" in s:
            s["mass"], s["height"], s["base_z"] = asset_info(OUT / "objects" / "lib" / s["asset"] / "object.usdz")
    build_textures()
    bg = Layer(OUT / "background.usda", "Background")
    add_room(bg)
    add_furniture(bg)
    bg.save()
    tb = Layer(OUT / "table.usda", "Table")
    add_table(tb)
    tb.save()
    lt = Layer(OUT / "lights.usda", "Lights")
    add_lights(lt)
    lt.save()
    for n, s in OBJECTS.items():
        add_object(n, s)

    st = Usd.Stage.CreateNew(str(OUT / "scene.usda"))
    UsdGeom.SetStageUpAxis(st, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(st, 1.0)
    UsdPhysics.SetStageKilogramsPerUnit(st, 1.0)
    world = UsdGeom.Xform.Define(st, "/World")
    st.SetDefaultPrim(world.GetPrim())
    UsdPhysics.Scene.Define(st, "/World/PhysicsScene").CreateGravityDirectionAttr(Gf.Vec3f(0, 0, -1))
    for nm, f in [("Background", "background.usda"), ("Table", "table.usda"), ("Lights", "lights.usda")]:
        st.DefinePrim(f"/World/{nm}").GetReferences().AddReference(f"./{f}")
    UsdGeom.Xform.Define(st, "/World/Objects")
    for n, s in OBJECTS.items():
        p = st.DefinePrim(f"/World/Objects/{n}")
        p.GetReferences().AddReference(f"./objects/{n}.usda")
        xf = UsdGeom.Xformable(p)
        xf.ClearXformOpOrder()
        xf.AddTranslateOp().Set(Gf.Vec3d(s["pos"][0] * SCALE, s["pos"][1] * SCALE, TABLE["top_z"] * SCALE + s.get("base_z", 0.0)))
        xf.AddRotateZOp().Set(float(s["yaw"]))
    st.GetRootLayer().Save()

    params = dict(
        frame="Z-up, meters; origin on floor under task-table center; +X along table length; +Y from robot side toward sofa/window",
        scale_correction=SCALE, meters_per_sfm_unit=0.151 * SCALE,
        table=scaled_params()[0], objects=scaled_params()[1], layout_unscaled=LAYOUT, sun_direction_to_sun=SUN_TO.tolist(),
        layers=dict(scene="scene.usda", background="background.usda", table="table.usda", lights="lights.usda",
                    objects={n: f"objects/{n}.usda" for n in OBJECTS}),
    )
    (OUT / "build_params.json").write_text(json.dumps(params, indent=1), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
