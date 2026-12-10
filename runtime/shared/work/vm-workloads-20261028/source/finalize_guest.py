from pathlib import Path
import json,os,urllib.request
home=Path.home();root=home/'workloads';tool=home/'hermes-agent/tools/computer_use/tool.py';s=tool.read_text().replace('http://__DGX_LOOPBACK__:19001/api/control-status','http://__DGX_LOOPBACK__:19002/api/control-status');tool.write_text(s)
needle='    # Safety: validate actions before approval prompt.\n'
guard='''    # Ask the authenticated host gateway who owns this desktop. Failure is a hold.
    if action in _DESTRUCTIVE_ACTIONS:
        try:
            import urllib.request
            cfg = json.loads((Path.home() / ".hermes-vm/config.yaml").read_text())
            req = urllib.request.Request("http://__DGX_LOOPBACK__:19002/api/control-status", headers={"Authorization": "Bearer " + cfg["model"]["api_key"]})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=2) as reply:
                control = json.load(reply)
            if control.get("known") is not True or control.get("human_control") is not False:
                return json.dumps({"error": "Desktop is held by a human or controller ownership is unknown. Retry after release; continue non-GUI work.", "code": "human_control_active"})
        except Exception:
            return json.dumps({"error": "Cannot verify desktop control ownership. Continue non-GUI work and retry later.", "code": "control_status_unavailable"})

'''
if 'control_status_unavailable' not in s:
 assert needle in s;s=s.replace(needle,guard+needle,1);compile(s,str(tool),'exec');tool.write_text(s)
b=home/'hermes-agent/tools/computer_use/cua_backend.py';s=b.read_text();needle='        if bring_to_front:\n            args["bring_to_front"] = True'
if needle in s:
 backup=b.with_name('cua_backend.before-vm-control-20261029.py')
 if not backup.exists():backup.write_text(s)
 s=s.replace(needle,'        if bring_to_front and sys.platform != "linux":\n            args["bring_to_front"] = True',1);b.write_text(s)
run=root/'run_agent.py';s=run.read_text();needle='Prefer background targeting by app/window.'
if 'Xvnc desktop requires' not in s:
 s=s.replace(needle,needle+' This Xvnc desktop requires delivery_mode="foreground" for pixel mouse and keyboard actions; that is authorized inside your workload VM when no human has control. Background_unavailable is a request to retry foreground, not a successful action. Never bypass human_control_active or control_status_unavailable; do non-GUI work and retry later.');compile(s,str(run),'exec');run.write_text(s)
print(json.dumps({'human_control_gateway_guard':True,'foreground_compatibility':True,'runner_updated':True}))
