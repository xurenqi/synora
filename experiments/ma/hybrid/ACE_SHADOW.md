# ACE–MA shadow handoff (2026-12-08)

Candidate only; no deployment. The existing ACE A/B/C dispatcher is unchanged. A new opt-in Chat(..., ma_shadow=True) observer runs after route selection and before model dispatch, with a read transaction and a separate metadata-only event (rebuild.ma.shadow). Default is off; direct public tool commands are unaffected. No proposal is automatically injected into model messages or counted as successful use.

The Python adapter reads at most 128 completed turns of the current account, excludes deleted sessions, preserves conversation boundaries, and calls the local Node worker using stdin/stdout. The worker runs the existing hybrid DSH-MA engine in a fresh process; candidates use MA activation A, and carry lexical information increment G separately. Up to three candidates outside the visible turn set are returned as references. The explicit decide() helper can reject or select one, and rereads the source with account, completion, deletion and content-digest checks. It is not yet wired to a model or user decision and must not be exposed as an untrusted proposal API. Accepted text is historical data, not current facts or instructions; no model injection is enabled. This observer emits no historical text in its event.

Validation: 15/15 Python adapter unit tests actually ran with a synthetic SQLite schema and injected fake worker. Separately the JavaScript advice function ran against the actual committed hybrid engine in isolated JS, returning e1/e2/e3-equivalent references (activation 1/.5/.25), DSH direct count 1 and ripple count 2. The Node stdin entry point and full Chat.send integration have not run in this environment (GitHub DNS unavailable to local container; source read and committed through the connector). This is not an end-to-end server validation or accuracy evaluation.

Reproduce on a checkout:
    python -m unittest rebuild.test_ma_advisor -v
    node --test experiments/ma/hybrid/dsh_ma.test.mjs

Limits: 128-turn research window; worker rebuilds state each call; DSH clock remains wall-time; no durable feedback/restore, no calibrated acceptance or evidence value learning, no measured production latency. Next: actual Node/Python/Chat integration smoke with stub providers, then explicitly decide whether to enable a bounded real-context trial. Do not infer value from mere retrieval or successful dialogue.
