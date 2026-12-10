import re
import sys
import queue
import textwrap
import threading
import importlib
import importlib.util
import time
import os
import unicodedata

# Los módulos de encadenamiento (encadenamiento_adelante.py y encadenamiento_atras.py)
# importan este archivo. Si este archivo se ejecuta directamente, esta línea hace que
# ellos usen ESTE mismo programa en vez de cargar una copia.
if __name__ == "__main__":
    sys.modules.setdefault("arboles_semanticos_completo", sys.modules["__main__"])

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

LIMITE_NODOS = 400

class TableauGrande(Exception):
    """El árbol tendría demasiados nodos para mostrarse."""

class NodoTableau:
    total = 0   # nodos creados en el árbol actual

    def __init__(self, formulas_nuevas, formulas_rama=None, aplicadas=None):
        NodoTableau.total += 1
        if NodoTableau.total > LIMITE_NODOS:
            raise TableauGrande()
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


def construir_tableau(formulas):
    NodoTableau.total = 0
    raiz = NodoTableau(formulas)
    raiz.expandir()
    return raiz

MSG_GRANDE = (f"este expediente tiene demasiadas ramas (más de {LIMITE_NODOS} nodos) y el árbol "
              "no cabría en pantalla. Usa el encadenamiento hacia adelante o hacia atrás con estas reglas, "
              "o prueba el árbol con menos reglas.")

# --------3B. BASE DE CONOCIMIENTO (hechos y reglas) Y LLAMADA A LOS ENCADENAMIENTOS----------
# Separa las fórmulas en hechos y reglas "si ... entonces ..." cuyo antecedente
# y consecuente son literales o conjunciones de literales.
# El encadenamiento hacia adelante y hacia atrás viven en sus propios archivos.

def _es_conj_literales(f):
    return es_literal(f) or (isinstance(f, And) and _es_conj_literales(f.izq) and _es_conj_literales(f.der))

def _aplanar(f):
    return _aplanar(f.izq) + _aplanar(f.der) if isinstance(f, And) else [f]

class Regla:
    def __init__(self, antecedentes, consecuente, num=None):
        self.antecedentes = antecedentes
        self.consecuente = consecuente
        self.num = num   # número de la regla original (R1, R2...)
    def __str__(self):
        return f"{' ∧ '.join(str(a) for a in self.antecedentes)} → {self.consecuente}"

def extraer_base(formulas):
    """Separa las fórmulas en hechos, reglas (tipo Horn con literales) e ignoradas."""
    hechos, reglas, ignoradas = [], [], []

    def agregar_regla(izq, der, num):
        for c in _aplanar(der):
            reglas.append(Regla(_aplanar(izq), c, num))

    for num, f in enumerate(formulas, 1):
        if _es_conj_literales(f):
            for l in _aplanar(f):
                if l not in hechos:
                    hechos.append(l)
        elif isinstance(f, Imp) and _es_conj_literales(f.izq) and _es_conj_literales(f.der):
            agregar_regla(f.izq, f.der, num)
        elif isinstance(f, Iff) and _es_conj_literales(f.izq) and _es_conj_literales(f.der):
            agregar_regla(f.izq, f.der, num)
            agregar_regla(f.der, f.izq, num)
        else:
            ignoradas.append(f)
    return hechos, reglas, ignoradas


def _solo_letras(texto):
    """'Encadenamiento atrás (1)' -> 'encadenamientoatras' (para reconocer nombres mal escritos)."""
    t = unicodedata.normalize("NFD", texto.lower())
    return re.sub(r"[^a-z]", "", "".join(c for c in t if unicodedata.category(c) != "Mn"))

def _similares(nombre, carpetas):
    """Archivos .py con nombre parecido a 'nombre' en esas carpetas -> [(ruta, bytes)]."""
    vistos, res = set(), []
    for c in carpetas:
        try:
            nombres = os.listdir(c)
        except OSError:
            continue
        for f in nombres:
            ruta = os.path.join(c, f)
            real = os.path.realpath(ruta)
            if f.lower().endswith(".py") and _solo_letras(f[:-3]) == _solo_letras(nombre) and real not in vistos:
                vistos.add(real)
                try:
                    res.append((ruta, os.path.getsize(ruta)))
                except OSError:
                    pass
    return res

