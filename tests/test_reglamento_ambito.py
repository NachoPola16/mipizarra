# tests/test_reglamento_ambito.py
"""Reglamento por ámbito: general o comunidad autónoma (que usa también el general)."""
import pytest
from pydantic import ValidationError

import contexto
import reglamento
from main import ReglamentoRequest
from rag_engine import (
    AMBITO_GENERAL, listar_ambitos, nombre_ambito, normalizar_ambito, responder_duda_reglamento,
)


def test_rebound_uses_the_indexed_paragraph_only_for_general_rules(monkeypatch, carpeta_ambitos):
    from pathlib import Path
    import reglamento
    md = Path(__file__).resolve().parents[1] / "data/reglamento/general/reglamento_fiba_normas_clave.md"
    text = md.read_text(encoding="utf-8")
    question = "El tiro toca el aro y hay rebote ofensivo. ¿Cuántos segundos quedan?"
    parts = ["--- REGLAMENTO GENERAL ---\n" + text]
    monkeypatch.setattr(reglamento, "recuperar_contexto_reglamento", lambda *args: parts)
    monkeypatch.setattr(reglamento, "_chat_reglamento", lambda *args: "model")
    result = reglamento.responder_duda_reglamento(question)
    assert result in text and "14 segundos" in result and "24 segundos" in result
    assert reglamento.responder_duda_reglamento(question, "aragon").endswith("model")
    assert reglamento.responder_duda_reglamento(question.replace("toca", "no toca")) == "model"
    parts[:] = ["--- MATERIAL PROPIO ---\n" + text]
    assert reglamento.responder_duda_reglamento(question).startswith("No encuentro")


@pytest.fixture
def carpeta_ambitos(tmp_path, monkeypatch):
    """data/reglamento de prueba: general, aragon, una carpeta vacía y otra con nombre no válido."""
    for nombre, con_md in [("general", True), ("aragon", True), ("vacia", False), ("Mal Nombre", True)]:
        d = tmp_path / nombre
        d.mkdir()
        if con_md:
            (d / "norma.md").write_text("# norma\n", encoding="utf-8")
    (tmp_path / "suelto.md").write_text("# suelto\n", encoding="utf-8")
    monkeypatch.setattr(contexto, "REGLAMENTO_DIR", str(tmp_path))
    return tmp_path


# ── listar_ambitos / normalizar_ambito ──────────────────────────────

def test_listar_ambitos_general_primero_y_solo_carpetas_validas(carpeta_ambitos):
    assert [a["id"] for a in listar_ambitos()] == ["general", "aragon"]


def test_listar_ambitos_sin_carpeta_devuelve_general(tmp_path, monkeypatch):
    monkeypatch.setattr(contexto, "REGLAMENTO_DIR", str(tmp_path / "no_existe"))
    assert [a["id"] for a in listar_ambitos()] == ["general"]


def test_listar_ambitos_del_repositorio():
    ids = [a["id"] for a in listar_ambitos()]
    assert ids[0] == "general"
    assert "aragon" in ids


def test_nombres_legibles():
    assert nombre_ambito("aragon") == "Aragón"
    assert nombre_ambito("castilla_y_leon") == "Castilla Y Leon"      # sin nombre propio: se deriva del id


@pytest.mark.parametrize("valor,esperado", [
    (None, "general"), ("", "general"), ("general", "general"),
    ("aragon", "aragon"), ("ARAGON", "aragon"), ("  aragon ", "aragon"),
    ("inexistente", "general"), ("vacia", "general"), ("../etc", "general"), ("aragon/../x", "general"),
])
def test_normalizar_ambito(carpeta_ambitos, valor, esperado):
    assert normalizar_ambito(valor) == esperado


# ── Validación de la petición ───────────────────────────────────────

def test_peticion_por_defecto_es_general():
    assert ReglamentoRequest(pregunta="¿Qué es una falta técnica?").ambito == "general"


def test_peticion_acepta_comunidad():
    assert ReglamentoRequest(pregunta="¿Cuántos tiempos muertos?", ambito="aragon").ambito == "aragon"


