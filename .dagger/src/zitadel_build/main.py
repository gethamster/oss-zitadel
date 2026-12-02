"""Run the repository's existing Nx API build through the managed controller."""
import json
from typing import Annotated
import dagger
from dagger import DefaultPath, dag, function, object_type

from . import image

GO = 'golang@sha256:23ce71337b726608afb1bc00986e630a05034a87a87ea1fc2cd1ae5cf33387eb'
NODE = 'node@sha256:2f0e17f8955e766e776ae16d3ac47519ca3edf47c07e5c1423527926fdd5d568'


@object_type
class ZitadelBuild:
    def container(self, source_inputs, source_identity, platform, *, native=True):
        if platform not in {'linux/amd64', 'linux/arm64'}:
            raise ValueError('macOS uses the enrolled native worker')
        node = dag.container(platform=dagger.Platform(platform)).from_(NODE)
        container = (dag.container(platform=dagger.Platform(platform)).from_(GO)
                .with_exec(['sh', '-ec', 'apt-get update && apt-get install -y --no-install-recommends python3 git unzip && rm -rf /var/lib/apt/lists/*'])
                .with_directory('/usr/local', node.directory('/usr/local'))
                .with_exec(['corepack', 'enable', 'pnpm'])
                .with_exec(['sh', '-ec', 'useradd --uid 1000 --create-home builder'])
                .with_env_variable('HOME', '/home/builder')
                .with_env_variable('GOPATH', '/home/builder/go')
                .with_env_variable('GOMODCACHE', '/go/pkg/mod')
                .with_env_variable('PATH', '/usr/local/go/bin:/usr/local/bin:/usr/bin:/bin')
                .with_env_variable('GOTOOLCHAIN', 'go1.26.10')
                .with_env_variable('NODE_OPTIONS', '--max-old-space-size=4096')
                .with_env_variable('NODE_USE_ENV_PROXY', '1')
                .with_env_variable('PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD', '1').with_env_variable('CYPRESS_INSTALL_BINARY', '0')
                .with_env_variable('NX_DAEMON', 'false').with_env_variable('NX_NO_CLOUD', 'true')
                .with_mounted_cache('/go/pkg/mod', dag.cache_volume('zitadel-go-modules'), owner='1000:1000')
                .with_mounted_cache('/cache/go-build', dag.cache_volume('zitadel-go-' + platform), owner='1000:1000')
                .with_env_variable('GOCACHE', '/cache/go-build')
                .with_mounted_cache('/cache/nx', dag.cache_volume('zitadel-nx-' + platform), owner='1000:1000')
                .with_env_variable('NX_CACHE_DIRECTORY', '/cache/nx')
                .with_mounted_cache('/pnpm', dag.cache_volume('zitadel-pnpm'), owner='1000:1000')
                # corepack downloads pnpm on first use as the builder; its default cache under
                # HOME was refused once (EACCES on /home/builder/.cache), so it gets its own.
                .with_mounted_cache('/cache/corepack', dag.cache_volume('zitadel-corepack'), owner='1000:1000')
                .with_env_variable('COREPACK_HOME', '/cache/corepack')
                .with_file('/inputs/source.bundle', source_inputs.file('source.bundle'))
                .with_exec(['git', 'clone', '--quiet', '/inputs/source.bundle', '/source'])
                .with_exec(['python3', '-c',
                            'import json,subprocess,sys; identity=json.loads(sys.argv[1]); '
                            'read=lambda ref: subprocess.check_output(["git","-C","/source","rev-parse",ref],text=True).strip(); '
                            'assert read("HEAD")==identity["commit_sha"] and read("HEAD^{tree}")==identity["tree_sha"], "Source identity differs"',
                            source_identity])
                .with_exec(['chown', '-R', '1000:1000', '/source', '/go', '/cache/go-build', '/pnpm'])
                .with_user('1000:1000')
                .with_workdir('/source'))
        if native:
            container = container.with_exec(['python3', '.dagger/prepare.py'])
        return container.with_exec(['pnpm', 'install', '--frozen-lockfile', '--store-dir', '/pnpm'])

    @function
    async def test(
        self, platform: str, source_inputs: dagger.Directory, source_identity: str,
        source: Annotated[dagger.Directory, DefaultPath('/')], variables: str = '{}',
        native: bool = True,
    ) -> str:
        if variables != '{}':
            raise ValueError('This recipe has no build-variable overrides')
        container = self.container(source_inputs, source_identity, platform, native=native)
        return await container.with_exec(['pnpm', 'nx', 'run', '@zitadel/api:test-unit']).stdout()

    @function
    async def test_hosted(
        self, platform: str, source_inputs: dagger.Directory, source_identity: str,
        source: Annotated[dagger.Directory, DefaultPath('/')], variables: str = '{}',
    ) -> str:
        return await self.test(
            platform, source_inputs, source_identity, source, variables, native=False,
        )

    @function
    def build(self, platform: str, source_inputs: dagger.Directory, source_identity: str,
              source: Annotated[dagger.Directory, DefaultPath('/')], variables: str = '{}') -> dagger.Directory:
        if variables != '{}':
            raise ValueError('This recipe has no build-variable overrides')
        return (self.container(source_inputs, source_identity, platform)
                .with_exec(['pnpm', 'nx', 'run', '@zitadel/api:build'])
                .with_exec(['python3', '.dagger/package.py'])
                .directory('/source/dist-native'))

    @function
    def build_image(
        self, platform: str, source_inputs: dagger.Directory, source_identity: str,
        source: Annotated[dagger.Directory, DefaultPath('/')], variables: str = '{}',
    ) -> dagger.Directory:
        if platform != 'linux/amd64' or variables != '{}':
            raise ValueError('The image recipe requires linux/amd64 and no build variables')
        hosted = (self.container(source_inputs, source_identity, platform, native=False)
                  .with_exec(['pnpm', 'nx', 'run', '@zitadel/api:build-linux']))
        commit = json.loads(source_identity)['commit_sha']
        archive = image.package(hosted, platform, commit).as_tarball()
        return dag.directory().with_file(image.ARCHIVE, archive)

    @function
    async def test_image(
        self, platform: str, source_inputs: dagger.Directory, source_identity: str,
        source: Annotated[dagger.Directory, DefaultPath('/')], variables: str = '{}',
    ) -> str:
        output = self.build_image(platform, source_inputs, source_identity, source, variables)
        built = dag.container(platform=dagger.Platform(platform)).import_(output.file(image.ARCHIVE))
        if await built.platform() != dagger.Platform(platform):
            raise ValueError('The built Zitadel image must use linux/amd64')
        if image.layer_count(await output.file(image.ARCHIVE).export('/tmp/' + image.ARCHIVE)) != 1:
            raise ValueError('The built Zitadel image must be a single layer')
        for path in ('/app/zitadel', '/app/share/LICENSE', '/app/share/SYSTEM-PROVIDER.md',
                     '/etc/passwd', '/etc/ssl/certs/ca-certificates.crt'):
            if await built.file(path).size() <= 0:
                raise ValueError('The built Zitadel image lacks ' + path)
        return json.dumps({'image_build_verified': True}, sort_keys=True)

    @function
    async def publish_image(
        self, platform: str, artifacts: dagger.Directory, execution: str,
        registry_token: dagger.Secret, secret_versions: str, variables: str = '{}',
    ) -> str:
        return await image.publish(
            platform, artifacts, execution, registry_token, secret_versions, variables,
        )
