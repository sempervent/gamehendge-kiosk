"""Backup and restore evidence classification. Checksums do not prove recoverability."""

STATES = (
    "not-configured",
    "configuration-unknown",
    "scheduled",
    "attempted",
    "completed",
    "integrity-verified",
    "restore-tested",
    "restore-failed",
    "evidence-stale",
    "evidence-unavailable",
)


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def classify_host(values, now, freshness=900, operator=None):
    values = values or {}
    operator = operator or {}
    backup = _num(values.get("backupAt"))
    restore = _num(values.get("restoreAt"))
    attempted = _num(values.get("backupAttemptAt"))
    scheduled = _num(values.get("backupNextAt"))
    integrity = values.get("backupIntegrity")
    restore_failed = values.get("restoreFailed")
    configured = operator.get("backupConfigured")
    source = []
    if backup is not None:
        source.append("gamehendge_backup_last_success_seconds")
    if restore is not None:
        source.append("gamehendge_restore_last_verified_seconds")
    if attempted is not None:
        source.append("gamehendge_backup_last_attempt_seconds")
    if scheduled is not None:
        source.append("gamehendge_backup_next_scheduled_seconds")

    if restore_failed in (1, True, "1"):
        state = "restore-failed"
    elif restore is not None and now - restore <= 90 * 86400:
        state = "restore-tested"
    elif integrity in (1, True, "1") and backup is not None:
        state = "integrity-verified"
    elif backup is not None and now - backup <= 36 * 3600:
        state = "completed"
    elif backup is not None and now - backup > 36 * 3600:
        state = "evidence-stale"
    elif attempted is not None:
        state = "attempted"
    elif scheduled is not None:
        state = "scheduled"
    elif configured is False:
        state = "not-configured"
    elif configured is True:
        state = "configuration-unknown"
    elif backup is None and restore is None:
        state = "evidence-unavailable"
    else:
        state = "configuration-unknown"

    next_action = {
        "not-configured": "Record whether backups are intentionally absent, then configure a job if required.",
        "configuration-unknown": "Confirm backup configuration from operator evidence. Missing metrics are not a successful backup.",
        "scheduled": "Wait for the scheduled attempt and collect completion evidence.",
        "attempted": "Inspect the attempt result. An attempt is not a completed backup.",
        "completed": "Completion is not recoverability. Schedule a restore verification.",
        "integrity-verified": "A checksum is not a restore test. Verify restore independently.",
        "restore-tested": "Keep the restore record current.",
        "restore-failed": "Inspect the failed restore test before treating recovery as ready.",
        "evidence-stale": "Refresh backup evidence. Stale success is not current protection.",
        "evidence-unavailable": "Install or repair backup evidence collection. Do not execute a backup from the kiosk.",
    }[state]
    observed = backup or restore or attempted or scheduled
    return {
        "state": state,
        "backupAt": backup,
        "restoreAt": restore,
        "attemptedAt": attempted,
        "scheduledAt": scheduled,
        "observedAt": observed,
        "ageSeconds": None if observed is None else max(0, now - observed),
        "source": source or ["absent"],
        "nextAction": next_action,
        "recoverable": False if state != "restore-tested" else True,
        "checksumProvesRestore": False,
    }


def classify_home_assistant(entities, scrape_up):
    backup_rows = [
        row
        for row in entities or []
        if "backup" in str(row.get("entity") or "").lower()
    ]
    unavailable = [row for row in backup_rows if not row.get("available")]
    if not scrape_up:
        ha_state = "unknown"
        evidence = "evidence-unavailable"
    elif unavailable:
        ha_state = "online"
        evidence = "evidence-unavailable"
    elif backup_rows:
        ha_state = "online"
        evidence = "completed" if all(row.get("available") for row in backup_rows) else "configuration-unknown"
    else:
        ha_state = "online" if scrape_up else "unknown"
        evidence = "configuration-unknown"
    return {
        "homeAssistant": ha_state,
        "backupEvidence": evidence,
        "unavailableSensors": [row.get("entity") for row in unavailable],
        "note": "Unavailable Home Assistant backup sensors do not prove Home Assistant itself is unavailable.",
    }


STATUS_CONTRACT = {
    "schema": "gamehendge.backup.status.contract.v1",
    "capability": "backup.status",
    "implemented": False,
    "execute": False,
    "requiredDistinctions": [
        "backup exists",
        "backup completed successfully",
        "backup integrity verified",
        "restore demonstrated",
        "recovery objective known",
        "backup destination independent",
    ],
    "requiredFields": [
        "resourceId",
        "hostId",
        "observedAt",
        "capability",
        "capabilityVersion",
        "receiptId",
        "verificationStatus",
        "provenance",
        "backupConfigured",
        "lastAttemptAt",
        "lastSuccessAt",
        "lastIntegrityAt",
        "lastRestoreTestAt",
        "destinationIndependent",
        "recoveryObjective",
    ],
    "note": (
        "BUTTER backup.status remains a proposal. The kiosk can classify these "
        "fields when authenticated receipts exist. Missing evidence stays "
        "evidence-unavailable. Checksums do not prove restore. The kiosk does "
        "not create backup jobs or execute the Heimdall migration."
    ),
}


ASSETS = (
    "olesteamy-kiosk-configuration",
    "olesteamy-production-console-state",
    "bertha-compose-configuration",
    "bertha-application-data",
    "heimdall-migration-pilot",
    "bertha-docker-named-volumes",
    "prometheus-configuration-and-data",
    "mcgrupp-storage",
    "tela-critical-data",
    "home-assistant",
    "pi-hole-configuration",
    "butter-operational-configuration",
    "butter-private-operational-configuration",
)


def asset_inventory():
    rows = []
    for asset in ASSETS:
        rows.append(
            {
                "asset": asset,
                "backupRequired": True,
                "backupExists": False,
                "backupCompletedSuccessfully": False,
                "integrityVerified": False,
                "restoreDemonstrated": False,
                "recoveryObjectiveKnown": False,
                "destinationIndependent": False,
                "policyKnown": False,
                "lastSuccessfulBackupKnown": False,
                "integrityVerificationKnown": False,
                "restoreTestKnown": False,
                "destinationKnown": False,
                "independent": False,
                "coverage": "missing",
                "note": "RAID, snapshots, synchronization, or a migrated SSD copy are not a demonstrated recoverable backup.",
            }
        )
    return {
        "schema": "gamehendge.backup.inventory.v1",
        "assets": rows,
        "covered": 0,
        "required": len(rows),
        "note": "No asset currently has demonstrated restore evidence. Collection must not execute backup jobs from the kiosk.",
        "statusContract": STATUS_CONTRACT,
    }
