"""El vigilante real con esperas más cortas, para que cada escenario tarde menos de un minuto."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "vigilante"))

import vigilante  # noqa: E402

T = vigilante.Tiempos
T.latido, T.espera, T.lectura_fresca, T.gracia, T.avance = 1.5, 0.5, 2, 10, 5
sys.exit(vigilante.principal())
