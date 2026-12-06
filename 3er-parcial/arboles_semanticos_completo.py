import re
import queue
import textwrap
import threading

try:
    import tkinter as tk
    from tkinter import ttk, font as tkfont, filedialog, messagebox
    from tkinter.scrolledtext import ScrolledText
    HAY_TK = True
except ImportError:
    HAY_TK = False


# -----1. ESTRUCTURAS DE DATOS Y ÁRBOL SINTÁCTICO (WFF)----

class Atom:
    def __init__(self, nombre, texto):
        self.nombre = nombre  # Letra (p, q, r...)
        self.texto = texto    # Significado ("hay luz verde")
    def __str__(self): return self.nombre
    def __repr__(self): return self.nombre
    def __eq__(self, o): return isinstance(o, Atom) and self.nombre == o.nombre
    def __hash__(self): return hash(self.nombre)

class Not:
    def __init__(self, sub): self.sub = sub
    def __str__(self): return f"¬{self.sub}" if isinstance(self.sub, Atom) else f"¬({self.sub})"
    def __repr__(self): return str(self)
    def __eq__(self, o): return isinstance(o, Not) and self.sub == o.sub
    def __hash__(self): return hash(('Not', self.sub))

class BinaryOp:
    def __init__(self, izq, der, sim): self.izq, self.der, self.sim = izq, der, sim
    def __str__(self): return f"({self.izq} {self.sim} {self.der})"
    def __repr__(self): return str(self)
    def __eq__(self, o): return type(o) == type(self) and self.izq == o.izq and self.der == o.der
    def __hash__(self): return hash((type(self), self.izq, self.der))

class And(BinaryOp):
    def __init__(self, i, d): super().__init__(i, d, "∧")
class Or(BinaryOp):
    def __init__(self, i, d): super().__init__(i, d, "∨")
class Imp(BinaryOp):
    def __init__(self, i, d): super().__init__(i, d, "→")
class Iff(BinaryOp):
    def __init__(self, i, d): super().__init__(i, d, "↔")


# -------2. PARSER DE LENGUAJE NATURAL---------

LETRAS = ['p', 'q', 'r', 's', 't', 'u', 'v', 'w', 'x', 'y', 'z']

