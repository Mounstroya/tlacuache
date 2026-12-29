"""Pide la contraseña del panel e imprime las líneas secretas para .env. No guarda nada."""
import getpass
import secrets
import sys

from .seguridad import crear_hash


def main():
    if sys.stdin.isatty():
        clave = getpass.getpass("Contraseña del panel (mínimo 12 caracteres): ")
        if clave != getpass.getpass("Repítela: "):
            sys.exit("Las contraseñas no coinciden.")
    else:
        clave = sys.stdin.readline().rstrip("\n")
    if len(clave) < 12:
        sys.exit("La contraseña debe tener al menos 12 caracteres.")
    print(f"PANEL_CLAVE_HASH={crear_hash(clave)}")
    print(f"TOKEN_VIGILANTE={secrets.token_urlsafe(36)}")
    print(f"TOKEN_ADMIN={secrets.token_urlsafe(36)}")
    print(f"TOKEN_INTEGRADOR={secrets.token_urlsafe(36)}")


if __name__ == "__main__":
    main()
