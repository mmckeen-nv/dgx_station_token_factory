"""Offline tests. Only disposable files and loopback sockets. No model requests."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import subprocess

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
from install_runtime import RUNTIME, materialize, windows, linux
from fleet_verify import expected, workload_tools, verify
from release_check import verify_release


class Checks(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root=Path(work.name)

    def test_mixed_release(self):
        f=self.root/'file'
        f.write_bytes(b'x')
        lock=dict(platform='linux',release='id',schema=1,files={'file':hashlib.sha256(b'x').hexdigest()})
        (self.root/'release-lock.json').write_text(json.dumps(lock))
        self.assertEqual(verify_release(self.root,'linux'),'id')
        f.write_bytes(b'y')
        with self.assertRaises(ValueError):verify_release(self.root,'linux')

    def test_layout(self):
        for platform in ('linux','windows'):
            if not (RUNTIME/platform).is_dir():continue
            target=self.root/platform
            materialize.render(platform,target,isolated=True)
            workload_tools().check_release(platform,target)
            self.assertEqual(len(set(expected(platform,'all'))),30 if platform=='linux' else 28)

    def test_linux(self):
        if not (RUNTIME/'linux').is_dir():self.skipTest('Linux only')
        from linux_install import Node
        node=Node('core',dict(kit='/kit',cache='/cache',overlay='/overlay',site='/site',
                              **{k+'_sha256':'1'*64 for k in ('site','kit','overlay')}),[])
        dest=self.root/'site'
        dest.mkdir()
        node.root=str(dest)
        node.site=dict(core_host='core.invalid',peer_host='peer.invalid',user='tester',
                       guest_user='ubuntu',guest_home='/home/ubuntu',peer_fabric='peer.invalid')
        release=self.root/'stage'
        node.render(release)
        data=dict(root=str(dest),manifest_sha256='1'*64,role='peer',phase='INSTALLED_STOPPED')
        for name in ('installation.json','.installer-owner.json'):
            (dest/name).write_text(json.dumps(data))
        with self.assertRaises(ValueError):linux(dest,release,'core')
        linux(dest,release,'peer')
        linux(dest,release,'peer')
        (release/'work/airfoil-lab/serve.py').write_text('changed')
        with self.assertRaises(ValueError):linux(dest,release,'peer')

    def test_windows(self):
        if not (RUNTIME/'windows').is_dir():self.skipTest('Windows only')
        opt,srv,state=[self.root/p for p in ('opt','srv','state')]
        for p in opt,srv,state:p.mkdir()
        (srv/'external_routing.py').write_text("URL='https://disabled.invalid/v1/chat/completions'")
        params=(dict(url='http://192.0.2.1:3110'),opt,srv,state,'/mnt/c/users/test','GPU-'+'a'*36)
        windows(*params)
        self.assertEqual(json.loads((srv/'config/network.json').read_text())['allowed_hosts'],['192.0.2.1'])
        (srv/'state').mkdir()
        (srv/'state/PAUSE').touch()
        with self.assertRaises(ValueError):windows(*params)
        sys.path[:0]=[str(opt),str(srv)]
        import station_relay as relay
        import broker_transport as bt
        with patch('subprocess.check_output',side_effect=[json.dumps([dict(gateway=ip)]) for ip in ('10.0.0.1','10.0.0.2','127.0.0.1')]):
            self.assertIn('10.0.0.1:18114',relay.url())
            url=relay.url(True)
            self.assertIn('10.0.0.2:18115',url)
            with self.assertRaises(RuntimeError):relay.url()
        command=bt.stream_command(relay.curl()+['--max-time','600',url])
        self.assertEqual(command[:2],['/usr/bin/curl','-q'])
        self.assertIn('1800',command)
        self.assertIn('120',command)
        for f in [opt/'model_broker.py',srv/'model_registry.py',srv/'external_routing.py']:
            self.assertNotIn('curl.exe',f.read_text())
            self.assertNotIn('WSL_INTEROP',f.read_text())

    def test_loopback_transport(self):
        if not (RUNTIME/'windows').is_dir():self.skipTest('Windows only')
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import importlib.util
        spec=importlib.util.spec_from_file_location('local_relay',RUNTIME/'windows/srv/station_relay.py')
        relay=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(relay)
        calls=[]
        class Mock(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                calls.append((self.server.server_port,self.path))
                self.send_response(200);self.end_headers()
            def do_POST(self):
                calls.append((self.server.server_port,self.path))
                req=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                if not req['stream']:return self.send_error(400)
                self.send_response(200);self.end_headers()
                self.wfile.write(b'data: {"choices":[{"delta":{"content":"OK"}}]}\n\ndata: [DONE]\n\n')
        ports=[]
        for _ in range(2):
            srv=HTTPServer(('127.0.0.1',0),Mock)
            self.addCleanup(srv.server_close)
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            self.addCleanup(srv.shutdown)
            ports.append(srv.server_port)
        relay.LOCAL,relay.HOSTED=ports
        with patch.object(relay,'gateway',return_value='127.0.0.1'):
            relay.probe(True)
        self.assertEqual(calls,[(ports[0],'/health'),(ports[1],'/health'),(ports[0],'/v1/chat/completions')])

    def test_catalog_revision(self):
        import fleet_verify as v
        row=dict(id='demo',current_task='job-000001',revision='a')
        def request(base,path,limit=0):
            if path=='/api/output-status':return json.dumps(dict(agents=[row]))
            self.assertGreaterEqual(limit,14<<20)
            return json.dumps(dict(agent_id='demo',task_id='job-000001',artifacts=[
                dict(latest=True,size_bytes=3,sha256='a'*64,download_url='/api/artifacts/'+'b'*64)]))
        cache={}
        with patch.object(v,'fetch',side_effect=request) as f:
            self.assertEqual(v.snapshot('unused',['demo'],cache),v.snapshot('unused',['demo'],cache))
            self.assertEqual(f.call_count,3)
            row['revision']='b'
            v.snapshot('unused',['demo'],cache)
            self.assertEqual(f.call_count,5)

    def test_publication(self):
        import fleet_verify as v
        def sample(data):
            return {'demo':[('job-000001',dict(saved_at='2099-01-01T00:00:00Z',size_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),path='result.svg',download_url='/file'))]}
        with patch.object(v.time,'sleep'),patch.object(v,'snapshot',side_effect=[sample(b'old'),sample(b'old'),sample(b'new')]) as snap,patch.object(v,'fetch',side_effect=[b'new',b'<html>']):
            self.assertEqual(verify('unused',['demo'])['demo']['path'],'result.svg')
            self.assertEqual(snap.call_count,3)


if __name__=='__main__':unittest.main()
