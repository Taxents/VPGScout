"""Run a new isolated Noir camera validation, leaving the previous run intact."""
from .check_pair_worker import check,LAB
from datetime import datetime,timezone

if __name__=='__main__':
    folder=LAB/('continuity-noir-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    folder.mkdir(exist_ok=False)
    print(folder,flush=True)
    check(folder)
