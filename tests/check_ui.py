"""End-to-end browser test using only offline examples and an empty store."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ['PELICAN_OFFLINE_DEMO']='1'
import bench
from preview import runtime,runtime_env

def main():
    node,pw,chrome=runtime()
    env=runtime_env(pw,chrome)
    with tempfile.TemporaryDirectory() as tmp,patch.object(bench,"STORE",Path(tmp)/"records"),patch.object(bench,"SAMPLES",Path(tmp)/"empty"),patch.object(bench.gateway,"run",side_effect=AssertionError("no requests")) as send,bench.create_server() as srv:
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        try:
            subprocess.run([node,"tests/check_ui.cjs","http://"+srv.address+"/",*sys.argv[1:]],cwd=ROOT,env=env,check=True,timeout=90)
            send.assert_not_called()
        finally:srv.shutdown()

if __name__=="__main__":main()