@pytest.mark.parametrize("malo", ["Aragón", "../x", "a", "x" * 31, "con espacio", "1aragon", "aragon;drop"])
def test_peticion_rechaza_ambito_mal_formado(malo):
    with pytest.raises(ValidationError):
        ReglamentoRequest(pregunta="¿Cuántos tiempos muertos?", ambito=malo)


# ── Recuperación y prompt según el ámbito ───────────────────────────

class _Resp:
    def raise_for_status(self):
        pass

    def json(self):
        return {"message": {"content": "respuesta de prueba"}}


@pytest.fixture
def espia(carpeta_ambitos, monkeypatch):
    """Registra las consultas a ChromaDB y el mensaje enviado al modelo."""
    reg = {"consultas": [], "mensaje": None}

    def consulta(nombre, texto, n_resultados=4, where=None):
        reg["consultas"].append((nombre, where))
        ambito = (where or {}).get("ambito", "sin_filtro")
        return f"texto de {nombre} [{ambito}]"

    def post(url, json=None, timeout=None):
        reg["mensaje"] = json["messages"][1]["content"]
        return _Resp()

    monkeypatch.setattr(reglamento, "consultar_coleccion", consulta)
    monkeypatch.setattr(reglamento.requests, "post", post)
    return reg


def test_general_no_consulta_comunidades(espia):
    assert responder_duda_reglamento("¿Qué es el paso cero?") == "respuesta de prueba"
    filtros = [w["ambito"] for _, w in espia["consultas"] if w]
    assert filtros and set(filtros) == {AMBITO_GENERAL}
    assert "ÁMBITO DE LA CONSULTA: general" in espia["mensaje"]
    assert "NORMATIVA DE" not in espia["mensaje"]


def test_comunidad_consulta_su_normativa_y_la_general(espia):
    responder_duda_reglamento("¿Cuántos jugadores juegan dos periodos?", "aragon")
    consultas = espia["consultas"]
    assert ("reglamento_md", {"ambito": "aragon"}) in consultas
    assert all(nombre != "reglamento" for nombre, _ in consultas)
    assert ("reglamento_md", {"ambito": "general"}) in consultas
    msg = espia["mensaje"]
    assert "ÁMBITO DE LA CONSULTA: Aragón" in msg
    assert "NORMATIVA DE ARAGÓN" in msg and "REGLAMENTO GENERAL" in msg
    assert msg.index("NORMATIVA DE ARAGÓN") < msg.index("REGLAMENTO GENERAL")   # la específica va primero
    assert "prevalece sobre la general" in msg


def test_ambito_desconocido_cae_en_general(espia):
    responder_duda_reglamento("¿Qué es el paso cero?", "inexistente")
    assert all(w["ambito"] == AMBITO_GENERAL for _, w in espia["consultas"] if w)
    assert "ÁMBITO DE LA CONSULTA: general" in espia["mensaje"]


def test_sin_resultados_se_abstiene_sin_invocar_ollama(carpeta_ambitos, monkeypatch):
    mensajes = []
    monkeypatch.setattr(reglamento, "consultar_coleccion", lambda *a, **k: "")
    monkeypatch.setattr(reglamento.requests, "post",
                        lambda url, json=None, timeout=None: (mensajes.append(json["messages"][1]["content"]), _Resp())[1])
    respuesta = responder_duda_reglamento("¿Cuántos tiempos muertos?", "aragon")
    assert "No encuentro información" in respuesta
    assert mensajes == []


def test_sin_normativa_local_conserva_contexto_general(carpeta_ambitos, monkeypatch):
    def consulta(nombre, texto, n_resultados=4, where=None):
        return "reglamento general" if where == {"ambito": "general"} else ""

    monkeypatch.setattr(reglamento, "consultar_coleccion", consulta)
    monkeypatch.setattr(reglamento, "_chat_reglamento", lambda *a: "Respuesta general.")
    respuesta = responder_duda_reglamento("¿Qué es una falta?", "aragon")
    assert respuesta.startswith("No encuentro normativa vigente verificada de Aragón")
    assert respuesta.endswith("Respuesta general.")


