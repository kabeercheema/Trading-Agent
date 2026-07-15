# Security policy

## Secret handling

- Northstar requests only Questrade market-data access. Account and order routes are absent from the application.
- Refresh tokens are encrypted with AES-256-GCM. The key is derived with Argon2id from a passphrase that is never persisted.
- Access tokens, decrypted refresh tokens, and the vault key exist only in backend memory.
- A newly rotated refresh token is encrypted through an atomic file replacement before it becomes active in application state.
- Token endpoints accept JSON over the loopback origin. Secrets never appear in URLs, frontend storage, logs, database records, or API responses.
- Questrade-provided API server URLs are accepted only when they use HTTPS and a `*.questrade.com` hostname.

## Local attack surface

- Docker publishes only `127.0.0.1:8787`; PostgreSQL has no host port.
- Mutating HTTP requests and WebSocket upgrades enforce known local browser origins.
- The application container runs as a non-root user with a read-only root filesystem and a writable vault volume only.
- External analytics and telemetry are not included.

The passphrase vault protects a token at rest, but cannot protect an unlocked session from malware or an already-compromised operating-system account. Users should maintain disk encryption, operating-system updates, and a locked screen.

## Reporting

For a private beta, report vulnerabilities directly to the maintainer. Never include a real Questrade token, decrypted vault, database dump, or full application log in a report. Revoke a possibly exposed token immediately in Questrade API Centre.
