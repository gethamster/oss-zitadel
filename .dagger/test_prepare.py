import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('prepare', Path(__file__).with_name('prepare.py'))
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class NativeCheckout(unittest.TestCase):
    def test_native_metadata_requires_the_exact_shared_port_patches(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = Path(__file__).resolve().parent.parent
            for relative in ('cmd/start/start.go', prepare.SHARED_PORT_FILE, 'internal/api/grpc/server/gateway.go'):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((source / relative).read_bytes())
            def git(*args):
                return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()
            git('init', '--quiet'); git('add', '.')
            git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.test',
                '-c', 'commit.gpgsign=false', 'commit', '--quiet', '-m', 'source')
            commit, tree = git('rev-parse', 'HEAD'), git('rev-parse', 'HEAD^{tree}')
            with self.assertRaisesRegex(ValueError, 'listener patch'):
                prepare.native_metadata(root)
            prepare.prepare(root)
            before = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*.go')}
            prepare.prepare(root)
            self.assertEqual(before, {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*.go')})
            metadata = prepare.native_metadata(root)
            self.assertEqual(metadata['sourceCommit'], commit)
            self.assertEqual(metadata['sourceTree'], tree)
            self.assertEqual(metadata['version'], '4.21.0-system.2')
            self.assertTrue(metadata['sharedPort'])
            self.assertEqual(metadata['sharedPortPatchSha256'], prepare.shared_port_patch_sha256())
            (root / prepare.SELF_FILE).write_text('not the reviewed patch')
            with self.assertRaisesRegex(ValueError, 'shared-port patches'):
                prepare.native_metadata(root)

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
