# SPDX-License-Identifier: Apache-2.0
"""Disposable recovery contract; trusted verification callbacks, no live adapters."""
from work_operation_ledger import transaction, require, tag, Refused

# This module is deliberately not a CLI or API endpoint. Callbacks must be
# supplied by the trusted authority, not by a client. They perform bounded
# offline verification of already collected, authoritative evidence.
BINDINGS=("operation","actor","service","reference","proposal","phase")
PROOF_FIELDS=set(BINDINGS)|{"reviewer","evidence","outcome","writer_excluded","owner_terminal","basis"}

def recover(path,operation,reviewer,evidence,authorize,verify):
    for value in (operation,reviewer,evidence): tag(value)
    with transaction(path) as db:
        row=db.execute("SELECT * FROM operations WHERE operation=?",(operation,)).fetchone()
        require(row is not None,"operation_not_found")
        binding={key:row[key] for key in BINDINGS}
        request={**binding,"reviewer":reviewer,"evidence":evidence}
        # No disclosure or state change without authority-specific approval.
        require(authorize(dict(request)) is True,"recovery_not_authorized")
        if row["phase"] in ("committed","no_write"):
            prior=db.execute("SELECT * FROM recoveries WHERE operation=?",(operation,)).fetchone()
            require(prior is not None and prior["reviewer"]==reviewer and prior["evidence"]==evidence
                    and prior["outcome"]==row["phase"],"terminal_operation")
            return {"status":row["phase"],"recovered":True,"dispatch_allowed":False,"reused":True}
        proof=verify(dict(request))
        require(isinstance(proof,dict) and set(proof)==PROOF_FIELDS,"recovery_evidence_unverified")
        require(all(proof[key]==value for key,value in request.items()),"recovery_binding_mismatch")
        require(proof["writer_excluded"] is True and proof["owner_terminal"] is True,
                "writer_or_owner_outcome_unverified")
        # Mere absence from an inventory is never a definitive no-write proof.
        # Reserved operations never received the dispatch grant. Dispatching
        # operations need explicit, authoritative proof of a terminal outcome.
        outcome=proof["outcome"];basis=proof["basis"]
        if row["phase"]=="reserved":
            require(outcome=="no_write" and basis=="reservation_never_dispatched","invalid_recovery_basis")
        elif row["phase"]=="dispatching":
            require((outcome,basis) in (("committed","exact_owner_readback"),("no_write","authoritative_terminal_no_write")),
                    "invalid_recovery_basis")
        else:
            raise Refused("invalid_operation_phase")
        changed=db.execute("UPDATE operations SET phase=?,evidence=? WHERE operation=? AND phase=?",
                           (outcome,evidence,operation,row["phase"]))
        require(changed.rowcount==1,"recovery_state_changed")
        db.execute("INSERT INTO recoveries(operation,reviewer,evidence,previous_phase,outcome,basis) VALUES (?,?,?,?,?,?)",
                   (operation,reviewer,evidence,row["phase"],outcome,basis))
        return {"status":outcome,"recovered":True,"dispatch_allowed":False,"reused":False}
