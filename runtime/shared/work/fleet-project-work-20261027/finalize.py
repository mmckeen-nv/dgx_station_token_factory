import pathlib,subprocess,time,json,fcntl
P=pathlib.Path('__DGX_LINUX_HOME__/work/fleet-project-work-20261027');R=pathlib.Path('__DGX_LINUX_HOME__/work/autonomous-fleet-20261027');MARK='project-milestone-continuation-finalize\n'
lock=(P/'deploy.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
p=R/'supervisor.py';old=p.read_text();new=old.replace("budgeted=w.get('turn_checkpointed',False);counted_failure=not (budgeted and incomplete(e))", "budgeted=w.get('turn_checkpointed',False);project_checkpoint=case.get('kind')=='project-release' and incomplete(e);counted_failure=not ((budgeted or project_checkpoint) and incomplete(e))").replace("w['latest_check']='needs-repair';feedback=type(e).__name__", "w['latest_check']='project-in-progress' if project_checkpoint else 'needs-repair';feedback=type(e).__name__").replace("'checkpoint':bool(budgeted),'failures':failures", "'checkpoint':bool(budgeted or project_checkpoint),'failures':failures").replace("if counted_failure:event(w['id'],'private-user-repair-request'", "if project_checkpoint and not budgeted:event(w['id'],'project-milestone-continuation',task=task,turn=w['turns'])\n                if counted_failure:event(w['id'],'private-user-repair-request'")
assert old!=new and "project_checkpoint=case.get" in new
assert not (R/'DRAIN').exists() and not (R/'STOP').exists()
(P/'supervisor-before-finalize.py').write_text(old);paused=False
try:
 (R/'DRAIN').write_text(MARK)
 deadline=time.monotonic()+30
 while time.monotonic()<deadline:
  d=json.loads((R/'status.json').read_text())
  if not d.get('active_model_requests') and all(not w.get('requests') for w in d['workers']):break
  time.sleep(2)
 subprocess.run(['systemctl','--user','stop','swarm-autonomous-fleet.service'],check=True,timeout=110);paused=True
 assert p.read_text()==old,'Concurrent supervisor update; do not overwrite'
 assert (R/'DRAIN').read_text()==MARK and not (R/'STOP').exists()
 p.write_text(new);(R/'project_work.py').write_bytes((P/'project_work.py').read_bytes());subprocess.run(['python3','-m','py_compile',str(p),str(R/'project_work.py')],check=True)
 (R/'DRAIN').unlink();subprocess.run(['systemctl','--user','start','swarm-autonomous-fleet.service'],check=True);paused=False
 (P/'deployment.json').write_text(json.dumps({'phase':'enabled-with-milestone-continuations','at':time.time(),'models_restarted':False,'existing_assignments_preserved':True},indent=2)+'\n')
finally:
 if (R/'DRAIN').exists() and (R/'DRAIN').read_text()==MARK:(R/'DRAIN').unlink()
 if paused and not (R/'STOP').exists():subprocess.run(['systemctl','--user','start','swarm-autonomous-fleet.service'],check=True)
