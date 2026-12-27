"""Corre DENTRO del sandbox, que no tiene red: une dos puertos locales con los sockets del vigilante.

  python3 -I -S puente.py CARPETA PUERTO_SALIDA PUERTO_SERVIDOR -- orden...
"""
import os
import socket
import sys
import threading


def unir(a, b):
    """Copia en ambos sentidos. Cuando un lado termina se cierran los dos."""
    def copiar(de, hacia):
        try:
            while True:
                d = de.recv(65536)
                if not d:
                    break
                hacia.sendall(d)
        except OSError:
            pass
        for s in (de, hacia):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
    otro = threading.Thread(target=copiar, args=(b, a), daemon=True)
    otro.start()
    copiar(a, b)
    otro.join()
    a.close()
    b.close()


def atender(escucha, ruta):
    while True:
        c, _ = escucha.accept()
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.connect(ruta)
        except OSError:
            c.close()
            s.close()
            continue
        threading.Thread(target=unir, args=(c, s), daemon=True).start()


def principal():
    carpeta, corte = sys.argv[1], sys.argv.index("--")
    escuchas = []
    for puerto, nombre in zip(sys.argv[2:corte], ("salida", "servidor")):
        e = socket.socket()
        e.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        e.bind(("127.0.0.1", int(puerto)))
        e.listen(64)
        escuchas.append((e, os.path.join(carpeta, nombre)))
    # El puente queda aparte; este proceso pasa a ser claude y recibe las señales directamente.
    if os.fork() == 0:
        if os.fork():
            os._exit(0)
        nulo = os.open(os.devnull, os.O_RDWR)
        for n in (0, 1, 2):
            os.dup2(nulo, n)
        for e in escuchas[1:]:
            threading.Thread(target=atender, args=e, daemon=True).start()
        atender(*escuchas[0])
    os.wait()
    orden = sys.argv[corte + 1:]
    os.execv(orden[0], orden)


if __name__ == "__main__":
    principal()
