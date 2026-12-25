# Policy release

Pushing a signed tag `policy-vX.Y.Z` tests the files in `policies/`, signs them and publishes a GitHub
release with their hash, signature and test results. It does not deploy anything.

```bash
pytest tests/policy
git tag -s policy-v1.2.3 -m "Policy 1.2.3"
git push origin policy-v1.2.3
```

It stops when the tag has no signature or the wrong format, a policy has a syntax error, a test
fails, or the repository secret `POLICY_SIGNING_KEY` is missing.

It accepts a tag signed by **any** key: no list of trusted keys is configured. Restrict who may push
tags in the repository settings.

To use a release, deploy its policy files together with `signature.json`; see
[docs/POLICY_SIGNING.md](../../docs/POLICY_SIGNING.md). Note that the proxy itself decides with
`proxy/dsl.py` and with what your OPA server has loaded.

To go back, deploy the files of an earlier tag. Do not move or delete tags.
