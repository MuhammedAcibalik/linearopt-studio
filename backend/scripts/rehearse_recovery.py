"""Synthetic-only encrypted backup/restore. Credentials are environment/file inputs."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from disaster_recovery import backup,restore,RecoveryError

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation",choices=["backup","restore","recover"])
    p.add_argument("--database",required=True)
    p.add_argument("--archive",type=Path)
    p.add_argument("--key-file",type=Path)
    args=p.parse_args()
    try:
        uri=os.environ["RECOVERY_TEST_MONGO_URL"]
        if args.operation == "recover":
            from recovery_integrity import recover_restored
            result = recover_restored(uri,args.database)
        else:
            if not args.archive or not args.key_file:
                p.error("backup/restore requires --archive and --key-file")
            result=backup(uri,args.database,args.archive,args.key_file) if args.operation=="backup" else restore(uri,args.database,args.archive,args.key_file)
        print(json.dumps(result,sort_keys=True))
    except Exception:
        print(json.dumps({"status":"failed","code":"recovery_rehearsal_failed","details":"Inspect private prerequisites; no credentials or records are printed"}))
        raise SystemExit(1)
