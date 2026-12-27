import sys

import uvicorn

from .config import ConfiguracionInvalida
from .main import crear_app

try:
    aplicacion = crear_app()
except ConfiguracionInvalida as e:
    sys.exit(f"No puedo arrancar: {e}")
uvicorn.run(aplicacion, host="0.0.0.0", port=8000, workers=1, access_log=False, server_header=False,
            proxy_headers=False, timeout_graceful_shutdown=10)
