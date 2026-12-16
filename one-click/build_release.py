"""Package only the listed launcher sources and the relevant platform runtime."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import zipfile

BASE = Path(__file__).resolve().parent
DOC = BASE.parent/'agent_deploy.md'
COMMON = ['install_runtime.py','release_check.py','verify_access.py','checks/installation.py','enroll_fleet.py','fleet_options.py','launch.py','commission.py','rehearsal.py','artifact_service.py','fleet_verify.py',
          'viewer/result-preview.html','viewer/result-preview.css','checks/workloads.py','checks/fleet_setup.py']
WINDOWS = ['model_manifest.py','checks/clean_windows.ps1','profiles/clean.windows.json','profiles/desktop-media.json','Clean-Windows.ps1','clean_wsl.py','prepare_wsl.sh','Station-Relay.ps1','Windows-Enrollment.ps1','checks/windows_enrollment.ps1','Hosted-Switchyard.ps1','Start-Hosted.ps1','Fleet-Options.ps1','Deploy-Windows.ps1','Windows-Fleet.ps1','Windows-Driver.ps1','checks/windows_driver.ps1','Build-Windows.ps1','Bootstrap.cs']
LINUX = ['base_media.py','checks/clean_install.py','profiles/terminal-media.json','profiles/clean.linux.json','clean_linux.py','shared_media.py','linux_install.py','deploy-swarm-linux','configure.py']


def archive(platform, program):
    files = {n:(BASE/n).read_bytes() for n in COMMON+(LINUX if platform=='linux' else WINDOWS)
             +[f'viewer/{platform}.js',f'profiles/rehearsal.{platform}.json',f'profiles/fleet.{platform}.json']}
    files['CLEAN_INSTALL.md'] = (BASE.parent/'CLEAN_INSTALL.md').read_bytes()
    files['agent_deploy.md'] = DOC.read_bytes()
    files['CUSTOMIZE_WORKLOADS.md'] = (BASE.parent/'CUSTOMIZE_WORKLOADS.md').read_bytes()
    files['WORKLOADS.md'] = (BASE.parent/'WORKLOADS.md').read_bytes()
    runtime = BASE.parent / 'runtime'
    for path in runtime.iterdir():
        if path.is_file() and path.suffix in {'.py', '.json', '.md'}:
            files['runtime/'+path.name] = path.read_bytes()
    import importlib.util
    spec = importlib.util.spec_from_file_location('release_materializer', runtime/'materialize.py')
    materializer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(materializer)
    for target, _ in materializer.entries(platform):
        files[target.relative_to(BASE.parent).as_posix()] = target.read_bytes()
    stream = io.BytesIO()
    if platform == 'linux':
        stream.write(b'#!/usr/bin/env python3\n')
        files['__main__.py'] = (BASE/'linux_bootstrap.py').read_bytes()
    else:
        files['Deploy-Swarm-Windows.exe'] = program.read_bytes()
    hashes = {name:hashlib.sha256(data).hexdigest() for name,data in sorted(files.items())}
    lock = dict(schema=1,platform=platform,files=hashes,
                release=hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest())
    files['release-lock.json']=json.dumps(lock,indent=2).encode()
    with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED) as out:
        for name,data in sorted(files.items()):
            info = zipfile.ZipInfo(name,(2026,1,1,0,0,0))
            info.external_attr = (0o100755 if name in LINUX or name.endswith('.exe') else 0o100644)<<16
            out.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED)
    return stream.getvalue()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--windows-exe',type=Path,default=BASE/'Deploy-Swarm-Windows.exe')
    parser.add_argument('--out',type=Path,default=BASE.parent/'dist/one-click')
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    checks = []
    archives = {}
    for platform,name in [('windows','Deploy-Swarm-Windows.zip'),('linux','deploy-swarm-linux.run')]:
        data=archive(platform,args.windows_exe)
        archives[name]=data
    for name,data in archives.items():
        path=args.out/name
        path.write_bytes(data)
        if name.endswith('.run'):
            path.chmod(0o755)
        checks.append(hashlib.sha256(data).hexdigest()+'  '+name)
    (args.out/'SHA256SUMS').write_text('\n'.join(checks)+'\n')


if __name__ == '__main__':
    main()
