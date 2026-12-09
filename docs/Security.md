# Security

Cybersecurity, anti-tampering and data-theft prevention are explicit contest objectives (S1). The preparation baseline protects the development host; it is not a complete application security design.

## Reported baseline (H2–H4)

| Control | Last known state |
| --- | --- |
| Network | ZeroTier online, primary remote access |
| SSH | Dropbear; key authentication worked over VPN; password login intended disabled |
| Inbound firewall | Default drop; allow authorized ZeroTier traffic; unsolicited physical-network inbound blocked |
| Outbound | Unrestricted; established traffic allowed |
| Forwarding | Blocked in preparation baseline |
| Listener binding | TCP 22 and 8765 reported on `0.0.0.0` on Pi 4; filtering relies on firewall |
| Kernel hardening | Redirect/source-routing/interface/systemd checks reported; some additional sysctl checks pending |
| Recovery | Local display/keyboard; no fallback network configuration |

SSH was tested inaccessible on local Wi-Fi during preparation. Pi 4 firewall rules and ZeroTier access were subsequently reported checked. Re-test both positive and negative paths after configuration changes. Verify key-only behavior and IPv6 exposure explicitly; do not infer them from an IPv4 listener listing. Exact peer addresses, interface identifiers and keys are intentionally omitted.

Earlier phone-specific ZeroTier troubleshooting found ARP and ICMP traffic but no SSH TCP SYN reaching the Pi; not resolved in recovered history. Do not weaken the firewall on that basis alone. Current phone connectivity needs independent verification if required.

## Application risks and suggested controls (not fully implemented)

| Risk | Candidate control / verification |
| --- | --- |
| Unauthorized dashboard or actuator access | Explicit authentication and authorization; least privilege; enforce permissions server-side |
| Data theft / camera privacy | Minimize collection and retention; restrict capture/stream access; avoid secrets or personal data in logs |
| Network interception | Choose authenticated encrypted transport appropriate to final deployment; review VPN trust and TLS needs |
| Malicious or malformed device messages | Validate message schema and allowed ranges; reject unknown commands; limit rates and time out safely |
| Tampered application or firmware | Track trusted releases and checksums; restrict write permissions; review physical access and update integrity |
| Cloned image identity | Regenerate/rotate unique identities and host keys where applicable; verify before concurrent deployment |
| Accidental exposure | Inspect listeners and both IPv4/IPv6 rules; probe physical LAN and unauthorized peers; minimize published ports |
| Unsafe actuation | Establish safe relay state, failure behavior and explicit authorization; test with safe loads only |
| RFID abuse | Verify reader/card technology; do not assume card UID alone provides strong authentication |
| Sensor failure or spoofing | Distinguish stale/invalid values from valid measurements; validate alarms and failure states |

These are security design candidates, not user-approved feature requirements or claims of compliance. The prototype must not be treated as a certified gas alarm, life-safety device or secure access-control system. Exact threat model, roles, credential management, data retention and response policy remain open.

## Deployment decision pending

The contest source explicitly leaves public web versus VPN publication undecided. Current ZeroTier development access does not imply a final decision. If public exposure is selected, reassess network boundaries, TLS, authentication, authorization and operational exposure before publishing. If VPN-only is selected, still enforce application-level authorization appropriate to the use case. Local touchscreen access also requires a considered trust model.

## Verification checklist (pending unless noted above)

- Inspect current firewall and listening sockets; test allowed access and blocked physical-network access, including IPv6 where applicable.
- Verify password SSH is rejected and unauthorized VPN peers cannot reach restricted services.
- Review outstanding kernel checks (`tcp_syncookies`, broadcast ICMP handling, `dmesg` and kernel-pointer restrictions) against the current system.
- Verify identities and host keys after image cloning; review file permissions and avoid publishing secrets.
- Once application interfaces exist, test unauthenticated/unauthorized commands, malformed messages, stale sensor input, data leakage and fail-safe behavior.

## Acquisition security review (2026-12-09)

Source inspection (S4–S5): Python bounds the line buffer to 1024 bytes, parses JSON and handles common malformed messages; DHT errors clear temperature/humidity. Firmware recognizes only PING and the two relay commands. These are partial controls, not complete schema validation or authentication.

Remaining gaps: validate event types, required fields, numeric ranges and binary flags strictly; reject unknown events; handle oversized firmware commands without interpreting a suffix; establish per-sensor freshness, disconnect/reconnect and fail-safe policy. USB serial has no application authentication or integrity protection. Restrict serial device access and physical access. The current reader prints RFID UIDs; review logging and retention before deployment. UID alone is not authentication. Relay state is firmware-reported, not physical feedback; off at startup does not establish a safe state for every load. No automatic gas or relay decisions are active. Test with safe loads only.
