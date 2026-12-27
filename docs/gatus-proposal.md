# Gatus independent monitoring proposal

Gatus is the preferred independent watchdog. It is not deployed by this release.

Intended host: Errand Wolfe.

Interface: `gamehendge.gatus.v1`

Until Gatus is commissioned, the console uses fixtures or an empty observation set. Fixture evidence is labeled and is not live independent monitoring.

## Proposed checks

| Check | Distinguishes |
| --- | --- |
| Bertha connectivity | Host reachability, not application health |
| Prometheus readiness | `/ -/ready` on the Prometheus process |
| OleSteamy console API | Loopback API reachability from a local collector, because production currently binds `127.0.0.1:8787` |
| Pi-hole DNS resolution | Resolver response, not every DNS record's correctness |
| Home Assistant availability | HTTP reachability, not automation correctness |
| Tela reachability | Network path, not QNAP vendor health |
| McGrupp reachability | Host reachability, not ZFS health |
| Gateway connectivity | Default gateway reachability |

Endpoint availability is not underlying application correctness.

## Constraints

- Do not deploy Gatus from the kiosk.
- Do not bind the production console beyond loopback without separate authorization.
- Pin an architecture-specific image digest if a later authorized deployment proceeds.
- Keep notifications local until separately authorized.
- A remote watchdog cannot currently probe the OleSteamy console API without a local collector or an authorized bind change.
