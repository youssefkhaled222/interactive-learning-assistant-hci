"""Prepare a WhatsApp-friendly project source ZIP from tracked Git HEAD.

Includes the uncommitted presentation helper scripts from this delivery only.
Excludes .git, local venvs, node_modules, model weights and private recordings.
"""
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

PHASE = Path(__file__).resolve().parent
ROOT = PHASE.parent
ADDITIONAL = [
    'phase2/run.cmd',
    'phase2/setup.cmd',
    'phase2/setup.ps1',
    'phase2/pack_hci.py',
    'phase2/launchers/discussion-tools.ps1',
    'phase2/DISCUSSION_QUICKSTART.md',
]

def should_skip(name):
    parts = PurePosixPath(name).parts
    if any(x in {'.git', '.venv', 'node_modules', '__pycache__', '.cache'} for x in parts):
        return True
    if any(x.startswith('.env') for x in parts):
        return True
    if name.startswith(('phase2/recordings/', 'phase2/templates/local/')):
        return True
    if name.startswith('phase2/models/') and Path(name).suffix.lower() in {'.task', '.pt', '.pth', '.onnx'}:
        return True
    return False


def git(*args):
    result = subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True, check=True)
    return result.stdout.strip()

def main():
    try:
        branch = git('branch', '--show-current')
        if branch != 'feature/real-eye-tracking':
            raise RuntimeError(f'Expected feature/real-eye-tracking, got {branch!r}. Do not package old main by mistake.')
        changed = git('status', '--porcelain', '--untracked-files=no')
        if changed:
            raise RuntimeError('Tracked files contain uncommitted changes. Commit or restore them before exporting:\n' + changed)
        commit = git('rev-parse', '--short=7', 'HEAD')
        downloads = Path.home() / 'Downloads'
        downloads.mkdir(exist_ok=True)
        target = downloads / f'LittleExplorers_PhaseII_{commit}.zip'
        if target.exists():
            raise RuntimeError(f'Archive already exists; do not overwrite it automatically: {target}')
        with tempfile.TemporaryDirectory(prefix='hci-source-') as temp:
            source = Path(temp) / 'git-source.zip'
            subprocess.run(['git', 'archive', '--format=zip', '-o', str(source), 'HEAD'], cwd=ROOT, check=True)
            with zipfile.ZipFile(source, 'r') as archive, zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED) as output:
                overrides = set(ADDITIONAL)
                for member in archive.infolist():
                    if member.filename not in overrides and not should_skip(member.filename):
                        output.writestr(member, archive.read(member.filename))
                for rel in ADDITIONAL:
                    file = ROOT / Path(rel)
                    if not file.is_file():
                        raise RuntimeError(f'Missing local discussion helper: {file}')
                    output.write(file, rel)
        with zipfile.ZipFile(target) as check:
            if check.testzip() is not None:
                raise RuntimeError('Archive CRC check failed; do not send it.')
            if 'phase2/backend/server.py' not in check.namelist():
                raise RuntimeError('Archive missing Python backend source.')
            if 'phase2/run.cmd' not in check.namelist():
                raise RuntimeError('Archive missing quick command helper.')
        print('SOURCE ZIP CREATED:', target)
        print('COMMIT:', commit, '| BRANCH:', branch)
        print('This ZIP intentionally excludes local environments, downloaded models, and private pose recordings.')
        print('Recipient must install Python 3.11, Node.js, Git; open phase2 and run .\\run setup on a fresh Windows PC.')
        return 0
    except (subprocess.CalledProcessError, RuntimeError, OSError, zipfile.BadZipFile) as exc:
        print('PACKAGING FAILED:', exc, file=sys.stderr)
        return 2

if __name__ == '__main__':
    raise SystemExit(main())
