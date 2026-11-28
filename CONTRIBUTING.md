# Contributing to VeriClaim

1. **No auto-approval without a benchmark.** Any change to
   `adjudication/decide.py` or `verification/` must ship with a test
   and, from Phase 4 on, a benchmark run showing the effect.
2. **Typed boundaries.** New cross-module data goes in
   `models/schemas.py` first.
3. **Messy-first tests.** Every new rule needs a passing case *and* a
   messy/adversarial case (bad math, missing date, injection text).
4. **Checks:** `make lint && make typecheck && make test` — all green
   before a PR.
5. **No secrets in code or fixtures.** Use `.env` (see `.env.example`);
   generated cases use synthetic merchants and amounts.
