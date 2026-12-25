# Replace the signing key

Do this when someone who knew the private key leaves, or when it may have leaked. Background:
[POLICY_SIGNING.md](../POLICY_SIGNING.md).

The proxy knows one public key, so signature and key must change together. In between, it denies
every call.

1. Create a key pair with the command in POLICY_SIGNING.md. Put the private key into your secret
   store and into the GitHub secret `POLICY_SIGNING_KEY`.
2. Sign the policies that are deployed now:
   ```bash
   SIGN_PRIVATE_KEY=... python scripts/sign_policy.py --signer "$(whoami)"
   ```
3. Deploy `artifacts/policy/signature.json` and the new `SIGN_PUBLIC_KEY` in one step, and restart.
4. Send one harmless call. `ERROR:policy_signature_invalid` in the answer means that key, signature
   and policy files do not belong together.
5. Delete the old private key. If it leaked, also check that the deployed policies are the ones in
   git: the old key could have signed others.

To go back, deploy the old signature file and the old public key together.
