# DSH–MA integration sandbox

This is an isolated research candidate, not a production integration. The vendored JavaScript core is DSH-Memory at b84d4be8c3c37127ec499c99e90ceff95529e681, with the original MIT notice embedded. The MA signals reuse the MA Lab v0.2 browser-port approach, not the complete Python research engine.

- Full original observations and predecessor references are retained separately from DSH's derived records.
- DSH may omit, truncate, or merge records without altering the original archive.
- Direct and ripple scores are kept separate from MA prediction, activation, and lexical information-gain scores. No cross-score calibration is assumed.
- Explicit cue-specific feedback affects MA ranking; confirmed-use receipts reinforce a DSH item at most once per receipt. Inspection is read-only and does not itself constitute use.
- Two instances provide isolated in-memory state, not production multi-user authorization.
- Snapshot export is available; durable storage, restore, deletion synchronization, actual ACE dispatch, semantic encoder, and production integration are not implemented. DSH uses wall-clock time, MA uses the event day; unified clocks remain future integration work.

## Observed validation (2026-12-08)

13/13 equivalent assertions passed in an isolated JavaScript execution environment using the pinned actual DSH core and the bridge, with no model API calls. The Node test file records these assertions for reproduction; it has not separately been run under Node on the target server. The raw GitHub domain was unavailable from the local container, so the source was read with the GitHub connector and the isolated execution did not use the Node filesystem.

Run from the repository root:

```sh
node --test experiments/ma/hybrid/dsh_ma.test.mjs
```

Synthetic example: query 旧唱机转盘吱呀响. DSH direct retrieved e1; ripple retrieved e1 and e2. MA returned e1, e2 and e3; the latter two had zero direct lexical seed and positive episode propagation. These are implementation smoke tests, not a comparative accuracy benchmark.

No production code, deployment, real conversation records, or ACE configuration changed.
