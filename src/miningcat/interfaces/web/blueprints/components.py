"""Settings › Components: the optional parts of MiningCat (infrastructure/system/components.py), installed or removed
as a job (its log is the settings'), and the OCR engine (infrastructure/ocr/engine.py)."""

from flask import Blueprint, jsonify, request

from miningcat.application import user_preferences
from miningcat.application.converter.jobs import InstallJob
from miningcat.infrastructure.ocr import engine as ocr_engine
from miningcat.infrastructure.system import components, pip
from miningcat.interfaces.web.errors import UserError
from miningcat.interfaces.web.jobs import JobBusyError, current_state
from miningcat.interfaces.web.requests import json_body

bp = Blueprint("components", __name__)

# A service account key is a few KB.
MAX_KEY_BYTES = 64 * 1024


def _component(component_id: str) -> components.Component:
    component = components.COMPONENTS.get(component_id)
    if component is None or not component.supported:
        raise UserError("Unknown component", f"No component {component_id!r} on this system.", 404)
    return component


def _start(job: InstallJob):
    state = current_state()
    try:
        state.start_job(job, lambda _: state.bus.publish({"type": "done", "kind": "install"}))
    except JobBusyError as exc:
        raise UserError("Busy", str(exc), 409)
    return jsonify(started=True)


@bp.get("/api/components")
def api_components():
    return jsonify(
        components=components.status(),
        pytorch=components.pytorch_status(),
        ocr={
            "engines": ocr_engine.engines_status(),
            "preferred": user_preferences.ocr_engine(),
            "google_vision_key": ocr_engine.GOOGLE_VISION_CREDENTIALS.exists(),
        },
    )


@bp.post("/api/components/<component_id>/install")
def api_install_component(component_id: str):
    _component(component_id)
    build = json_body().get("pytorch")
    if build is not None and build not in pip.pytorch_builds():
        raise UserError("Unknown PyTorch build", f"This computer can't take PyTorch's {build!r} build.")
    return _start(InstallJob(component_id, "settings", pytorch=build))


@bp.post("/api/components/<component_id>/uninstall")
def api_uninstall_component(component_id: str):
    needing = components.required_by(_component(component_id).id)
    if needing:
        raise UserError("Can't uninstall", f"{', '.join(needing)} need it: uninstall them first.")
    if not components.uninstall_commands(component_id):
        raise UserError("Can't uninstall", "This component can't be uninstalled from MiningCat.")
    return _start(InstallJob(component_id, "settings", uninstall=True))


@bp.post("/api/ocr/google-vision-key")
def api_save_google_vision_key():
    upload = request.files.get("key")
    if upload is None:
        raise UserError("Missing file", "Choose the JSON key of your Google Cloud service account.")
    data = upload.read(MAX_KEY_BYTES + 1)
    if len(data) > MAX_KEY_BYTES:
        raise UserError("Not a key", "This file is too large to be a service account key.")
    try:
        ocr_engine.save_google_vision_credentials(data)
    except ocr_engine.CredentialsError as exc:
        raise UserError("Not a key", str(exc))
    return jsonify(saved=True)


@bp.delete("/api/ocr/google-vision-key")
def api_remove_google_vision_key():
    ocr_engine.remove_google_vision_credentials()
    if user_preferences.ocr_engine() == "gvision":
        user_preferences.save_preferences({"ocr_engine": ocr_engine.AUTO})
    return jsonify(removed=True)
