"""Run the pinned worker CLI from its relocatable guest kit."""
import os
import site
import sys
from pathlib import Path
root=Path(__file__).resolve().parent
dependencies=root/'deps'
source=root/'hermes'
site.addsitedir(str(dependencies))
sys.path.insert(0,str(source))
from hermes_cli.main import main
if __name__=='__main__':main()
