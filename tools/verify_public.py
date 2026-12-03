"""Rebuild the public release in a temporary copy of a Git checkout."""

from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
QUEUE_FIGURE = Path('docs/queue.svg')
# Keep published tables whose rebuild needs the fare extract or the full stress sweep.
REFERENCE_TABLES = {
    'direction_cases.csv', 'heldout_scores.csv', 'loan_direction.csv',
    'long_stress_summary.csv', 'opening_cases.csv', 'persistence.csv',
    'proxy_stress.csv', 'proxy_stress_summary.csv', 'q5_proxy_aggregate.csv',
    'quote_screen.csv',
}
REBUILD_SCRIPTS = (
    'run.py', 'q5.py', 'q5_followup.py', 'q5_access.py',
    'tools/verify_q5_access.py', 'final_audit.py', 'tools/report_evidence.py', 'tools/plot_queue.py',
)


def run_python(directory, *args):
    print('+ python ' + ' '.join(args), flush=True)
    subprocess.run([sys.executable, '-E', *args], cwd=directory, check=True)


def is_generated_table(path):
    return path.parent == Path('results') and path.suffix == '.csv' and path.name not in REFERENCE_TABLES


def text_bytes(path):
    return path.read_bytes().replace(b'\r\n', b'\n')


def verify():
    listing = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT)
    tracked = {Path(name) for name in listing.decode('utf-8').split('\0') if name}
    outputs = {path for path in tracked if is_generated_table(path)} | {QUEUE_FIGURE}
    expected = {path: text_bytes(ROOT / path) for path in outputs}

    with TemporaryDirectory(prefix='d2702-public-') as tmp:
        copy = Path(tmp)
        for path in sorted(tracked):
            if path in outputs:
                continue
            destination = copy / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / path, destination)
        for directory in ('results', 'docs'):
            (copy / directory).mkdir(exist_ok=True)

        for script in REBUILD_SCRIPTS:
            run_python(copy, script)
        run_python(copy, '-m', 'unittest', 'discover', '-s', 'tests')
        run_python(copy, 'sweep.py', '--cases', '32', '--output', 'stress-smoke.csv')
        run_python(copy, 'stress_audit.py', 'stress-smoke.csv', 'stress-smoke-summary.csv')

        actual = {
            path.relative_to(copy) for path in (copy / 'results').glob('*.csv')
            if is_generated_table(path.relative_to(copy))
        }
        if (copy / QUEUE_FIGURE).is_file():
            actual.add(QUEUE_FIGURE)
        differences = [
            f'{status} {path.as_posix()}'
            for status, paths in (
                ('missing', outputs - actual),
                ('unexpected', actual - outputs),
                ('changed', {path for path in outputs & actual if text_bytes(copy / path) != expected[path]}),
            )
            for path in sorted(paths)
        ]

    if differences:
        raise SystemExit('Public rebuild does not match the checkout:\n' + '\n'.join(differences))
    print(f'Public verification passed: {len(outputs)} regenerated files match the checkout.')


if __name__ == '__main__':
    verify()
