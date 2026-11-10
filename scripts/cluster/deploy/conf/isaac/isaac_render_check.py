import os
import sys
import time

t0 = time.time()
from isaacsim import SimulationApp

app = SimulationApp({"headless": True, "extra_args": os.environ.get("RT_EXTRA", "").split()})
print(f"[rt] app up {time.time() - t0:.1f}s", flush=True)
import omni.replicator.core as rep
import warp as wp

rep.create.cube(position=(0, 0, 0))
cam = rep.create.camera(position=(2, 2, 2), look_at=(0, 0, 0))
rp = rep.create.render_product(cam, (320, 240))
ann = rep.AnnotatorRegistry.get_annotator("rgb")
ann.attach(rp)
t1 = time.time()
for _ in range(3):
    rep.orchestrator.step()
d = ann.get_data()
print(f"[rt] cpu rgb {d.shape} mean {d.mean():.1f} in {time.time() - t1:.1f}s", flush=True)
t1 = time.time()
g = ann.get_data(device="cuda")
print(f"[rt] cuda rgb {type(g).__name__} {getattr(g, 'device', None)} {g.shape}", flush=True)
x = wp.clone(g)
wp.synchronize()
print(f"[rt] warp clone ok {x.numpy().mean():.1f} in {time.time() - t1:.1f}s", flush=True)
sys.stdout.flush()
import os

os._exit(0)
