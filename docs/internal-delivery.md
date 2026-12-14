# Internal research delivery

The first operating target is internal research use. The owner selected this
scope on 2026-12-14. This does not authorize a public plaintext binary release
or change any project or dependency license. Existing historical qualification
receipts retain their original scope and release flags.

## Preserve the actual tested package

The Linux and Windows candidate workflows can retain the complete package
without publishing its plaintext bytes. The final sealing step runs only after
all of that platform's package, native execution and raw evidence checks have
succeeded. It verifies the actual ZIP against the smoke receipt and source-lock
receipt before encrypting it. The binary ZIP is preserved byte-for-byte; no
repacking, patched executable, substituted DLL or receipt-only reconstruction
is accepted as the tested package.

Sealing is enabled on `internal-delivery/*` pull-request branches or by an
explicit `internal_delivery` workflow-dispatch input. Other pull requests keep
the ordinary qualification workflow. The committed `internal-recipient.pem`
contains only a public X.509 recipient certificate. The private key is created
and retained outside every Git checkout and never supplied to Actions.

The encrypted artifact contains exactly these files:

| File | Purpose |
| --- | --- |
| `candidate.cms` | The original ZIP protected by OpenSSL CMS authenticated encryption |
| `recipient.pem` | Public certificate identifying the intended decryption key |
| `envelope.json` | Package/ciphertext identities, source revisions and original qualification receipt bindings |

OpenSSL CMS uses AES-256-GCM and RSA-OAEP with SHA-256 for both OAEP and MGF1.
This is a standard CMS envelope, not a custom cryptographic primitive. Windows
uses the CI-only UCRT64 OpenSSL executable; it is not added to the application
payload. This recipient certificate is not a code-signing certificate.

The envelope does not authenticate a software publisher. Before unsealing, an
operator must identify the intended repository, source commit, successful run
and artifact ID, then verify the downloaded artifact's complete digest and
size against GitHub's recorded metadata. An arbitrary encrypted file and its
self-consistent JSON are not a release approval.

## Retrieve into private storage

Use the committed source version of the tool and the private recipient key:

```sh
python3 -B tools/release/internal_delivery.py \
  --unseal downloaded-sealed-directory \
  --private-key /private/location/recipient-key.pem \
  --envelope-sha256 EXPECTED_DIGEST_FROM_VERIFIED_CI_HANDOFF \
  --output /private/location/EONCardio-internal-candidate.zip
```

Use the actual trusted envelope digest and a new output path. Decryption writes to a temporary private file, requires
successful CMS authentication, and checks the original package size and
SHA-256 before making the output available. Wrong keys, changed ciphertext,
receipt mismatches and existing destinations are refused. A failure must not
leave a partial plaintext candidate at the destination.

Retain the complete plaintext ZIP privately together with its original smoke,
source and raw-evidence receipts, the CI/artifact identities and the operating
guide. Recheck the ZIP after transfer. Store a recovery copy separately; do not
depend on Actions' 90-day retention. The private key may be retained separately
for recovery of the encrypted artifact or rotated for a future delivery. It
must not be copied into the repository, public attachments or application ZIP.

## Acceptance scope

Internal delivery makes an already-tested package recoverable. It adds no
numerical qualification by itself. The supported runtime, browser workflows,
model scope, cancellation/failure semantics and any outstanding acceptance
items remain those recorded for that exact candidate. A later source commit
or regenerated package needs its own identity and affected qualification.

Linux qualification includes the same ZIP on the build host and in the
Ubuntu 24.04 runtime-only container. Windows qualification uses the hosted
Windows 2022 x64 environment with a relocated complete package and no
development tools in its runtime PATH. Neither record is an observation of
an untested physical workstation. Initial operation on another target host
must preserve that host's actual package and runtime identity.

The public binary redistribution decision, code signing and distribution
obligations are separate from this owner-authorized internal research use.
They remain required before public plaintext binary publication.

Protocol reference: [OpenSSL CMS command documentation](https://docs.openssl.org/3.5/man1/openssl-cms/).