def _cargar(nombre, requeridas=(), peso_aprox=""):
    """Importa el módulo de encadenamiento y comprueba que tenga las funciones que se usarán.
    - Si el archivo se guardó después de abrir el programa, lo vuelve a leer.
    - Si el archivo está vacío pero hay otra copia buena parecida (p. ej. «… (1).py»)
      en la carpeta, en la carpeta superior o en Descargas, usa esa.
    - Si no, explica qué archivos encontró y cuánto pesa cada uno."""
    carpeta = os.path.dirname(os.path.abspath(__file__))

    def completo(m):
        return m is not None and all(hasattr(m, f) for f in requeridas)

    modulo = None
    try:
        modulo = importlib.import_module(nombre)
    except ModuleNotFoundError as e:
        if e.name != nombre:          # falla algo DENTRO del módulo: que se vea el error real
            raise
    if modulo is not None and not completo(modulo):
        try:
            importlib.invalidate_caches()
            modulo = importlib.reload(modulo)
        except Exception:
            pass
    if completo(modulo):
        return modulo

    home = os.path.expanduser("~")
    carpetas = [carpeta, os.path.dirname(carpeta), os.getcwd(),
                os.path.join(home, "Downloads"), os.path.join(home, "Descargas")]
    copias = sorted(_similares(nombre, carpetas), key=lambda x: -x[1])
    for ruta, peso in copias:
        if peso == 0:
            continue
        try:
            spec = importlib.util.spec_from_file_location(nombre, ruta)
            candidato = importlib.util.module_from_spec(spec)
            sys.modules[nombre] = candidato
            spec.loader.exec_module(candidato)
        except Exception:
            sys.modules.pop(nombre, None)
            continue
        if completo(candidato):
            return candidato
        sys.modules.pop(nombre, None)

    lista = "\n".join(f"    - {r}  ({b} bytes)" for r, b in copias) or "    (no encontré ninguno)"
    raise ImportError(
        f"No puedo usar {nombre}.py: falta o está vacío/incompleto.\n"
        f"Carpeta del programa: {carpeta}\n"
        f"Archivos con ese nombre que encontré:\n{lista}\n"
        f"El bueno debe pesar unos {peso_aprox or 'varios KB'} y tener las funciones: {', '.join(requeridas)}.\n"
        f"Copia ese archivo a la carpeta del programa y vuelve a intentar.")

def usar_adelante():
    """Carga encadenamiento_adelante.py solo cuando se necesita."""
    return _cargar("encadenamiento_adelante", ("texto_adelante",), "3,900 bytes")

_SIN_VOZ = object()      # la voz no pudo responder: se usa el cuadro de diálogo

def usar_voz():
    """Carga interfaz_voz.py solo cuando se activa la voz."""
    return _cargar("interfaz_voz", ("Voz", "interpretar_respuesta", "normalizar_dictado", "resumen_hablado"),
                   "15,500 bytes")

def usar_atras():
    """Carga encadenamiento_atras.py solo cuando se necesita."""
    return _cargar("encadenamiento_atras", ("texto_atras", "adivinar"), "12,300 bytes")


# ---------4. PERSONAJE Y ESCENARIOS--------

