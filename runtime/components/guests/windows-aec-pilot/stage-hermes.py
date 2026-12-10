"""Assemble an offline Windows ARM64 Hermes runtime in the pilot kit on the Station."""
import hashlib, json, os, subprocess, zipfile
from pathlib import Path

root = Path(__file__).resolve().parent
kit = root / 'kit'
build = root / 'build'
build.mkdir(exist_ok=True)
wheel = build / 'uv.whl'
url = 'https://files.pythonhosted.org/packages/8c/d7/59a108985cfc5f1cb0afea1108ff5a0bc4994b405af0825fb3085f068de8/uv-0.13.10-py3-none-win_arm64.whl'
sha = '8b0a15613aae9a3e1c134bb5ee706583af0addced7eb1add992f8b1b3e3a92a0'
if not wheel.exists():
    subprocess.run(['curl.exe','-fLsS','--retry','2',url,'-o',str(wheel)], check=True)
with wheel.open('rb') as f:
    if hashlib.file_digest(f,'sha256').hexdigest()!=sha:raise ValueError('uv checksum')
uv = build / 'uv.exe'
if not uv.exists():
    with zipfile.ZipFile(wheel) as z:uv.write_bytes(z.read(next(s for s in z.namelist() if s.endswith('/uv.exe'))))
srczip = kit / 'hermes-source.zip'
with zipfile.ZipFile(srczip) as z:
    src = build / z.namelist()[0]
    if not (src/'uv.lock').exists():z.extractall(build)
env = dict(os.environ, UV_CACHE_DIR=str(build/'cache'), UV_PYTHON_INSTALL_REGISTRY='0', UV_LINK_MODE='copy', UV_PYTHON_BIN_DIR=str(build/'bin'))
def run(*args):
    subprocess.run([str(uv), *map(str,args)],env=env,cwd=src,check=True)
runtime = kit / 'runtime-x64'
run('python','install','cpython-3.14-windows-x86_64-none','--install-dir',runtime,'--no-bin','--no-registry')
python = next(p for p in runtime.glob('cpython-*/python.exe') if not p.parent.is_junction())
requirements=build/'locked.txt'
run('export','--frozen','--no-dev','--extra','computer-use','--no-emit-project','--format','requirements.txt','--output-file',requirements,'--quiet')
run('pip','install','--python',python,'--target',kit/'deps','--require-hashes','-r',requirements)
# Resolve the CLI from the pinned local checkout at run time, without absolute paths in a virtual environment.
import shutil
project = kit/'hermes'
if not project.exists():shutil.copytree(src,project,ignore=shutil.ignore_patterns('__pycache__','.venv'))
testenv = dict(os.environ,HERMES_HOME=str(build/'smoke-profile'),PYTHONPATH=os.pathsep.join(map(str,(project,kit/'deps'))),PYTHONIOENCODING='utf-8')
result=subprocess.run([str(python),'-c','from hermes_cli.main import main; main()','--version'],cwd=project,env=testenv,capture_output=True,text=True,encoding='utf-8',errors='replace')
print(result.stdout[-2000:],result.stderr[-1200:],flush=True);result.check_returncode()
(kit/'hermes-runtime.json').write_text(json.dumps({'interpreter':str(python.relative_to(kit)),'source':'hermes','commit':'bf0203a794a07aac3ff764972ab9087baa4e4f4e','version_output':result.stdout.strip()},indent=2))
