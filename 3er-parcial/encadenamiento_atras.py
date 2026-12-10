import re
from arboles_semanticos_completo import Atom, Not, es_literal, extraer_base, con_mayusculas, PERSONAJE

SI, NO, TAL_VEZ = "si", "no", "tal vez"


def _nom(l, parser):
    """Literal con su significado: q (arranco la carrera) / ¬q (no arranco la carrera)."""
    base = l.sub if isinstance(l, Not) else l
    texto = con_mayusculas(parser.atomo_a_texto.get(base.nombre, ""))
    return f"{l} ({'no ' if isinstance(l, Not) else ''}{texto})"

def _texto(l, parser):
    base = l.sub if isinstance(l, Not) else l
    return con_mayusculas(parser.atomo_a_texto.get(base.nombre, ""))


# ------------------------------------------------------------------
# Meta dada por el usuario: demostrar la meta preguntando lo que falte
# ------------------------------------------------------------------
def encadenar_atras(meta, hechos, reglas, parser, preguntar=None, respuestas_previas=None):
    """Parte de la meta y busca reglas que la concluyan. Cuando una submeta no es un hecho
    y NINGUNA regla la concluye, le PREGUNTA al usuario con preguntar(nombre, texto, n),
    que devuelve True (sí), False (no) o None (no sé).
    Devuelve (se_prueba, traza, cadena, respuestas)."""
    traza, cadena = [], []
    respuestas = dict(respuestas_previas or {})
    numeros = {nombre: i for i, nombre in enumerate(respuestas, 1)}
    contador = [len(respuestas)]

    def anotar(c):
        if c not in cadena:
            cadena.append(c)

    def probar(m, pila, nivel):
        sangria = "   " * nivel
        nm = _nom(m, parser)
        base = m.sub if isinstance(m, Not) else m
        positivo = isinstance(m, Atom)
        opuesto = Not(m) if positivo else m.sub

        if m in hechos:
            traza.append(f"{sangria}✓ {nm} es un hecho")
            anotar(f"{nm} es un hecho")
            return True
        if base.nombre in respuestas:               # ya se le preguntó al usuario
            v = respuestas[base.nombre]
            num = numeros[base.nombre]
            if v is None:
                traza.append(f"{sangria}✕ {nm}: dijiste que no lo sabes (pregunta {num})")
                return False
            if v == positivo:
                traza.append(f"{sangria}✓ {nm}: lo confirmaste en la pregunta {num}")
                anotar(f"{nm}: lo confirmaste tú (pregunta {num})")
                return True
            traza.append(f"{sangria}✕ {nm}: dijiste lo contrario en la pregunta {num}")
            return False
        if m in pila:
            traza.append(f"{sangria}↺ {nm} ya se está probando (ciclo)")
            return False

        candidatas = [r for r in reglas if r.consecuente == m]
        for r in candidatas:
            traza.append(f"{sangria}? {nm}: probar con R{r.num} [{r}]")
            if all(probar(a, pila | {m}, nivel + 1) for a in r.antecedentes):
                traza.append(f"{sangria}✓ {nm} queda probado por R{r.num}")
                anotar(f"R{r.num} [{r}] → se concluye {nm}")
                return True

        # Ninguna regla la concluye: se le pregunta al usuario (solo submetas, no la meta)
        if nivel > 0 and preguntar is not None and not candidatas and opuesto not in hechos:
            contador[0] += 1
            n = contador[0]
            texto = con_mayusculas(parser.atomo_a_texto[base.nombre])
            ans = preguntar(base.nombre, texto, n)
            respuestas[base.nombre] = ans
            numeros[base.nombre] = n
            etiqueta = {True: "sí", False: "no", None: "no sé"}[ans]
            traza.append(f"{sangria}❓ Pregunta {n}: ¿es cierto que {texto}? → {etiqueta}")
            if ans is not None and ans == positivo:
                anotar(f"{nm}: lo confirmaste tú (pregunta {n})")
                return True
            return False

        traza.append(f"{sangria}✕ {nm}: " +
                     ("no es hecho ni hay regla que lo concluya" if not candidatas else "no se pudo probar"))
        return False

    ok = probar(meta, frozenset(), 0)
    return ok, traza, cadena, respuestas