PERSONAJE = {
    "nombre": "Rayo McQueen y Mate",
    "expande": "Mate desarma",
    "cerrada": "¡CHOQUE EN PISTA!",
    "abierta": "PISTA LIBRE",
    "escenario": "Carrera",
    "adivina_intro": [
        ("Rayo McQueen", "¡Piloto, piensa en un carro de mi catálogo! Yo te hago preguntas de sí, no o no sé hasta adivinar cuál es."),
    ],
    "adivina_si": [
        ("Mate", "¡Eso estuvo buenísimo, Rayo! ¿Jugamos otra vez?"),
    ],
    "adivina_no": [
        ("Rayo McQueen", "Hmm... ninguno de los modelos de mi catálogo encaja con tus respuestas."),
        ("Mate", "Quizá es un carro que todavía no conocemos, Rayo."),
    ],
    "atras_intro": [
        ("Rayo McQueen", "¡Piloto, piensa en un carro! Voy a hacerte preguntas: respóndeme sí, no o no sé. Con tus respuestas armo la cadena que demuestra si es el modelo de tu meta."),
    ],
    "atras_si": [
        ("Rayo McQueen", "¡Ka-chow! Se puede DEMOSTRAR la meta: esa cadena nos lleva directo a la línea de meta."),
        ("Mate", "¡Qué bien lo hicimos, Rayo!"),
    ],
    "atras_no": [
        ("Rayo McQueen", "Hmm... con lo que sé NO se puede demostrar la meta. Nos faltan datos en la pista."),
        ("Mate", "Quizá falta otra regla, Rayo, o saber algo más."),
    ],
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
    '1': ("Consistente (Porsche 911)", [
        "Si tiene dos puertas y tiene techo bajo y tiene motor potente, entonces es un deportivo",
        "Si es de origen alemán y es un deportivo y tiene motor trasero, entonces es un Porsche 911",
        "Si es un Porsche 911, entonces no es un Fiat 500",
        "Tiene dos puertas",
        "Tiene techo bajo",
        "Tiene motor potente",
        "Es de origen alemán",
        "Tiene motor trasero",
    ]),
    '2': ("Inconsistente (Porsche y Fiat)", [
        "Si tiene dos puertas y tiene techo bajo y tiene motor potente, entonces es un deportivo",
        "Si es de origen alemán y es un deportivo y tiene motor trasero, entonces es un Porsche 911",
        "Si es un Porsche 911, entonces no es un Fiat 500",
        "Tiene dos puertas",
        "Tiene techo bajo",
        "Tiene motor potente",
        "Es de origen alemán",
        "Tiene motor trasero",
        "Es un Fiat 500",
    ]),
    '3': ("Catálogo de modelos (Rayo pregunta)", [
        "Si tiene dos puertas y tiene techo bajo y tiene motor potente, entonces es un deportivo",
        "Si es de origen alemán y es un deportivo y tiene motor trasero, entonces es un Porsche 911",
        "Si es de origen estadounidense y es un deportivo y tiene motor delantero, entonces es un Ford Mustang",
        "Si es de origen italiano y es un deportivo y tiene motor central, entonces es un Ferrari",
        "Si tiene techo alto y tiene puerta lateral corrediza, entonces es una van",
        "Si es de origen alemán y es una van y tiene motor trasero, entonces es un Volkswagen Combi",
        "Si tiene tamaño pequeño y consume poco combustible, entonces es un auto compacto",
        "Si es de origen alemán y es un auto compacto y tiene motor trasero, entonces es un Volkswagen Beetle",
        "Si es de origen italiano y es un auto compacto, entonces es un Fiat 500",
        "Si tiene caja de carga abierta y es de origen estadounidense, entonces es un Ford F-150",
    ]),
}

# Meta sugerida para el encadenamiento hacia atrás de cada escenario
METAS = {'1': "Es un Porsche 911", '2': "Es un Porsche 911", '3': "Es un Porsche 911"}

# Métodos de inferencia que el usuario puede elegir
METODOS = {
    '1': ("Árbol semántico (tableau)", "tableau"),
    '2': ("Encadenamiento hacia adelante", "adelante"),
    '3': ("Encadenamiento hacia atrás", "atras"),
}

NOMBRES = ["Rayo McQueen", "Mate", "Radiador Springs", "Doc Hudson", "Sally",
           "Luigi", "Guido", "Flo", "Sheriff", "Chick Hicks",
           "Porsche 911", "Ford Mustang", "Ford F-150", "Volkswagen Combi",
           "Volkswagen Beetle", "Fiat 500", "Ferrari"]

def con_mayusculas(t):
    # El parser pasa todo a minúsculas; aquí devolvemos las mayúsculas a los nombres
    for n in NOMBRES:
        t = re.sub(rf'\b{re.escape(n.lower())}\b', n, t)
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
        texto_cadena = usar_adelante().texto_adelante(formulas, parser)
    elif metodo == "atras" and meta_texto.strip():
        try:
            parser.parsear(meta_texto)   # crea el átomo de la meta antes de mostrar los átomos
        except ValueError:
            pass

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
    if metodo == "atras":
        atras = usar_atras()
        if meta_texto.strip():
            decir(p["atras_intro"])
            texto, respuestas = atras.texto_atras(parser, formulas, meta_texto, preguntar_consola)
        else:
            decir(p["adivina_intro"])     # sin meta: Rayo pregunta hasta adivinar
            texto, respuestas = atras.adivinar(formulas, parser, preguntar_consola)
        print("\n" + texto)
        return respuestas
    if metodo != "tableau":
        print(texto_cadena)
        return

    try:
        raiz = construir_tableau(formulas)
    except TableauGrande:
        print(f"\n  Mate: Rayo, {MSG_GRANDE}")
        return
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

