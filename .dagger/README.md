# Managed API releases

This System-native recipe preserves the reviewed loopback-only API listener
patch without changing the source checkout or normal upstream releases. The
managed Dagger controller runs the existing `@zitadel/api:test-unit` and
`@zitadel/api:build` targets with the pinned Go and Node images. Nx retains the
existing protobuf, asset, and console generation dependencies. The check keeps
Go's race-enabled unit tests. Integration and runtime qualification remain
separate requirements before promoting a System release.

Linux recipes clone the controller's verified `source.bundle` and check its
commit and tree before running Nx. This retains the Git metadata required by
the existing integration package initialization, including when unit tests
import it. Source credentials remain in the controller.

The native macOS ARM64 worker uses `.dagger/native.json`. It requires Node 22,
Corepack, a Go installation capable of selecting `go1.26.10`, and Python 3.11 or
newer. Set the plain build variable `ZITADEL_NODE_HOME` to an operator-owned
Node 22 installation when the shared host uses another Node release. The
package manager version comes from `package.json`. Source credentials remain
with the controller. The native macOS recipe has no publication action.

Packaging reads the completed executable, verifies its CLI, and writes a stable
archive containing `bin/zitadel` and `LICENSE`. R2 publication and System assembly
reuse that retained archive. Packaging does not invoke the compiler.

## Hosted image recipe

Enroll `.dagger/tenant-service-zitadel.json` as a separate Linux AMD64 project.
It runs `build-image` and `test-image`, retaining only `zitadel.oci.tar`.
Nothing invokes that graph until the image project is enrolled. `release.json`
still builds only the native archive; it has no image publication action.
The image compiles its own unpatched executable with `@zitadel/api:build-linux`;
it never waits for a native build or reads a native artifact.

`test-image` imports the image and verifies its platform, executable, license,
provider notice, user database and CA bundle.

The `publish-image` action imports the retained OCI archive without compiling.
Its publication variables select `REGISTRY_IMAGE`; the hosted enrollment selects
`us-central1-docker.pkg.dev/oss-foundry/dashboard/zitadel`. It accepts the existing
`REGISTRY_TOKEN` publication credential and versioned secret contract. The tag is
`<source commit>-amd64-<build id>` and the returned reference is digest-pinned.
The retained archive's actual platform must be `linux/amd64`; a mismatch is
refused before attaching registry credentials or invoking a push.
Build and test variables remain `{}`.

The separate image project needs `kubernetes_preview` enrollment for component
`zitadel`, artifact `zitadel.oci.tar`, the selected registry image, a current
System tooling repository, and `source_repository` pointing to canonical
oss-zitadel. Existing native/R2 projects remain unchanged.

- `source_repository` requires the supporting oss-sre revision to be running on the controller before enrollment.
- The checkout must have the canonical oss-zitadel origin; ancestry proves membership in that checkout's main, not its repository identity.
- An image in the registry is not an accepted release; acceptance happens at the signed point.

The registry credential grant and controller enrollment are private operator
configuration, not files in this repo.

### Image inputs

The image recipe declares `.dagger` for its own recipe, Python module, pinned
Go/Node images and SDK metadata; `apps` for the Dockerfile, entrypoint, Nx target
and application sources; `LICENSE` and `SYSTEM-PROVIDER.md` for embedded notices.
The executable is a generated output, `.artifacts/bin/linux/amd64/zitadel.local`,
not a separate source input. Go/Nx dependencies and remaining repository inputs
are enumerated in the recipe's `source_paths`, including root lock/config files
and source directories. The verified Git bundle is bound by `source-inputs` and
`source-identity`, not by an untracked native artifact.

Run the publication-contract tests without registry access:

```sh
uv run --with dagger-io==0.21.10 python -m unittest discover -s .dagger -p 'test_image.py' -v
```
