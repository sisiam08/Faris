"""Home-facing factory for the FARIS particle intelligence cloud."""
from __future__ import annotations

from faris.ui.particle_cloud import AI_STATES, STATE_LABELS, create_particle_cloud


def AiCore(tokens=None, parent=None):
    return create_particle_cloud(tokens=tokens, parent=parent, variant="core")
