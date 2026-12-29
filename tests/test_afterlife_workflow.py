"""Offline tests of the workflow that makes the pack with Afterlife, .github/workflows/deathui9-afterlife.yml.

Its long jobs run only after an approval, so a mistake in them would show late. The tests read the workflow as text and
need nothing but the standard library. The step that compares the image with its pin runs here for real.
"""
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / '.github/workflows'
LOCK = "github.event_name == 'workflow_dispatch' || contains(github.event.head_commit.message, '[afterlife]')"


def read(name):
    """A workflow as dictionaries and lists, with every value as text.

    This knows only the YAML that our workflows have: mappings, lists, [a, b], blocks of text after | and comments.
    """
    lines = (WORKFLOWS / name).read_text().splitlines()

    def depth(line):
        return len(line) - len(line.lstrip())

    def following():
        """How deep the next line is that is neither empty nor a comment; -1 at the end."""
        while lines and lines[0].lstrip()[:1] in ('', '#'):
            lines.pop(0)
        return depth(lines[0]) if lines else -1

    def value(text, outer):
        if text == '|':
            block = []
            while lines and (not lines[0].strip() or depth(lines[0]) > outer):
                block.append(lines.pop(0))
            return textwrap.dedent('\n'.join(block)).rstrip('\n') + '\n'
        text = re.sub(r'(^|\s+)#.*', '', text)
        if text[:1] in tuple('\'"{>&*!|'):
            raise ValueError(f'{name}: this kind of value is not known here: {text}')
        if text[:1] == '[':
            return [part.strip() for part in text[1:-1].split(',')]
        return text or node(outer)

    def node(outer):
        """The mapping or the list that is deeper than its key."""
        here = following()
        if here <= outer:
            return ''
        if lines[0].startswith('- ', here):
            items = []
            while following() == here:
                item = lines[0][here:].removeprefix('- ')
                if re.match(r'[\w-]+:( |$)', item):  # a mapping, whose first key is behind the dash
                    lines[0] = ' ' * (here + 2) + item
                    items.append(node(here))
                else:
                    lines.pop(0)
                    items.append(value(item, here))
            return items
        fields = {}
        while following() == here:
            key, colon, text = lines.pop(0).strip().partition(':')
            if not colon or key in fields:
                raise ValueError(f'{name}: not a new key: {key}')
            fields[key] = value(text.strip(), here)
        return fields

    workflow = node(-1)
    if lines:
        raise ValueError(f'{name}: this line stands wrong: {lines[0]}')
    return workflow


AFTERLIFE, PACK, RECOVERY = map(read, ('deathui9-afterlife.yml', 'deathui9-pack.yml', 'a55x-recovery-build.yml'))
JOBS = AFTERLIFE['jobs']
# What the job "pack" runs to make the image. The lines that go on in the next one are put together.
BUILD_IMAGE = (ROOT / 'pack/build_image.sh').read_text().split('set -euo pipefail', 1)[1].replace('\\\n', '')


def steps(workflow=AFTERLIFE):
    """Every step with the name of its job."""
    return [(name, step) for name, job in workflow['jobs'].items() for step in job['steps']]


def commands(job):
    """What a job runs, without the comments."""
    return re.sub(r'(?m)(^|\s+)#.*', '', '\n'.join(step['run'] for name, step in steps() if name == job and 'run' in step))


class ReaderTests(unittest.TestCase):
    def test_it_reads_like_a_real_one(self):
        try:
            import yaml
        except ImportError:
            self.skipTest('needs PyYAML')
        for name, workflow in (('deathui9-afterlife.yml', AFTERLIFE), ('deathui9-pack.yml', PACK), ('a55x-recovery-build.yml', RECOVERY)):
            with self.subTest(name):
                self.assertEqual(workflow, yaml.load((WORKFLOWS / name).read_text(), yaml.BaseLoader))


