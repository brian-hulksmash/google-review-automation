import re
import shutil
from filelock import FileLock

def profile_path(settings, account_id):
    if not re.fullmatch(r"[a-f0-9]{32}", account_id):
        raise ValueError("Invalid account ID.")
    raw_root = settings.profiles
    if raw_root.is_symlink() or (hasattr(raw_root, "is_junction") and raw_root.is_junction()):
        raise ValueError("Profile directory links are not supported.")
    root = raw_root.resolve()
    if root.parent != settings.data_dir.resolve():
        raise ValueError("Profile directory is outside the data directory.")
    path = root / account_id
    if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
        raise ValueError("Profile links are not supported.")
    if path.resolve().parent != root:
        raise ValueError("Profile path is outside the profile directory.")
    return path

def profile_lock(settings, account_id):
    profile_path(settings, account_id)
    directory = settings.data_dir / "locks"
    directory.mkdir(exist_ok=True)
    return FileLock(str(directory / (account_id + ".lock")), timeout=0)

def remove_profile(settings, account_id):
    path = profile_path(settings, account_id)
    if path.exists():
        shutil.rmtree(path)
