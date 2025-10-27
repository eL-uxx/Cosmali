import logging
from quart import Blueprint

script_bp = Blueprint("script", __name__, url_prefix="/script")
logger = logging.getLogger(__name__)


def sanitize_input(value):
    import html

    if isinstance(value, str):
        return html.escape(value)
    return value
