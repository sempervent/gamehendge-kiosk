"""Actionable incident briefs. Recommendations are not executable actions."""

from __future__ import annotations

CLASS_BY_RULE = {
    "GH.CAP.VOLUME": "CAPACITY RISK",
    "GH.CAP.POOL": "CAPACITY RISK",
    "GH.CAP.FS": "CAPACITY RISK",
    "GH.QNAP.STATE": "DEGRADED PERFORMANCE",
    "GH.HOST.TEMP": "DEGRADED PERFORMANCE",
    "GH.HOST.TEMP.HIST": "HISTORICAL EVENT",
    "GH.DISK.MAINT": "HISTORICAL EVENT",
    "GH.ZFS.ERROR.HIST": "HISTORICAL EVENT",
    "GH.SMART.CRC": "HISTORICAL EVENT",
    "GH.SMART.AGE": "KNOWN MAINTENANCE",
    "GH.ZFS.POOL": "CURRENT FAILURE",
    "GH.ZFS.MEMBER": "CURRENT FAILURE",
    "GH.SMART.HEALTH": "CURRENT FAILURE",
    "GH.MON.TARGET": "MONITORING FAILURE",
    "GH.MON.PROM": "MONITORING FAILURE",
    "GH.MON.QUERY": "MONITORING FAILURE",
    "GH.MON.WRITER": "MISSING COVERAGE",
    "GH.QNAP.COVERAGE": "MISSING COVERAGE",
    "GH.SEC.SSH.COVERAGE": "MISSING COVERAGE",
    "GH.BKP.EVIDENCE": "MISSING COVERAGE",
    "GH.BKP.RESTORE.MISSING": "MISSING COVERAGE",
    "GH.AI.COVERAGE": "MISSING COVERAGE",
    "GH.IOT.BACKUP": "MISSING COVERAGE",
    "GH.HOST.TIMEZONE": "UNVERIFIED STATE",
    "GH.HOST.CLOCK": "UNVERIFIED STATE",
    "GH.HOST.CLOCK.SKEW": "UNVERIFIED STATE",
    "GH.HOST.CLOCK.OFFSET": "UNVERIFIED STATE",
    "GH.MAINT.RECORD": "KNOWN MAINTENANCE",
}

AUTH_RULES = {
    "GH.ZFS.POOL",
    "GH.ZFS.MEMBER",
    "GH.SMART.HEALTH",
    "GH.CAP.VOLUME",
    "GH.HOST.TEMP",
}


def classify(finding):
    rule = finding.get("ruleId") or ""
    if finding.get("state") == "Resolved":
        return "HISTORICAL EVENT"
    if finding.get("state") == "Unknown":
        return "UNVERIFIED STATE"
    if rule in CLASS_BY_RULE:
        return CLASS_BY_RULE[rule]
    queue = finding.get("queue") or ""
    if queue == "Improve monitoring":
        return "MISSING COVERAGE"
    if queue == "Schedule maintenance":
        return "KNOWN MAINTENANCE"
    if finding.get("severity") in ("P1", "P2"):
        return "CURRENT FAILURE"
    return "UNVERIFIED STATE"


def _host(finding):
    hosts = finding.get("hosts") or finding.get("affected") or []
    if hosts:
        return ", ".join(str(item) for item in hosts)
    return finding.get("host") or finding.get("resourceId") or "unspecified"


def diagnostic_commands(finding):
    host = finding.get("host") or ""
    resource = finding.get("resourceId") or ""
    rule = finding.get("ruleId") or ""
    commands = []
    if rule.startswith("GH.HOST.TEMP") and host:
        commands.append(f"ssh {host}-ops 'cat /sys/class/hwmon/hwmon*/temp*_input'")
        commands.append(
            f"ssh {host}-ops 'grep -H . /sys/devices/system/cpu/cpu0/thermal_throttle/*'"
        )
    elif rule.startswith("GH.CAP.FS") and host:
        mount = resource.split(":")[-1] if resource.startswith("filesystem:") else "/"
        commands.append(f"ssh {host}-ops 'df -hT {mount}'")
    elif rule == "GH.CAP.VOLUME":
        commands.append("Review Tela volume utilization and vendor WARNING separately from RAID health.")
    elif rule.startswith("GH.ZFS") or rule.startswith("GH.SMART") or rule == "GH.DISK.MAINT":
        commands.append("ssh mcgrupp-ops true  # zpool is collector-owned; do not start a scrub from the kiosk")
    elif rule.startswith("GH.MON"):
        commands.append("curl -fsS http://172.16.1.78:9090/-/ready")
    elif rule == "GH.QNAP.COVERAGE":
        commands.append("A successful SNMP scrape is not RAID or disk health.")
    return commands


def enrich(finding):
    classification = classify(finding)
    evidence = [str(item) for item in (finding.get("evidence") or []) if item]
    actions = [str(item) for item in (finding.get("actions") or []) if item]
    commands = finding.get("commands") or []
    rendered = [
        item.get("rendered") or item.get("note") or item.get("command")
        for item in commands
        if isinstance(item, dict)
    ]
    finding["classification"] = classification
    finding["what"] = finding.get("title") or finding.get("ruleId")
    finding["where"] = _host(finding)
    finding["whyMatters"] = finding.get("why") or finding.get("impact")
    finding["howKnown"] = evidence[0] if evidence else "No current observation is attached."
    finding["whatToDo"] = actions[0] if actions else "Inspect the attached evidence before changing the system."
    finding["howToVerify"] = (
        finding.get("recovery")
        or finding.get("recoveryCriteria")
        or "Fresh measurements return to the recovery condition."
    )
    finding["authorizationRequired"] = (finding.get("ruleId") in AUTH_RULES) or (
        finding.get("severity") in ("P1", "P2") and classification == "CURRENT FAILURE"
    )
    finding["diagnosticCommands"] = diagnostic_commands(finding) + [item for item in rendered if item]
    finding["remediationNote"] = (
        "Remediation commands are recommendations. The kiosk does not execute them."
    )
    finding["trend"] = finding.get("trend") or (
        "recovering" if finding.get("state") == "Recovering" else finding.get("state") or "unknown"
    )
    return finding


def enrich_all(findings):
    return [enrich(row) for row in findings]
