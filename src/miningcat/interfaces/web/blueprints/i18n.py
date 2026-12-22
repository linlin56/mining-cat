from flask import Blueprint, jsonify

from miningcat.application import i18n

bp = Blueprint("i18n", __name__)


@bp.get("/api/i18n")
def api_i18n():
    """The translations of the current UI language, for the web pages' scripts."""
    return jsonify(i18n.page_data())
