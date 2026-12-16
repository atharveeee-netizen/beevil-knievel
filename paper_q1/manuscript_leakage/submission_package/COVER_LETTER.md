# Cover Letter

**To:**  
The Editors-in-Chief  
*Computers and Electronics in Agriculture*  
Elsevier

**Date:** December 16, 2026

**Subject:** Submission of Original Research Article: *"Split Protocol or Feature Transform? Explaining Generalisation Gaps in Acoustic Honeybee Colony Classification"*

Dear Editors,

We are pleased to submit our original research manuscript titled **"Split Protocol or Feature Transform? Explaining Generalisation Gaps in Acoustic Honeybee Colony Classification"** for consideration as a regular research article in *Computers and Electronics in Agriculture*.

### Context and Motivation
Acoustic machine learning models for honeybee (*Apis mellifera*) colony state monitoring frequently report test accuracies exceeding 90%. However, recent independent evaluations have observed that the same models degrade sharply when deployed on previously unseen physical hives. In the current literature, two competing hypotheses have been proposed to explain this performance drop:
1. **Split Leakage**: Random row-level train-test splits allow near-duplicate temporal frames from continuous recordings to cross the evaluation boundary, causing models to memorize colony-specific background signatures rather than biological state.
2. **Feature Encoding**: Fixed-gain audio representations retain microphone gain and site-specific acoustics, acting as acoustic fingerprints rather than state descriptors.

### Key Contributions & Findings
To resolve this debate, we execute a structured benchmark on the public MSPB dataset (1,836,914 raw telemetry rows and 293 measured physical inspections across 53 hives in two apiaries, excluding 13 unmeasured inspections rather than encoding blank cells as zeros):
- **Empirical Quantification of Leakage**: Reproducing published row-level evaluation protocols (202,364 rows across 293 windows) demonstrates that random row splits reach 88.0% accuracy vs 77.0% under hive holdout (+11.0 pp), while in our controlled 300-row/window comparison random splits inflate Random Forest performance by +7.2 macro-F1 points (`0.7879` to `0.7154`).
- **Resolution via Unit of Analysis**: Aggregating continuous streams to the physical inspection event eliminates systematic hive-leakage across gain-invariant bands and fusion (`p = 0.188` across 15 model-transform pairs), while raising out-of-fold unseen-hive macro F1 from `0.7154` to `0.7749` (Random Forest).
- **Climate Dominance Over Acoustics**: While adding indoor temperature and humidity raises acoustic-band macro F1 by `+9.8` to `+14.4` points and transfers across apiaries, evaluating the 6 climate features alone matches or exceeds acoustic fusion across unseen hives (`0.8434`–`0.8970`), unseen apiaries (`0.8117`–`0.8709`), and temporal holdout (up to `0.8451` vs a `-32.3` to `-8.3` point F1 drop when acoustics are included).
- **Reproducibility & Provenance**: Every numeric claim, table, and figure in the manuscript is generated programmatically from verified public data and reproducible analysis scripts.

### Author Disclosures
- **Originality**: This manuscript is original, has not been published previously, and is not currently under consideration for publication elsewhere.
- **Related Work Separation**: **[AUTHORS TO CONFIRM BEFORE SUBMISSION]** A separate unpublished conference manuscript in the project repository addresses edge-node hardware/telemetry architecture; none of the empirical leakage, missing-label, or climate-ablation studies reported here appear in that draft.
- **Competing Interests**: The authors declare that they have no known competing financial interests or personal relationships that could have appeared to influence the work reported in this paper.

We believe this work addresses a critical methodological challenge in precision apiculture and provides agricultural AI researchers with clear, practical evaluation guidelines for robust colony monitoring.

Thank you very much for your time and consideration of our work.

Sincerely,

**Atharve Dahima** (Corresponding Author)  
**[CONFIRM AUTHOR LIST / AFFILIATION / EMAIL BEFORE SUBMISSION — differs across `main.tex` (Independent), `CREDIT_AUTHOR_STATEMENT.md` (3 authors), MNIT Jaipur (`2022uec1404@mnit.ac.in`), and `LICENSE` (Rashtriya Raksha University)]**

