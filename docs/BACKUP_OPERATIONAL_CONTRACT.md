# Backup operational contract — design, not a deployed service

The supported current deployment is a standalone MongoDB 8.0.34. The existing
AES-256-GCM rehearsal in `disaster_recovery.py` remains synthetic-only and refuses
non-loopback/customer namespaces. It is not a production export command or KMS
integration. `ops/backup/production-contract.yml` records required provisioning
inputs; its placeholders intentionally prevent a readiness claim.

For the current standalone topology, stop every API/worker/maintenance writer,
capture a durable checkpoint, acquire server-wide fsyncLock and take a filesystem
snapshot or full consistent database archive including indexes and durable intent
collections. Confirm unlock even after a lost acknowledgement. Abort and alert if
lock time can exceed 120 seconds; use a maintenance window and a topology/capacity
appropriate snapshot method instead of extending that time silently. A server with
other databases/writers is not eligible for this rehearsal or its server-wide lock.
No standalone transaction or live cross-collection point-in-time read is assumed.

A separately approved replica-set deployment requires a replica-set-consistent
provider snapshot and continuous oplog archival/replay with a recorded common
recovery timestamp. An arbitrary secondary dump without validated oplog boundaries
is insufficient. Replica-set backup is a different production adapter; the current
standalone rehearsal intentionally rejects replica sets. This task neither changes
the supported topology nor installs that adapter.

After snapshot completion, authenticate and encrypt a manifest containing server
version, topology, checkpoint timestamp, complete collection/index inventory,
schema/worker/request/organization protocol versions and content digests. Transfer
only ciphertext to a separately provisioned offsite failure domain with immutable
object retention. Initial retention targets are 24 hourly, 30 daily and 12 monthly
checkpoints, subject to an explicit business retention decision. These are targets;
no bucket, replication, retention lock or scheduler was created in this task.

Production key management must use a separately provisioned KMS key and one fresh
AES-256 data key per checkpoint. Bind wrapping/decryption to an authenticated context
identifying the backup service, environment and checkpoint; never put financial or
tenant labels into ordinary KMS/monitoring logs. Store only the wrapped data key and
key/version reference with ciphertext. Plaintext data keys exist only in the backup
process's bounded memory and are discarded after use. Never put keys in command
arguments, repository files, ordinary logs or CI artifacts. The existing owned 0600
key-file interface is retained for isolated synthetic testing only.

Rotate master keys through provider policy and validate a restore across rotation.
Retain decrypt permission/key material for old checkpoints until their retention
expires and a replacement restore is independently verified. Do not revoke an old
key merely because a new backup succeeded. Schedule backup at least hourly for the
target **RPO ≤1 hour**; target **RTO ≤30 minutes** assumes available infrastructure,
approved operator access and keys. Neither target has been established at production
scale. Synthetic measured durations remain separate evidence in the task report.

Separate application, snapshot writer, KMS administrator and restore roles. The
application cannot administer snapshots/KMS. The backup role writes checkpoints and
generates data keys but cannot delete offsite objects or authorize a restore. A
distinct approved break-glass role reads ciphertext and requests context-bound KMS
decryption into a fresh isolated restore namespace. Record access decisions and
checkpoint identifiers in a protected audit channel; never log datasets or secrets.

Every failed or overdue backup must emit authenticated operational status to a
collector and a staffed external receiver, with retry count, last successful
timestamp and a finite error category. Alert when the most recent verified success
is older than 75 minutes. Alert delivery, acknowledgement and escalation must be
tested; a firing Prometheus alert alone does not prove delivery to an operator.
No email, Slack or other external notification service is configured or contacted
by this task.

Restore is an operator-controlled sequence: authenticate the entire envelope,
restore into a fresh quarantined namespace, verify counts/indexes/schema and tenant
relationships, recover accepted organization/project/job/history intents, invalidate
source leases and process authority, independently recheck recognized mathematical
receipts, then start the actual API/worker and test role/tenant separation. Preserve
the newer checkpoint before any rollback. Never silently reset quota reservations,
reuse job keys or replace historical membership rows. Perform a scale-appropriate
drill at least monthly and after schema, topology or key-policy changes.

**NO-GO:** offsite encrypted storage, KMS policies/rotation, production-consistent
snapshot scheduling, staffed notification routing and production-size restore
evidence are not provisioned or verified here. Exact required operator inputs are
the unfilled fields in `production-contract.yml`; no production data was accessed.
