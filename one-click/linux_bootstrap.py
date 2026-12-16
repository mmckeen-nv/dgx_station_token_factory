"""Entry point inside the self-contained Linux .run file."""
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile


def main():
    archive = Path(sys.argv[0]).resolve()
    version = hashlib.sha256(archive.read_bytes()).hexdigest()
    cache = Path(os.environ.get('XDG_CACHE_HOME', Path.home()/'.cache'))/'constellation-launchers'
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    release = cache/version
    with (cache/(version+'.lock')).open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not release.exists():
            work = Path(tempfile.mkdtemp(dir=cache))
            try:
                with zipfile.ZipFile(archive) as files:
                    for name in files.namelist():
                        target = work/name
                        if not target.resolve().is_relative_to(work.resolve()):
                            raise ValueError('Unexpected archive member')
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(files.read(name))
                work.rename(release)
            finally:
                if work.exists():
                    shutil.rmtree(work)
    args = sys.argv[1:]
    sys.path.insert(0,str(release))
    from release_check import verify_release
    print('Verified Linux release',verify_release(release,'linux')[:16],flush=True,file=sys.stderr)
    if args == ['--self-test']:
        subprocess.run([sys.executable,str(release/'checks/installation.py')],check=True)
        return subprocess.call([sys.executable,str(release/'checks/clean_install.py')])
    if args[:1] == ['--base-media']:
        return subprocess.call([sys.executable, str(release/'base_media.py'), *args[1:]])
    if args[:1] == ['--verify-media']:
        return subprocess.call([sys.executable, str(release/'shared_media.py'), *args[1:]])
    if args[:1] == ['--stage-runtime']:
        return subprocess.call([sys.executable, str(release/'runtime/materialize.py'), 'linux', *args[1:]])
    from configure import configure, settings_path
    site = settings_path()
    if args == ['--configure'] or (not args and not site.exists() and not archive.with_name('site.linux.json').is_file()):
        if site.exists():
            print('Edit your existing site profile at',site,file=sys.stderr)
            return 2
        configure(release,site)
        if args or input('Run this saved deployment now? [Y/n] ').strip().lower() not in ('','y','yes'):
            return 0
    if not args or args == ['--plan']:
        adjacent = archive.with_name('site.linux.json')
        args = [str(adjacent if adjacent.is_file() else site), *args]
    return subprocess.call([sys.executable, str(release/'launch.py'), 'linux', *args])


if __name__ == '__main__':
    sys.exit(main())
