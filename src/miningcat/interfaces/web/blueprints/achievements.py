from flask import Blueprint, jsonify, render_template, request

from miningcat.application import achievements, activity

bp = Blueprint("achievements", __name__)


# The user's achievements, by category, and their rank (static/achievements.js).
@bp.get("/achievements/")
def achievements_page():
    return render_template("achievements.html")


@bp.get("/api/achievements")
def api_achievements():
    if not activity.enabled():
        return jsonify({"enabled": False})
    return jsonify({"enabled": True, **achievements.overview()})


# The tiers unlocked since a page last asked, each shown once in a popup (static/ui.js).
@bp.post("/api/achievements/new")
def api_new_achievements():
    return jsonify({"new": achievements.claim_new()})


# A page records what the user did that only it knows of (the pages of MiningCat opened), see application/activity.py.
@bp.before_app_request
def page_opened():
    if request.method == "GET" and request.endpoint in achievements.PAGES:
        activity.record("page", detail=request.endpoint, once=True)
