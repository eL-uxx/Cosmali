"""Modular script route package.

Each concern (management, versions, execution, collections, api helpers, analysis)
is split into a dedicated module and registered onto the shared Blueprint.
"""

from .blueprint import script_bp, logger
from .management import *
from .execution import *
from .versions import *
from .collections import *
from .api_endpoints import *


def register_script_routes(app):
    """Register the script blueprint with the app (backwards compatible)."""
    app.register_blueprint(script_bp)
    return app
