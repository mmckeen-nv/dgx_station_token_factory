"""Select the current worker publication, never relabel an older task as current."""
from pathlib import PurePosixPath

def select_output(rows, active_task=None, security=False, html_ready=None, entrypoint=None, excluded=(), image_ready=None, task_entrypoints=None):
    # Rows: identity, path, kind, saved_at, task, bytes.
    rows = sorted(rows, key=lambda x: (x[3], x[1]), reverse=True)
    task = active_task or (rows[0][4] if rows else None)
    current = [r for r in rows if r[4] == task]
    def visible(r):
        name = r[1].lower()
        if r[1] in excluded:return False
        if not security and r[2]=='image' and name.endswith(('.png','.jpg','.jpeg','.webp')) and image_ready is not None and not image_ready(r[0]):return False
        if not security and ('template' in PurePosixPath(name).name or 'freecad-installation-check' in name or '/tool-readiness/' in '/'+name):
            return False
        return ((r[2] == 'html' and r[5] >= (1 if security or (html_ready is not None and ((r[4]==task and r[1]==entrypoint) or (r[4]!=task and task_entrypoints is not None and task_entrypoints.get(r[4])==r[1]))) else 1600) and (security or html_ready is None or html_ready(r[0]))) or
                (r[2] == 'image' and r[5] > 1000) or name.endswith(('.stl', '.obj')))
    if not security and task_entrypoints is not None:
        # A previous release's source/demo HTML must never outrank its declared studio.
        # Keep workspace identity separate from the last complete presentation.
        previous={}
        for r in rows:
            if r[4]!=task:previous.setdefault(r[4],[]).append(r)
        groups=[current,*previous.values()]
        for group in groups:
            if not group:continue
            owner=group[0][4]
            preferred=entrypoint if owner==task else task_entrypoints.get(owner)
            # Reject the current invalid manifest, but retain an independently
            # declared previous release rather than blanking the worker window.
            if entrypoint=='__publication_not_ready__' and (owner==task or preferred is None):continue
            candidates=[r for r in group if visible(r)]
            if preferred is not None:
                visual=next((r for r in candidates if r[1]==preferred),None)
            else:
                visual=next(iter([r for r in candidates if r[2]=='html'] or candidates),None)
            if visual is None and owner==task and preferred!="__publication_not_ready__":
                # A worker can publish usable CAD ahead of a renderable HTML studio.
                visual=next((r for r in candidates if r[2]=="model3d" and r[1].lower().endswith((".stl",".obj")) and not {"input","inputs","reference","references"}.intersection(PurePosixPath(r[1].lower()).parts)),None)
            if visual is None and owner==task and preferred!="__publication_not_ready__":
                visual=next((r for r in candidates if r[2]=="image" and PurePosixPath(r[1]).name in ("preview.png","analysis.png","detail.png")),None)
            if visual is None:continue
            pictures=[r for r in group if r[2]=='image' and visible(r) and r[3]>=visual[3]]
            return task,current,visual,pictures
        return task,current,None,[]
    if entrypoint is not None:
        candidate=next((r for r in current if r[1]==entrypoint and visible(r)),None)
        # An incomplete new task cannot erase the last usable prior-task visual.
        # Never substitute an unrelated page from the same current task.
        if candidate is None and entrypoint!='__publication_not_ready__':
            prior=[r for r in rows if r[4]!=task and visible(r)]
            if prior:
                newest=prior[0][4];same=[r for r in prior if r[4]==newest]
                candidate=next(iter([r for r in same if r[2]=='html'] or same),None)
        pictures=[r for r in current if r[2]=='image' and visible(r) and candidate and r[3]>=candidate[3]]
        return task,current,candidate,pictures
    candidates = [r for r in current if visible(r)]
    if not candidates:
        candidates = [r for r in rows if visible(r)]
        if candidates:
            latest_task=candidates[0][4]
            candidates=[r for r in candidates if r[4]==latest_task]
    html = [r for r in candidates if r[2] == 'html']
    # Newer authored presentations win over an obsolete index.html.
    visual = next(iter(html or candidates), None)
    pictures = sorted((r for r in candidates if r[2] == 'image' and r[1].lower().endswith(('.png','.jpg','.jpeg','.webp'))), key=lambda r:r[3], reverse=True)
    # A picture from a previous milestone is not a current HTML capture.
    if visual and visual[2] == 'html':
        pictures = [p for p in pictures if p[3] >= visual[3]]
    return task, current, visual, pictures

def bind_owned_manifest(manifest,worker,task,mission):
    """Supply omitted metadata from the catalog's trusted workspace ownership.
    Explicit conflicting claims remain intact so declared_entrypoint rejects them.
    This binds ownership only, never validates scientific results.
    """
    if not isinstance(manifest,dict):return manifest
    bound=dict(manifest)
    if 'entrypoint' in bound:
        bound.setdefault('worker',worker)
        bound.setdefault('task',task)
        bound.setdefault('mission',mission)
    return bound

def declared_entrypoint(manifest,worker,task):
    """Only an explicitly identity-bound publication can supersede heuristics."""
    if not isinstance(manifest,dict) or 'entrypoint' not in manifest:return None
    if manifest.get('worker')!=worker or manifest.get('task')!=task or not isinstance(manifest.get('mission'),str) or not manifest['mission'].strip():raise ValueError('Publication identity or mission missing')
    path=manifest['entrypoint']
    if isinstance(path,str):path=path.removeprefix('./')
    if not isinstance(path,str) or not path or '\\' in path or PurePosixPath(path).is_absolute() or any(p in ('..','.') or p.startswith('.') for p in path.split('/')):raise ValueError('Invalid publication entrypoint')
    if PurePosixPath(path).suffix.lower() not in {'.html','.svg','.png','.jpg','.jpeg','.webp','.stl','.obj'}:raise ValueError('Unsupported visual entrypoint')
    return path

PERSISTENT_WORKSPACES={'ubuntu-01':'aec-current','ubuntu-02':'spaceflight-current','ubuntu-03':'molecular-current','ubuntu-04':'robotics-current','ubuntu-05':'fusion-current'}
def persistent_workspace_tasks(publication):
    """Operator-owned VM export mapping, not a worker's claim of completion."""
    import re
    result={}
    for worker,group in PERSISTENT_WORKSPACES.items():
        task=publication.get('tasks',{}).get(worker[-2:],{}).get(group)
        if isinstance(task,str) and re.fullmatch(r'job-\d{6}',task):result[worker]=task
    return result


def presentation_revision(rows, visual, render_types):
    """Bind freshness to the displayed task's offline assets, not a different live task."""
    import hashlib
    if not visual:return None
    assets=[r for r in rows if r[4]==visual[4] and PurePosixPath(r[1]).suffix.lower() in render_types]
    if not assets:assets=[visual]
    return {'revision':hashlib.sha256(''.join(sorted(r[0] for r in assets)).encode()).hexdigest(),
            'saved_at':max(r[3] for r in assets),'entry_saved_at':visual[3],
            'file_count':sum(r[4]==visual[4] for r in rows)}
