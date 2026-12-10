"""Protected loader for unmodified official upstream Mesa 3.5.4 SugarscapeG1mt.

Loads `mesa.examples.advanced.sugarscape_g1mt` directly from the installed `mesa`
package without triggering unrelated optional examples (e.g. networkx).
"""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import mesa


def load_upstream_sugarscape():
    """Return `(SugarscapeG1mt, Trader, sugar_map_path)` from official installed mesa."""
    mesa_root = Path(mesa.__file__).resolve().parent
    base = mesa_root / "examples" / "advanced" / "sugarscape_g1mt"
    sugar_map = base / "sugar-map.txt"

    pkg_mod_name = "_upstream_mesa_sugarscape"
    agents_mod_name = f"{pkg_mod_name}.agents"
    model_mod_name = f"{pkg_mod_name}.model"

    if model_mod_name not in sys.modules:
        # Ensure mesa.examples.advanced.sugarscape_g1mt.agents resolves cleanly
        for name in (
            "mesa.examples",
            "mesa.examples.advanced",
            "mesa.examples.advanced.sugarscape_g1mt",
        ):
            if name not in sys.modules:
                mod = types.ModuleType(name)
                mod.__path__ = [str(base)]
                sys.modules[name] = mod

        spec_a = importlib.util.spec_from_file_location(
            "mesa.examples.advanced.sugarscape_g1mt.agents", base / "agents.py"
        )
        assert spec_a is not None and spec_a.loader is not None
        mod_a = importlib.util.module_from_spec(spec_a)
        sys.modules[spec_a.name] = mod_a
        sys.modules[agents_mod_name] = mod_a
        spec_a.loader.exec_module(mod_a)

        spec_m = importlib.util.spec_from_file_location(
            "mesa.examples.advanced.sugarscape_g1mt.model", base / "model.py"
        )
        assert spec_m is not None and spec_m.loader is not None
        mod_m = importlib.util.module_from_spec(spec_m)
        sys.modules[spec_m.name] = mod_m
        sys.modules[model_mod_name] = mod_m
        spec_m.loader.exec_module(mod_m)

    mod_a = sys.modules[agents_mod_name]
    mod_m = sys.modules[model_mod_name]
    return mod_m.SugarscapeG1mt, mod_a.Trader, sugar_map
