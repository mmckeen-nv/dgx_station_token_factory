"""Read the final force coefficients and pressure convergence report from a completed SU2 case."""
import json
import math


def read_result(volume):
    receipt = volume.with_name('solver-receipt.json')
    log = volume.with_name('solver.log')
    if not receipt.exists() or not log.exists():
        return {}
    try:
        record = json.loads(receipt.read_bytes())
    except (ValueError, OSError):
        return {}
    if not isinstance(record, dict) or not record.get('finishedUtc'):
        return {}
    outputs = record.get('volumes')
    if not isinstance(outputs, list) or volume.name not in outputs:
        return {}
    if record.get('exitCode') not in (0, None):
        return {'completed': False}

    columns = {}
    final = {}
    pressure = {}
    success = False
    with log.open(encoding='utf-8-sig', errors='replace') as stream:
        for line in stream:
            if 'Exit Success' in line:
                success = True
            if not line.lstrip().startswith('|'):
                continue
            row = [item.strip() for item in line.strip().strip('|').split('|')]
            if 'Inner_Iter' in row:
                columns = {key: row.index(key) for key in ('Inner_Iter', 'CD', 'CL', 'rms[P]') if key in row}
                continue
            if row[0] == 'rms[P]' and len(row) == 4 and row[-1] in ('Yes', 'No'):
                target = row[2].split()
                if len(target) == 2 and target[0] in ('<', '<='):
                    try:
                        value = float(target[1])
                    except ValueError:
                        continue
                    if math.isfinite(value):
                        pressure = {'target': value, 'targetMet': row[-1] == 'Yes'}
                continue
            if columns and len(row) > max(columns.values()) and row[columns['Inner_Iter']].isdigit():
                # Keep exactly the final iteration, including the absence of a usable force value.
                final = {}
                for key, index in columns.items():
                    try:
                        value = float(row[index])
                    except ValueError:
                        continue
                    if math.isfinite(value):
                        final[key] = value
    if record.get('exitCode') is None and not success:
        return {}
    return {'completed': True, 'final': final, 'pressure': pressure}


def caption(result):
    if result.get('completed') is False:
        return ['Solver reported failure']
    values = result.get('final', {})
    lines = []
    forces = [f'{label} {values[key]:.6f}' for key, label in (('CD', 'Drag (CD)'), ('CL', 'Lift (CL)')) if key in values]
    if forces:
        lines.append('     '.join(forces))
    if 'rms[P]' in values:
        line = f"Pressure residual {values['rms[P]']:.2f} (log10 RMS)"
        pressure = result.get('pressure', {})
        if 'targetMet' in pressure:
            status = 'met' if pressure['targetMet'] else 'missed'
            line += f"     Target {pressure['target']:g} {status}"
        lines.append(line)
    return lines