@pytest.mark.parametrize("ambito", ["general", "aragon"])
@pytest.mark.parametrize("pregunta", ["Cuantos tiempos muertos hay en  un partido?", "¿Cuántos tiempos muertos por equipo?"])
def test_cupo_fiba_no_multiplica_por_cuarto(carpeta_ambitos, monkeypatch, ambito, pregunta):
    from pathlib import Path
    md = Path(__file__).resolve().parents[1] / "data/reglamento/general/reglamento_fiba_normas_clave.md"
    def buscar(nombre, texto, n_resultados, where):
        if where == {"ambito": "aragon"}:
            return ""
        assert {"seccion": "Estructura del partido (FIBA senior)"} in where["$and"]
        return md.read_text(encoding="utf-8").split("### Tiempos muertos")[1].split("###")[0]
    monkeypatch.setattr(reglamento, "consultar_coleccion", buscar)
    monkeypatch.setattr(reglamento, "_chat_reglamento", lambda *a: pytest.fail("No generation expected"))
    r = responder_duda_reglamento(pregunta, ambito)
    assert "5 tiempos muertos" in r and "2:00" in r and "prórroga" in r
    assert ("No encuentro normativa vigente verificada" in r) == (ambito == "aragon")
    assert "5 tiempos muertos" not in responder_duda_reglamento(pregunta + " en mini", ambito)


# ── Datos del repositorio ───────────────────────────────────────────

def test_los_md_de_cada_ambito_existen_y_no_estan_vacios():
    from conftest import DATA_DIR
    for ambito in ("general", "aragon"):
        ficheros = list((DATA_DIR / "reglamento" / ambito).glob("*.md"))
        assert ficheros, f"sin .md en data/reglamento/{ambito}"
        assert all(f.stat().st_size > 500 for f in ficheros)


# ── presupuesto de contexto por colección ──────────────────────────────

@pytest.fixture
def espia_larga(carpeta_ambitos, monkeypatch):
    """Cada colección devuelve mucho texto con una marca propia al final; registra n_resultados."""
    reg = {"n": {}, "mensaje": None}

    def consulta(nombre, texto, n_resultados=4, where=None):
        reg["n"][(nombre, (where or {}).get("ambito"))] = n_resultados
        return ("relleno " * 400) + f"MARCA_{nombre.upper()}"

    def post(url, json=None, timeout=None):
        reg["mensaje"] = json["messages"][1]["content"]
        return _Resp()

    monkeypatch.setattr(reglamento, "consultar_coleccion", consulta)
    monkeypatch.setattr(reglamento.requests, "post", post)
    return reg


def test_un_fragmento_largo_del_reglamento_no_deja_fuera_a_la_teoria(espia_larga):
    responder_duda_reglamento("¿Cuántas faltas elimina a un jugador?")
    msg = espia_larga["mensaje"]
    assert "REGLAMENTO GENERAL" in msg and "MATERIAL PROPIO" in msg
    assert msg.count("relleno") > 0
    assert "relleno" in msg.split("MATERIAL PROPIO")[1]          # el material propio también llega


def test_cada_coleccion_tiene_su_propio_recorte_en_el_mensaje(espia_larga):
    responder_duda_reglamento("¿Cuántas faltas elimina a un jugador?")
    msg = espia_larga["mensaje"]
    general = msg.split("--- REGLAMENTO GENERAL")[1].split("--- MATERIAL PROPIO")[0]
    assert "relleno" in general and 2400 < len(general) <= 3600 + 120


def test_se_piden_mas_fragmentos_del_reglamento_curado_que_del_resto(espia_larga):
    # el fragmento correcto puede quedar por debajo del tercero: el .md curado es la colección más fiable
    responder_duda_reglamento("¿Cuántas faltas elimina a un jugador?")
    n = espia_larga["n"]
    assert n[("reglamento_md", AMBITO_GENERAL)] >= 6
    assert ("reglamento", AMBITO_GENERAL) not in n


