"""Download and check the public datasets."""

from pathlib import Path
from paper_q1.data_tools.download_mspb import ingest_mspb
from paper_q1.data_tools.download_zenodo_1321278 import ingest_zenodo_1321278


def ingest_datasets(data_dir: Path) -> int:
    """MSPB is needed for every result. Zenodo 1321278 is only described in the data audit."""
    print("MSPB")
    have_mspb = ingest_mspb(data_dir)
    print("Zenodo 1321278 (optional)")
    if not ingest_zenodo_1321278(data_dir):
        print("  Incomplete. No published result uses it.")
    return 0 if have_mspb else 1


def audit_datasets(data_dir: Path, results_dir: Path) -> int:
    """Describe the raw files and write results/data_audit.json."""
    from paper_q1.data_tools.audit import run_full_data_audit
    return run_full_data_audit(data_dir, results_dir)
