# Gatus deployment candidate

Status: independently commissioned on Errand Wolfe for isolated preview ingestion. Production console ingestion remains disabled.

Intended host: Errand Wolfe (`aarch64`). Current observation: Gatus `v5.38.0` is running from the pinned index digest, bound to `127.0.0.1:8080`.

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

## Commissioned runtime

- Image: `twinproduction/gatus:v5.38.0@sha256:085ed63da963728965d00a3c78aa6167e3bf135218485b893201758e079e8415`
- Bind: `127.0.0.1:8080` on Errand Wolfe
- Storage: in-memory, bounded results
- Checks: 60-second interval
- Privileges: read-only root, all capabilities dropped, no Docker socket, config mounted read-only

LAN clients cannot reach Gatus. A LAN bind was not used because no authorized firewall or network restriction exists. Isolated preview fetches statuses over the existing trusted SSH path. Production ingestion remains disabled.

ICMP checks failed after capabilities were dropped. Host checks therefore use previously validated TCP endpoints. Prometheus readiness uses `/-/ready`. Home Assistant uses HTTP 200. Pi-hole uses DNS `pi.hole` A `172.16.0.2`.

The kernel discarded the container memory limit because the memory cgroup controller is absent. Process RSS remains the usable memory observation.

## Operator acceptance procedure

1. Confirm Errand Wolfe identity and host key through the existing operations path.
2. Confirm the pinned image digest for `aarch64`.
3. Keep Gatus on loopback until an authorized client restriction exists.
4. Start with the proposed checks at a low frequency.
5. Verify each required interpreted state with fixtures first, then with authorized live observations.
6. Confirm the kiosk still treats missing Gatus observations as independent-monitor absence, not as a Bertha outage.
7. Do not change the production console bind address as part of this acceptance.

Application health remains unverified. Host reachability is not console correctness.