def test_la_peticion_de_reglamento_desactiva_el_razonamiento(carpeta_ambitos, monkeypatch):
    enviados = []
    monkeypatch.setattr(reglamento, "consultar_coleccion", lambda *a, **k: "evidencia")
    monkeypatch.setattr(reglamento.requests, "post",
                        lambda url, json=None, timeout=None: (enviados.append(json), _Resp())[1])
    responder_duda_reglamento("¿Qué es el paso cero?")
    assert enviados and enviados[0].get("think") is False


def test_el_reglamento_usa_su_propio_modelo(carpeta_ambitos, monkeypatch):
    # cada modo puede usar un modelo distinto: el de reglamento se elige aparte del de sesión
    enviados = []
    monkeypatch.setattr(reglamento, "consultar_coleccion", lambda *a, **k: "evidencia")
    monkeypatch.setattr(reglamento, "MODEL_REGLAMENTO", "modelo-de-reglamento")
    monkeypatch.setattr(reglamento.requests, "post",
                        lambda url, json=None, timeout=None: (enviados.append(json), _Resp())[1])
    responder_duda_reglamento("¿Qué es el paso cero?")
    assert enviados[0]["model"] == "modelo-de-reglamento"


def test_sin_modelo_propio_el_reglamento_usa_el_de_sesion(monkeypatch):
    import importlib
    import config
    monkeypatch.delenv("OLLAMA_MODEL_REGLAMENTO", raising=False)
    monkeypatch.setenv("OLLAMA_MODEL_SESION", "modelo-de-sesion")
    recargado = importlib.reload(config)
    try:
        assert recargado.MODEL_REGLAMENTO == "modelo-de-sesion"
    finally:
        monkeypatch.delenv("OLLAMA_MODEL_SESION", raising=False)
        importlib.reload(config)


def test_el_md_curado_conserva_seis_fragmentos(espia_larga):
    responder_duda_reglamento("¿A qué altura está el aro en minibasket?")
    assert espia_larga["n"][("reglamento_md", AMBITO_GENERAL)] == 6


def test_la_peticion_de_reglamento_aguanta_la_carga_del_modelo_y_lo_mantiene_cargado(carpeta_ambitos, monkeypatch):
    # la primera pregunta tras un rato inactivo obliga a cargar el modelo en la GPU (35 a 100 s); con 90 s de límite
    # fallaba con la respuesta vacía. Se da margen y se pide a Ollama que lo mantenga cargado entre preguntas.
    enviados = []
    monkeypatch.setattr(reglamento, "consultar_coleccion", lambda *a, **k: "evidencia")
    monkeypatch.setattr(reglamento.requests, "post",
                        lambda url, json=None, timeout=None: (enviados.append((json, timeout)), _Resp())[1])
    responder_duda_reglamento("¿Qué es el paso cero?")
    carga, tiempo = enviados[0]
    assert tiempo >= 180 and carga.get("keep_alive") == "30m"


# ── Ollama falla a veces al cargar gemma4 (500 tras ~35 s): se reintenta y, si sigue, se usa el modelo reducido ──

class _RespChat:
    def __init__(self, status=200, texto="Respuesta."):
        self.status_code, self._texto = status, texto

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"{self.status_code} Server Error")

    def json(self):
        return {"message": {"content": self._texto}}


def _preparar_chat(monkeypatch, respuestas):
    import reglamento
    monkeypatch.setattr(reglamento, "consultar_coleccion", lambda *a, **k: "evidencia")
    monkeypatch.setattr(reglamento, "MODEL_REGLAMENTO", "grande")
    monkeypatch.setattr(reglamento, "MODEL_SESION", "pequeno")
    llamadas = []

    def post(url, json, timeout):
        llamadas.append(json["model"])
        return respuestas.pop(0)

    monkeypatch.setattr(reglamento.requests, "post", post)
    return reglamento, llamadas


def test_si_ollama_falla_una_vez_se_reintenta_con_el_mismo_modelo(monkeypatch):
    reglamento, llamadas = _preparar_chat(monkeypatch, [_RespChat(500), _RespChat(200, "La norma es esta.")])
    r = reglamento.responder_duda_reglamento("¿cuántos periodos debe jugar un benjamín?")
    assert r == "La norma es esta."
    assert llamadas == ["grande", "grande"]


