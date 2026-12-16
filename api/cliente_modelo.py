"""Translate transport and response failures without exposing prompts or upstream details."""
import requests


class FalloModelo(Exception):
    def __init__(self, estado=503):
        self.estado = estado
        super().__init__("El modelo no está disponible." if estado == 503 else "Respuesta del modelo no válida.")


def pedir_texto(url, *, json, timeout, permitir_vacio=False):
    try:
        respuesta = requests.post(url, json=json, timeout=timeout)
        respuesta.raise_for_status()
    except requests.RequestException as exc:
        raise FalloModelo() from exc
    try:
        datos = respuesta.json()
        texto = datos["message"]["content"] if "messages" in json else datos["response"]
        if not isinstance(texto, str) or (not permitir_vacio and not texto.strip()):
            raise ValueError("Empty model output")
        return texto, datos.get("done_reason")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise FalloModelo(502) from exc
