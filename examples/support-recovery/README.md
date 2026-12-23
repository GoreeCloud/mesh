# Support delivery recovery fixture

This development fixture tests how a private support request could be delivered without losing it or sending it twice. It uses made-up requests and test keys only. It is not a support inbox: it has no address, no network connection and no real reports.

## How it works
1. `support_ledger.py` records a request as pending before anything is sent. The same request ID with different content is refused.
2. `support_adapter.py` hands the request to the recipient once. If the reply is lost, the request stays pending and is never sent again. Reconciling asks the recipient whether it accepted the request.
3. `support_recipient.py` records one acceptance in its own database and returns a receipt. Repeating the same request returns the same receipt.
4. The adapter checks the receipt's proof before it marks the request accepted.

Neither database stores the text of a report. Both need a private folder and file that only the owner can read, and neither is created again by accident when reopened.

## Tests
The tests need Linux and Python 3:

```sh
python3 -B -m unittest discover -s examples/support-recovery -v
```

They cover repeated and simultaneous requests, changed content, denied access, forged receipts and reopening after a lost reply. `test_support_crash.py` stops a process suddenly just before and just after each of the three database saves, then checks that unfinished saves are undone, finished ones remain, and no request is accepted twice.

`ui-contract-smoke.mjs` runs the real GC UI delivery code against this fixture for three kinds of request and four outcomes: accepted, lost reply, denied and forged receipt. It checks the SHA-256 of both GC UI files before loading them. The required `fixture` check runs it against GoreeCloud/gc-ui at `932c23103b59e605cf5aa2f6b20b14e1db71cc26`. To run it yourself, copy `lab/support-draft.js` and `lab/private-support-delivery.js` from that commit into a private folder with a `package.json` that contains `{"type":"module"}`, then run:

```sh
node examples/support-recovery/ui-contract-smoke.mjs FOLDER
```

## Limits
- A stopped process is tested. Power loss, disk failure, backup and restore, and several servers are not.
- Two requests with different IDs are treated as different, even if the text is the same.
- Each database stops at 1,000 requests. Nothing is deleted automatically.
- A real service would still need sign-in, consent, key storage, a retention policy and a real recipient.
- Never run the crash tests against real data.