class ParserNL:
    def __init__(self):
        self.texto_a_atomo = {}
        self.atomo_a_texto = {}
        self.idx = 0

    def _obtener_atomo(self, texto):
        if texto not in self.texto_a_atomo:
            letra = LETRAS[self.idx % len(LETRAS)] + (str(self.idx // len(LETRAS)) if self.idx >= len(LETRAS) else "")
            self.idx += 1
            atomo = Atom(letra, texto)
            self.texto_a_atomo[texto] = atomo
            self.atomo_a_texto[letra] = texto
        return self.texto_a_atomo[texto]

    def parsear(self, texto):
        t = re.sub(r'[.,;!¡?¿]', '', texto.lower().strip())
        t = re.sub(r'\s+', ' ', t)

        # Acepta variantes con acento de los conectores: "sí y sólo sí", "ó", "Sí ..."
        t = re.sub(r'\bs[ií] y s[oó]lo s[ií]\b', 'si y solo si', t)
        t = re.sub(r'\bó\b', 'o', t)
        t = re.sub(r'^sí\b', 'si', t)

        if t.startswith('si ') and ' entonces ' not in t:
            raise ValueError(f"Falta 'entonces' en la regla: «{texto.strip()}»")

        if t.startswith('no es cierto que '):
            return Not(self.parsear(t[17:]))
        if ' si y solo si ' in t:
            i, d = t.split(' si y solo si ', 1)
            return Iff(self.parsear(i), self.parsear(d))
        m = re.match(r'^si\s+(.+?)\s+entonces\s+(.+)$', t)
        if m:
            return Imp(self.parsear(m.group(1)), self.parsear(m.group(2)))
        if ' o ' in t:
            i, d = t.split(' o ', 1)
            return Or(self.parsear(i), self.parsear(d))
        if ' y ' in t:
            i, d = t.split(' y ', 1)
            return And(self.parsear(i), self.parsear(d))
        if t.startswith('no '):
            return Not(self._obtener_atomo(t[3:].strip()))
        return self._obtener_atomo(t)


# --------3. REGLAS DE EXPANSIÓN Y MOTOR TABLEAU----------

def es_literal(f):
    return isinstance(f, Atom) or (isinstance(f, Not) and isinstance(f.sub, Atom))

def obtener_regla(f):
    # Alfa: una sola rama | Beta: bifurcación
    if isinstance(f, Not) and isinstance(f.sub, Not): return ('ALPHA', [f.sub.sub])
    if isinstance(f, And): return ('ALPHA', [f.izq, f.der])
    if isinstance(f, Not) and isinstance(f.sub, Or): return ('ALPHA', [Not(f.sub.izq), Not(f.sub.der)])
    if isinstance(f, Not) and isinstance(f.sub, Imp): return ('ALPHA', [f.sub.izq, Not(f.sub.der)])

    if isinstance(f, Or): return ('BETA', [[f.izq], [f.der]])
    if isinstance(f, Imp): return ('BETA', [[Not(f.izq)], [f.der]])
    if isinstance(f, Not) and isinstance(f.sub, And): return ('BETA', [[Not(f.sub.izq)], [Not(f.sub.der)]])
    if isinstance(f, Iff): return ('BETA', [[f.izq, f.der], [Not(f.izq), Not(f.der)]])
    if isinstance(f, Not) and isinstance(f.sub, Iff): return ('BETA', [[f.sub.izq, Not(f.sub.der)], [Not(f.sub.izq), f.sub.der]])
    return None

class NodoTableau:
    def __init__(self, formulas_nuevas, formulas_rama=None, aplicadas=None):
        self.formulas = list(formulas_nuevas)
        self.formulas_rama = list(formulas_rama) if formulas_rama else list(formulas_nuevas)
        self.aplicadas = set(aplicadas) if aplicadas else set()
        self.hijos = []
        self.cerrado = False
        self.motivo_cierre = None
        self.formula_expandida = None
        self._verificar_cierre()

    def _verificar_cierre(self):
        literales = [f for f in self.formulas_rama if es_literal(f)]
        for f in literales:
            if isinstance(f, Atom) and Not(f) in literales:
                self.cerrado = True
                self.motivo_cierre = (f, Not(f))
                return
            elif isinstance(f, Not) and f.sub in literales:
                self.cerrado = True
                self.motivo_cierre = (f.sub, f)
                return

    def expandir(self):
        if self.cerrado: return
        f_exp = next((f for f in self.formulas_rama if not es_literal(f) and f not in self.aplicadas), None)
        if not f_exp: return

        self.formula_expandida = f_exp
        self.aplicadas.add(f_exp)
        tipo, res = obtener_regla(f_exp)

        if tipo == 'ALPHA':
            hijo = NodoTableau(res, self.formulas_rama + res, self.aplicadas)
            self.hijos.append(hijo)
            hijo.expandir()
        elif tipo == 'BETA':
            for rama in res:
                hijo = NodoTableau(rama, self.formulas_rama + rama, self.aplicadas)
                self.hijos.append(hijo)
                hijo.expandir()


# --------3B. ENCADENAMIENTO HACIA ADELANTE Y HACIA ATRÁS----------
# Trabaja con hechos (literales) y reglas "si ... entonces ..." cuyo antecedente
# y consecuente son literales o conjunciones de literales.

def _es_conj_literales(f):
    return es_literal(f) or (isinstance(f, And) and _es_conj_literales(f.izq) and _es_conj_literales(f.der))

def _aplanar(f):
    return _aplanar(f.izq) + _aplanar(f.der) if isinstance(f, And) else [f]

class Regla:
    def __init__(self, antecedentes, consecuente):
        self.antecedentes = antecedentes
        self.consecuente = consecuente
    def __str__(self):
        return f"{' ∧ '.join(str(a) for a in self.antecedentes)} → {self.consecuente}"

def extraer_base(formulas):
    """Separa las fórmulas en hechos, reglas (tipo Horn con literales) e ignoradas."""
    hechos, reglas, ignoradas = [], [], []

    def agregar_regla(izq, der):
        for c in _aplanar(der):
            reglas.append(Regla(_aplanar(izq), c))

    for f in formulas:
        if _es_conj_literales(f):
            for l in _aplanar(f):
                if l not in hechos:
                    hechos.append(l)
        elif isinstance(f, Imp) and _es_conj_literales(f.izq) and _es_conj_literales(f.der):
            agregar_regla(f.izq, f.der)
        elif isinstance(f, Iff) and _es_conj_literales(f.izq) and _es_conj_literales(f.der):
            agregar_regla(f.izq, f.der)
            agregar_regla(f.der, f.izq)
        else:
            ignoradas.append(f)
    return hechos, reglas, ignoradas

def encadenar_adelante(hechos, reglas):
    """Devuelve (conocidos, pasos, contradicciones). Cada paso = (regla, literal derivado)."""
    conocidos = list(hechos)
    pasos = []
    cambio = True
    while cambio:
        cambio = False
        for r in reglas:
            if r.consecuente not in conocidos and all(a in conocidos for a in r.antecedentes):
                conocidos.append(r.consecuente)
                pasos.append((r, r.consecuente))
                cambio = True
    contradicciones = [l for l in conocidos if not isinstance(l, Not) and Not(l) in conocidos]
    return conocidos, pasos, contradicciones

def encadenar_atras(meta, hechos, reglas):
    """Devuelve (se_prueba, traza). Parte de la meta y busca hacia atrás."""
    traza = []

    def probar(m, pila, nivel):
        sangria = "   " * nivel
        if m in hechos:
            traza.append(f"{sangria}✓ {m} es un hecho")
            return True
        if m in pila:
            traza.append(f"{sangria}↺ {m} ya se está probando (ciclo)")
            return False
        candidatas = [r for r in reglas if r.consecuente == m]
        if not candidatas:
            traza.append(f"{sangria}✕ {m}: no es hecho ni hay regla que lo concluya")
            return False
        for r in candidatas:
            traza.append(f"{sangria}? {m}: probar con la regla [{r}]")
            if all(probar(a, pila | {m}, nivel + 1) for a in r.antecedentes):
                traza.append(f"{sangria}✓ {m} queda probado")
                return True
        traza.append(f"{sangria}✕ {m} no se pudo probar")
        return False

    ok = probar(meta, frozenset(), 0)
    return ok, traza

def _lineas_base(hechos, reglas, ignoradas):
    out = ["  Hechos: " + (", ".join(str(h) for h in hechos) or "(ninguno)")]
    out.append("  Reglas: " + ("; ".join(str(r) for r in reglas) or "(ninguna)"))
    if ignoradas:
        out.append("  (No aplican al encadenamiento: " + ", ".join(str(f) for f in ignoradas) + ")")
    return out

def texto_adelante(formulas):
    hechos, reglas, ignoradas = extraer_base(formulas)
    out = ["ENCADENAMIENTO HACIA ADELANTE (de los hechos hacia las conclusiones)"]
    out += _lineas_base(hechos, reglas, ignoradas)
    conocidos, pasos, contra = encadenar_adelante(hechos, reglas)
    for i, (r, nuevo) in enumerate(pasos, 1):
        out.append(f"  Paso {i}: [{r}] → se deriva {nuevo}")
    if not pasos:
        out.append("  No se pudo derivar nada nuevo.")
    out.append("  Conocidos al final: " + (", ".join(str(c) for c in conocidos) or "(ninguno)"))
    if contra:
        out.append("  ⚠ Contradicción: se derivó " + ", ".join(f"{l} y ¬{l}" for l in contra))
    return "\n".join(out) + "\n"

def texto_atras(parser, formulas, meta_texto):
    hechos, reglas, ignoradas = extraer_base(formulas)
    out = ["ENCADENAMIENTO HACIA ATRÁS (de la meta hacia los hechos)"]
    out += _lineas_base(hechos, reglas, ignoradas)
    if not meta_texto.strip():
        out.append("  Escribe una meta para probar (por ejemplo «Arranco la carrera»).")
        return "\n".join(out) + "\n"
    try:
        meta = parser.parsear(meta_texto)
    except ValueError as e:
        out.append(f"  {e}")
        return "\n".join(out) + "\n"
    if not es_literal(meta):
        out.append("  La meta debe ser un hecho simple (por ejemplo «arranco la carrera» o «no arranco la carrera»).")
        return "\n".join(out) + "\n"
    out.append(f"  Meta: {meta} = {con_mayusculas(meta_texto.strip().lower())}")
    ok, traza = encadenar_atras(meta, hechos, reglas)
    out += ["  " + t for t in traza]
    out.append(f"  Resultado: {'la meta SÍ se deduce' if ok else 'la meta NO se puede deducir'}")
    return "\n".join(out) + "\n"


# ---------4. PERSONAJE Y ESCENARIOS--------

PERSONAJE = {
    "nombre": "Rayo McQueen y Mate",
    "expande": "Mate desarma",
    "cerrada": "¡CHOQUE EN PISTA!",
    "abierta": "PISTA LIBRE",
    "escenario": "Carrera",
    "saludo": [
        ("Rayo McQueen", "¡Bienvenido a Radiador Springs, piloto! Llegaron unas reglas sospechosas a la pista. ¡Mate, la bitácora!"),
        ("Mate", "Aquí la traigo, Rayo. Esto fue lo que logramos descifrar:"),
    ],
    "ok": [
        ("Rayo McQueen", "¡Ka-chow! Las reglas son CONSISTENTES: no hay ninguna contradicción en la pista."),
    ],
    "fin_ok": [
        ("Mate", "Oye, Rayo, ¿y si echamos una carrera para celebrar?"),
        ("Rayo McQueen", "Hecho, Mate. Caso cerrado... ¡por ahora!"),
    ],
    "mal": [
        ("Rayo McQueen", "¡Hay un choque! Las reglas son INCONSISTENTES: todas las ramas terminan en contradicción."),
        ("Mate", "¡Se chocan entre ellas, Rayo! Ni yo manejando de reversa haría un desastre así."),
        ("Rayo McQueen", "Buen trabajo, piloto. Regresemos a la pista."),
    ],
}

CASOS = {
    '1': ("Consistente", [
        "Si hay luz verde, entonces arranco la carrera",
        "Si hay aceite en la pista, entonces no arranco la carrera",
        "Hay luz verde",
    ]),
    '2': ("Inconsistente", [
        "Si hay luz verde, entonces arranco la carrera",
        "Si hay aceite en la pista, entonces no arranco la carrera",
        "Hay luz verde",
        "Hay aceite en la pista",
    ]),
}

# Meta sugerida para el encadenamiento hacia atrás de cada escenario
METAS = {'1': "Arranco la carrera", '2': "Arranco la carrera"}

# Métodos de inferencia que el usuario puede elegir
METODOS = {
    '1': ("Árbol semántico (tableau)", "tableau"),
    '2': ("Encadenamiento hacia adelante", "adelante"),
    '3': ("Encadenamiento hacia atrás", "atras"),
}

NOMBRES = ["Rayo McQueen", "Mate", "Radiador Springs", "Doc Hudson", "Sally",
           "Luigi", "Guido", "Flo", "Sheriff", "Chick Hicks"]

def con_mayusculas(t):
    # El parser pasa todo a minúsculas; aquí devolvemos las mayúsculas a los nombres
    for n in NOMBRES:
        t = re.sub(rf'\b{n.lower()}\b', n, t)
    return t

def decir(lineas):
    for quien, msg in lineas:
        print(f"\n  {quien}: {msg}")


# ---------5. MODO CONSOLA--------

def imprimir_arbol(nodo, p, prefijo="", es_ultimo=True):
    conector = "└── " if es_ultimo else "├── "
    f_str = ", ".join(str(f) for f in nodo.formulas)

    if nodo.cerrado:
        estado = f"✕ ({p['cerrada']} {nodo.motivo_cierre[0]} y {nodo.motivo_cierre[1]} chocan)"
    elif not nodo.hijos:
        estado = f"✓ ({p['abierta']})"
    else:
        estado = f"[{p['expande']}: {nodo.formula_expandida}]"

    print(f"{prefijo}{conector}{f_str} {estado}")

    nuevo = prefijo + ("    " if es_ultimo else "│   ")
    for i, hijo in enumerate(nodo.hijos):
        imprimir_arbol(hijo, p, nuevo, i == len(nodo.hijos) - 1)

def obtener_hojas(nodo):
    if not nodo.hijos: return [nodo]
    return [h for hijo in nodo.hijos for h in obtener_hojas(hijo)]

def modelo_de_rama(hoja):
    modelo = {}
    for lit in [f for f in hoja.formulas_rama if es_literal(f)]:
        if isinstance(lit, Atom): modelo[lit.nombre] = "V"
        else: modelo[lit.sub.nombre] = "F"
    return modelo

def resolver(reglas_texto, p, metodo="tableau", meta_texto=""):
    parser = ParserNL()
    try:
        formulas = [parser.parsear(r) for r in reglas_texto if r.strip()]
    except ValueError as e:
        print("\n" + "="*60)
        print(f"\n  Mate: Rayo, hay un problema con la bitácora. {e}")
        print("  Rayo McQueen: Corrígela con el formato «Si ..., entonces ...» e inténtalo de nuevo, piloto.")
        return

    # El encadenamiento se calcula antes de imprimir los átomos (la meta puede crear uno nuevo)
    texto_cadena = ""
    if metodo == "adelante":
        texto_cadena = texto_adelante(formulas)
    elif metodo == "atras":
        texto_cadena = texto_atras(parser, formulas, meta_texto)

    # 1. Saludo, átomos y reglas
    print("\n" + "="*60)
    decir(p["saludo"])
    print("\n  Átomos:")
    for letra, texto in parser.atomo_a_texto.items():
        print(f"    {letra} = {con_mayusculas(texto)}")
    print("\n  Reglas:")
    for i, f in enumerate(formulas, 1):
        print(f"    R{i}: {f}")
    print("\n" + "-"*60)

    # 2. Método elegido
    if metodo != "tableau":
        print(texto_cadena)
        return

    raiz = NodoTableau(formulas)
    raiz.expandir()
    imprimir_arbol(raiz, p)

    hojas = obtener_hojas(raiz)
    abiertas = [h for h in hojas if not h.cerrado]
    print("\n" + "-"*60)
    print(f"  Ramas: {len(hojas)} → {len(hojas) - len(abiertas)} cerradas (✕) y {len(abiertas)} abiertas (✓)")

    if abiertas:
        decir(p["ok"])
        for idx, h in enumerate(abiertas, 1):
            modelo = modelo_de_rama(h)
            asig = ", ".join(f"{k} = {v}" for k, v in sorted(modelo.items()))
            print(f"\n    ▶ {p['escenario']} {idx}: ({asig})")
            for k, v in sorted(modelo.items()):
                print(f"       · {'Ocurre' if v == 'V' else 'NO ocurre'}: {con_mayusculas(parser.atomo_a_texto[k])}")
        decir(p["fin_ok"])
    else:
        decir(p["mal"])

def pedir_reglas_manual():
    print("Escribe una regla por línea (línea vacía para terminar):")
    reglas = []
    while True:
        linea = input("> ").strip()
        if not linea: break
        reglas.append(linea)
    return reglas

def pedir_metodo():
    print("\nMétodo de inferencia:")
    for k, (titulo, _) in METODOS.items():
        print(f"  {k}. {titulo}")
    while True:
        opc = input("Método: ").strip()
        if opc in METODOS:
            return METODOS[opc][1]
        print("Opción no válida, intenta de nuevo.")

def menu_consola(cola=None):
    """Menú en bucle. Si hay 'cola', también manda cada consulta a la ventana gráfica."""
    while True:
        print(f"\nEscenarios de {PERSONAJE['nombre']}:")
        for k, (titulo, _) in CASOS.items():
            print(f"  {k}. {titulo}")
        print("  3. Escribir mis propias reglas")
        print("  0. Salir")

        opc = input("\nOpción: ").strip()

        if opc == '0':
            print("\n  Rayo McQueen: ¡Nos vemos en la pista, piloto! ¡Ka-chow!")
            if cola is not None:
                cola.put(("salir", None))
            break
        elif opc == '3':
            reglas = pedir_reglas_manual()
            if not reglas:
                print("No escribiste ninguna regla.")
                continue
        elif opc in CASOS:
            reglas = CASOS[opc][1]
        else:
            print("Opción no válida, intenta de nuevo.")
            continue

        metodo = pedir_metodo()
        meta = ""
        if metodo == "atras":
            sugerida = METAS.get(opc, "") if opc in CASOS else ""
            aviso = f" (Enter = «{sugerida}»)" if sugerida else ""
            meta = input(f"Meta a probar{aviso}: ").strip() or sugerida

        resolver(reglas, PERSONAJE, metodo, meta)
        if cola is not None:
            cola.put(("reglas", (reglas, metodo, meta)))   # la ventana muestra lo mismo
        input("\nPresiona Enter para volver al menú...")


# ---------6. INTERFAZ GRÁFICA (tkinter)--------

PAD_X, PAD_Y = 12, 8
GAP_X, GAP_Y = 26, 55
WRAP = 34          # caracteres por línea dentro de cada caja
MARGEN = 40

ESTILOS = {
    "cerrado":   {"fill": "#fdecea", "line": "#c0392b", "estado": "#c0392b"},
    "abierto":   {"fill": "#e7f5ec", "line": "#2e8b57", "estado": "#2e8b57"},
    "expandido": {"fill": "#eef3fb", "line": "#4a6fa5", "estado": "#4a6fa5"},
}

class Caja:
    """Información de dibujo de un nodo del tableau."""
    def __init__(self, nodo, p, fuente):
        self.nodo = nodo
        f_str = ", ".join(str(f) for f in nodo.formulas)
        self.lineas = textwrap.wrap(f_str, WRAP, break_long_words=False) or [""]

        if nodo.cerrado:
            self.tipo = "cerrado"
            a, b = nodo.motivo_cierre
            estado = f"✕ {p['cerrada']} {a} y {b} chocan"
        elif not nodo.hijos:
            self.tipo = "abierto"
            estado = f"✓ {p['abierta']}"
        else:
            self.tipo = "expandido"
            estado = f"[{p['expande']}: {nodo.formula_expandida}]"
        self.estado = textwrap.wrap(estado, WRAP, break_long_words=False)

        todas = self.lineas + self.estado
        self.ancho = max(fuente.measure(l) for l in todas) + 2 * PAD_X
        self.alto = (len(todas) * fuente.metrics("linespace")) + 2 * PAD_Y + 4

        self.hijos = [Caja(h, p, fuente) for h in nodo.hijos]

        if self.hijos:
            suma = sum(h.ancho_sub for h in self.hijos) + GAP_X * (len(self.hijos) - 1)
            self.ancho_sub = max(self.ancho, suma)
        else:
            self.ancho_sub = self.ancho
        self.cx = 0
        self.y = 0

    def posicionar(self, x_izq, y):
        self.cx = x_izq + self.ancho_sub / 2
        self.y = y
        if self.hijos:
            total = sum(h.ancho_sub for h in self.hijos) + GAP_X * (len(self.hijos) - 1)
            cursor = x_izq + (self.ancho_sub - total) / 2
            for h in self.hijos:
                h.posicionar(cursor, y + self.alto + GAP_Y)
                cursor += h.ancho_sub + GAP_X

    def profundidad_y(self):
        base = self.y + self.alto
        return max([base] + [h.profundidad_y() for h in self.hijos])


def construir_reporte(parser, formulas, raiz=None, metodo="tableau", meta_texto=""):
    p = PERSONAJE
    out = []

    def dec(lineas):
        for quien, msg in lineas:
            out.append(f"{quien}: {msg}\n")

    dec(p["saludo"])
    out.append("\nReglas:\n")
    for i, f in enumerate(formulas, 1):
        out.append(f"  R{i}: {f}\n")
    out.append("\n")

    if metodo == "adelante":
        out.append(texto_adelante(formulas))
        return "".join(out)
    if metodo == "atras":
        out.append(texto_atras(parser, formulas, meta_texto))
        return "".join(out)

    hojas = obtener_hojas(raiz)
    abiertas = [h for h in hojas if not h.cerrado]
    out.append(f"Ramas: {len(hojas)} → {len(hojas) - len(abiertas)} cerradas (✕) "
               f"y {len(abiertas)} abiertas (✓)\n\n")

    if abiertas:
        dec(p["ok"])
        for idx, h in enumerate(abiertas, 1):
            modelo = modelo_de_rama(h)
            asig = ", ".join(f"{k} = {v}" for k, v in sorted(modelo.items()))
            out.append(f"\n▶ {p['escenario']} {idx}: ({asig})\n")
            for k, v in sorted(modelo.items()):
                marca = "Ocurre" if v == "V" else "NO ocurre"
                out.append(f"   · {marca}: {con_mayusculas(parser.atomo_a_texto[k])}\n")
        out.append("\n")
        dec(p["fin_ok"])
    else:
        dec(p["mal"])
    return "".join(out)


class App:
    def __init__(self, root, cola=None):
        self.root = root
        self.cola = cola
        root.title("Árboles semánticos – Rayo McQueen y Mate")
        root.geometry("1300x780")

        self.fuente = tkfont.nametofont("TkDefaultFont").copy()
        self.fuente.configure(size=10)
        self.fuente_b = self.fuente.copy()
        self.fuente_b.configure(weight="bold")

        panel = ttk.PanedWindow(root, orient="horizontal")
        panel.pack(fill="both", expand=True)

        # ----- Izquierda: controles + reporte -----
        izq = ttk.Frame(panel, padding=8)
        panel.add(izq, weight=1)

        ttk.Label(izq, text="Escenario:").pack(anchor="w")
        self.combo = ttk.Combobox(
            izq, state="readonly",
            values=[titulo for titulo, _ in CASOS.values()] + ["Mis propias reglas"],
        )
        self.combo.current(0)
        self.combo.pack(fill="x", pady=(0, 6))
        self.combo.bind("<<ComboboxSelected>>", self.cargar_escenario)

        ttk.Label(izq, text="Método:").pack(anchor="w")
        self.combo_metodo = ttk.Combobox(
            izq, state="readonly", values=[titulo for titulo, _ in METODOS.values()],
        )
        self.combo_metodo.current(0)
        self.combo_metodo.pack(fill="x", pady=(0, 6))
        self.combo_metodo.bind("<<ComboboxSelected>>", self.actualizar_meta)

        ttk.Label(izq, text="Reglas (una por línea):").pack(anchor="w")
        self.txt_reglas = tk.Text(izq, height=8, wrap="word", font=self.fuente)
        self.txt_reglas.pack(fill="x", pady=(0, 6))

        ttk.Label(izq, text="Meta (solo para encadenamiento hacia atrás):").pack(anchor="w")
        self.ent_meta = ttk.Entry(izq)
        self.ent_meta.pack(fill="x", pady=(0, 6))

        botones = ttk.Frame(izq)
        botones.pack(fill="x", pady=(0, 4))
        ttk.Button(botones, text="Resolver y graficar", command=self.resolver).pack(side="left")
        ttk.Button(botones, text="Limpiar", command=self.limpiar).pack(side="left", padx=6)

        botones2 = ttk.Frame(izq)
        botones2.pack(fill="x", pady=(0, 4))
        ttk.Button(botones2, text="Guardar reglas", command=self.guardar_reglas).pack(side="left")
        ttk.Button(botones2, text="Cargar reglas", command=self.cargar_reglas).pack(side="left", padx=6)

        self.lbl_estado = ttk.Label(izq, text="", foreground="#2e8b57")
        self.lbl_estado.pack(anchor="w", pady=(0, 4))

        ttk.Label(izq, text="Bitácora:").pack(anchor="w")
        self.reporte = ScrolledText(izq, wrap="word", font=self.fuente, state="disabled")
        self.reporte.pack(fill="both", expand=True)

        # ----- Derecha: canvas con scroll -----
        der = ttk.Frame(panel)
        panel.add(der, weight=4)

        # Tabla de átomos (se empaqueta primero para quedar hasta abajo)
        marco_atomos = ttk.LabelFrame(der, text="Átomos", padding=4)
        marco_atomos.pack(side="bottom", fill="x")
        self.tabla_atomos = ttk.Treeview(
            marco_atomos, columns=("letra", "significado"), show="headings", height=5
        )
        self.tabla_atomos.heading("letra", text="Átomo")
        self.tabla_atomos.heading("significado", text="Significado")
        self.tabla_atomos.column("letra", width=80, anchor="center", stretch=False)
        self.tabla_atomos.column("significado", width=700, anchor="w")
        sb_atomos = ttk.Scrollbar(marco_atomos, orient="vertical", command=self.tabla_atomos.yview)
        self.tabla_atomos.configure(yscrollcommand=sb_atomos.set)
        sb_atomos.pack(side="right", fill="y")
        self.tabla_atomos.pack(side="left", fill="x", expand=True)

        self.canvas = tk.Canvas(der, bg="white", highlightthickness=0)
        sb_y = ttk.Scrollbar(der, orient="vertical", command=self.canvas.yview)
        sb_x = ttk.Scrollbar(der, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)
        sb_y.pack(side="right", fill="y")
        sb_x.pack(side="bottom", fill="x")
        self.canvas.pack(fill="both", expand=True)

        # Arrastrar con el mouse y rueda para desplazarse
        self.canvas.bind("<ButtonPress-1>", lambda e: self.canvas.scan_mark(e.x, e.y))
        self.canvas.bind("<B1-Motion>", lambda e: self.canvas.scan_dragto(e.x, e.y, gain=1))
        self.canvas.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-1 * (e.delta // 120), "units"))
        self.canvas.bind("<Shift-MouseWheel>", lambda e: self.canvas.xview_scroll(-1 * (e.delta // 120), "units"))
        self.canvas.bind("<Button-4>", lambda e: self.canvas.yview_scroll(-1, "units"))
        self.canvas.bind("<Button-5>", lambda e: self.canvas.yview_scroll(1, "units"))

        self.cargar_escenario()
        if self.cola is not None:
            self.revisar_cola()

    # ---------- Comunicación con la consola (modo "ambas") ----------
    def revisar_cola(self):
        try:
            while True:
                tipo, dato = self.cola.get_nowait()
                if tipo == "reglas":
                    reglas, metodo, meta = dato
                    claves = [m for _, m in METODOS.values()]
                    self.combo_metodo.current(claves.index(metodo))
                    self.combo.current(len(self.combo["values"]) - 1)
                    self.txt_reglas.delete("1.0", "end")
                    self.txt_reglas.insert("1.0", "\n".join(reglas))
                    self._poner_meta(meta)
                    self.resolver()
                elif tipo == "salir":
                    self.root.destroy()
                    return
        except queue.Empty:
            pass
        self.root.after(150, self.revisar_cola)

    # ---------- Acciones ----------
    def _metodo_actual(self):
        return list(METODOS.values())[self.combo_metodo.current()][1]

    def actualizar_meta(self, _evento=None):
        estado = "normal" if self._metodo_actual() == "atras" else "disabled"
        self.ent_meta.configure(state=estado)

    def _poner_meta(self, texto):
        self.ent_meta.configure(state="normal")
        self.ent_meta.delete(0, "end")
        self.ent_meta.insert(0, texto)
        self.actualizar_meta()

    def cargar_escenario(self, _evento=None):
        idx = self.combo.current()
        self.txt_reglas.delete("1.0", "end")
        claves = list(CASOS.keys())
        meta = ""
        if idx < len(claves):
            self.txt_reglas.insert("1.0", "\n".join(CASOS[claves[idx]][1]))
            meta = METAS.get(claves[idx], "")
        self._poner_meta(meta)

    def mostrar_atomos(self, parser=None):
        self.tabla_atomos.delete(*self.tabla_atomos.get_children())
        if parser is None:
            return
        for letra, texto in parser.atomo_a_texto.items():
            self.tabla_atomos.insert("", "end", values=(letra, con_mayusculas(texto)))

    def limpiar(self):
        self.txt_reglas.delete("1.0", "end")
        self._poner_meta("")
        self.canvas.delete("all")
        self.mostrar_atomos()
        self.mostrar_reporte("")

    def _reglas_del_cuadro(self):
        return [l.strip() for l in self.txt_reglas.get("1.0", "end").splitlines() if l.strip()]

    def guardar_reglas(self):
        reglas = self._reglas_del_cuadro()
        if not reglas:
            messagebox.showwarning("Guardar reglas", "No hay reglas para guardar.")
            return
        ruta = filedialog.asksaveasfilename(
            title="Guardar reglas",
            defaultextension=".txt",
            initialfile="mis_reglas.txt",
            filetypes=[("Texto", "*.txt"), ("Todos los archivos", "*.*")],
        )
        if not ruta:
            return
        try:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write("\n".join(reglas) + "\n")
        except OSError as e:
            messagebox.showerror("Guardar reglas", f"No se pudo guardar el archivo:\n{e}")
            return
        self.lbl_estado.configure(text=f"✓ {len(reglas)} regla(s) guardadas en {ruta}")

    def cargar_reglas(self):
        ruta = filedialog.askopenfilename(
            title="Cargar reglas",
            filetypes=[("Texto", "*.txt"), ("Todos los archivos", "*.*")],
        )
        if not ruta:
            return
        try:
            with open(ruta, "r", encoding="utf-8-sig") as f:
                reglas = [l.strip() for l in f.read().splitlines() if l.strip()]
        except (OSError, UnicodeDecodeError) as e:
            messagebox.showerror("Cargar reglas", f"No se pudo leer el archivo:\n{e}")
            return
        if not reglas:
            messagebox.showwarning("Cargar reglas", "El archivo no tiene reglas.")
            return
        self.combo.current(len(self.combo["values"]) - 1)   # "Mis propias reglas"
        self.txt_reglas.delete("1.0", "end")
        self.txt_reglas.insert("1.0", "\n".join(reglas))
        self.lbl_estado.configure(text=f"✓ {len(reglas)} regla(s) cargadas de {ruta}")

    def mostrar_reporte(self, texto):
        self.reporte.configure(state="normal")
        self.reporte.delete("1.0", "end")
        self.reporte.insert("1.0", texto)
        self.reporte.configure(state="disabled")

    def resolver(self):
        reglas = [l for l in self.txt_reglas.get("1.0", "end").splitlines() if l.strip()]
        if not reglas:
            self.mostrar_reporte("Escribe al menos una regla.")
            self.canvas.delete("all")
            self.mostrar_atomos()
            return

        parser = ParserNL()
        try:
            formulas = [parser.parsear(r) for r in reglas]
        except ValueError as e:
            self.canvas.delete("all")
            self.mostrar_atomos()
            self.mostrar_reporte(
                f"Mate: Rayo, hay un problema con la bitácora. {e}\n\n"
                "Rayo McQueen: Corrígela con el formato «Si ..., entonces ...» "
                "e inténtalo de nuevo, piloto."
            )
            return

        metodo = self._metodo_actual()
        meta = self.ent_meta.get().strip()

        if metodo == "tableau":
            raiz = NodoTableau(formulas)
            raiz.expandir()
            self.mostrar_reporte(construir_reporte(parser, formulas, raiz))
            self.mostrar_atomos(parser)
            self.dibujar(raiz)
        else:
            reporte = construir_reporte(parser, formulas, None, metodo, meta)
            self.mostrar_reporte(reporte)
            self.mostrar_atomos(parser)   # después del reporte: la meta puede crear un átomo
            self.canvas.delete("all")
            self.canvas.configure(scrollregion=(0, 0, 0, 0))
            self.canvas.create_text(
                MARGEN, MARGEN, anchor="nw", font=self.fuente,
                text="El encadenamiento no usa árbol.\n"
                     "Elige «Árbol semántico (tableau)» en Método para verlo dibujado.",
            )

    # ---------- Dibujo ----------
    def dibujar(self, raiz):
        self.canvas.delete("all")
        arbol = Caja(raiz, PERSONAJE, self.fuente)
        arbol.posicionar(MARGEN, MARGEN)

        ancho_total = arbol.ancho_sub + 2 * MARGEN
        alto_total = arbol.profundidad_y() + MARGEN
        self.canvas.configure(scrollregion=(0, 0, ancho_total, alto_total))

        self._dibujar_aristas(arbol)
        self._dibujar_cajas(arbol)

        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

    def _dibujar_aristas(self, caja):
        for h in caja.hijos:
            self.canvas.create_line(
                caja.cx, caja.y + caja.alto, h.cx, h.y,
                fill="#7f8c8d", width=1.5, arrow="last",
            )
            self._dibujar_aristas(h)

    def _dibujar_cajas(self, caja):
        est = ESTILOS[caja.tipo]
        x1, y1 = caja.cx - caja.ancho / 2, caja.y
        x2, y2 = caja.cx + caja.ancho / 2, caja.y + caja.alto
        self.canvas.create_rectangle(x1, y1, x2, y2, fill=est["fill"], outline=est["line"], width=2)

        paso = self.fuente.metrics("linespace")
        y = y1 + PAD_Y
        for linea in caja.lineas:
            self.canvas.create_text(caja.cx, y, text=linea, anchor="n",
                                    font=self.fuente, fill="#222222")
            y += paso
        y += 4
        for linea in caja.estado:
            self.canvas.create_text(caja.cx, y, text=linea, anchor="n",
                                    font=self.fuente_b, fill=est["estado"])
            y += paso

        for h in caja.hijos:
            self._dibujar_cajas(h)


# ---------7. PROGRAMA PRINCIPAL--------

def abrir_gui(cola=None):
    ventana = tk.Tk()
    App(ventana, cola)
    return ventana

if __name__ == "__main__":
    print("=== MOTOR DE INFERENCIA POR ÁRBOLES SEMÁNTICOS ===")
    print("Elige el modo:")
    print("  1. Interfaz gráfica")
    print("  2. Consola")
    print("  3. Ambas a la vez (menú en consola + árbol dibujado en la ventana)")
    modo = input("\nOpción: ").strip()

    if modo in ('1', '3') and not HAY_TK:
        print("\nNo se encontró tkinter en este Python; usando solo la consola.")
        modo = '2'

    cola = queue.Queue() if modo == '3' else None
    ventana = None
    if modo in ('1', '3'):
        try:
            ventana = abrir_gui(cola)
        except tk.TclError:
            print("\nNo se pudo abrir la ventana: este equipo no tiene pantalla "
                  "(por ejemplo GitHub Codespaces o un servidor).")
            print("Ejecuta el programa en tu computadora para usar la interfaz gráfica.")
            print("Mientras tanto, se usará la consola.")

    if ventana is None:
        menu_consola()
    elif modo == '1':
        ventana.mainloop()
    else:
        # La consola corre en otro hilo; la ventana debe quedarse en el hilo principal
        threading.Thread(target=menu_consola, args=(cola,), daemon=True).start()
        ventana.mainloop()