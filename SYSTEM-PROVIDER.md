# System identity provider

This repository preserves Zitadel v4.20.0 at upstream commit
`8afa5dd37a8e723efb9eace8d09fd5c1cccef694` and its AGPL-3.0 license.
The System patch adds EdDSA to the API access-token verifier's accepted signing
algorithms. Zitadel already supports issuing these tokens. The `4.20.0-system.2`
provider also accepts a Session v2 passkey challenge before an account has been
selected. Its server-issued challenge lets a discoverable passkey identify and
authenticate its owner in one ceremony. The account is bound only after the
credential signature and required user verification pass; existing account-bound
challenges retain their original behavior. No database migration is needed.

The missing-translation warning retains the message ID and error type, but omits
notification arguments and error text. Those can contain one-time credentials,
including password-reset, verification, invitation and sign-in codes.

Issuer, expiry,
signature verification and API authorization remain enforced.

Corresponding source, including the patch and regression test, is available at
https://github.com/gethamster/oss-zitadel. Release artifacts identify their source
commit. Native System packages additionally apply the documented loopback-only
listener change in System's `apps/studio/deploy/identity/build-native.py`; that
source and build receipt accompany the native distribution.

Run the focused verifier check with:

```sh
pnpm install --frozen-lockfile
pnpm nx run @zitadel/api:test-unit --skipNxCache --command='go test -race ./internal/authz/repository/eventsourcing/eventstore -count=1 -v'
```

Use the upstream `@zitadel/api` Nx generation, console and packaging targets for
complete release artifacts. No database migration or principal replacement is
part of this patch.