def preguntar_consola(nombre, texto, n, restantes=None):
    """Pregunta estilo Akinator: True = sí, False = no, None = no sé."""
    print(f"\n  Pregunta {n} — Rayo McQueen: ¿Es cierto que {texto}?")
    if restantes:
        print(f"     (Aún considero {len(restantes)}: {', '.join(restantes)})")
    while True:
        r = input("  Responde (s = sí, n = no, ? = no sé): ").strip().lower()
        if r in ('s', 'si', 'sí'): return True
        if r in ('n', 'no'): return False
        if r in ('?', 'ns', 'no se', 'no sé'): return None
        print("  Responde con s, n o ?.")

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
        print("  4. Escribir mis propias reglas")
        print("  0. Salir")

        opc = input("\nOpción: ").strip()

        if opc == '0':
            print("\n  Rayo McQueen: ¡Nos vemos en la pista, piloto! ¡Ka-chow!")
            if cola is not None:
                cola.put(("salir", None))
            break
        elif opc == '4':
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
            ejemplo = METAS.get(opc, "") if opc in CASOS else ""
            ayuda = f"ej. «{ejemplo}»; " if ejemplo else ""
            meta = input(f"Meta a probar ({ayuda}Enter = que Rayo adivine): ").strip()

        try:
            respuestas = resolver(reglas, PERSONAJE, metodo, meta)
        except ImportError as e:          # falta un archivo de encadenamiento
            print(f"\n  Mate: Rayo, {e}")
            continue
        if cola is not None:
            cola.put(("reglas", (reglas, metodo, meta, respuestas)))   # la ventana muestra lo mismo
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
    def __init__(self, nodo, p, fuente, z=1.0):
        self.nodo = nodo
        self.gap_x = GAP_X * z
        self.gap_y = GAP_Y * z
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
        self.ancho = max(fuente.measure(l) for l in todas) + 2 * PAD_X * z
        self.alto = (len(todas) * fuente.metrics("linespace")) + 2 * PAD_Y * z + 4

        self.hijos = [Caja(h, p, fuente, z) for h in nodo.hijos]

        if self.hijos:
            suma = sum(h.ancho_sub for h in self.hijos) + self.gap_x * (len(self.hijos) - 1)
            self.ancho_sub = max(self.ancho, suma)
        else:
            self.ancho_sub = self.ancho
        self.cx = 0
        self.y = 0

    def posicionar(self, x_izq, y):
        self.cx = x_izq + self.ancho_sub / 2
        self.y = y
        if self.hijos:
            total = sum(h.ancho_sub for h in self.hijos) + self.gap_x * (len(self.hijos) - 1)
            cursor = x_izq + (self.ancho_sub - total) / 2
            for h in self.hijos:
                h.posicionar(cursor, y + self.alto + self.gap_y)
                cursor += h.ancho_sub + self.gap_x

    def profundidad_y(self):
        base = self.y + self.alto
        return max([base] + [h.profundidad_y() for h in self.hijos])


