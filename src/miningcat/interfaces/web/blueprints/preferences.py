from flask import Blueprint, current_app, jsonify

from miningcat.application import achievements, activity, user_preferences
from miningcat.interfaces.web.requests import json_body

bp = Blueprint("preferences", __name__)


@bp.get("/api/preferences")
def api_preferences():
    return jsonify(user_preferences.get_preferences())


@bp.post("/api/preferences")
def api_save_preferences():
    before = activity.enabled()
    saved = user_preferences.save_preferences(json_body())
    # Turned on: what the user did before counts, and what's already reached is unlocked (popups at the next page).
    if activity.enabled() and not before:
        achievements.turn_on()
    # Turned on or off: the Discord status changes at once, not at the next page.
    discord = current_app.extensions["miningcat"].discord
    if discord is not None:
        discord.refresh()
    return jsonify(saved)
