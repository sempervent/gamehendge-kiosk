# Gatus deployment candidate

Status: preparation only. Do not deploy Gatus from this document without separate authorization.

Intended host: Errand Wolfe (`aarch64`). Current observation: SSH is listening, Docker is present, Gatus is inactive.

## Image

Pin an architecture-specific digest. Do not use an unpinned `latest` tag.

Candidate previously recorded for this workstream:

- `twinproduction/gatus:v5.38.0`
- linux/arm64 digest must be confirmed at commissioning time from the publisher, then recorded in the private deployment notes.

## Runtime constraints

- In-memory or otherwise bounded storage
- Low-frequency checks
- Bounded logs
- LAN-restricted bind
- No unnecessary persistent database
- No public notifications until separately authorized

## Proposed checks

| Check | Distinguishes |
| --- | --- |
| Bertha host connectivity | Network reachability, not application health |
| Prometheus `/-/ready` | Prometheus process readiness |
| OleSteamy host connectivity | Host reachability |
| Pi-hole DNS resolution | Resolver response |
| Home Assistant HTTP | HTTP reachability, not automation correctness |
| Tela reachability | Network path, not QNAP vendor health |
| McGrupp reachability | Host reachability, not ZFS health |
| Gateway connectivity | Default gateway reachability |

OleSteamy production console binds `127.0.0.1:8787`. Do not expose it to the LAN merely to make an external health check pass. A narrowly scoped alternative is a local collector on OleSteamy that writes a loopback observation for later independent comparison, or an authorized dedicated health endpoint that does not publish the console UI.

## Required interpreted states

- BERTHA ONLINE / PROMETHEUS ONLINE
- BERTHA ONLINE / PROMETHEUS UNAVAILABLE
- BERTHA UNREACHABLE
- BERTHA INTENTIONALLY OFFLINE
- GATUS UNAVAILABLE
- OBSERVATION STALE
- OBSERVATION UNKNOWN

## Operator acceptance procedure

1. Confirm Errand Wolfe identity and host key through the existing operations path.
2. Confirm the pinned image digest for `aarch64`.
3. Bind Gatus to the LAN address only.
4. Start with the proposed checks at a low frequency.
5. Verify each required interpreted state with fixtures first, then with authorized live observations.
6. Confirm the kiosk still treats missing Gatus observations as independent-monitor absence, not as a Bertha outage.
7. Do not change the production console bind address as part of this acceptance.

Use synthetic fixtures until actual Gatus commissioning has been separately authorized.