def _lineas_base(hechos, reglas, ignoradas):
    out = ["  Hechos: " + (", ".join(str(h) for h in hechos) or "(ninguno)")]
    out.append("  Reglas: " + ("; ".join(str(r) for r in reglas) or "(ninguna)"))
    if ignoradas:
        out.append("  (No aplican al encadenamiento: " + ", ".join(str(f) for f in ignoradas) + ")")
    return out

def _bloque_cadena(ok, traza, cadena):
    out = ["", "  Recorrido (de la meta hacia las submetas):"]
    out += ["    " + t for t in traza]
    if ok:
        out += ["", "  Cadena que lo demuestra (de los hechos hacia la meta):"]
        out += [f"    {i}. {c}" for i, c in enumerate(cadena, 1)]
    return out

def texto_atras(parser, formulas, meta_texto, preguntar=None):
    """Devuelve (texto, respuestas). Si hay 'preguntar', el sistema interroga al usuario."""
    p = PERSONAJE
    hechos, reglas, ignoradas = extraer_base(formulas)
    out = ["ENCADENAMIENTO HACIA ATRÁS (de la meta hacia los hechos)"]
    out += _lineas_base(hechos, reglas, ignoradas)
    if not meta_texto.strip():
        out.append("  Escribe una meta para probar (por ejemplo «Es un Porsche 911»).")
        return "\n".join(out) + "\n", {}
    try:
        meta = parser.parsear(meta_texto)
    except ValueError as e:
        out.append(f"  {e}")
        return "\n".join(out) + "\n", {}
    if not es_literal(meta):
        out.append("  La meta debe ser un hecho simple (por ejemplo «es un porsche 911» o «no es un porsche 911»).")
        return "\n".join(out) + "\n", {}
    out.append(f"  Meta: {_nom(meta, parser)}")

    ok, traza, cadena, respuestas = encadenar_atras(meta, hechos, reglas, parser, preguntar)

    out.append(f"  Preguntas hechas: {len(respuestas)}")
    out += _bloque_cadena(ok, traza, cadena)
    out.append("")
    out.append(f"  Resultado: {'la meta SÍ se puede demostrar' if ok else 'la meta NO se puede demostrar con lo que se sabe'}")
    for quien, msg in p["atras_si" if ok else "atras_no"]:
        out.append(f"  {quien}: {msg}")
    return "\n".join(out) + "\n", respuestas


# ------------------------------------------------------------------
# Sin meta: Rayo pregunta hasta adivinar (modo Akinator completo)
# ------------------------------------------------------------------
def _estado(m, hechos, reglas, respuestas, pend, pila=frozenset(), nivel=0):
    """Estado de un literal con lo que se sabe hasta ahora:
       SI (ya está probado), NO (descartado) o TAL_VEZ (aún se puede probar).
       En 'pend' junta los literales que habría que preguntar para probarlo."""
    base = m.sub if isinstance(m, Not) else m
    positivo = isinstance(m, Atom)
    opuesto = Not(m) if positivo else m.sub

    if m in hechos:
        return SI
    if base.nombre in respuestas:
        v = respuestas[base.nombre]
        return SI if (v is not None and v == positivo) else NO
    if m in pila:
        return NO
    candidatas = [r for r in reglas if r.consecuente == m]
    if candidatas:
        resultado = NO
        for r in candidatas:
            locales, estado_regla = [], SI
            for a in r.antecedentes:
                e = _estado(a, hechos, reglas, respuestas, locales, pila | {m}, nivel + 1)
                if e == NO:
                    estado_regla = NO
                    break
                if e == TAL_VEZ:
                    estado_regla = TAL_VEZ
            if estado_regla == SI:
                return SI
            if estado_regla == TAL_VEZ:
                resultado = TAL_VEZ
                pend.extend(locales)
        return resultado
    if nivel > 0 and opuesto not in hechos:
        pend.append(m)
        return TAL_VEZ
    return NO

