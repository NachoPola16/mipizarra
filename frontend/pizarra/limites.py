"""Fixed-window counters shared by Django workers on the same SQLite database."""
import time

from django.db import connection, transaction
from django.utils.crypto import salted_hmac


def consumir(cupos, segundos):
    """Atomically reserve all counters, or none when one has hit its limit."""
    ahora = int(time.time())
    with transaction.atomic(), connection.cursor() as cursor:
        # Acquire the SQLite write lock before reading any counters.
        cursor.execute("DELETE FROM pizarra_contadores WHERE vence <= %s", [ahora])
        claves = [(salted_hmac("cuotas", k, algorithm="sha256").hexdigest(), n) for k, n in cupos.items()]
        for clave, limite in claves:
            cursor.execute("SELECT usados FROM pizarra_contadores WHERE clave = %s", [clave])
            fila = cursor.fetchone()
            if fila and fila[0] >= limite:
                return False
        for clave, _ in claves:
            cursor.execute(
                "INSERT INTO pizarra_contadores VALUES (%s, 1, %s) "
                "ON CONFLICT(clave) DO UPDATE SET usados = usados + 1", [clave, ahora + segundos])
    return True


def liberar(claves):
    with connection.cursor() as cursor:
        for clave in claves:
            cursor.execute("DELETE FROM pizarra_contadores WHERE clave = %s",
                           [salted_hmac("cuotas", clave, algorithm="sha256").hexdigest()])
