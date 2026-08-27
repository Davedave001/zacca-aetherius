# ============================================================================
# Aetherius Betti-engine verification — paste this as a Colab cell in
# AETHERIUS_FULL_SYSTEM_COLAB.ipynb, AFTER the TPU-init cell (cell 6).
#
# It runs the checklist in docs/verify-classify-topology.md against the LIVE
# engine to confirm `classify_topology` actually computes persistent homology
# and is not a stub returning literals. Prints a PASS/SUSPECT verdict.
# ============================================================================
import importlib
import inspect

import numpy as np

# 1) Locate classify_topology (try the known module paths in the repo).
classify_topology = None
for module_path in (
    "jax_conal_engine.geometry_discovery_engine",
    "geometry_discovery_engine",
    "pure_math_engine.geometry_discovery_engine",
):
    try:
        classify_topology = getattr(importlib.import_module(module_path), "classify_topology")
        print(f"[1/6] FOUND classify_topology in: {module_path}")
        break
    except Exception:
        continue
if classify_topology is None:
    raise SystemExit("[FAIL] classify_topology not importable — find its module in the repo and edit the paths above.")

# 2) Is a real TDA library actually referenced in the source? (heuristic)
try:
    source = inspect.getsource(classify_topology)
except Exception:
    source = inspect.getsource(importlib.import_module(classify_topology.__module__))
uses_tda = any(lib in source for lib in ("ripser", "gudhi", "ripser_parallel", "persistent_homology"))
print(f"[2/6] TDA library referenced in source: {uses_tda}")

# 3) Smoke test — a noisy circle has a loop (b1 ~ 1); a blob does not (b1 = 0).
t = np.linspace(0, 2 * np.pi, 200)
circle = np.column_stack([np.cos(t), np.sin(t)]) + np.random.normal(0, 0.02, (200, 2))
blob = np.random.normal(0, 1.0, (200, 2))
# If the engine needs a JAX array, wrap: import jax.numpy as jnp; circle = jnp.array(circle)
result_circle = classify_topology(circle)
result_blob = classify_topology(blob)
print(f"[3/6] circle -> {result_circle}")
print(f"       blob   -> {result_blob}")
same_output = str(result_circle) == str(result_blob)
print(f"       circle == blob ? {same_output}   (True → NOT computing homology → FAIL)")

# 4) Determinism — identical input twice gives identical output.
deterministic = str(classify_topology(circle)) == str(classify_topology(circle))
print(f"[4/6] deterministic on repeat: {deterministic}")

# 5) Does Betti-1 actually distinguish the loop from the blob?
def _betti1(result):
    if isinstance(result, dict):
        for key in ("betti", "betti_numbers", "b"):
            seq = result.get(key)
            if isinstance(seq, (list, tuple)) and len(seq) > 1:
                return seq[1]
        for key in ("b1", "betti_1"):
            if key in result:
                return result[key]
    return None

b1_circle, b1_blob = _betti1(result_circle), _betti1(result_blob)
print(f"[5/6] b1(circle)={b1_circle}  b1(blob)={b1_blob}   (expect circle > blob if real)")

# 6) Verdict — the load-bearing signals are: real TDA import + deterministic + shapes differ.
likely_real = uses_tda and deterministic and not same_output
print("=" * 62)
print("VERDICT:", "LIKELY REAL ✅" if likely_real else "SUSPECT — treat as a stub ❌")
if not likely_real:
    print("  → Do NOT claim a topological moat. Ship the CPU graph wedges")
    print("    (fraud-ring with λ₂ spectral cohesion, cascade, contradiction) —")
    print("    they're already built, tested, and more regulator-explainable.")
print("  Record the outcome in LICENSE-THIRD-PARTY.md / docs/aetherius-integration.md.")
print("=" * 62)
