"""Create a native ParaView state from solved SU2 volume fields, using one scale and camera."""
import hashlib
import json
import math
import sys
import textwrap
from pathlib import Path

from paraview import servermanager, simple as pv
from vtkmodules.vtkCommonDataModel import vtkCellTypes
# ParaView can also run this file from its Python Shell, with a project directory on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from solve_summary import caption as result_caption, read_result

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def read_outline(source, target):
    points = []
    for line in source.read_text(encoding="utf-8-sig").splitlines():
        values = line.partition("#")[0].replace(",", " ").split()
        if not values:
            continue
        if len(values) != 2:
            raise ValueError("Expected ordered x y coordinates")
        x,y = map(float,values)
        if not all(math.isfinite(v) for v in (x,y)):
            raise ValueError("Non-finite profile coordinate")
        points.append((x,y))
    if not 8 <= len(points) <= 100000:
        raise ValueError("Expected an airfoil perimeter")
    with target.open("w",encoding="ascii") as out:
        out.write("# vtk DataFile Version 3.0\nWorker airfoil coordinates\nASCII\nDATASET POLYDATA\n")
        out.write(f"POINTS {len(points)} double\n")
        for x,y in points:
            out.write(f"{x:.15g} {y:.15g} 0\n")
        out.write(f"LINES 1 {len(points)+1}\n{len(points)} " + " ".join(map(str,range(len(points)))) + "\n")
    return len(points)


def main():
    state = Path(sys.argv[1])
    args=sys.argv[2:]
    outline=None
    if "--outline" in args:
        n=args.index("--outline")
        if n != 1 or len(args) != 3:
            raise ValueError("Use one baseline with an in-progress outline")
        outline=Path(args[n+1]).resolve(strict=True)
        args=args[:n]
    files=[Path(arg).resolve(strict=True) for arg in args]
    if len(files) not in (1, 2):
        raise ValueError('Expected a baseline and optionally one candidate')
    if len(files) == 2 and sha(files[0]) == sha(files[1]):
        raise ValueError('Candidate and baseline volume fields are identical')
    for path in files:
        status = path.parent / 'solver-status.json'
        if status.exists() and not (path.parent / 'solver-receipt.json').is_file():
            raise ValueError(f'Wait for the solver receipt before publishing {path.parent.name}')
    data = [pv.OpenDataFile(str(path)) for path in files]
    for field in data:
        field.UpdatePipeline()
        grid = servermanager.Fetch(field)
        types = vtkCellTypes()
        if hasattr(grid, 'GetDistinctCellTypes'):
            from vtkmodules.vtkCommonDataModel import vtkCellTypeUtilities
            grid.GetDistinctCellTypes(types)
            planar = any(vtkCellTypeUtilities.GetDimension(types.GetCellType(i)) == 2 for i in range(types.GetNumberOfTypes()))
        else:
            # ParaView 5.13 on Linux uses the earlier VTK API. Accept the
            # linear triangle, polygon, pixel and quadrilateral cells from SU2.
            grid.GetCellTypes(types)
            planar = any(types.GetCellType(i) in (5, 7, 8, 9) for i in range(types.GetNumberOfTypes()))
        if not planar:
            raise ValueError('Expected a 2D fluid volume. A surface trace cannot show the surrounding pressure field.')
    quantity = None
    for name, label in [('Pressure_Coefficient', 'Pressure coefficient (Cp)'), ('Pressure', 'Static pressure (Pa)')]:
        for association, attr in [('POINTS', 'PointData'), ('CELLS', 'CellData')]:
            if all(name in getattr(field, attr).keys() for field in data):
                quantity = name, label, association, attr
                break
        if quantity:
            break
    if not quantity:
        raise ValueError('No common solved pressure field. Check the SU2 VOLUME_OUTPUT list.')
    name, label, association, attr = quantity
    ranges = [getattr(field, attr)[name].GetRange() for field in data]
    low, high = min(v[0] for v in ranges), max(v[1] for v in ranges)
    if not all(math.isfinite(x) for x in (low, high)) or high <= low:
        raise ValueError('Invalid or uniform pressure data')
    layout = pv.CreateLayout('Airfoil comparison')
    split = len(files)==2 or outline is not None
    if split:
        layout.SplitHorizontal(0, 0.5)
    lut = pv.GetColorTransferFunction(name)
    lut.ApplyPreset('Cool to Warm', True)
    lut.RescaleTransferFunction(low, high)
    lut.AutomaticRescaleRangeMode = 'Never'
    evidence = []
    for i, (path, field) in enumerate(zip(files, data)):
        view = pv.CreateView('RenderView')
        layout.AssignView(1+i if split else 0, view)
        display = pv.Show(field, view)
        pv.ColorBy(display, (association, name))
        display.SetScalarBarVisibility(view, True)
        bar = pv.GetScalarBar(lut, view)
        bar.Title = label
        bar.ComponentTitle = ''
        bar.WindowLocation = 'Lower Center'
        bar.Orientation = 'Horizontal'
        title = pv.Text()
        result = read_result(path)
        heading = 'NACA 0012 baseline' if i == 0 else 'Hermes candidate'
        details = [line for part in result_caption(result) for line in textwrap.wrap(part, width=30 if split else 55)]
        title.Text = '\n'.join([heading, *details])
        caption = pv.Show(title, view)
        caption.WindowLocation = 'Upper Center'
        caption.FontSize = 13 if split else 15
        view.InteractionMode = '2D'
        view.CameraParallelProjection = 1
        view.CameraPosition = [0.5, 0, 4]
        view.CameraFocalPoint = [0.5, 0, 0]
        view.CameraViewUp = [0, 1, 0]
        view.CameraParallelScale = 1.2 if split else 0.82
        evidence.append({'file': str(path), 'sha256': sha(path), 'points': field.GetDataInformation().GetNumberOfPoints(), 'range': ranges[i], 'solver': result})
    lut.RescaleTransferFunction(low, high)
    outline_info=None
    if outline:
        target=state.with_suffix(".vtk")
        count=read_outline(outline,target)
        view=pv.CreateView("RenderView")
        layout.AssignView(2,view)
        obj=pv.OpenDataFile(str(target))
        outline_view=pv.Show(obj,view)
        outline_view.DiffuseColor=[0.21,0.85,0.95]
        outline_view.LineWidth=4
        text=pv.Text()
        text.Text=f"Hermes airfoil geometry\n{outline.stem}  ·  {count:,} points"
        tag=pv.Show(text,view)
        tag.WindowLocation="Upper Center"
        tag.FontSize=13
        view.InteractionMode="2D"
        view.CameraParallelProjection=1
        view.CameraPosition=[0.5,0,4]
        view.CameraFocalPoint=[0.5,0,0]
        view.CameraViewUp=[0,1,0]
        view.CameraParallelScale=1.2
        outline_info={"source":str(outline),"points":count,"sha256":sha(outline)}
    pv.SaveState(str(state))
    if sys.platform == 'linux':
        layout.SetSize(1600, 900)
        pv.SaveScreenshot(str(state.with_suffix('.pending.png')), layout, ImageResolution=[1600, 900])
        state.with_suffix('.pending.png').replace(state.with_suffix('.png'))
    state.with_suffix('.json').write_text(json.dumps({'fields': evidence, 'quantity':name, 'sharedRange':[low, high], 'outline':outline_info, 'presentationVersion':2}, indent=2))
if __name__ == '__main__':
    main()
