"""Reprocess saved raw AR Teleop packets without a camera or live backend."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from src.arcore_receiver import AdapterSettings, ArcoreMotionAdapter, decode_pose
from particlefilterbackend.road_filter import advance_pose


def replay(path):
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    config = next(row['config'] for row in rows if row['type'] == 'metadata')
    settings = AdapterSettings(**config.get('arcore_settings', {}))
    heading = config['heading_deg']
    adapter = ArcoreMotionAdapter(heading, settings)
    pose = np.array([0., 0., np.radians(heading)])
    distance = 0.
    statuses = Counter()
    first = last = None
    malformed = 0
    for row in rows:
        if row['type'] != 'raw_pose':
            continue
        if row.get('parse_error'):
            malformed += 1
            continue
        packet = decode_pose(row['raw_text'].encode())
        if first is None:
            first = packet['position'].copy()
        last = packet['position'].copy()
        motion, diagnostic = adapter.process(packet, row['host_receive_s'])
        statuses[diagnostic['status']] += 1
        if motion and motion['motion_valid']:
            advance_pose(pose, motion)
            distance += np.hypot(motion['forward_delta_m'], motion['right_delta_m'])
    updates = [row for row in rows if row['type'] == 'update']
    previous = updates[-1] if updates else {}
    return dict(log=str(path), scope='Adapter replay only; no OSM or PF corrections; not ground truth',
                recorded_distance_m=previous.get('distance_m'),
                recorded_net_m=previous.get('baseline', {}).get('net_displacement_m'),
                replay_distance_m=float(distance), replay_net_m=float(np.linalg.norm(pose[:2])),
                replay_east_north_m=pose[:2].tolist(),
                raw_net_xyz_m=None if first is None else (last-first).tolist(),
                statuses=dict(statuses), malformed=malformed,
                acceleration_window_s=settings.acceleration_window_s)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('logs', nargs='+')
    parser.add_argument('--output', help='Write comparison JSON; source logs remain unchanged')
    args = parser.parse_args()
    result = [replay(path) for path in args.logs]
    text = json.dumps(result, indent=2, allow_nan=False)
    if args.output:
        output = Path(args.output)
        if output.resolve() in [Path(path).resolve() for path in args.logs]:
            parser.error('Output must differ from input logs')
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text + '\n', encoding='utf-8')
    print(text)
