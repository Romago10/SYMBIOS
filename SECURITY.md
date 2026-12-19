# Security and privacy

SYMBIOS is pre-alpha research software, not production or clinical software. The default demonstration is synthetic and offline.

- Keep all participant input, credentials, conversations, databases and generated bundles private. Do not include them in public issue reports or pull requests. Review output paths and file permissions; local storage is not encryption.
- Treat model responses and candidate code as untrusted. Do not change the bounded coaching vocabulary or isolated scorer to execute arbitrary model-generated tools, shell commands, or SQL against the interaction history.
- For optional inference, use a trusted loopback-only daemon, a locally installed license-reviewed model and explicitly disabled cloud features. No model download or paid service should run automatically.
- The append-only store and hashes are integrity checks, not protection against the machine/file owner. Keep original evidence files read-only for analysis or work on copies.

## Report a concern

If GitHub private vulnerability reporting is available in this repository, prefer it. Otherwise, open a public issue containing only a sanitized high-level description and ask a maintainer to arrange a private reporting channel. Never post exploit payloads with secrets, private participant data, or sensitive logs. A synthetic minimal reproduction and affected commit are useful.

Human data retention is not authorized by this policy. A separately approved protocol, explicit consent and a retention/deletion plan are required before any participant collection.
