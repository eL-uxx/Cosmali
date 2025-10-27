"""Compatibility wrapper for legacy imports.

The monolithic `script_routes.py` has been decomposed into the package
`routes.scripts`. This file remains so existing imports like
`from routes.script_routes import register_script_routes` continue to work.

All actual implementation now lives under `routes/scripts/` modules.
"""

from .scripts import register_script_routes  # noqa: F401

__all__ = ["register_script_routes"]
