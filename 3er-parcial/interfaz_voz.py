import array
import re
import time
import unicodedata

SI, NO, NOSE, NADA = "si", "no", "nose", "nada"

INSTALAR = "pip install SpeechRecognition pyttsx3 sounddevice"


class VozError(Exception):
    """Algo falló con el micrófono, el reconocimiento o la voz. El mensaje explica qué hacer."""


# ------------------------------------------------------------------
# Texto: de lo que se dicta a reglas, y de reglas/informes a lo que se habla
# ------------------------------------------------------------------
def _plano(texto):
    """Minúsculas, sin acentos y sin signos: 'Sí, claro.' -> 'si claro'."""
    t = unicodedata.normalize("NFD", texto.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ñ ]", " ", t)).strip()

def normalizar_dictado(texto):
    """Deja lo dictado listo para el parser: «si llueve entonces no salgo» ->
    «Si llueve, entonces no salgo»."""
    t = re.sub(r"\s+", " ", texto.strip()).rstrip(".,;!?¡¿ ")
    if re.match(r"(?i)^s[ií]\s", t) and not re.search(r",\s*entonces", t, re.I):
        t = re.sub(r"\s+entonces\s+", ", entonces ", t, count=1, flags=re.I)
    return t[:1].upper() + t[1:] if t else t

def interpretar_respuesta(texto):
    """Entiende la respuesta hablada: devuelve SI, NO, NOSE o NADA (no se entendió)."""
    t = _plano(texto or "")
    if not t:
        return NADA
    if re.search(r"\b(no se|nose|no lo se|ni idea|quizas?|tal vez|no estoy seguro|no sabria|no recuerdo|puede ser)\b", t):
        return NOSE
    if re.search(r"\b(claro|por supuesto|desde luego|obvio)( que)? no\b", t) or \
       re.search(r"\bno es (cierto|verdad|correcto)\b", t):
        return NO
    dice_si = re.search(r"\b(si|claro|correcto|afirmativo|cierto|exacto|asi es|efectivamente|por supuesto|aja|ajam|simon)\b", t)
    dice_no = re.search(r"\b(no|negativo|falso|nunca|nel|nop|incorrecto|para nada)\b", t)
    if dice_si and not dice_no:
        return SI
    if dice_no and not dice_si:
        return NO
    return NADA

def limpiar_para_voz(texto):
    """Quita símbolos que sonarían raro: [p ∧ q → r], ✓, ¬, R1 ..."""
    t = texto
    t = re.sub(r"\[[^\]]*\]", "", t)
    t = re.sub(r"\bR(\d+)\b", r"regla \1", t)
    t = re.sub(r"(?<![\wáéíóúñ])¬?[a-z]\d*\s*\(([^)]*)\)", r"\1", t)   # q (arranco la carrera) -> arranco la carrera
    t = t.replace("⚠", "Cuidado: ").replace("¬", "no ").replace("∧", " y ").replace("∨", " o ")
    t = t.replace("↔", " si y solo si ").replace("→", ", ")
    t = re.sub(r"[✓✕❓▶↺·•]", "", t)
    t = re.sub(r"\(\s*\)", "", t)                 # paréntesis que quedaron vacíos
    t = re.sub(r"\s+([,.:;!?])", r"\1", t)
    return re.sub(r"\s+", " ", t).strip()

_CLAVES = ("Resultado", "Ramas", "⚠", "Sin contradicciones", "Preguntas hechas", "Meta")

def resumen_hablado(reporte, maximo=1200, omitir=()):
    """Lo que Rayo dice en voz alta: los diálogos y las líneas clave del informe
    (respuesta, resultado, conclusiones), no todo el recorrido.
    'omitir' son frases que no se repiten (por ejemplo, el saludo de siempre)."""
    omitir = {o.strip() for o in omitir}
    partes, en_conclusiones = [], False
    for linea in reporte.splitlines():
        l = linea.strip()
        if not l:
            continue
        m = re.match(r"^(Rayo McQueen|Mate):\s*(.*)$", l)
        if m:
            if m.group(2).strip() in omitir:
                continue
            partes.append(f"{m.group(1)} dice: {m.group(2)}")
            en_conclusiones = False
            continue
        if l.startswith("Conclusiones"):
            partes.append("Conclusiones:")
            en_conclusiones = True
            continue
        if en_conclusiones and not l.startswith(("⚠", "Sin contradicciones")):
            m2 = re.search(r"\(([^)]*)\)\s*$", l)      # «q = V   (Ocurre: ...)» -> «Ocurre: ...»
            if m2:
                partes.append(m2.group(1))
            continue
        en_conclusiones = False
        if l.startswith("⚠"):
            partes.append("Cuidado: se llegó a una contradicción, las reglas son inconsistentes.")
            continue
        m3 = re.match(r"^Ramas:\s*(\d+)\D+(\d+) cerradas.*?(\d+) abiertas", l)
        if m3:
            partes.append(f"El árbol tiene {m3.group(1)} ramas: {m3.group(2)} cerradas y {m3.group(3)} abiertas.")
            continue
        if l.startswith(_CLAVES) or l.startswith("·"):
            partes.append(l)
    if not partes and len(reporte.strip()) < 300:       # mensajes cortos (avisos, errores)
        partes.append(reporte.strip())
    texto = limpiar_para_voz(" ".join(p if p.endswith((".", "!", "?", ":")) else p + "." for p in partes))
    if len(texto) > maximo:
        texto = texto[:maximo].rsplit(" ", 1)[0] + "."
    return texto


