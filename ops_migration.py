"""Storage migration visibility. Intended configuration is not completion evidence."""

STATES = (
    "planned",
    "in-progress",
    "completed",
    "recovery-verification-pending",
    "rollback-required",
    "original-retained",
    "backup-evidence-missing",
)


def current():
    return {
        "schema": "gamehendge.migration.v1",
        "pilot": "heimdall",
        "state": "planned",
        "source": "/apps/heimdall",
        "destination": "/srv/containers/heimdall",
        "composeProject": "heimdall",
        "bind": "/apps/heimdall/config -> /config",
        "originalRetained": True,
        "backupEvidence": "missing",
        "recoveryVerified": False,
        "complete": False,
        "note": (
            "Migration is planned only. Completion requires an application-consistent copy, "
            "updated bind mounts, service verification, and retained original data. "
            "Intended destination configuration is not completion evidence."
        ),
        "states": list(STATES),
    }
