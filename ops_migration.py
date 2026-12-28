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
        "source": "/apps/heimdall/config",
        "destination": "/srv/containers/heimdall/config",
        "composeProject": "heimdall",
        "bind": "/apps/heimdall/config -> /config",
        "destinationMount": "/srv/containers",
        "destinationMountRequired": True,
        "originalRetained": True,
        "backupEvidence": "missing",
        "recoveryVerified": False,
        "complete": False,
        "note": (
            "Migration is planned only. Completion requires an application-consistent copy, "
            "updated bind mounts, service verification, and retained original data. "
            "The procedure must refuse to proceed when /srv/containers is not mounted. "
            "Intended destination configuration is not completion evidence."
        ),
        "states": list(STATES),
    }
