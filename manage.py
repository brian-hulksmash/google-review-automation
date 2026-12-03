"""Interactive setup and local app launcher."""
import argparse
import getpass
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from werkzeug.security import generate_password_hash

from settings import ROOT, load, setup
from db import Store

def new_password():
    password=getpass.getpass("Choose a dashboard password (14+ characters): ")
    if password!=getpass.getpass("Confirm password: "):
        raise ValueError("Passwords did not match.")
    if len(password)<14:
        raise ValueError("Use at least 14 characters.")
    return password

def main():
    parser=argparse.ArgumentParser(description="Personal Review Manager")
    parser.add_argument("--data-dir",default=str(ROOT/"data"))
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("setup")
    sub.add_parser("serve")
    sub.add_parser("worker")
    sub.add_parser("change-password")
    model=sub.add_parser("model")
    model.add_argument("model_name")
    args=parser.parse_args()
    if args.command=="setup":
        settings=setup(args.data_dir,new_password())
        Store(settings.database).initialize()
        print("Setup complete. Run python manage.py serve.")
        return
    settings=load(args.data_dir)
    if args.command in ("change-password","model"):
        target=settings.data_dir/"settings.json"
        config=json.loads(target.read_text(encoding="utf-8"))
        if args.command=="change-password":
            config["password_hash"]=generate_password_hash(new_password())
            config["secret_key"]=secrets.token_urlsafe(48)
        else:
            import re
            if not re.fullmatch(r"[a-zA-Z0-9._-]{1,100}",args.model_name):
                raise ValueError("Invalid model name.")
            config["model"]=args.model_name
        temp=target.with_suffix(".tmp")
        with temp.open("w",encoding="utf-8") as output: json.dump(config,output,indent=2)
        if os.name!="nt": temp.chmod(0o600)
        os.replace(temp,target)
        print("Updated. Restart the app to apply this change.")
        return
    if args.command=="worker":
        from worker import run
        run(settings)
        return
    from app import create_app
    from waitress import serve
    app=create_app(settings)
    flags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0
    stop_file=settings.data_dir/("stop-"+secrets.token_hex(8))
    process=subprocess.Popen([sys.executable,str(ROOT/"worker.py"),"--data-dir",str(settings.data_dir),"--stop-file",str(stop_file)],
                             cwd=ROOT,creationflags=flags)
    print("Open http://127.0.0.1:5000 . Press Ctrl+C here to stop.")
    try:
        serve(app,host="127.0.0.1",port=5000,threads=4,clear_untrusted_proxy_headers=True)
    finally:
        stop_file.touch()
        print("Stopping the worker and closing its browser...")
        try: process.wait(timeout=45)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait()
        stop_file.unlink(missing_ok=True)

if __name__=="__main__":
    try: main()
    except ValueError as exc:
        print("Error: " + str(exc))
        sys.exit(1)
    except KeyboardInterrupt:
        pass
