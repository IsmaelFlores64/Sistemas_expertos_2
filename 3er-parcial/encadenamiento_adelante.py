"""
ENCADENAMIENTO HACIA ADELANTE
-----------------------------
A partir de los HECHOS, dispara las reglas "si ... entonces ..." y deduce todo lo que
se pueda concluir, mostrando el orden en que se dispara cada regla.

Lo llama arboles_semanticos_completo.py cuando el usuario elige este método.
Prueba rápida por separado:  python encadenamiento_adelante.py
"""
from arboles_semanticos_completo import Not, extraer_base, _es_conj_literales, _aplanar, con_mayusculas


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

def _asig(l):
    """Valor de verdad de un literal: p -> 'p = V', ¬p -> 'p = F'."""
    return f"{l.sub} = F" if isinstance(l, Not) else f"{l} = V"

def _significado(l, parser):
    base = l.sub if isinstance(l, Not) else l
    texto = con_mayusculas(parser.atomo_a_texto.get(base.nombre, ""))
    return f"{'NO ocurre' if isinstance(l, Not) else 'Ocurre'}: {texto}"

def texto_adelante(formulas, parser=None):
    hechos, reglas, ignoradas = extraer_base(formulas)
    out = ["ENCADENAMIENTO HACIA ADELANTE (de los hechos hacia las conclusiones)"]

    # Hechos iniciales (con la regla/línea de la que vienen)
    origen = {}
    for n, f in enumerate(formulas, 1):
        if _es_conj_literales(f):
            for l in _aplanar(f):
                origen.setdefault(l, n)
    out.append("  Hechos iniciales:")
    for h in hechos:
        out.append(f"    R{origen[h]}: {_asig(h)}")
    if not hechos:
        out.append("    (ninguno)")

    out.append("  Reglas:")
    for r in reglas:
        out.append(f"    R{r.num}: {r}")
    if not reglas:
        out.append("    (ninguna)")
    if ignoradas:
        out.append("  (No aplican al encadenamiento: " +
                   ", ".join(f"R{formulas.index(f) + 1}: {f}" for f in ignoradas) + ")")

    conocidos, pasos, contra = encadenar_adelante(hechos, reglas)

    out.append("")
    out.append("  Orden en que se disparan las reglas:")
    for i, (r, nuevo) in enumerate(pasos, 1):
        causas = " y ".join(_asig(a) for a in r.antecedentes)
        out.append(f"    Paso {i}: R{r.num} se dispara porque {causas} → {_asig(nuevo)}")
    if not pasos:
        out.append("    Ninguna regla se pudo disparar.")

    disparadas = [r for r, _ in pasos]
    for r in reglas:
        if r in disparadas:
            continue
        faltan = [a for a in r.antecedentes if a not in conocidos]
        if faltan:
            out.append(f"    R{r.num} no se dispara: no se cumple " + ", ".join(_asig(a) for a in faltan))
        else:
            out.append(f"    R{r.num} no aporta nada nuevo: {_asig(r.consecuente)} ya se conocía")

    out.append("")
    out.append("  Conclusiones (todo lo que se deduce):")
    for l in conocidos:
        extra = f"   ({_significado(l, parser)})" if parser else ""
        out.append(f"    {_asig(l)}{extra}")
    if contra:
        out.append("  ⚠ Contradicción: " + ", ".join(f"{l} = V y {l} = F" for l in contra) +
                   " → las reglas son INCONSISTENTES")
    else:
        out.append("  Sin contradicciones: las reglas son consistentes.")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    from arboles_semanticos_completo import ParserNL, CASOS
    parser = ParserNL()
    formulas = [parser.parsear(r) for r in CASOS['1'][1]]
    print(texto_adelante(formulas, parser))