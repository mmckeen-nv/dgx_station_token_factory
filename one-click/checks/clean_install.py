"""No deployment, network, elevation or model execution."""
from pathlib import Path
import hashlib
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

base=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(base))
from install_runtime import materialize
import shared_media
import clean_linux
if (base/'clean_wsl.py').exists():
    import clean_wsl
import linux_install

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def sample(platform):
    cfg=json.loads((base/'profiles'/f'clean.{platform}.json').read_text())
    cfg['url']='http://core.invalid:3110'
    if platform=='linux':
        host='.'.join(map(str,(192,0,2,5)))
        cfg['url']=f'http://{host}:3110'
        cfg.update(peer_ssh='operator@peer.invalid',core_host=host,core_fabric='first.invalid',
                   peer_fabric='second.invalid',windows_base_disk='/media/windows/base.qcow2',
                   windows_base_sha256='a'*64,operator_tls='/private/tls')
        for role in linux_install.ROLES:
            cfg[role].update(root='/srv/new/'+role,beam_weights='/media/weights/beam',
                             gpu_cdi='nvidia.com/gpu=GPU-'+'a'*36)
        cfg['core']['muse_weights']='/media/weights/muse'
    else:
        for guest in cfg['guests']:
            guest.update(address=guest['role']+'.invalid',gateway=guest['role']+'-gateway.invalid')
    return cfg

class Clean(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def test_shared(self):
        media=self.root/'media'
        media.mkdir()
        src=self.root/'source'
        src.mkdir()
        payload=src/'tool.py'
        payload.write_bytes(b'good')
        manifest=src/'manifest.json'
        manifest.write_text(json.dumps(dict(files={'tool.py':dict(bytes=4,sha256=digest(payload))},models_included=False)))
        lock=digest(manifest)
        with self.assertRaises(ValueError):shared_media.media(media,src)
        payload.write_bytes(b'evil')
        with self.assertRaises(ValueError):shared_media.media(media,src,lock)
        dest=media/shared_media.VERSION
        self.assertFalse((dest/'manifest.json').exists())
        payload.write_bytes(b'good')
        self.assertEqual(shared_media.media(media,src,lock)['files'],1)
        self.assertEqual(shared_media.media(media,src,lock),shared_media.media(media,lock=lock))
        client=dest/'tool.py'
        client.write_bytes(b'evil')
        with self.assertRaises(ValueError):shared_media.media(media,lock=lock)
        client.unlink()
        client.symlink_to(payload)
        with self.assertRaises(ValueError):shared_media.media(media,lock=lock)

    def test_holds(self):
        (self.root/'state').mkdir()
        for name in clean_linux.HOLDS:
            p=self.root/'work'/name
            p.parent.mkdir(parents=True)
            p.write_text('Fresh installation: qualify before activation.\n')
        clean_linux.holds(self.root)
        p.write_text('operator pause')
        with self.assertRaises(ValueError):clean_linux.holds(self.root,True)
        self.assertTrue(all((self.root/'work'/x).exists() for x in clean_linux.HOLDS))

    @unittest.skipUnless((base/'clean_wsl.py').exists(),'Windows source only')
    def test_weights(self):
        src=self.root/'weights'
        src.mkdir()
        files={'config.json':'{}','tokenizer.json':'{}','model.safetensors.index.json':json.dumps(
              dict(weight_map={'layer':'part.safetensors'})),'part.safetensors':'fixture'}
        for name,value in files.items():(src/name).write_text(value)
        manifest=src/'weights.json'
        import model_manifest
        self.assertEqual(model_manifest.record(src),digest(manifest))
        with self.assertRaises(ValueError):model_manifest.record(src)
        args=(src,manifest,digest(manifest),self.root/'dest')
        self.assertEqual(clean_wsl.verify_model(*args)['shards'],1)
        (args[-1]/'part.safetensors').write_text('changed')
        with self.assertRaises(ValueError):clean_wsl.verify_model(*args)

    def test_https_redirect(self):
        from verify_access import check
        from unittest.mock import MagicMock
        host=sample('linux')['core_host']
        def client(code,location='',body=b''):
            item=MagicMock()
            response=item.getresponse.return_value
            response.status=code
            response.getheader.return_value=location
            response.read.return_value=body
            return item
        lan=f'http://{host}:3110'
        with patch('verify_access.http.client.HTTPConnection',return_value=client(200)):
            with self.assertRaises(RuntimeError):
                check(lan,redirect_overview=True)
        with patch('verify_access.http.client.HTTPConnection',side_effect=[
                client(302,f'https://{host}:24400/'),client(200,body=b'worker-output-dialog')]), \
             patch('verify_access.http.client.HTTPSConnection',side_effect=[
                client(302,'/__operator/login'), client(200,body=b'password'), client(403)]):
            check(lan,redirect_overview=True)

    def test_linux(self):
        cfg=sample('linux')
        with patch.object(linux_install,'command',side_effect=AssertionError('SSH or mutation in plan')):
            self.assertIn('read-only',linux_install.deploy(cfg,True)['phases'][0])
        for role in linux_install.ROLES:
            site=clean_linux.profile(cfg,role)
            node=linux_install.Node(role,dict(generated=site,cache='/shared'),[])
            node.render(self.root/role)
        cfg['peer']['root']='/tmp/../etc'
        with self.assertRaises(ValueError):linux_install.deploy(cfg,True)

    @unittest.skipUnless((base/'clean_wsl.py').exists(),'Windows source only')
    def test_windows(self):
        cfg=sample('windows')
        vals=clean_wsl.settings(cfg,'TEST','/mnt/c/users/demo','GPU-'+'a'*36)
        release=self.root/'runtime'
        count=materialize.render('windows',release,vals)
        self.assertGreater(count,700)
        linux_install.workload_tools().check_release('windows',release)
        for path in ('opt/staging/glm53-mtp/serve.sh','components/guests/windows-cfd-pilot/Start-CfdDesktop.ps1',
                     'components/guests/windows-aec-pilot/Start-HermesDesktop.ps1',
                     'srv/source/snapshot/work/sphere-dashboard/public/index.html'):
            self.assertTrue((release/path).is_file(),path)

if __name__=='__main__':unittest.main()
