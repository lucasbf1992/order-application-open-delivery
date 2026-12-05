"""Chaves e assinaturas: HMAC do webhook e chave dos tokens, derivada da credencial."""

import hashlib
import hmac
import json
import secrets


def sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def same(received: str, expected: str) -> bool:
    return secrets.compare_digest(received.encode(), expected.encode())


def new_salt() -> bytes:
    return secrets.token_bytes(16)


def derive_key(client_id: str, client_secret: str, salt: bytes) -> bytes:
    # scrypt com sal: do que fica no banco não se lê a credencial.
    credential = json.dumps([client_id, client_secret]).encode()
    return hashlib.scrypt(credential, salt=salt, n=2**14, r=8, p=1)


def hash_token(token: str, key: bytes) -> str:
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()
