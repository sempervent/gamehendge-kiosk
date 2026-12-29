# Permanent Gatus receipt handoff

Status: designed and implemented for isolated preview. Production ingestion remains disabled.

Gatus stays bound to `127.0.0.1:8080` on Errand Wolfe. The production kiosk must not receive operator SSH credentials, a Docker socket, or a LAN path to Gatus.

## Compared mechanisms

| Mechanism | Assessment |
| --- | --- |
| Dedicated restricted observation retrieval | A future account could fetch only the loopback Gatus statuses. That still gives the consumer a remote login path and is unnecessary for the first permanent handoff. |
| Authenticated bounded receipt publication | Preferred. An independent collector on Wolfe reads loopback Gatus, writes a `gamehendge.gatus.receipt.v1` file atomically, and a later restricted transfer places that file in a preview or production inbox. |
| Small independent collector outside the production kiosk boundary | Required companion to publication. The collector runs on Wolfe or another non-kiosk host. The kiosk only reads a local receipt file. |

BUTTER receipt handoff prefers the same operator-mediated file transfer for the first live commissioning. The kiosk remains a consumer.

## Receipt requirements

- Schema `gamehendge.gatus.receipt.v1`
- Trusted provenance
- UTC observation and publication timestamps
- Freshness limit of 300 seconds
- Bounded observation count
- Atomic publication by temporary file, `fsync`, and rename
- Explicit failure states: missing, invalid, untrusted provenance, stale, unavailable, empty
- Loopback source bind `127.0.0.1:8080`
- No public network exposure
- No unrestricted SSH access
- No Docker socket access for the consumer
- No persistent Gatus database required

Preview may still fetch statuses over the existing operator SSH path. That path is labeled `preview-operator-fetch` and is not a production credential design.

## Docker memory limit

The Gatus container requests a memory limit. Errand Wolfe currently exposes cgroup controllers `cpuset cpu io pids`. The memory controller is absent, so Docker discarded the limit. Process RSS remains the usable memory observation. This milestone does not change Wolfe boot parameters or reboot the host.

## Production

Leave `GATUS_OBSERVATIONS` unset in production until the handoff has passed acceptance. Missing Gatus observations are independent-monitor absence. They are not proof that Bertha is down.
