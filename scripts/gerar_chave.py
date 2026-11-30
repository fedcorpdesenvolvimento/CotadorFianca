"""Gera valores para SECRET_KEY e FERNET_KEY. Uso: python scripts/gerar_chave.py"""

import secrets

from cryptography.fernet import Fernet

print("SECRET_KEY=" + secrets.token_urlsafe(48))
print("FERNET_KEY=" + Fernet.generate_key().decode())
