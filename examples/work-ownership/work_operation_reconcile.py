# SPDX-License-Identifier: Apache-2.0
"""Read-only reconciliation of quarantined disposable ledger snapshots."""
import contextlib
import hashlib
import sqlite3

from work_operation_backup import private_read, reject_sidecars, manifest_valid, inspect, MAX_ROWS
from work_operation_ledger import require, tag

def verified_snapshot(path,manifest):
    require(manifest_valid(manifest),"invalid_expected_manifest")
    raw=private_read(path);reject_sidecars(path)
    require(len(raw)==manifest["bytes"] and hashlib.sha256(raw).hexdigest()==manifest["sha256"],"backup_integrity_failure")
    with contextlib.closing(sqlite3.connect(":memory:",isolation_level=None)) as db:
        db.deserialize(raw)
        db.execute("PRAGMA trusted_schema=OFF")
        info=inspect(db,"quarantine")
        require(all(info[k]==manifest[k] for k in info),"manifest_state_mismatch")
        ops={r[0]:r[1:] for r in db.execute("SELECT operation,actor,service,reference,proposal,ticket_hash,phase,evidence FROM operations LIMIT ?",(MAX_ROWS+1,))}
        receipts={r[0]:r[1:] for r in db.execute("SELECT operation,reviewer,evidence,previous_phase,outcome,basis FROM recoveries LIMIT ?",(MAX_ROWS+1,))}
        return info,ops,receipts

def reconcile(restored,restored_manifest,authority,authority_manifest,expected_checkpoint):
    """Compare verified historical candidate to independently held authority.

    Neither manifests nor checkpoint authenticate their custodian. A match is
    never activation permission. No writes or external calls are performed.
    """
    tag(expected_checkpoint)
    before,old_ops,old_receipts=verified_snapshot(restored,restored_manifest)
    after,new_ops,new_receipts=verified_snapshot(authority,authority_manifest)
    require(after["checkpoint"]==expected_checkpoint,"authority_checkpoint_mismatch")
    counts={"missing_operations":0,"additional_operations":0,"binding_conflicts":0,
            "phase_conflicts":0,"advanced_operations":0,"receipt_conflicts":0,
            "additional_receipts":0}
    counts["missing_operations"]=len(old_ops.keys()-new_ops.keys())
    counts["additional_operations"]=len(new_ops.keys()-old_ops.keys())
    for key in old_ops.keys() & new_ops.keys():
        old,new=old_ops[key],new_ops[key]
        if old[:5]!=new[:5]:
            counts["binding_conflicts"]+=1;continue
        if old[5:]==new[5:]:continue
        a,b=old[5],new[5]
        if a=="reserved" and b in ("dispatching","committed","no_write") or a=="dispatching" and b in ("committed","no_write"):
            counts["advanced_operations"]+=1
        else:
            counts["phase_conflicts"]+=1
    for key,receipt in old_receipts.items():
        if new_receipts.get(key)!=receipt:counts["receipt_conflicts"]+=1
    counts["additional_receipts"]=len(new_receipts.keys()-old_receipts.keys())
    conflict=any(counts[k] for k in ("missing_operations","binding_conflicts","phase_conflicts","receipt_conflicts"))
    exact=before["checkpoint"]==after["checkpoint"]
    require(not exact or not any(counts.values()),"checkpoint_comparison_mismatch")
    result="divergent_history" if conflict else ("matching_history" if exact else "authority_ahead")
    return {"status":result,"dispatch_allowed":False,"activation_allowed":False,
            "scope":"disposable_quarantined_history","restored_unresolved":before["unresolved"],
            "authority_unresolved":after["unresolved"],**counts}
