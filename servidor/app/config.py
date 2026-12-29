"""Configuración leída del entorno. Nada de rutas, dominios ni nombres propios en el código."""
import ipaddress
import os
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo


class ConfiguracionInvalida(RuntimeError):
    pass


@dataclass(frozen=True)
class Config:
    ruta_datos: str
    token_vigilante: str
    token_admin: str
    clave_hash: str
    zona_horaria: str = "America/Mexico_City"
    hosts: tuple = ("127.0.0.1", "localhost")
    cookie_segura: bool = False
    ruta_panel: str = "/srv/panel"
    latido_max: int = 40
    sesion_dias: int = 7
    codigo_minutos: int = 5
    contacto_avisos: str = "https://example.com/tlacuache"
    token_integrador: str = ""      # vacío: nada sale hacia GitHub
    extras: dict = field(default_factory=dict)

    def __post_init__(self):
        for nombre in ("token_vigilante", "token_admin"):
            if len(getattr(self, nombre)) < 32:
                raise ConfiguracionInvalida(
                    f"{nombre.upper()} falta o tiene menos de 32 caracteres. "
                    "Genera los valores con: python -m app.preparar")
        if self.token_integrador and len(self.token_integrador) < 32:
            raise ConfiguracionInvalida("TOKEN_INTEGRADOR tiene menos de 32 caracteres. Déjalo vacío si no usas el integrador.")
        tokens = [t for t in (self.token_vigilante, self.token_admin, self.token_integrador) if t]
        if len(set(tokens)) != len(tokens):
            raise ConfiguracionInvalida("TOKEN_VIGILANTE, TOKEN_ADMIN y TOKEN_INTEGRADOR deben ser distintos.")
        if not self.contacto_avisos.startswith(("https://", "mailto:")):
            raise ConfiguracionInvalida("CONTACTO_AVISOS debe empezar con https:// o mailto:")
        if not self.clave_hash.startswith("scrypt:"):
            raise ConfiguracionInvalida(
                "PANEL_CLAVE_HASH falta o no es válido. Genera el valor con: python -m app.preparar")
        try:
            ZoneInfo(self.zona_horaria)
        except Exception as e:
            raise ConfiguracionInvalida(f"ZONA_HORARIA no existe: {self.zona_horaria}") from e


def _ip_privada(ip):
    """El panel nunca se publica en todas las interfaces ni en una IP de internet."""
    try:
        d = ipaddress.ip_address(ip.strip("[]"))
    except ValueError:
        raise ConfiguracionInvalida(f"IP_PUBLICA no es una IP: {ip}") from None
    if d.is_unspecified or d.is_global:
        raise ConfiguracionInvalida(f"IP_PUBLICA={ip} deja el panel abierto a internet. Usa la IP de tu VPN o 127.0.0.1.")
    return ip.lower()


def desde_entorno() -> Config:
    e = os.environ
    hosts = {"127.0.0.1", "localhost"}
    hosts.update(h.strip().lower() for h in e.get("HOSTS_PERMITIDOS", "").split(",") if h.strip())
    ip = e.get("IP_PUBLICA", "").strip()
    if ip:
        hosts.add(_ip_privada(ip))
    return Config(
        ruta_datos=e.get("RUTA_DATOS") or "/datos",
        token_vigilante=e.get("TOKEN_VIGILANTE", ""),
        token_admin=e.get("TOKEN_ADMIN", ""),
        token_integrador=e.get("TOKEN_INTEGRADOR", ""),
        clave_hash=e.get("PANEL_CLAVE_HASH", ""),
        zona_horaria=e.get("ZONA_HORARIA") or "America/Mexico_City",
        hosts=tuple(sorted(hosts)),
        contacto_avisos=e.get("CONTACTO_AVISOS") or Config.contacto_avisos,
        cookie_segura=e.get("COOKIE_SEGURA", "").lower() in ("1", "true", "si", "sí"),
    )
