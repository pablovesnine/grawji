"""Read-only hardware check for the camera-to-PC bank read.

Runs only with a Fuji body connected in USB RAW CONV./BACKUP RESTORE
mode (marker: requires_camera). It never writes to the camera: it
reads every bank's preset properties, decodes them, re-encodes and
compares prop-by-prop, accounting for the write-side omissions (mono
props, kelvin outside Temperature, color on mono/sepia, grain Off
stored as 6/7).
"""

from __future__ import annotations

import pytest

from grawji.camera import camera_presets as cp
from grawji.camera.camera_backup import setup
from grawji.camera.core import CameraSession
from grawji.camera.preset_recipe import (
    PROP_COLOR,
    PROP_GRAIN,
    PROP_MONO_MG,
    PROP_MONO_WC,
    PROP_WB_COLOR_TEMP,
    RECIPE_PROPS,
    UNSET_SENTINEL,
    decode_recipe,
    encode_recipe,
)

pytestmark = pytest.mark.requires_camera

_MONO_PREFIXES = ("Acros", "Monochrome")


@pytest.fixture(autouse=True)
def _need_camera() -> None:
    """Skip when no Fuji body is connected."""
    from grawji.camera import camera_info

    if camera_info.detect_camera() is None:
        pytest.skip("no Fuji body connected via USB")


def test_bank_read_decodes_what_the_camera_stores() -> None:
    """Every bank's decoded recipe re-encodes to the camera's own props."""
    session = CameraSession()
    cam = session._connect_backup()
    try:
        info = setup(cam)
        if not cp.supports_presets(info.props):
            pytest.skip(f"{info.model} has no preset properties")
        original = cp._active_slot(cam)
        try:
            for slot in range(7):
                cp._select_slot(cam, slot)
                raw = {
                    prop: value
                    for prop in RECIPE_PROPS
                    if (value := cp._get_prop(cam, prop)) is not None
                }
                recipe = decode_recipe(raw)
                reencoded = dict(encode_recipe(recipe, base=raw))
                is_mono = recipe.film_simulation.startswith(_MONO_PREFIXES)
                skip = set()
                if not is_mono:
                    skip |= {PROP_MONO_WC, PROP_MONO_MG}
                if recipe.white_balance != "Temperature":
                    skip.add(PROP_WB_COLOR_TEMP)
                if is_mono or recipe.film_simulation == "Sepia":
                    skip.add(PROP_COLOR)
                for prop in RECIPE_PROPS:
                    if prop in skip:
                        continue
                    stored, written = raw.get(prop), reencoded.get(prop)
                    if (
                        prop == PROP_GRAIN
                        and stored in (6, 7)
                        and written == 1
                    ):
                        continue
                    if stored == UNSET_SENTINEL and written == 0:
                        continue
                    assert stored == written, (
                        f"bank C{slot + 1} prop 0x{prop:04x}: "
                        f"camera holds {stored}, decode re-encodes {written}"
                    )
        finally:
            cp._restore_slot(cam, original)
    finally:
        session._safe_disconnect(cam)
