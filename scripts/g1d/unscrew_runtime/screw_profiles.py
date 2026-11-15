"""User-approved source Nongfu bottle geometry and thread, in metres."""

PROFILES = {
    "nongfu_original_pitch_v1": dict(
        body_z=0.11425,
        cap_z=0.22030,
        cap_half_xy=0.0165,
        cap_half_z=0.0082,
        bottle_half_z=0.11425,
        pitch=0.0027,
        release_turns=2.0,
        release_lift=0.0054,
    )
}


def profile(name="nongfu_original_pitch_v1"):
    if name not in PROFILES:
        raise ValueError("Unregistered screw geometry profile: " + name)
    return PROFILES[name]