class StartTests(unittest.TestCase):
    def test_a_push_to_the_branch_or_a_manual_run_starts_it(self):
        paths = ['.github/workflows/deathui9-afterlife.yml', 'afterlife/**', 'tests/test_afterlife_*.py', 'pack/afterlife.json',
                 'phone/**', 'tests/test_phone.py']
        self.assertEqual(AFTERLIFE['on'], {'push': {'branches': ['recovery/a55x-test'], 'paths': paths}, 'workflow_dispatch': ''})

    def test_such_a_push_does_not_start_the_recovery_build(self):
        # Patterns that begin in different ways cannot match the same file.
        ours, theirs = ([re.split(r'[*?\[]', path)[0] for path in workflow['on']['push']['paths']] for workflow in (AFTERLIFE, RECOVERY))
        for one in ours:
            for other in theirs:
                self.assertFalse(one.startswith(other) or other.startswith(one), f'{one} and {other}')

    def test_everything_but_the_tests_waits_for_an_approval(self):
        waiting = set()
        for name, job in JOBS.items():
            needs = job.get('needs', [])
            # Another condition, such as always(), would start a job although the one that it needs was left out.
            if job.get('if') == LOCK or 'if' not in job and waiting & {*([needs] if isinstance(needs, str) else needs)}:
                waiting.add(name)
        self.assertEqual(waiting, JOBS.keys() - {'tests'})
        self.assertEqual(JOBS['pack']['needs'], 'tests')

    def test_every_test_file_runs(self):
        run = commands('tests')
        self.assertIn("python3 -m unittest discover -s tests -p 'test_afterlife_*.py'\n", run)
        for path in (ROOT / 'tests').glob('*.py'):
            if re.search(r'''["']afterlife["'/]''', path.read_text()) and not fnmatch(path.name, 'test_afterlife_*.py'):
                self.assertIn(f'python3 -m unittest tests.{path.stem}\n', run)