def candidatos_finales(reglas):
    """Las posibles respuestas: conclusiones positivas que no se usan como condición
    de otra regla (por ejemplo, los modelos de carro)."""
    usados = {a for r in reglas if not isinstance(r.consecuente, Not) for a in r.antecedentes}
    todos = []
    for r in reglas:
        c = r.consecuente
        if not isinstance(c, Not) and c not in todos:
            todos.append(c)
    return [c for c in todos if c not in usados] or todos

def adivinar(formulas, parser, preguntar):
    """Rayo pregunta hasta llegar a la respuesta. Devuelve (texto, respuestas).
    Cada vez pregunta lo que más modelos posibles necesitan saber y va descartando."""
    p = PERSONAJE
    hechos, reglas, ignoradas = extraer_base(formulas)
    out = ["ENCADENAMIENTO HACIA ATRÁS — MODO ADIVINAR (Rayo hace las preguntas)"]
    out += _lineas_base(hechos, reglas, ignoradas)
    cands = candidatos_finales(reglas)
    if not cands:
        out.append("  No hay reglas que lleguen a una respuesta final.")
        return "\n".join(out) + "\n", {}
    out.append("  Posibles respuestas: " + ", ".join(_texto(c, parser) for c in cands))

    respuestas, registro = {}, []

    def evaluar():
        res = []
        for c in cands:
            pend = []
            res.append((c, _estado(c, hechos, reglas, respuestas, pend), pend))
        return res

    estados = evaluar()
    ganador = None
    while True:
        probados = [c for c, e, _ in estados if e == SI]
        if probados:
            ganador = probados[0]
            break
        viables = [(c, pend) for c, e, pend in estados if e == TAL_VEZ]
        if not viables:
            break
        conteo, orden = {}, {}
        for c, pend in viables:
            vistos = set()
            for lit in pend:
                nombre = (lit.sub if isinstance(lit, Not) else lit).nombre
                if nombre not in vistos:
                    vistos.add(nombre)
                    conteo[nombre] = conteo.get(nombre, 0) + 1
                    orden.setdefault(nombre, len(orden))
        if not conteo:
            break
        elegida = max(conteo, key=lambda k: (conteo[k], -orden[k]))   # la que más modelos necesitan
        n = len(respuestas) + 1
        texto = con_mayusculas(parser.atomo_a_texto[elegida])
        ans = preguntar(elegida, texto, n, [_texto(c, parser) for c, _ in viables])
        respuestas[elegida] = ans
        estados = evaluar()
        quedan = [_texto(c, parser) for c, e, _ in estados if e != NO]
        etiqueta = {True: "sí", False: "no", None: "no sé"}[ans]
        registro.append(f"    {n}. ¿es cierto que {texto}? → {etiqueta}   (modelos posibles: {len(quedan)})")

    out.append(f"  Preguntas hechas: {len(respuestas)}")
    out += ["", "  Preguntas y respuestas:"] + (registro or ["    (no hizo falta preguntar)"])
    out.append("")
    if ganador is not None:
        out.append(f"  RESPUESTA: {_nom(ganador, parser)}")
        ok, traza, cadena, _ = encadenar_atras(ganador, hechos, reglas, parser, None, respuestas)
        out += _bloque_cadena(ok, traza, cadena)
        out.append("")
        modelo = re.sub(r"^es (un|una)\s+", "", _texto(ganador, parser))
        out.append(f"  Rayo McQueen: ¡Ka-chow! ¡Ya lo tengo, piloto! Tu carro es: {modelo}.")
        for quien, msg in p["adivina_si"]:
            out.append(f"  {quien}: {msg}")
    else:
        out.append("  RESPUESTA: ninguno de los modelos del catálogo encaja con tus respuestas.")
        out.append("")
        for quien, msg in p["adivina_no"]:
            out.append(f"  {quien}: {msg}")
    return "\n".join(out) + "\n", respuestas


if __name__ == "__main__":
    from arboles_semanticos_completo import ParserNL, CASOS, preguntar_consola
    parser = ParserNL()
    formulas = [parser.parsear(r) for r in CASOS['3'][1]]
    texto, _ = adivinar(formulas, parser, preguntar_consola)
    print(texto)