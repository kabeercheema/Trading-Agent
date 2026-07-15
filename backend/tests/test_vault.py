import json

import pytest

from app.vault import TokenVault, VaultError


def test_vault_encrypts_rotates_and_relocks(tmp_path):
    path = tmp_path / "vault.json"
    vault = TokenVault(path)
    vault.create("correct horse battery staple")
    vault.replace_refresh_token("secret-refresh-token-value-123")

    serialized = path.read_text(encoding="utf-8")
    assert "secret-refresh-token-value-123" not in serialized
    assert json.loads(serialized)["cipher"] == "aes-256-gcm"

    vault.lock()
    with pytest.raises(VaultError):
        vault.get_refresh_token()

    vault.unlock("correct horse battery staple")
    assert vault.get_refresh_token() == "secret-refresh-token-value-123"


def test_vault_rejects_wrong_passphrase(tmp_path):
    vault = TokenVault(tmp_path / "vault.json")
    vault.create("correct horse battery staple")
    vault.lock()
    with pytest.raises(VaultError, match="Unable to unlock"):
        vault.unlock("incorrect passphrase value")
