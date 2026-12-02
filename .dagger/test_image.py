"""Managed OCI packaging and publication contracts without registry writes."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))
from zitadel_build import image
from zitadel_build.main import ZitadelBuild

COMMIT = 'a' * 40
BUILD = 'b' * 64
REGISTRY = 'us-central1-docker.pkg.dev/test-project/images/zitadel'
EXECUTION = json.dumps({
    'source': {'commit_sha': COMMIT}, 'build_id': BUILD,
    'artifacts': [{'name': image.ARCHIVE}],
})
VERSIONS = json.dumps({'REGISTRY_TOKEN': {'id': 'fixture', 'revision': 1}})
VARIABLES = json.dumps({'REGISTRY_IMAGE': REGISTRY})


def oci_archive(path, layers, nested):
    import hashlib, io, tarfile
    blobs = {}
    def blob(value):
        data = json.dumps(value).encode()
        digest = 'sha256:' + hashlib.sha256(data).hexdigest()
        blobs[digest] = data
        return {'digest': digest}
    manifest = blob({'config': {'digest': 'sha256:' + '0' * 64}, 'layers': [{}] * layers})
    if nested:
        manifest = blob({'manifests': [manifest]})
    index = json.dumps({'manifests': [manifest]}).encode()
    with tarfile.open(path, 'w') as bundle:
        for name, data in [('index.json', index)] + [('blobs/sha256/' + d.split(':')[1], v) for d, v in blobs.items()]:
            info = tarfile.TarInfo(name); info.size = len(data); bundle.addfile(info, io.BytesIO(data))


class ImageTests(unittest.IsolatedAsyncioTestCase):
    def test_layer_count(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            for layers, nested in ((1, False), (5, True)):
                path = Path(temp) / f'{layers}.tar'
                oci_archive(path, layers, nested)
                self.assertEqual(image.layer_count(path), layers)

    def test_immutable_tag(self):
        selected = image.publication_inputs('linux/amd64', EXECUTION, VERSIONS, VARIABLES)
        self.assertEqual(selected, (COMMIT, REGISTRY, REGISTRY + ':' + COMMIT + '-amd64-' + BUILD))

    def test_incomplete_binding(self):
        with self.assertRaises(ValueError):
            image.publication_inputs('linux/arm64', EXECUTION, VERSIONS, VARIABLES)
        with self.assertRaises(ValueError):
            image.publication_inputs('linux/amd64', EXECUTION, '{}', VARIABLES)
        with self.assertRaises(ValueError):
            image.publication_inputs('linux/amd64', EXECUTION, VERSIONS, '{}')

    def test_unretained_image(self):
        execution = json.loads(EXECUTION)
        execution['artifacts'] = [{'name': 'zitadel-linux-amd64.tar.gz'}]
        with self.assertRaisesRegex(ValueError, 'retained'):
            image.publication_inputs('linux/amd64', json.dumps(execution), VERSIONS, VARIABLES)

    def test_build_identity(self):
        execution = json.loads(EXECUTION)
        execution['build_id'] = 'branch-name'
        with self.assertRaisesRegex(ValueError, 'build identity'):
            image.publication_inputs('linux/amd64', json.dumps(execution), VERSIONS, VARIABLES)

    def test_hosted_listener(self):
        builder = ZitadelBuild()
        hosted = Mock()
        source_inputs = Mock()
        identity = json.dumps({'commit_sha': COMMIT})
        with patch.object(builder, 'container', return_value=hosted) as container:
            with patch('zitadel_build.main.image.package') as package:
                with patch('zitadel_build.main.dag.directory') as directory:
                    builder.build_image('linux/amd64', source_inputs, identity, Mock())
        container.assert_called_once_with(source_inputs, identity, 'linux/amd64', native=False)
        hosted.with_exec.assert_called_once_with(['pnpm', 'nx', 'run', '@zitadel/api:build-linux'])
        package.assert_called_once_with(hosted.with_exec.return_value, 'linux/amd64', COMMIT)
        directory.return_value.with_file.assert_called_once_with(
            image.ARCHIVE, package.return_value.as_tarball.return_value,
        )

    def test_native_only_platform(self):
        for platform in ('linux/amd64', 'linux/arm64'):
            builder = ZitadelBuild()
            native = Mock()
            with patch.object(builder, 'container', return_value=native):
                with patch('zitadel_build.main.image.package') as package:
                    output = builder.build(platform, Mock(), '{}', Mock())
            expected = native.with_exec.return_value.with_exec.return_value.directory.return_value
            self.assertIs(output, expected)
            package.assert_not_called()

    def test_image_platform(self):
        with self.assertRaisesRegex(ValueError, 'linux/amd64'):
            ZitadelBuild().build_image('linux/arm64', Mock(), '{}', Mock())

    def test_image_recipe_inputs(self):
        root = Path(__file__).resolve().parents[1]
        native = json.loads((root / 'release.json').read_text())
        recipe = json.loads((root / '.dagger/tenant-service-zitadel.json').read_text())
        self.assertNotIn('publication', native)
        self.assertEqual(native['build'], 'build')
        self.assertEqual(recipe['build'], 'build-image')
        self.assertEqual(recipe['checks'], {'test': 'test-hosted', 'image': 'test-image'})
        self.assertEqual(recipe['publication']['function'], 'publish-image')
        inputs = set(recipe['source_paths'])
        self.assertTrue({'.dagger', 'apps', 'LICENSE', 'SYSTEM-PROVIDER.md'} <= inputs)

    async def test_application_graphs(self):
        for function, native in (('test', True), ('test_hosted', False)):
            with self.subTest(function=function):
                builder = ZitadelBuild()
                container = Mock()
                container.with_exec.return_value.stdout = AsyncMock(return_value='passed')
                inputs, source = Mock(), Mock()
                with patch.object(builder, 'container', return_value=container) as prepared:
                    result = await getattr(builder, function)(
                        'linux/amd64', inputs, '{}', source,
                    )
                self.assertEqual(result, 'passed')
                prepared.assert_called_once_with(inputs, '{}', 'linux/amd64', native=native)
                container.with_exec.assert_called_once_with(
                    ['pnpm', 'nx', 'run', '@zitadel/api:test-unit'],
                )

    async def test_image_check(self):
        builder = ZitadelBuild()
        built = Mock()
        built.platform = AsyncMock(return_value='linux/amd64')
        built.file.return_value.size = AsyncMock(return_value=1)
        for layers, verified in ((1, True), (3, False)):
            with self.subTest(layers=layers), patch.object(builder, 'build_image') as build:
                build.return_value.file.return_value.export = AsyncMock(return_value='/tmp/x.tar')
                with patch('zitadel_build.main.dag.container') as container, \
                        patch('zitadel_build.main.image.layer_count', return_value=layers):
                    container.return_value.import_.return_value = built
                    built.file.reset_mock()
                    if not verified:
                        with self.assertRaisesRegex(ValueError, 'single layer'):
                            await builder.test_image('linux/amd64', Mock(), '{}', Mock())
                        continue
                    result = await builder.test_image('linux/amd64', Mock(), '{}', Mock())
                self.assertTrue(json.loads(result)['image_build_verified'])
                self.assertEqual(built.file.call_count, 5)


class PublicationTests(unittest.IsolatedAsyncioTestCase):
    async def publication(self, reference):
        container = Mock()
        container.import_.return_value = container
        container.platform = AsyncMock(return_value='linux/amd64')
        container.with_label.return_value = container
        container.with_registry_auth.return_value = container
        container.publish = AsyncMock(return_value=reference)
        artifacts = Mock()
        credential = Mock()
        with patch.object(image.dag, 'container', return_value=container):
            result = await image.publish(
                'linux/amd64', artifacts, EXECUTION, credential, VERSIONS, VARIABLES,
            )
        artifacts.file.assert_called_once_with(image.ARCHIVE)
        container.with_registry_auth.assert_called_once_with(
            REGISTRY.split('/')[0], 'oauth2accesstoken', credential,
        )
        container.publish.assert_awaited_once_with(REGISTRY + ':' + COMMIT + '-amd64-' + BUILD)
        container.with_exec.assert_not_called()
        return json.loads(result)

    async def test_retained_archive(self):
        reference = REGISTRY + '@sha256:' + 'c' * 64
        result = await self.publication(reference)
        self.assertEqual(result['image'], reference)
        self.assertEqual(result['source_commit'], COMMIT)

    async def test_archive_platform(self):
        container = Mock()
        container.import_.return_value = container
        container.platform = AsyncMock(return_value='linux/arm64')
        with patch.object(image.dag, 'container', return_value=container):
            with self.assertRaises(ValueError) as refused:
                await image.publish(
                    'linux/amd64', Mock(), EXECUTION, Mock(), VERSIONS, VARIABLES,
                )
        self.assertEqual(str(refused.exception), 'Retained Zitadel image must use linux/amd64')
        container.with_registry_auth.assert_not_called()
        container.publish.assert_not_called()

    async def test_registry_response(self):
        with self.assertRaisesRegex(ValueError, 'immutable'):
            await self.publication(REGISTRY + ':latest')


if __name__ == '__main__':
    unittest.main()
