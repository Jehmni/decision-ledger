# Decision Ledger · Design decisions

## Which values belong in the record?

A reference to a policy version alone would leave us unable to detect a changed threshold that happens to produce the same result. Keep the applied threshold next to the input, version, request ID and route. Compare both the threshold and the route during replay.

## Why acquire a write lock before looking up the request?

Two workers can otherwise read the same absent ID. SQLite serialises the competing writes. A matching retry gets the saved result, while a conflicting retry gets an explicit error. This trades write throughput for a small concurrency model that can be tested on a laptop.

A read transaction gives the audit a consistent view of policies and decisions. The proposed limit is applied only to records that passed replay.

## Where does the guarantee end?

The CLI prevents policy redefinition. Someone with direct access to the database can alter both tables. Replay checks internal consistency and cannot prove an entry is authentic or detect a coordinated rewrite. A multi-user deployment would need access control and independent evidence of the original records.

[Return to the tool](README.md)
