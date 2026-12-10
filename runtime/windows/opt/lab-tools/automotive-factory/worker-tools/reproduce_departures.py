"""Reproduce a legacy accepted worker's matched departure timeline from its retained inputs."""
import argparse
import hashlib
import json
from pathlib import Path

from engine import digest, validate_plan
from forecast_plan import atomic_write, replay
from layout_comparison import checked_departures
from quote_plan import operating_geometry


def verified_input(folder, name, expected_sha):
    if not isinstance(name,str) or Path(name).name!=name:
        raise ValueError("Invalid source filename")
    path=folder/name
    if path.is_symlink() or path.stat().st_size > 8*1024*1024:
        raise ValueError("Unsafe replay input")
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=expected_sha:
        raise ValueError("Replay input checksum mismatch: "+name)
    return json.loads(data.decode("utf-8-sig"))


def reproduce(folder):
    record=json.loads((folder/'capacity-decision.json').read_text(encoding='utf-8-sig'))
    if (record['worker']!='windows-01' or record['decision']!='submitted_for_host_acceptance'
            or record['matched_snapshot_file']!='capacity-decision-snapshot.json'):
        raise ValueError("No submitted worker decision in this folder")
    plant=verified_input(folder,record['matched_snapshot_file'],record['matched_snapshot_sha256'])
    candidate=validate_plan(verified_input(folder,record['candidate_file'],record['candidate_sha256']))
    baseline=validate_plan(operating_geometry(plant))
    seconds=record['elapsed_sim_seconds']
    if (not 1<=seconds<=28800 or plant['time']!=record['start_sim_second']
            or plant['layout']!=digest(baseline) or plant['layout']!=record['source_layout']
            or digest(candidate)!=record['candidate_layout']):
        raise ValueError("Capture, clock or layout identity mismatch")
    series={}
    for arm,plan in [('baseline',baseline),('candidate',candidate)]:
        run=replay(plan,baseline,plant,seconds)
        if (run['customer_shipments']!=record[arm+'_customer_units']
                or run['shipments_in_forecast']!=record[arm+'_units']):
            raise ValueError(arm+" no longer reproduces the accepted worker totals")
        series[arm]=run['customer_departures']
    if checked_departures(record,series) is None:
        raise ValueError("Reproduced departures failed reconciliation")
    fields=('candidate_sha256','matched_snapshot_sha256','source_layout','candidate_layout',
            'elapsed_sim_seconds','start_sim_second','baseline_customer_units','candidate_customer_units')
    return {**{k:record[k] for k in fields},'customer_departures':series}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    evidence=reproduce(args.folder)
    atomic_write(args.out,json.dumps(evidence,separators=(',',':')).encode())
    print(json.dumps(evidence))
