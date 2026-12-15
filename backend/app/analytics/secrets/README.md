Keys live here and nowhere else. Never commit them, never put them in a web folder that is served, never print them.

- google-sa.json   Google service account key (Google Cloud console > IAM > Service accounts > Keys > JSON)
- encryption.key   made by: uv run python -m app.cli new-encryption-key   (keep a backup)
- link-secret      made by: uv run python -m app.cli new-link-secret      (the host app needs the same value)
