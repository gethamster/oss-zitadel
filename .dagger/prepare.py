"""Keep the existing System-native loopback listener patch exact and repeatable."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

BEFORE = 'lc.Listen(ctx, "tcp", fmt.Sprintf(":%d", port))'
AFTER = 'lc.Listen(ctx, "tcp", fmt.Sprintf("127.0.0.1:%d", port))'


SHARED_PORT_FILE = "internal/net/start_port.go"

SHARED_PORT_BEFORE = """//go:build !integration

package net

import (
	"net"
)

func ListenConfig() *net.ListenConfig {
	return &net.ListenConfig{}
}
"""

SHARED_PORT_AFTER = """//go:build !integration

package net

import (
	"net"
	"syscall"

	"golang.org/x/sys/unix"
)

func ListenConfig() *net.ListenConfig {
	return &net.ListenConfig{
		Control: reusePort,
	}
}

func reusePort(network, address string, conn syscall.RawConn) error {
	return conn.Control(func(descriptor uintptr) {
		err := syscall.SetsockoptInt(int(descriptor), syscall.SOL_SOCKET, unix.SO_REUSEPORT, 1)
		if err != nil {
			panic(err)
		}
	})
}
"""

SELF_FILE = "internal/net/self.go"

SELF_SOURCE = """package net

import "google.golang.org/grpc/test/bufconn"

// Self is this process's own in-memory listener. The gRPC gateway reaches the gRPC
// server of its own process through it, never another process sharing the TCP port.
var Self = bufconn.Listen(1 << 20)
"""

SELF_EDITS = (
    ("cmd/start/start.go", """			errCh <- http1Server.Serve(lis)
		}
	}()
""", """			errCh <- http1Server.Serve(lis)
		}
	}()
	go func() {
		if tlsConfig != nil {
			errCh <- http1Server.ServeTLS(net.Self, "", "")
		} else {
			errCh <- http1Server.Serve(net.Self)
		}
	}()
"""),
    ("internal/api/grpc/server/gateway.go", """	"fmt"
	"net/http"
""", """	"fmt"
	"net"
	"net/http"
"""),
    ("internal/api/grpc/server/gateway.go", """	http_mw "github.com/zitadel/zitadel/internal/api/http/middleware"
)
""", """	http_mw "github.com/zitadel/zitadel/internal/api/http/middleware"
	zitadel_net "github.com/zitadel/zitadel/internal/net"
)
"""),
    ("internal/api/grpc/server/gateway.go", """	conn, err := grpc.Dial(endpoint, opts...)
""", """	opts = append(opts, grpc.WithContextDialer(func(ctx context.Context, _ string) (net.Conn, error) {
		return zitadel_net.Self.DialContext(ctx)
	}))
	conn, err := grpc.Dial(endpoint, opts...)
"""),
)

def patch_shared_port(root: Path) -> None:
    """Apply every shared-port patch exactly once; refuse any upstream drift."""
    path = root / SHARED_PORT_FILE
    if path.read_text() != SHARED_PORT_AFTER:
        if path.read_text() != SHARED_PORT_BEFORE:
            raise ValueError("pinned upstream listener configuration changed; refusing an unverified patch")
        path.write_text(SHARED_PORT_AFTER)
    self_path = root / SELF_FILE
    if not self_path.exists():
        self_path.write_text(SELF_SOURCE)
    elif self_path.read_text() != SELF_SOURCE:
        raise ValueError("pinned upstream already has an in-memory listener; refusing an unverified patch")
    for relative, before, after in SELF_EDITS:
        path = root / relative
        source = path.read_text()
        if source.count(after) == 1:
            continue
        if source.count(before) != 1:
            raise ValueError("pinned upstream gateway or listener changed; refusing an unverified patch")
        path.write_text(source.replace(before, after))

def shared_port_patch_sha256() -> str:
    parts = [SHARED_PORT_BEFORE, SHARED_PORT_AFTER, SELF_SOURCE] + [part for edit in SELF_EDITS for part in edit]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()

def patch_sha256(before: str, after: str) -> str:
    return hashlib.sha256((before + "\n" + after).encode()).hexdigest()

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
        patch_shared_port(root)
        return
    if source.count(BEFORE) != 1 or AFTER in source:
        raise ValueError('The reviewed System-native listener patch no longer matches')
    path.write_text(source.replace(BEFORE, AFTER))
    patch_shared_port(root)


def native_metadata(root=Path('.')):
    """Bind the native patches and version to the verified source tree."""
    if (root / 'cmd/start/start.go').read_text().count(AFTER) != 1:
        raise ValueError('The native listener patch was not applied')
    if (root / SHARED_PORT_FILE).read_text() != SHARED_PORT_AFTER or (root / SELF_FILE).read_text() != SELF_SOURCE:
        raise ValueError('The native shared-port patches were not applied')
    if any((root / relative).read_text().count(after) != 1 for relative, _, after in SELF_EDITS):
        raise ValueError('The native self-gRPC patches were not applied')
    def git(ref):
        return subprocess.check_output(['git', '-C', str(root), 'rev-parse', ref], text=True).strip()
    return {'version': '4.21.0-system.2', 'sourceCommit': git('HEAD'), 'sourceTree': git('HEAD^{tree}'),
            'listenerPatchSha256': patch_sha256(BEFORE, AFTER),
            'sharedPort': True, 'sharedPortPatchSha256': shared_port_patch_sha256()}


if __name__ == '__main__':
    if os.environ.get('RELEASE_SOURCE_INPUTS'):
        ensure_source_checkout(Path('.'), Path(os.environ['RELEASE_SOURCE_INPUTS']),
                               json.loads(os.environ['RELEASE_SOURCE_IDENTITY']))
    prepare()
