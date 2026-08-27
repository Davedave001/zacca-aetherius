# Verify the Betti Engine Is Real — `classify_topology`

Before betting the loan-hopping "moat" on PMCA's persistent homology, confirm the code
that computes it is *real* and not a stub returning literals. This codebase has a track
record of exactly that failure: `evolution_modeler.project_trajectory` returned hardcoded
`0.93 / 0.38`, and the ethics-monitor PII check reported "safe" on records that still held
raw PII. Treat "Betti Numbers via Ripser" as a claim to verify, not a fact.

**Where it lives:** `continuous_particle_geometry_logger.py` calls
`from jax_conal_engine.geometry_discovery_engine import classify_topology`. That file is in
the `jax_conal_engine` package — which was **NOT** in the 108-page compendium. So the actual
homology implementation is unseen. Open it first.

---

## The 8 checks

**1. It exists and imports a real TDA library.**
```bash
sed -n '1,80p' jax_conal_engine/geometry_discovery_engine.py
grep -rnE "import (ripser|gudhi)|from (ripser|gudhi|gtda)" jax_conal_engine/
```
Expect a genuine `ripser`/`gudhi` import that is actually *called*, not imported-and-ignored.

**2. It is NOT a stub returning literals.** Read `classify_topology` end to end. Red flags:
- returns a hardcoded dict (`{"name": "...", "confidence": 0.9, "betti": [1,0]}`) regardless of input,
- `confidence` is a constant, or `betti`/`b1` never derives from the ripser output,
- `random.*` anywhere in the "analysis",
- a `try/except` that swallows the ripser call and falls back to canned values on every run.
The Betti numbers must be **read out of the persistence diagram**, not assigned.

**3. Smoke test — known shapes give known Betti numbers.** Betti-0 = connected components,
Betti-1 = loops. A noisy circle must yield b₁≈1; a blob b₁=0; two blobs b₀=2.
```python
import numpy as np
from jax_conal_engine.geometry_discovery_engine import classify_topology

circle = np.column_stack([np.cos(t := np.linspace(0, 2*np.pi, 200)), np.sin(t)]) \
         + np.random.normal(0, 0.02, (200, 2))
blob = np.random.normal(0, 1, (200, 2))
print("circle:", classify_topology(circle))   # expect a loop → b1 ≈ 1
print("blob:  ", classify_topology(blob))      # expect no loop → b1 = 0
```
If the circle and the blob return the *same* topology, it is not computing homology.

**4. Determinism.** Same input twice → identical Betti numbers (a real TDA reduction is
deterministic; a stub faking it with randomness will not be).
```python
a = classify_topology(circle); b = classify_topology(circle)
assert a == b, "non-deterministic → suspect faked output"
```

**5. It is actually used, not discarded.** Trace the call site in
`continuous_particle_geometry_logger.py`: is `top_res` written to the log / acted on, or
computed and thrown away? A result that never influences anything is decorative.

**6. CPU or GPU/TPU-bound?** Does `classify_topology` run under plain NumPy/ripser on CPU,
or does it require JAX/XLA (and the `jax_conal_engine` package's TPU path)? For the credit
product slice this must run CPU-only — if it hard-requires TPU, it is research, not product.

**7. Provenance is clean.** Confirm this path pulls **no** borrower-adjacent data and no
hardcoded personal paths:
```bash
grep -rnE "ethics_monitor_log|qualia_state|ai_diary|C:\\\\Users\\\\Nick|HF_TOKEN" \
  jax_conal_engine/geometry_discovery_engine.py
```
Expect no hits. (These appear elsewhere in the engine; keep them out of anything you vendor.)

**8. Input shape you can actually feed.** `classify_topology(pos_j)` takes a point cloud
(`N × d`). Confirm the signature and dtype, because the DCS would feed it a graph-derived
embedding, not a Ricci-flow particle array — that adapter is real work, not wiring.

---

## Verdict rubric

- **Checks 1–4 pass** → the Betti engine is real. It's still a *point-cloud* TDA over the
  wrong domain; repurposing it to a borrower graph and proving it produces a stable,
  discriminating re-identification signature is a back-test, not a drop-in.
- **Any of 1–4 fails** → it's a stub or wrong-shape. Do not claim a topological moat; the
  fraud-ring / cascade / contradiction wedges already ship on CPU graph methods
  (now including the λ₂ spectral-gap cohesion) and are more explainable to a regulator anyway.

Record the outcome in `LICENSE-THIRD-PARTY.md` / `docs/aetherius-integration.md` so the
decision is on the record, whichever way it goes.