def test_si_el_modelo_grande_sigue_fallando_responde_el_reducido_y_lo_dice(monkeypatch):
    reglamento, llamadas = _preparar_chat(monkeypatch, [_RespChat(500), _RespChat(500), _RespChat(200, "Dos periodos.")])
    r = reglamento.responder_duda_reglamento("¿cuántos periodos debe jugar un benjamín?")
    assert r.startswith("Dos periodos.")
    assert "modelo reducido" in r
    assert llamadas == ["grande", "grande", "pequeno"]


def test_si_fallan_todos_el_mensaje_es_claro(monkeypatch):
    reglamento, llamadas = _preparar_chat(monkeypatch, [_RespChat(500)] * 3)
    with pytest.raises(reglamento.FalloModelo) as fallo:
        reglamento.responder_duda_reglamento("¿cuántos periodos debe jugar un benjamín?")
    assert fallo.value.estado == 503
    assert len(llamadas) == 3


def test_con_el_mismo_modelo_para_todo_no_hay_respaldo_distinto(monkeypatch):
    import reglamento
    reglamento_, llamadas = _preparar_chat(monkeypatch, [_RespChat(500), _RespChat(500)])
    monkeypatch.setattr(reglamento, "MODEL_SESION", "grande")
    with pytest.raises(reglamento.FalloModelo) as fallo:
        reglamento.responder_duda_reglamento("¿faltas personales?")
    assert fallo.value.estado == 503
    assert llamadas == ["grande", "grande"]


# ── La búsqueda se amplía con el vocabulario del reglamento (cuartos → periodos, niños → jugadores…) ───────────

def test_la_consulta_ampliada_traduce_el_vocabulario_de_la_calle():
    from reglamento import consulta_ampliada
    q = consulta_ampliada("que reglas hay sobre los cuartos jugados por niños en categoria benjamin")
    assert q.startswith("que reglas hay sobre los cuartos jugados por niños en categoria benjamin")
    for termino in ("periodos", "jugadores", "minibasket", "participación mínima"):
        assert termino in q


def test_la_consulta_ampliada_no_toca_lo_que_ya_usa_el_vocabulario_del_reglamento():
    from reglamento import consulta_ampliada
    assert consulta_ampliada("segundos para sacar de banda") == "segundos para sacar de banda"


def test_la_consulta_ampliada_no_repite_terminos():
    from reglamento import consulta_ampliada
    q = consulta_ampliada("niños y niñas, cuartos o cuarto")
    assert q.count("jugadores") == 1 and q.count("periodos") == 1


def test_el_modelo_recibe_la_pregunta_original_y_la_busqueda_la_ampliada(monkeypatch):
    import reglamento
    buscadas, enviadas = [], []
    monkeypatch.setattr(reglamento, "consultar_coleccion",
                        lambda col, q, **k: buscadas.append(q) or "evidencia")
    monkeypatch.setattr(reglamento.requests, "post",
                        lambda url, json, timeout: enviadas.append(json["messages"][-1]["content"]) or _RespChat(200, "ok"))
    reglamento.responder_duda_reglamento("cuartos de los niños", "general")
    assert buscadas and all("periodos" in q and "jugadores" in q for q in buscadas)
    assert "PREGUNTA: cuartos de los niños" in enviadas[0]


def test_el_reglamento_general_explica_la_participacion_minima_en_frases():
    # la norma solo estaba en una celda de una tabla ancha y la búsqueda no la encontraba con «participación mínima en
    # minibasket»; la sección en frases es lo que la hace recuperable (se mide con tools/ y el contenedor de la API)
    from pathlib import Path
    md = (Path(__file__).resolve().parent.parent / "data" / "reglamento" / "general"
          / "reglamento_competicion_formacion_espana.md").read_text(encoding="utf-8")
    seccion = md.split("### Participación mínima: cuántos periodos o cuartos tiene que jugar cada niño")[1].split("###")[0]
    for texto in ("Benjamín y alevín", "2 periodos de los 5 primeros", "participación mínima en minibasket", "Infantil"):
        assert texto in seccion
