"""Restore a stopped legacy volume archive into a NEW volume, never overwrite a volume."""

import argparse
import json
import subprocess
import tarfile
from pathlib import Path

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--source", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--confirm-new-target")
    p.add_argument("--image", default="betterhealth-python-flat:3.12")
    a = p.parse_args()
    if (
        not a.target.startswith("betterhealth-phase5-restore-test-")
        and a.confirm_new_target != a.target
    ):
        raise SystemExit("Only explicitly named isolated restore-test targets are accepted")
    if (
        subprocess.run(["docker", "volume", "inspect", a.target], capture_output=True).returncode
        == 0
    ):
        raise SystemExit("Refusing to overwrite an existing volume")
    with tarfile.open(a.archive, "r:gz") as tar:
        member = tar.extractfile("_manifest.json")
        if member is None:
            raise ValueError("Archive manifest missing")
        manifest = json.load(member)
    expected = {
        k[len(a.source) + 1 :]: v for k, v in manifest.items() if k.startswith(a.source + "/")
    }
    if not expected:
        raise SystemExit("Source volume not present in verified manifest")
    subprocess.run(
        ["docker", "volume", "create", "--label", "betterhealth.phase5=restore-test", a.target],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    script = """import hashlib,json,os,pathlib,sys,tarfile
source=sys.argv[1];expected={};actual={}
with tarfile.open('/source/archive.tar.gz','r|gz') as tar:
 for member in tar:
  if member.name=='_manifest.json':
   expected={k[len(source)+1:]:v for k,v in json.load(tar.extractfile(member)).items() if k.startswith(source+'/')};continue
  if not member.name.startswith(source+'/'):continue
  relative=pathlib.PurePosixPath(member.name[len(source)+1:])
  if relative.is_absolute() or '..' in relative.parts:raise ValueError('Unsafe archive path')
  target=pathlib.Path('/restore')/relative
  if member.isdir():target.mkdir(parents=True,exist_ok=True)
  elif member.isfile():
   target.parent.mkdir(parents=True,exist_ok=True);h=hashlib.sha256()
   with tar.extractfile(member) as src,target.open('wb') as dst:
    for block in iter(lambda:src.read(1048576),b''):h.update(block);dst.write(block)
   actual[str(relative)]=h.hexdigest()
  else:raise ValueError('Special files require separate review')
  os.chown(target,member.uid,member.gid);os.chmod(target,member.mode);os.utime(target,(member.mtime,member.mtime))
if actual!=expected:raise ValueError('Restored file hashes do not match')
print(json.dumps({'restored_files':len(actual),'all_hashes_match':True,'ownership_preserved':True}))
"""
    command = [
        "docker",
        "run",
        "--rm",
        "--read-only",
        "--user",
        "0:0",
        "--mount",
        f"type=volume,src={a.target},dst=/restore",
        "--mount",
        f"type=bind,src={a.archive.resolve()},dst=/source/archive.tar.gz,readonly",
        a.image,
        "python",
        "-c",
        script,
        a.source,
    ]
    result = subprocess.check_output(command).decode()
    print(result.strip())
