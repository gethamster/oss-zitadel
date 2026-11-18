"""Package and publish the retained API image using the managed publication contract."""
import json
import re

import dagger
from dagger import dag

ARCHIVE = 'zitadel.oci.tar'
SOURCE = 'https://github.com/gethamster/oss-zitadel'


def package(built, platform, commit):
    binary = '.artifacts/bin/' + platform + '/zitadel.local'
    context = dag.directory()
    for path in ('apps/api/Dockerfile', 'apps/api/entrypoint.sh', binary):
        context = context.with_file(path, built.file('/source/' + path))

    arguments = {'TARGETPLATFORM': platform, 'BINARY': 'zitadel.local'}
    image = context.docker_build(
        dockerfile='apps/api/Dockerfile', platform=dagger.Platform(platform),
        build_args=[dagger.BuildArg(name=key, value=value) for key, value in arguments.items()],
    )
    return (image.with_file('/app/share/LICENSE', built.file('/source/LICENSE'))
            .with_file('/app/share/SYSTEM-PROVIDER.md', built.file('/source/SYSTEM-PROVIDER.md'))
            .with_label('org.opencontainers.image.source', SOURCE)
            .with_label('org.opencontainers.image.revision', commit)
            .with_label('org.opencontainers.image.version', commit)
            .with_label('org.opencontainers.image.licenses', 'AGPL-3.0-only'))


def publication_inputs(platform, execution, secret_versions, variables):
    identity = json.loads(execution)
    versions = json.loads(secret_versions)
    values = json.loads(variables)
    destination = values.get('REGISTRY_IMAGE', '')
    registry = r'[a-z0-9-]+-docker\.pkg\.dev/[a-z][a-z0-9-]+/[a-z0-9._-]+/zitadel'
    if (platform != 'linux/amd64' or set(values) != {'REGISTRY_IMAGE'}
            or set(versions) != {'REGISTRY_TOKEN'} or not re.fullmatch(registry, destination)):
        raise ValueError('Invalid Zitadel image publication binding')

    commit = identity['source']['commit_sha']
    build_id = identity.get('build_id', '')
    if not re.fullmatch(r'[a-f0-9]{64}', build_id):
        raise ValueError('Publication requires the complete managed build identity')
    if (not re.fullmatch(r'[a-f0-9]{40}', commit)
            or not any(row['name'] == ARCHIVE for row in identity['artifacts'])):
        raise ValueError('Publication requires the retained Zitadel image')
    tag = destination + ':' + commit + '-amd64-' + build_id
    return commit, destination, tag


async def publish(platform, artifacts, execution, registry_token, secret_versions, variables):
    commit, destination, tag = publication_inputs(platform, execution, secret_versions, variables)
    image = dag.container(platform=dagger.Platform(platform)).import_(artifacts.file(ARCHIVE))
    if await image.platform() != dagger.Platform(platform):
        raise ValueError('Retained Zitadel image must use linux/amd64')
    image = image.with_label('org.opencontainers.image.revision', commit)
    image = image.with_registry_auth(
        destination.split('/', 1)[0], 'oauth2accesstoken', registry_token,
    )

    reference = await image.publish(tag)
    expected = re.escape(destination) + r'(?::[a-z0-9-]+)?@sha256:[a-f0-9]{64}'
    if not re.fullmatch(expected, reference):
        raise ValueError('Registry did not return an immutable Zitadel image digest')
    return json.dumps({
        'source_commit': commit, 'component': 'zitadel', 'platform': platform,
        'image': destination + '@' + reference.rsplit('@', 1)[1],
    }, sort_keys=True)
