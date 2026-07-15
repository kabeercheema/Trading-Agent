from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class VaultError(Exception):
    pass


class TokenVault:
    version = 1

    def __init__(self, path: Path):
        self.path = path
        self._key: bytes | None = None
        self._refresh_token: str | None = None

    @property
    def exists(self) -> bool:
        return self.path.exists()

    @property
    def unlocked(self) -> bool:
        return self._key is not None

    @property
    def has_token(self) -> bool:
        return bool(self._refresh_token)

    def status(self) -> dict[str, bool]:
        return {"exists": self.exists, "unlocked": self.unlocked, "has_token": self.has_token}

    def create(self, passphrase: str) -> None:
        if len(passphrase) < 12:
            raise VaultError("Passphrase must contain at least 12 characters")
        if self.exists:
            raise VaultError("Vault already exists")
        salt = os.urandom(16)
        self._key = self._derive_key(passphrase, salt)
        self._refresh_token = ""
        self._write(salt, self._key, "")

    def unlock(self, passphrase: str) -> None:
        if not self.exists:
            raise VaultError("Vault does not exist")
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            salt = base64.b64decode(payload["salt"])
            key = self._derive_key(passphrase, salt)
            nonce = base64.b64decode(payload["nonce"])
            ciphertext = base64.b64decode(payload["ciphertext"])
            plaintext = AESGCM(key).decrypt(nonce, ciphertext, b"northstar-vault-v1")
            secret = json.loads(plaintext.decode("utf-8"))
        except Exception as exc:
            raise VaultError("Unable to unlock vault") from exc
        self._key = key
        self._refresh_token = secret.get("refresh_token", "")

    def lock(self) -> None:
        self._key = None
        self._refresh_token = None

    def get_refresh_token(self) -> str:
        if not self.unlocked:
            raise VaultError("Vault is locked")
        if not self._refresh_token:
            raise VaultError("No Questrade token is stored")
        return self._refresh_token

    def replace_refresh_token(self, refresh_token: str) -> None:
        token = refresh_token.strip()
        if len(token) < 16:
            raise VaultError("Refresh token is invalid")
        if not self._key or not self.exists:
            raise VaultError("Vault is locked")
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        salt = base64.b64decode(payload["salt"])
        self._write(salt, self._key, token)
        self._refresh_token = token

    @staticmethod
    def _derive_key(passphrase: str, salt: bytes) -> bytes:
        return hash_secret_raw(
            passphrase.encode("utf-8"),
            salt,
            time_cost=3,
            memory_cost=65536,
            parallelism=2,
            hash_len=32,
            type=Type.ID,
        )

    def _write(self, salt: bytes, key: bytes, refresh_token: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        nonce = os.urandom(12)
        plaintext = json.dumps({"refresh_token": refresh_token}).encode("utf-8")
        ciphertext = AESGCM(key).encrypt(nonce, plaintext, b"northstar-vault-v1")
        payload = {
            "version": self.version,
            "kdf": "argon2id",
            "cipher": "aes-256-gcm",
            "salt": base64.b64encode(salt).decode("ascii"),
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        }
        with NamedTemporaryFile(
            "w", encoding="utf-8", dir=self.path.parent, delete=False
        ) as temp:
            json.dump(payload, temp, indent=2)
            temp.flush()
            os.fsync(temp.fileno())
            temp_path = Path(temp.name)
        os.replace(temp_path, self.path)
