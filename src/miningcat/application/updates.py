from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from miningcat.application import activity
from miningcat.infrastructure.system import updates


class Outcome(Enum):
    # The clone cannot update on its own, and check.off says why.
    OFF = "off"
    UP_TO_DATE = "up to date"
    UPDATED = "updated"
    # FAILED means that the code did not move or the look for an update failed, and error says why.
    # INSTALL_FAILED means that the code moved without its packages, which need `make install`.
    FAILED = "failed"
    INSTALL_FAILED = "install failed"

    @property
    def code_changed(self) -> bool:
        return self in (Outcome.UPDATED, Outcome.INSTALL_FAILED)


@dataclass(frozen=True)
class UpdateOutcome:
    outcome: Outcome
    check: updates.UpdateCheck
    error: str = ""


INSTALL_FAILED = (
    "MiningCat is updated, but installing its packages failed (see pip's output in the terminal): run make install."
)
# The portable release: the next launch tries the install again (updates.pending_install).
RELEASE_INSTALL_FAILED = (
    "MiningCat is updated, but installing its packages failed (see the terminal): start MiningCat again to try again."
)
# After INSTALL_FAILED: the server isn't running (neither the old code nor the new one would run right).
START_AGAIN = "Then start MiningCat again (make gui)."


def commits(count: int) -> str:
    return f"{count} new commit{'s' * (count > 1)}"


def what(check: updates.UpdateCheck) -> str:
    """What an update brings: a version of the release, or commits of a clone."""
    return f"version {check.target}" if check.release else commits(check.commits)


def install_failed(check: updates.UpdateCheck) -> str:
    return RELEASE_INSTALL_FAILED if check.release else INSTALL_FAILED


def describe(check: updates.UpdateCheck, changes: bool = False) -> list[str]:
    """Where the clone stands, in lines; `changes`: with the subjects of the new commits."""
    if check.off:
        return [f"Updates off: {check.off}"]
    if check.error:
        return [f"Can't look for an update: {check.error}"]
    if not check.available:
        return ["MiningCat is up to date."]
    lines = [f"An update is available ({what(check)})" + (":" if changes else ".")]
    return lines + [f"  - {subject}" for subject in check.changes] if changes else lines


def update_now(
    say: Callable[[str], None] = print,
    say_up_to_date: bool = True,
    check: updates.UpdateCheck | None = None,
    install: bool = True,
) -> UpdateOutcome:
    """Updates MiningCat when a newer commit passed the CI (`check`: a look for it just made, else made here),
    telling how it goes with `say`. Not `install`: only the code moves, the caller installs the packages (with
    updates.install_packages, once no process uses them)."""
    check = check or updates.check()
    if not check.available:
        if check.off or check.error or say_up_to_date:
            for line in describe(check):
                say(line)
        if check.error:
            return UpdateOutcome(Outcome.FAILED, check, describe(check)[0])
        return UpdateOutcome(Outcome.OFF if check.off else Outcome.UP_TO_DATE, check)
    say(f"Updating MiningCat ({what(check)})…")
    try:
        result = updates.update(check, install)
    except updates.UpdateError as exc:
        say(f"Update failed: {exc}")
        return UpdateOutcome(Outcome.FAILED, check, str(exc))
    if result.returncode != 0:
        say(install_failed(check))
        return UpdateOutcome(Outcome.INSTALL_FAILED, check, install_failed(check))
    say(f"MiningCat is updated to {check.short(check.target)}.")
    activity.record("update", detail=check.short(check.target))
    return UpdateOutcome(Outcome.UPDATED, check)