class PackTests(unittest.TestCase):
    def test_the_order(self):
        order = ['fetch.sh inputs', 'build_image.sh system.img work', '.corrected_system.sha256',
                 'build_pack.py --pack pack/afterlife.json']
        self.assertEqual(re.findall('|'.join(map(re.escape, order)), commands('pack')), order)
        self.assertEqual(JOBS['pack']['steps'][-1]['id'], 'upload')
        # build.py builds nothing with --assemble alone. check_art.py makes two files that graft.py needs, and it needs
        # the image as it was before.
        order = ['extract.py', '--hooks --page --assemble', 'check_art.py --image', 'graft.py --image']
        self.assertEqual(re.findall('|'.join(map(re.escape, order)), BUILD_IMAGE), order)

    def test_the_scripts_have_the_options(self):
        calls = re.findall(r'python3 (pack/\w+\.py)(.*)', commands('pack'))
        calls += [('afterlife/' + script, arguments) for script, arguments in re.findall(r'python3 (\w+\.py)(.*)', BUILD_IMAGE)]
        self.assertEqual(len(calls), 6)
        for script, arguments in calls:
            for option in re.findall(r'--[a-z-]+', arguments):
                self.assertRegex((ROOT / script).read_text(), f'''["']{option}["']''', script)

    def test_no_job_deletes_a_script_that_it_still_needs(self):
        """The first real run put its downloads into tools, and the clean-up took that folder of the repository along."""
        for job in JOBS:
            run = commands(job)
            for found in re.finditer(r'\brm -r\w* (.+)', run):
                ours = [name for name in found[1].split() if (ROOT / name).exists()]
                if ours:
                    self.assertNotRegex(run[found.end():], r'python3 |pack/|afterlife/', f'{job} deletes {ours}')

    def test_the_inputs_of_beta_1_are_enough(self):
        """fetch.sh reads only pack.json, so the pack with Afterlife cannot have another file."""
        beta, afterlife = (json.loads((ROOT / 'pack' / name).read_text()) for name in ('pack.json', 'afterlife.json'))
        self.assertEqual(afterlife['base_system'], beta['corrected_system'])
        for part in ('odin', 'files', 'downloads', 'recoveries'):
            self.assertEqual(afterlife[part], beta[part], part)

    def test_only_the_zip_leaves_a_run(self):
        """The repository is public, and so are its artifacts."""
        uploads = [(job, step['with']) for job, step in steps() if 'upload' in step.get('uses', '')]
        self.assertEqual(uploads, [('pack', {'path': 'output/*.zip', 'archive': 'false', 'retention-days': '90'})])
        self.assertEqual(AFTERLIFE['permissions'], {'contents': 'read', 'actions': 'read'})
        for job in JOBS.values():
            self.assertNotIn('permissions', job)

    def test_an_error_stops_a_job(self):
        for name, job in JOBS.items():
            self.assertNotIn('continue-on-error', job, name)
        for job, step in steps():
            with self.subTest(job=job, step=step.get('name', step.get('uses'))):
                self.assertLessEqual(step.keys(), {'name', 'id', 'uses', 'with', 'env', 'run'})  # no if and no continue-on-error
                if '\n' in step.get('run', ''):
                    self.assertTrue(step['run'].startswith('set -euo pipefail\n'))

    @unittest.skipUnless(shutil.which('bash'), 'needs bash')
    def test_the_commands_are_valid(self):
        checks = [['bash', '-n']] + [['shellcheck', '-s', 'bash', '-S', 'warning', '-']] * bool(shutil.which('shellcheck'))
        for job, step in steps():
            for check in checks if 'run' in step else ():
                with self.subTest(job=job, step=step.get('name'), check=check[0]):
                    result = subprocess.run(check, input=step['run'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                    self.assertEqual((result.returncode, result.stdout), (0, ''))


@unittest.skipUnless(shutil.which('bash') and shutil.which('jq'), 'needs bash and jq')
class PinTests(unittest.TestCase):
    """The step that compares the image with its pin, with a made-up image."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        for name, data in {'system.img': b'an image', 'work/asm/framework.jar': b'a changed file', 'work/asm/boot-image.prof': b'a profile'}.items():
            (self.folder / name).parent.mkdir(parents=True, exist_ok=True)
            (self.folder / name).write_bytes(data)
        (self.folder / 'inputs').mkdir()
        self.found = hashlib.sha256(b'an image').hexdigest()

    def compare(self, pinned):
        (self.folder / 'pack').mkdir()
        (self.folder / 'pack/afterlife.json').write_text(json.dumps(pinned))
        step, = (step for _, step in steps() if '.corrected_system.sha256' in step.get('run', ''))
        # The shell that GitHub takes when a step names none.
        return subprocess.run(['bash', '-e', '-c', step['run']], cwd=self.folder, capture_output=True, text=True)

    def test_the_pinned_image_goes_into_the_pack(self):
        result = self.compare({'corrected_system': {'sha256': self.found}})
        self.assertEqual((result.returncode, result.stdout), (0, ''), result.stderr)
        self.assertEqual((self.folder / 'inputs' / self.found).read_bytes(), b'an image')
        self.assertFalse((self.folder / 'system.img').exists())

    def test_another_image_stops_the_job(self):
        result = self.compare({'corrected_system': {'sha256': '0' * 64}})
        self.assertNotEqual(result.returncode, 0)
        error, *parts = result.stdout.splitlines()
        self.assertTrue(error.startswith('::error::'))
        self.assertIn(self.found, error)
        self.assertIn('0' * 64, error)
        self.assertEqual([line.split()[1] for line in parts], ['work/asm/boot-image.prof', 'work/asm/framework.jar'])
        self.assertEqual(list((self.folder / 'inputs').iterdir()), [])

    def test_a_missing_pin_stops_the_job(self):
        self.assertNotEqual(self.compare({}).returncode, 0)
        self.assertEqual(list((self.folder / 'inputs').iterdir()), [])


class ModelTests(unittest.TestCase):
    """deathui9-pack.yml has passed on GitHub. What both workflows have must stay the same."""

    def test_the_installation_is_a_copy(self):
        self.assertEqual(JOBS['install-pack'], PACK['jobs']['install-pack'])

    def test_the_actions_have_the_same_commits(self):
        ours, theirs = ({step['uses'] for _, step in steps(workflow) if 'uses' in step} for workflow in (AFTERLIFE, PACK))
        self.assertLessEqual(ours, theirs)
        for action in ours:
            self.assertRegex(action, r'^actions/[a-z-]+@[0-9a-f]{40}$')


if __name__ == '__main__':
    unittest.main()