def construir_reporte(parser, formulas, raiz=None, metodo="tableau", meta_texto="", preguntar=None):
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
        out.append(usar_adelante().texto_adelante(formulas, parser))
        return "".join(out)
    if metodo == "atras":
        atras = usar_atras()
        if meta_texto.strip():
            dec(p["atras_intro"])
            out.append("\n")
            texto, _ = atras.texto_atras(parser, formulas, meta_texto, preguntar)
        else:
            dec(p["adivina_intro"])       # sin meta: Rayo pregunta hasta adivinar
            out.append("\n")
            texto, _ = atras.adivinar(formulas, parser, preguntar)
        out.append(texto)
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
        self.voz = None              # se crea la primera vez que se usa la voz
        self._ocupado = False        # hay un dictado en curso
        self._resolviendo = False    # hay una consulta en curso
        root.title("Árboles semánticos – Rayo McQueen y Mate")
        root.geometry("1300x780")

        self.fuente = tkfont.nametofont("TkDefaultFont").copy()
        self.fuente.configure(size=10)
        self.fuente_b = self.fuente.copy()
        self.fuente_b.configure(weight="bold")
        self.zoom = 1.0                      # factor de zoom del árbol
        self.raiz = None                     # árbol dibujado actualmente
        self.fuente_z = self.fuente.copy()   # fuentes que cambian con el zoom
        self.fuente_zb = self.fuente_b.copy()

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

        ttk.Label(izq, text="Meta (solo hacia atrás; vacía = Rayo adivina):").pack(anchor="w")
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

        voz_marco = ttk.LabelFrame(izq, text="Voz", padding=4)
        voz_marco.pack(fill="x", pady=(0, 4))
        fila_voz = ttk.Frame(voz_marco)
        fila_voz.pack(fill="x")
        ttk.Button(fila_voz, text="Dictar regla o hecho", command=self.dictar_regla).pack(side="left")
        ttk.Button(fila_voz, text="Dictar meta", command=self.dictar_meta).pack(side="left", padx=6)
        fila_voz2 = ttk.Frame(voz_marco)
        fila_voz2.pack(fill="x", pady=(4, 0))
        self.var_voz = tk.BooleanVar(value=False)
        ttk.Checkbutton(fila_voz2, text="Modo voz (Rayo habla y escucha)", variable=self.var_voz,
                        command=self.alternar_voz).pack(side="left")
        ttk.Button(fila_voz2, text="Leer respuesta", command=self.leer_respuesta).pack(side="left", padx=6)
        fila_voz3 = ttk.Frame(voz_marco)
        fila_voz3.pack(fill="x", pady=(4, 0))
        ttk.Label(fila_voz3, text="Voz:").pack(side="left")
        self.combo_voz = ttk.Combobox(fila_voz3, state="readonly", width=26, values=["Automática (español)"])
        self.combo_voz.current(0)
        self.combo_voz.pack(side="left", padx=4)
        self.combo_voz.bind("<ButtonPress-1>", lambda e: self._cargar_voces())   # lista las voces al abrir
        self.combo_voz.bind("<<ComboboxSelected>>", self.cambiar_voz)
        self.combo_vel = ttk.Combobox(fila_voz3, state="readonly", width=8, values=["Lenta", "Normal", "Rápida"])
        self.combo_vel.current(1)
        self.combo_vel.pack(side="left")
        self.combo_vel.bind("<<ComboboxSelected>>", self.cambiar_voz)
        ttk.Button(fila_voz3, text="Probar voz", command=self.probar_voz).pack(side="left", padx=6)
        self._ids_voces = []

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

        barra = ttk.Frame(der)
        barra.pack(side="top", fill="x")
        ttk.Button(barra, text="Alejar −", command=lambda: self._zoom(1 / 1.25)).pack(side="left", padx=(0, 4))
        ttk.Button(barra, text="Acercar +", command=lambda: self._zoom(1.25)).pack(side="left", padx=(0, 4))
        ttk.Button(barra, text="100%", command=self._zoom_100).pack(side="left", padx=(0, 4))
        ttk.Button(barra, text="Ajustar a la ventana", command=self._ajustar).pack(side="left", padx=(0, 8))
        self.lbl_zoom = ttk.Label(barra, text="100%")
        self.lbl_zoom.pack(side="left")
        ttk.Label(barra, text="   (Ctrl + rueda del mouse también hace zoom)").pack(side="left")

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
        # Zoom con Ctrl + rueda (Windows/Mac) y Ctrl + Button-4/5 (Linux)
        self.canvas.bind("<Control-MouseWheel>", self._zoom_rueda)
        self.canvas.bind("<Control-Button-4>", lambda e: self._zoom_rueda(e, 1))
        self.canvas.bind("<Control-Button-5>", lambda e: self._zoom_rueda(e, -1))
        # Zoom con teclado: Ctrl + / Ctrl - / Ctrl 0
        root.bind("<Control-plus>", lambda e: self._zoom(1.25))
        root.bind("<Control-equal>", lambda e: self._zoom(1.25))
        root.bind("<Control-minus>", lambda e: self._zoom(1 / 1.25))
        root.bind("<Control-Key-0>", lambda e: self._zoom_100())

        self.cargar_escenario()
        if self.cola is not None:
            self.revisar_cola()

    # ---------- Comunicación con la consola (modo "ambas") ----------
    def revisar_cola(self):
        try:
            while True:
                tipo, dato = self.cola.get_nowait()
                if tipo == "reglas":
                    reglas, metodo, meta, respuestas = dato
                    claves = [m for _, m in METODOS.values()]
                    self.combo_metodo.current(claves.index(metodo))
                    self.combo.current(len(self.combo["values"]) - 1)
                    self.txt_reglas.delete("1.0", "end")
                    self.txt_reglas.insert("1.0", "\n".join(reglas))
                    self._poner_meta(meta)
                    self.resolver(respuestas)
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
            meta = ""   # vacía: en el método hacia atrás, Rayo adivina el modelo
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
        self._vaciar()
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

    def resolver(self, respuestas=None):
        if self._resolviendo:
            return
        self._resolviendo = True
        try:
            self._resolver_interno(respuestas)
            if self.var_voz.get():            # modo voz: Rayo dice la respuesta
                self.leer_respuesta()
        finally:
            self._resolviendo = False

    def _preguntar_gui(self, nombre, texto, n, restantes=None):
        """Pregunta del Akinator. Con el modo voz activo Rayo la dice y escucha la respuesta;
        si no la entiende (o falla la voz), sale un cuadro: Sí = True, No = False, Cancelar = no sé."""
        if self.var_voz.get():
            r = self._preguntar_voz(texto, n)
            if r is not _SIN_VOZ:
                return r
        extra = ""
        if restantes:
            extra = f"\n\n(Aún considero {len(restantes)}: {', '.join(restantes)})"
        return messagebox.askyesnocancel(
            f"Rayo McQueen – Pregunta {n}",
            f"¿Es cierto que {texto}?{extra}\n\nSí = es cierto   ·   No = no es cierto   ·   Cancelar = no sé",
            parent=self.root,
        )

    # ---------- Voz ----------
    def _voz(self):
        if self.voz is None:
            self.voz = usar_voz().Voz()
        return self.voz

    def _estado_voz(self, texto):
        self.lbl_estado.configure(text=texto, foreground="#2e8b57")
        self.root.update()

    def _en_hilo(self, funcion):
        """Corre 'funcion' en otro hilo (micrófono / voz) sin congelar la ventana."""
        resultado = {}

        def trabajo():
            try:
                resultado["valor"] = funcion()
            except Exception as e:
                resultado["error"] = e

        hilo = threading.Thread(target=trabajo, daemon=True)
        hilo.start()
        while hilo.is_alive():
            self.root.update()
            time.sleep(0.03)
        if "error" in resultado:
            raise resultado["error"]
        return resultado.get("valor")

    def _cargar_voces(self):
        """Llena la lista con las voces instaladas en el sistema (solo la primera vez)."""
        if self._ids_voces:
            return
        try:
            voces = self._en_hilo(usar_voz().listar_voces)
        except Exception as e:
            messagebox.showwarning("Voz", str(e))
            return
        self._ids_voces = [v[0] for v in voces]
        self.combo_voz.configure(values=["Automática (español)"] +
                                 [f"{n}{'  (español)' if es else ''}" for _, n, es in voces])

    def cambiar_voz(self, _evento=None):
        """Aplica la voz y la velocidad elegidas."""
        try:
            voz = self._voz()
        except Exception as e:
            messagebox.showwarning("Voz", str(e))
            return
        i = self.combo_voz.current()
        voz.voz_id = self._ids_voces[i - 1] if 0 < i <= len(self._ids_voces) else None
        voz.velocidad = (140, 175, 215)[self.combo_vel.current()]

    def probar_voz(self):
        if self._ocupado:
            return
        self._ocupado = True
        try:
            self._cargar_voces()
            self.cambiar_voz()
            voz = self._voz()
            self._en_hilo(lambda: voz.hablar("Hola, piloto. Así suena esta voz."))
        except Exception as e:
            messagebox.showwarning("Voz", str(e))
        finally:
            self._ocupado = False

    def _dictar(self, aviso):
        """Escucha una frase por el micrófono. Devuelve el texto listo, o None."""
        if self._ocupado:
            return None
        self._ocupado = True
        try:
            voz = self._voz()
            self._estado_voz(aviso)
            texto = self._en_hilo(voz.escuchar)
            if texto is None:
                self._estado_voz("No escuché nada. Intenta otra vez.")
                return None
            if texto == "":
                self._estado_voz("No te entendí. Intenta otra vez.")
                return None
            self._estado_voz(f"Escuché: «{texto}»")
            return usar_voz().normalizar_dictado(texto)
        except Exception as e:          # falta una librería, no hay micrófono, sin internet...
            self.lbl_estado.configure(text="")
            messagebox.showwarning("Voz", str(e))
            return None
        finally:
            self._ocupado = False

    def dictar_regla(self):
        texto = self._dictar("Escuchando... di una regla o un hecho (por ejemplo: «si tiene techo bajo entonces es un deportivo»)")
        if not texto:
            return
        actual = self.txt_reglas.get("1.0", "end").strip()
        self.txt_reglas.delete("1.0", "end")
        self.txt_reglas.insert("1.0", (actual + "\n" if actual else "") + texto)
        self.combo.current(len(self.combo["values"]) - 1)      # «Mis propias reglas»

    def dictar_meta(self):
        texto = self._dictar("Escuchando... di la meta (por ejemplo: «es un Porsche 911»)")
        if texto:
            self._poner_meta(texto)

    def alternar_voz(self):
        """Activa o desactiva el modo voz; al activarlo revisa que todo esté instalado."""
        if not self.var_voz.get():
            self._estado_voz("Modo voz desactivado.")
            return
        try:
            voz = self._voz()
            ok, detalle = voz.comprobar()
            if not ok:
                self.var_voz.set(False)
                messagebox.showwarning("Voz", "Al modo voz le falta algo:\n\n" + detalle)
                return
            if voz.aviso:
                messagebox.showinfo("Voz", voz.aviso)
            self._estado_voz("Modo voz activado: Rayo habla y escucha.")
            self._en_hilo(lambda: voz.hablar("Modo voz activado. Soy Rayo McQueen, te escucho."))
        except Exception as e:
            self.var_voz.set(False)
            messagebox.showwarning("Voz", str(e))

    def _preguntar_voz(self, texto, n):
        """Rayo dice la pregunta y escucha sí / no / no sé. Devuelve True, False, None o _SIN_VOZ."""
        try:
            voz_mod = usar_voz()
            voz = self._voz()
            self._estado_voz(f"Pregunta {n}: ¿es cierto que {texto}?  (responde sí, no o no sé)")
            r = self._en_hilo(lambda: voz.preguntar_si_no(f"Pregunta {n}. ¿Es cierto que {texto}?"))
        except Exception as e:
            messagebox.showwarning("Voz", f"{e}\n\nSigo con cuadros de pregunta.")
            self.var_voz.set(False)
            return _SIN_VOZ
        if r == voz_mod.NADA:
            return _SIN_VOZ
        self._estado_voz(f"Entendí: «{voz.ultimo_oido}»")
        return {voz_mod.SI: True, voz_mod.NO: False, voz_mod.NOSE: None}[r]

    def leer_respuesta(self):
        """Rayo dice en voz alta lo importante del informe."""
        if self._ocupado:
            return
        self._ocupado = True
        try:
            voz_mod = usar_voz()
            voz = self._voz()
            omitir = [m for clave in ("saludo", "atras_intro", "adivina_intro") for _, m in PERSONAJE[clave]]
            resumen = voz_mod.resumen_hablado(self.reporte.get("1.0", "end"), omitir=omitir)
            if not resumen:
                self._estado_voz("No hay nada que leer todavía.")
                return
            self._estado_voz("Rayo está hablando...")
            self._en_hilo(lambda: voz.hablar(resumen))
            self._estado_voz("")
        except Exception as e:
            self.lbl_estado.configure(text="")
            messagebox.showwarning("Voz", str(e))
        finally:
            self._ocupado = False

    def mostrar_reporte(self, texto):
        self.reporte.configure(state="normal")
        self.reporte.delete("1.0", "end")
        self.reporte.insert("1.0", texto)
        self.reporte.configure(state="disabled")

    def _resolver_interno(self, respuestas=None):
        reglas = [l for l in self.txt_reglas.get("1.0", "end").splitlines() if l.strip()]
        if not reglas:
            self.mostrar_reporte("Escribe al menos una regla.")
            self._vaciar()
            self.mostrar_atomos()
            return

        parser = ParserNL()
        try:
            formulas = [parser.parsear(r) for r in reglas]
        except ValueError as e:
            self._vaciar()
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
            try:
                raiz = construir_tableau(formulas)
            except TableauGrande:
                self._vaciar()
                self.mostrar_atomos(parser)
                self.mostrar_reporte(f"Mate: Rayo, {MSG_GRANDE}")
                return
            self.mostrar_reporte(construir_reporte(parser, formulas, raiz))
            self.mostrar_atomos(parser)
            self.dibujar(raiz)
        else:
            if respuestas is not None:      # vienen de la consola: no se vuelve a preguntar
                preguntar = lambda nombre, texto, n, restantes=None: respuestas.get(nombre)
            else:
                preguntar = self._preguntar_gui
            try:
                reporte = construir_reporte(parser, formulas, None, metodo, meta, preguntar)
            except ImportError as e:      # falta un archivo de encadenamiento
                self._vaciar()
                self.mostrar_reporte(str(e))
                return
            self.mostrar_reporte(reporte)
            self.mostrar_atomos(parser)   # después del reporte: la meta puede crear un átomo
            self._vaciar()
            self.canvas.configure(scrollregion=(0, 0, 0, 0))
            self.canvas.create_text(
                MARGEN, MARGEN, anchor="nw", font=self.fuente,
                text="El encadenamiento no usa árbol.\n"
                     "Elige «Árbol semántico (tableau)» en Método para verlo dibujado.",
            )

    # ---------- Dibujo ----------
    def _vaciar(self):
        self.canvas.delete("all")
        self.raiz = None

    def _fuentes_zoom(self):
        tam = max(3, round(10 * self.zoom))
        self.fuente_z.configure(size=tam)
        self.fuente_zb.configure(size=tam)

    def _zoom(self, factor):
        if self.raiz is None:
            return
        self.zoom = min(3.0, max(0.1, self.zoom * factor))
        self.dibujar(self.raiz, conservar_vista=True)

    def _zoom_100(self):
        if self.raiz is None:
            return
        self.zoom = 1.0
        self.dibujar(self.raiz, conservar_vista=True)

    def _zoom_rueda(self, evento, sentido=None):
        if sentido is None:
            sentido = 1 if evento.delta > 0 else -1
        self._zoom(1.15 if sentido > 0 else 1 / 1.15)
        return "break"

    def _ajustar(self):
        """Elige el zoom con el que todo el árbol cabe en la ventana."""
        if self.raiz is None:
            return
        self.canvas.update_idletasks()
        cw = max(self.canvas.winfo_width(), 100)
        ch = max(self.canvas.winfo_height(), 100)
        self.zoom = 1.0
        for _ in range(4):        # varias pasadas: las fuentes no escalan de forma exacta
            self._fuentes_zoom()
            arbol = Caja(self.raiz, PERSONAJE, self.fuente_z, self.zoom)
            arbol.posicionar(MARGEN, MARGEN)
            ancho = arbol.ancho_sub + 2 * MARGEN
            alto = arbol.profundidad_y() + MARGEN
            f = min(cw / ancho, ch / alto)
            if 0.97 <= f <= 1.03:
                break
            self.zoom = min(1.5, max(0.1, self.zoom * f))
        self.dibujar(self.raiz, conservar_vista=True)
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

    def dibujar(self, raiz, conservar_vista=False):
        centro = None
        if conservar_vista:       # al hacer zoom se mantiene el centro de lo que se está viendo
            self.canvas.update_idletasks()
            x0, x1 = self.canvas.xview()
            y0, y1 = self.canvas.yview()
            centro = ((x0 + x1) / 2, (y0 + y1) / 2)
        else:
            self.zoom = 1.0       # un árbol nuevo empieza al 100%
        self._vaciar()
        self.raiz = raiz
        self._fuentes_zoom()

        arbol = Caja(raiz, PERSONAJE, self.fuente_z, self.zoom)
        arbol.posicionar(MARGEN, MARGEN)

        ancho_total = arbol.ancho_sub + 2 * MARGEN
        alto_total = arbol.profundidad_y() + MARGEN
        self.canvas.configure(scrollregion=(0, 0, ancho_total, alto_total))

        self._dibujar_aristas(arbol)
        self._dibujar_cajas(arbol)
        self.lbl_zoom.configure(text=f"{round(self.zoom * 100)}%")

        self.canvas.update_idletasks()
        if centro:
            vx0, vx1 = self.canvas.xview()
            vy0, vy1 = self.canvas.yview()
            self.canvas.xview_moveto(max(0, centro[0] - (vx1 - vx0) / 2))
            self.canvas.yview_moveto(max(0, centro[1] - (vy1 - vy0) / 2))
        else:
            self.canvas.xview_moveto(0)
            self.canvas.yview_moveto(0)

    def _dibujar_aristas(self, caja):
        for h in caja.hijos:
            self.canvas.create_line(
                caja.cx, caja.y + caja.alto, h.cx, h.y,
                fill="#7f8c8d", width=max(1, 1.5 * self.zoom), arrow="last",
            )
            self._dibujar_aristas(h)

    def _dibujar_cajas(self, caja):
        est = ESTILOS[caja.tipo]
        x1, y1 = caja.cx - caja.ancho / 2, caja.y
        x2, y2 = caja.cx + caja.ancho / 2, caja.y + caja.alto
        self.canvas.create_rectangle(x1, y1, x2, y2, fill=est["fill"], outline=est["line"], width=max(1, 2 * self.zoom))

        paso = self.fuente_z.metrics("linespace")
        y = y1 + PAD_Y * self.zoom
        for linea in caja.lineas:
            self.canvas.create_text(caja.cx, y, text=linea, anchor="n",
                                    font=self.fuente_z, fill="#222222")
            y += paso
        y += 4
        for linea in caja.estado:
            self.canvas.create_text(caja.cx, y, text=linea, anchor="n",
                                    font=self.fuente_zb, fill=est["estado"])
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