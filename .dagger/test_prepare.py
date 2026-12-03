import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('prepare', Path(__file__).with_name('prepare.py'))
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class NativeCheckout(unittest.TestCase):
    def test_export_keeps_frozen_identity_and_working_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, exported, inputs = [root / name for name in ('source', 'exported', 'inputs')]
            for path in (source, exported, inputs): path.mkdir()
            def git(*args):
                return subprocess.check_output(['git', '-C', str(source), *args], text=True).strip()
            git('init', '--quiet')
            (source / 'file').write_text('accepted source')
            git('add', 'file')
            git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.test',
                '-c', 'commit.gpgsign=false', 'commit', '--quiet', '-m', 'fixture')
            identity = {'commit_sha': git('rev-parse', 'HEAD'), 'tree_sha': git('rev-parse', 'HEAD^{tree}')}
            git('bundle', 'create', str(inputs / 'source.bundle'), 'HEAD')
            (exported / 'file').write_text('reviewed working patch')
            prepare.ensure_source_checkout(exported, inputs, identity)
            prepare.ensure_source_checkout(exported, inputs, identity)
            self.assertEqual((exported / 'file').read_text(), 'reviewed working patch')
            self.assertEqual(subprocess.check_output(['git', '-C', str(exported), 'rev-parse', '--show-toplevel'], text=True).strip(), str(exported))
            wrong = {**identity, 'tree_sha': '0' * 40}
            with self.assertRaisesRegex(ValueError, 'verified source identity'):
                prepare.ensure_source_checkout(exported, inputs, wrong)


if __name__ == '__main__': unittest.main()
