"""Explicit, resumable setup. Never downloads on ordinary app launch."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess as sp
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ffdrive.profiles import PROFILES,MATE,migrate

REV="d66487fa0deb83cfbae88fc143d7d76987d3437a"
BASE=f"https://huggingface.co/mradermacher/UI-Mate-9B-GGUF/resolve/{REV}/"
SIZES={"model":6467970336,"projector":918166016}
STEP=48*1024**2


def valid(path,field):
    if not path.is_file() or path.stat().st_size!=SIZES[field]:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()==PROFILES[MATE][field+"Hash"]


def segments(cache,offset,total):
    while offset<total:
        end=min(offset+STEP,total)
        chunk=cache/str(offset)
        yield offset,end,chunk
        offset=end


def acquire(field,cache,download):
    name=PROFILES[MATE][field]
    final=ROOT/"models"/name
    if valid(final,field):
        return True
    if final.exists():
        raise ValueError("Unexpected existing model file. Move it aside before retrying: "+name)
    part=cache/(name+".part")
    offset=part.stat().st_size if part.exists() else 0
    total=SIZES[field]
    print(name,offset,"contiguous bytes of",total,flush=True)
    if not download:
        return False
    if offset>total:
        raise ValueError("Oversized partial file")
    cache.mkdir(parents=True,exist_ok=True)
    final.parent.mkdir(exist_ok=True)
    if cache.resolve().drive!=final.resolve().drive:
        raise ValueError("The staging directory must be on the installation drive")
    if field=="projector" and offset<total:
        sp.run(["curl.exe","-fL","--retry","5","-C","-","-o",str(part),BASE+name],check=True)
    elif field=="model":
        for start,end,chunk in segments(cache,offset,total):
            length=chunk.stat().st_size if chunk.exists() else 0
            if length>end-start:
                raise ValueError("Unexpected chunk length")
            if length<end-start:
                tail=cache/(name+".range")
                sp.run(["curl.exe","-fL","--retry","5","--range",f"{start+length}-{end-1}",
                        "--max-filesize",str(end-start-length),"-o",str(tail),BASE+name],check=True)
                if tail.stat().st_size!=end-start-length:
                    raise ValueError("Server did not supply the requested range")
                with chunk.open("ab") as dst,tail.open("rb") as src:
                    shutil.copyfileobj(src,dst)
                tail.unlink()
            with part.open("ab") as dst,chunk.open("rb") as src:
                shutil.copyfileobj(src,dst)
                dst.flush()
                os.fsync(dst.fileno())
            chunk.unlink()
            print(end,"of",total,flush=True)
    if not valid(part,field):
        raise ValueError("Size or SHA-256 check failed for "+name)
    part.rename(final)
    return True


def setup(cache,download):
    available=[acquire(field,cache,download) for field in SIZES]
    if not all(available):
        print("Pending. Use --download to fetch the missing bytes.")
        return
    for port in (8080,8178,8765):
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1",port))==0:
                raise RuntimeError("Freefall or another local service is running. Quit Freefall first.")
    if sp.run(["tasklist.exe","/FI","IMAGENAME eq llama-server.exe","/FO","CSV","/NH"],
              capture_output=True,check=True).stdout.lower().find(b"llama-server.exe")>=0:
        raise RuntimeError("A vision model is already running.")
    for script in ("offline_replay.py","offline_drive.py"):
        sp.run([sys.executable,"-I","-B","-X","utf8",str(ROOT/"tools"/script)],cwd=ROOT,check=True)
    from offline_model import probe
    settings=ROOT/"desk-settings.json"
    before=settings.read_bytes() if settings.exists() else b"{}"
    if not probe(MATE):
        raise RuntimeError("Visual, history, verifier or text gate failed. Preferred model unchanged.")
    if (settings.read_bytes() if settings.exists() else b"{}")!=before:
        raise RuntimeError("Settings changed during the probe. Retry with Freefall closed.")
    cfg=json.loads(before.decode("utf-8-sig"))
    updated=migrate(cfg,True)
    if updated!=cfg:
        backup=ROOT/"backups"/"before-mate-settings.json"
        backup.parent.mkdir(exist_ok=True)
        if not backup.exists():
            backup.write_bytes(before)
        temp=settings.with_suffix(".migrating")
        temp.write_text(json.dumps(updated,indent=1),encoding="utf8")
        if settings.exists() and settings.read_bytes()!=before:
            raise RuntimeError("Settings changed during validation. Retry with Freefall closed.")
        temp.replace(settings)
    marker=ROOT/"models"/"ui-mate-validated.json"
    pending=marker.with_suffix(".tmp")
    pending.write_text(json.dumps(PROFILES[MATE],sort_keys=True),encoding="utf8")
    pending.replace(marker)
    print("Validation passed. Preferred profile:",updated["model"])


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--cache",type=Path,default=ROOT/"models"/".pending")
    parser.add_argument("--download",action="store_true")
    args=parser.parse_args()
    sys.path.insert(0,str(ROOT/"tools"))
    setup(args.cache.resolve(),args.download)