# ------------------------------------------------------------------
# Micrófono y voz
# ------------------------------------------------------------------
_PISTAS_ES = ("spanish", "español", "espanol", "es-", "es_", "sabina", "helena", "pablo",
              "raul", "dalia", "jorge", "laura", "mexic")


def listar_voces():
    """Voces instaladas en el sistema: [(id, nombre, es_español)], las de español primero."""
    try:
        import pyttsx3
    except ImportError:
        raise VozError(f"Falta la librería pyttsx3. Instálala con:\n  {INSTALAR}")
    Voz._iniciar_com()
    try:
        motor = pyttsx3.init()
        voces = [(str(v.id), str(getattr(v, "name", v.id)), Voz._es_espanol(v))
                 for v in (motor.getProperty("voices") or [])]
    except Exception as e:
        raise VozError(f"No pude leer las voces del sistema: {e}")
    return sorted(voces, key=lambda x: not x[2])


class Voz:
    def __init__(self, idioma="es-MX"):
        self.idioma = idioma          # idioma del reconocimiento (es-MX, es-ES, es-AR...)
        self.aviso = ""               # avisos (por ejemplo: no hay voz en español)
        self.ultimo_oido = ""         # lo último que se reconoció
        self.voz_id = None            # voz elegida (None = automática, en español si hay)
        self.velocidad = 175          # palabras por minuto aproximadas

    # ---- reconocimiento (voz -> texto) ----
    @staticmethod
    def _modulo_sr():
        try:
            import speech_recognition as sr
        except ImportError:
            raise VozError(f"Falta la librería SpeechRecognition. Instálala con:\n  {INSTALAR}")
        return sr

    def _capturar(self, sr, reconocedor, espera, limite):
        """Graba lo que diga el usuario. Devuelve AudioData, o None si nadie habló."""
        microfono = None
        try:
            microfono = sr.Microphone()          # usa PyAudio si está instalado
        except (AttributeError, OSError, ImportError):
            microfono = None
        if microfono is not None:
            try:
                with microfono as fuente:
                    reconocedor.adjust_for_ambient_noise(fuente, duration=0.5)
                    try:
                        return reconocedor.listen(fuente, timeout=espera, phrase_time_limit=limite)
                    except sr.WaitTimeoutError:
                        return None
            except OSError:
                pass                              # sin micrófono con PyAudio: se prueba sounddevice
        return self._capturar_sounddevice(sr, espera, limite)

    @staticmethod
    def _capturar_sounddevice(sr, espera, limite):
        try:
            import sounddevice as sd
        except ImportError:
            raise VozError("No encontré cómo usar el micrófono. Instala:\n"
                           f"  {INSTALAR}\n(sounddevice funciona en todas las versiones de Python)")
        FS, BLOQUE = 16000, 1600                  # 16 kHz, bloques de 0.1 s

        def rms(b):
            a = array.array("h", b)
            return (sum(x * x for x in a) / max(1, len(a))) ** 0.5

        try:
            with sd.RawInputStream(samplerate=FS, channels=1, dtype="int16", blocksize=BLOQUE) as flujo:
                ambiente = [rms(bytes(flujo.read(BLOQUE)[0])) for _ in range(5)]
                umbral = max(350.0, 2.5 * sum(ambiente) / len(ambiente))
                datos, previo = bytearray(), b""
                hablando, silencio, t0 = False, 0, time.time()
                while True:
                    bloque = bytes(flujo.read(BLOQUE)[0])
                    fuerte = rms(bloque) > umbral
                    if hablando:
                        datos += bloque
                        silencio = 0 if fuerte else silencio + 1
                        if silencio >= 9 or len(datos) > limite * FS * 2:
                            break
                    elif fuerte:
                        hablando = True
                        datos += previo + bloque
                    else:
                        previo = bloque
                        if time.time() - t0 > espera:
                            return None
        except Exception as e:
            raise VozError(f"No pude abrir el micrófono: {e}\n"
                           "Revisa que esté conectado y que Windows permita a Python usarlo "
                           "(Configuración > Privacidad > Micrófono).")
        return sr.AudioData(bytes(datos), FS, 2)

    def escuchar(self, espera=7, limite=12):
        """Escucha por el micrófono y devuelve el texto reconocido.
        None = nadie habló, "" = no se entendió."""
        sr = self._modulo_sr()
        reconocedor = sr.Recognizer()
        audio = self._capturar(sr, reconocedor, espera, limite)
        if audio is None:
            return None
        try:
            texto = reconocedor.recognize_google(audio, language=self.idioma)
        except sr.UnknownValueError:
            return ""
        except sr.RequestError as e:
            raise VozError("No pude conectarme al reconocimiento de voz de Google "
                           f"(hace falta internet): {e}")
        self.ultimo_oido = texto
        return texto

    # ---- voz (texto -> voz) ----
    @staticmethod
    def _iniciar_com():
        """En Windows, cada hilo que hable necesita iniciar COM."""
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception:
            try:
                import comtypes
                comtypes.CoInitialize()
            except Exception:
                pass

    @staticmethod
    def _es_espanol(v):
        busca = " ".join([str(getattr(v, "name", "")), str(getattr(v, "id", "")),
                          " ".join(str(i) for i in (getattr(v, "languages", None) or []))]).lower()
        return any(p in busca for p in _PISTAS_ES)

    def _elegir_voz(self, motor):
        if self.voz_id:                       # el usuario eligió una voz
            motor.setProperty("voice", self.voz_id)
            self.aviso = ""
            return
        for v in motor.getProperty("voices") or []:
            if self._es_espanol(v):
                motor.setProperty("voice", v.id)
                self.aviso = ""
                return
        self.aviso = ("No encontré una voz en español en tu sistema; se usará la voz por defecto. "
                      "En Windows: Configuración > Hora e idioma > Voz > Agregar voces.")

    def hablar(self, texto):
        """Dice el texto en voz alta y espera a que termine."""
        texto = limpiar_para_voz(texto)
        if not texto:
            return
        try:
            import pyttsx3
        except ImportError:
            raise VozError(f"Falta la librería pyttsx3. Instálala con:\n  {INSTALAR}")
        self._iniciar_com()
        try:
            motor = pyttsx3.init()
            self._elegir_voz(motor)
            motor.setProperty("rate", self.velocidad)
            motor.say(texto)
            motor.runAndWait()
            motor.stop()
        except Exception as e:
            raise VozError(f"No pude hablar: {e}")

    # ---- preguntas sí / no por voz ----
    def preguntar_si_no(self, pregunta, intentos=3, espera=8):
        """Rayo dice la pregunta y escucha. Devuelve SI, NO, NOSE o NADA (si no se entendió)."""
        for i in range(intentos):
            if i == 0:
                self.hablar(pregunta)
            else:
                self.hablar("No te escuché. Responde sí, no, o no sé." if oido is None
                            else "No te entendí. Responde sí, no, o no sé.")
            oido = self.escuchar(espera=espera, limite=5)
            if oido:
                r = interpretar_respuesta(oido)
                if r != NADA:
                    return r
        return NADA

    # ---- diagnóstico ----
    def comprobar(self):
        """Revisa qué piezas funcionan. Devuelve (todo_bien, texto con el detalle)."""
        lineas, bien = [], True

        def anota(ok, texto):
            nonlocal bien
            bien = bien and ok
            lineas.append(("✓ " if ok else "✗ ") + texto)

        try:
            sr = self._modulo_sr()
            anota(True, "SpeechRecognition instalado")
        except VozError:
            sr = None
            anota(False, f"Falta SpeechRecognition  ->  {INSTALAR}")
        mic = False
        try:
            sr.Microphone.list_microphone_names()
            mic = True
            lineas.append("  (micrófono por PyAudio)")
        except Exception:
            try:
                import sounddevice as sd
                mic = any(d.get("max_input_channels", 0) > 0 for d in sd.query_devices())
                lineas.append("  (micrófono por sounddevice)")
            except Exception:
                mic = False
        anota(mic, "Micrófono disponible" if mic else f"No encontré micrófono  ->  {INSTALAR}")
        try:
            import pyttsx3
            self._iniciar_com()
            motor = pyttsx3.init()
            self._elegir_voz(motor)
            anota(True, "pyttsx3 instalado")
            if self.aviso:
                lineas.append("  ! " + self.aviso)
        except ImportError:
            anota(False, f"Falta pyttsx3  ->  {INSTALAR}")
        except Exception as e:
            anota(False, f"pyttsx3 no pudo iniciar: {e}")
        lineas.append("Nota: el reconocimiento de voz de Google necesita internet.")
        return bien, "\n".join(lineas)


if __name__ == "__main__":
    voz = Voz()
    ok, detalle = voz.comprobar()
    print(detalle)
    if ok:
        voz.hablar("Hola, soy Rayo McQueen. Dime una regla.")
        print("Escuchando...")
        oido = voz.escuchar()
        print("Escuché:", repr(oido))
        if oido:
            print("Como regla:", normalizar_dictado(oido))
            voz.hablar(f"Entendí: {oido}")