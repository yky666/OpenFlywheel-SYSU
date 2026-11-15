## 2026-11-15 Bounded cup upright compensation
- Use a 10-degree controller deadband inside the unchanged 15-degree native confirmation; avoid continuous rotation of an already-valid source grasp.
- Correct only excess tilt with <=0.5-degree references, retaining native source-mesh certification and motor/contact/slip limits.
- Previous cup trial stopped cooperatively to retain RGB before applying this controller correction.
- Folder actual pads were ~1 mm outside the front edge after closure; corrected 4 mm inset proposal is in native trial.
