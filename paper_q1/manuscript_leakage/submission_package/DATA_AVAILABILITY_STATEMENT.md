# Data and Code Availability Statement

**Manuscript Title:** Split Protocol or Feature Transform? Explaining Generalisation Gaps in Acoustic Honeybee Colony Classification  
**Journal:** *Computers and Electronics in Agriculture* (Elsevier)

### 1. Primary Public Data
The Multi-Sensor Precision Beekeeping (MSPB) dataset analyzed in this study is an open-access public dataset published by Zhu et al. (2024), *Scientific Data*, 11(1):860 (DOI: `10.1038/s41597-024-03695-1`), and is openly accessible via Zenodo at:  
- **Zenodo Record:** [https://zenodo.org/records/11398835](https://zenodo.org/records/11398835)  
- **Persistent DOI:** `10.5281/zenodo.11398835`  
- **Data License:** Creative Commons Attribution 4.0 International (CC BY 4.0).

### 2. Software, Pipelines, and Reproduction Code
All code required to download the raw data, verify SHA-256 file checksums against `MANIFEST.csv`, extract features (`missing_policy='drop'`), execute the four-rung leakage evaluation ladder and climate-only comparisons, run row-level and threshold sensitivity sweeps, and regenerate the manuscript figures and macros is in the project repository (**[RECONCILE SOFTWARE LICENSE BEFORE SUBMISSION]**: root `LICENSE` currently contains a proprietary notice, whereas draft metadata cited MIT; permanent Zenodo archive tag to be minted upon submission acceptance):  
- **GitHub Repository:** [https://github.com/atharveeee-netizen/beevil-knievel](https://github.com/atharveeee-netizen/beevil-knievel)  
- **Permanent Software Archive:** Pending final accepted release.

The repository is structured to enable single-command reproduction using `python -m paper_q1.leakage_ladder` and `python -m paper_q1.leakage_spec_generator`.

