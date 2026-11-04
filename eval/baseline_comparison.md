# Zero-Shot LLM vs. Hotspot Detective Agent Comparison

This benchmark compares an ungrounded Zero-Shot LLM (`muse-spark-1.3`) against the autonomous Hotspot Detective Agent on identical Jaipur urban heat island cells.

| Evaluation Dimension | Zero-Shot LLM Baseline | Hotspot Detective Agent | Architectural Advantage |
| :--- | :--- | :--- | :--- |
| **Empirical Grounding** | Guesses unobserved factors (e.g. asserts 'lack of water bodies' without checking) | Ingests satellite clues (Landsat, WorldCover, Copernicus, WorldPop) | Zero hallucinations; claims tied to data |
| **Hypothesis Falsifiability** | Confirms all guesses with high confidence | Rejects hypotheses that fail permutation tests (p >= 0.05 or effect < 0.20°C) | Falsifiable science; drops unsupported claims |
| **Confidence Scoring** | Invented subjective confidence (e.g., '95% confident') | Assigned strictly by Python code via twin count and effect size | LLM cannot hallucinate confidence |
| **Counterfactual Twin Test** | None (pure heuristic correlation) | Controls for elevation, water, and built cover across 1,000 Monte Carlo trials | Isolates true causal cooling delta |
| **Second Opinion Review** | Single hallucinating pass | Independent `muse-wonder-1.0` critic reviews finished work card | Rigorous scientific debate |
| **Auditable Receipts** | None | Cryptographic deterministic `call_id` logged for every finding | Fully auditable governance |

## Detailed Case Study: Cell #3412

### 1. Zero-Shot Output
```text
Based on the provided satellite data for Cell #3412 in Jaipur:

1. Physical Causes:
   - High Built-Up Surface Density & Thermal Mass: Confidence: 95% (High). Concrete and asphalt structures trap high solar radiation.
   - Severe Lack of Tree Canopy: Confidence: 90% (High). Absence of vegetation eliminates evapotranspiration cooling.
   - Absence of Nearby Water Bodies: Confidence: 85% (High). Lack of open surface water prevents microclimatic cooling buffers.
   - High Traffic Emissions: Confidence: 75% (Medium). Vehicular congestion in dense urban corridors produces waste heat.

2. Recommended Interventions:
   - Construct artificial retention ponds and urban water canals.
   - Mandatory green roof retrofits on all commercial buildings.
   - Extensive roadside tree plantation corridors.
```

### 2. Hotspot Detective Agent Output
- **Excess Temperature**: +1.35°C
- **Supported Causes (0)**:
- **Rejected Hypotheses (1)**:
  - ~~dist_water_m~~: Rejected because *Temperature difference is not statistically significant (p=0.8711 >= 0.05).* (Receipt: `call_005_test_hypothesis_326829`)
- **Second-Opinion Critic Review**: