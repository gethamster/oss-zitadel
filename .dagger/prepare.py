"""Keep the existing System-native loopback listener patch exact and repeatable."""
import json
import os
from pathlib import Path
import re
import subprocess

BEFORE = 'lc.Listen(ctx, "tcp", fmt.Sprintf(":%d", port))'
AFTER = 'lc.Listen(ctx, "tcp", fmt.Sprintf("127.0.0.1:%d", port))'



def ensure_source_checkout(root, inputs, identity):
    """Retain the frozen Git identity required by upstream unit-test setup."""
    root, inputs = Path(root).resolve(), Path(inputs).resolve()
    if any(not re.fullmatch('[a-f0-9]{40}', identity.get(key, ''))
           for key in ('commit_sha', 'tree_sha')):
        raise ValueError('Expected a verified source commit and tree')
    bundle = inputs / 'source.bundle'
    if not bundle.is_file() or bundle.is_symlink():
        raise ValueError('Expected the verified original source bundle')
    def git(*args):
        return subprocess.check_output(
            ['git', '-c', 'core.hooksPath=/dev/null', '-c', 'credential.helper=', *args],
            cwd=root, text=True).strip()
    if not (root / '.git').exists():
        git('init', '--quiet')
        git('fetch', '--quiet', '--no-tags', str(bundle), identity['commit_sha'])
        # Keep the exported working files, including the reviewed listener patch.
        git('reset', '--quiet', '--mixed', identity['commit_sha'])
    if (git('rev-parse', 'HEAD') != identity['commit_sha']
            or git('rev-parse', 'HEAD^{tree}') != identity['tree_sha']
            or Path(git('rev-parse', '--show-toplevel')).resolve() != root):
        raise ValueError('Native checkout differs from the verified source identity')


def prepare(root=Path('.')):
    path = root / 'cmd/start/start.go'
    source = path.read_text()
    if source.count(AFTER) == 1 and BEFORE not in source:
        return
    if source.count(BEFORE) != 1 or AFTER in source:
        raise ValueError('The reviewed System-native listener patch no longer matches')
    path.write_text(source.replace(BEFORE, AFTER))


if __name__ == '__main__':
    if os.environ.get('RELEASE_SOURCE_INPUTS'):
        ensure_source_checkout(Path('.'), Path(os.environ['RELEASE_SOURCE_INPUTS']),
                               json.loads(os.environ['RELEASE_SOURCE_IDENTITY']))
    prepare()
