from flask import Blueprint, jsonify, request

from miningcat.application import onboarding, study_language
from miningcat.interfaces.web.requests import json_body
from miningcat.interfaces.web.requests import study_language as language_of

bp = Blueprint("profile", __name__)


@bp.get("/api/profile")
def api_profile():
    return jsonify(current=study_language.describe(study_language.current()), languages=study_language.overview())


@bp.post("/api/profile")
def api_set_profile():
    try:
        study_language.set_current(str(json_body().get("language") or ""))
    except ValueError as exc:
        return jsonify(title="Language", error=str(exc)), 400
    return jsonify(current=study_language.describe(study_language.current()))


# The guided setup of a language (the home page): what it already has, and whether it opens.
@bp.get("/api/onboarding")
def api_onboarding():
    return jsonify(onboarding.status(language_of(request.args.get("language"))))


# Finished or closed: it doesn't open again for the language.
@bp.post("/api/onboarding/done")
def api_onboarding_done():
    language = language_of(json_body().get("language"))
    onboarding.finish(language)
    return jsonify(onboarding.status(language))
