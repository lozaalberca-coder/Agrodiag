"""AgroDiag · Palta y cítricos — sistema experto fitosanitario (UNJFSC · Sistemas Inteligentes).
Ejecutar: streamlit run app.py   |   IA con foto: define GROQ_API_KEY en Secrets o como variable de entorno.
Apoyo a la decisión: productos y dosis deben validarse con un ingeniero agrónomo y la etiqueta SENASA."""
import base64, io, json, os, re, sqlite3
from contextlib import contextmanager
from datetime import date, datetime
import pandas as pd
import streamlit as st

st.set_page_config(page_title="AgroDiag · Palta y cítricos", page_icon="🥑", layout="wide")

# ======= BASE DE CONOCIMIENTO =======
# ======================= BASE DE CONOCIMIENTO =======================
GRUPOS = {
    "🍃 Hojas": {"clorosis": "Clorosis (amarillamiento)", "defoliacion": "Defoliación progresiva",
        "hojas_pequenas": "Hojas pequeñas y brotes pobres", "manchas_necroticas": "Manchas necróticas en hojas/frutos",
        "necrosis_bordes": "Necrosis en bordes de hojas", "bronceado": "Bronceado/tostado/plateado de hojas",
        "galerias_hojas": "Galerías plateadas en hojas jóvenes", "fumagina": "Hollín negro sobre hojas/frutos",
        "moteado_asimetrico": "Moteado amarillo asimétrico en hojas"},
    "🪵 Tronco, ramas y raíces": {"cancros": "Cancros en tronco/ramas", "exudado_blanquecino": "Exudados blanquecinos",
        "goma_tronco": "Goma en el tronco", "muerte_regresiva": "Muerte regresiva de ramas",
        "raices_podridas": "Raíces podridas / negras / sin raicillas"},
    "🥑 Frutos y planta": {"marchitez": "Marchitez general", "caida_frutos": "Caída de frutos",
        "pudricion_pedunculo": "Pudrición desde el pedúnculo", "cicatrices_fruto": "Cicatrices/bronceado en la cáscara",
        "picaduras_fruto": "Picaduras o larvas en el fruto", "costras_verrugosas": "Costras o verrugas corchosas",
        "frutos_deformes": "Frutos pequeños/deformes/redondeados"},
    "🐛 Plagas y ambiente": {"presencia_acaros": "Presencia de ácaros", "insectos_blancos": "Mosca blanca / queresas / algodonosos",
        "psilido": "Psílido (Diaphorina citri) observado", "alta_humedad": "Alta humedad / lluvias",
        "mal_drenaje": "Suelo mal drenado / exceso de riego"},
}
SINTOMAS = {k: v for g in GRUPOS.values() for k, v in g.items()}
P, C = "palta", "citrico"

# sintomas: peso (suma 1) | cf: certeza máxima | excluye: contradicen | alerta: acción obligatoria
DX = [
 dict(id="D01", nombre="Tristeza del palto (Phytophthora cinnamomi)", cultivos={P}, cf=.92,
  sintomas={"raices_podridas": .25, "marchitez": .20, "defoliacion": .15, "clorosis": .15, "hojas_pequenas": .10, "mal_drenaje": .15},
  desc="Hongo de suelo, la enfermedad más destructiva del palto. Pudre las raíces finas; el follaje se amarillea, se marchita y cae. Favorecida por suelos arcillosos, mal drenados y riego excesivo.",
  manejo=["Mejorar drenaje (camellones) y medir el riego", "Usar patrones tolerantes (p. ej. Duke 7) y no dañar raíces al abonar o deshierbar",
          "Trichoderma con materia orgánica descompuesta (suelo supresivo)", "Fosetil-Al o mefenoxam rotando modos de acción"],
  fuente="SENASA; INIA-Plantwise (2018); UNALM-Chavimochic (2021); Portal Frutícola (2026)"),
 dict(id="D02", nombre="Antracnosis (Colletotrichum gloeosporioides)", cultivos={P, C}, cf=.88,
  sintomas={"manchas_necroticas": .35, "pudricion_pedunculo": .25, "alta_humedad": .20, "caida_frutos": .20},
  desc="Manchas necróticas en hojas y frutos y pudrición de frutos, frecuente en poscosecha. Se favorece con humedad alta y lluvias.",
  manejo=["Fungicidas cúpricos o estrobirulinas rotando modos de acción", "Poda sanitaria y ventilación de copa", "Retirar frutos afectados; cuidar el manejo poscosecha"],
  fuente="Portal Frutícola (2026); Montoya (2021); ICA Colombia (cítricos)"),
 dict(id="D03", nombre="Muerte regresiva, cancros y pudrición peduncular (Lasiodiplodia theobromae)", cultivos={P, C}, cf=.88,
  sintomas={"cancros": .30, "muerte_regresiva": .25, "pudricion_pedunculo": .20, "exudado_blanquecino": .15, "marchitez": .10},
  desc="Hongo oportunista de heridas (poda, injerto, estrés). Causa cancros, muerte regresiva y pudrición del fruto desde el pedúnculo. Principal causa de muerte post-plantación en Hass si obstruye la unión del injerto.",
  manejo=["Podar y retirar el material afectado; proteger cortes y heridas de injerto", "Reducir estrés hídrico y nutricional",
          "Bioproductos inductores de resistencia (en investigación UNALM)", "Pocos ingredientes activos eficaces: rotar para evitar resistencia"],
  fuente="Chávez & Aragón (Ica, 2024); Llanos & Apaza (UNALM); Alama et al. (Piura, 2006)"),
 dict(id="D04", nombre="Arañita roja (Oligonychus yothersi / punicae)", cultivos={P}, cf=.90,
  sintomas={"presencia_acaros": .40, "bronceado": .40, "defoliacion": .20},
  desc="Ácaros que raspan y succionan el haz de las hojas: tostado, pérdida de clorofila y caída de hojas en ataques fuertes.",
  manejo=["Monitoreo de hojas por muestreo", "Aceites agrícolas y acaricidas selectivos rotando", "Cuidar enemigos naturales (ácaros depredadores)"],
  fuente="Cáritas/Portal Frutícola (2017); Portal Frutícola (2026)"),
 dict(id="D05", nombre="Trips del palto (Heliothrips haemorrhoidalis)", cultivos={P}, cf=.80,
  sintomas={"cicatrices_fruto": .60, "bronceado": .25, "caida_frutos": .15},
  desc="Raspado de frutos recién cuajados que deja cicatrices marrón-plateadas en la cáscara y baja la calidad exportable.",
  manejo=["Monitoreo desde floración y cuajado", "Spinosad o tiametoxam en floración (según guía; verificar registro vigente)", "Control biológico"],
  fuente="Cáritas/Portal Frutícola (2017); Portal Frutícola (2026)"),
 dict(id="D06", nombre="Roña del palto (Sphaceloma perseae)", cultivos={P}, cf=.78,
  sintomas={"costras_verrugosas": .60, "manchas_necroticas": .20, "alta_humedad": .20},
  desc="Lesiones corchosas en frutos, hojas y brotes, favorecida por humedad.",
  manejo=["Cobre o estrobirulinas rotando", "Poda sanitaria y aireación"], fuente="Portal Frutícola (2026)"),
 dict(id="D07", nombre="Deficiencia de boro", cultivos={P}, cf=.70,
  sintomas={"frutos_deformes": .60, "hojas_pequenas": .20, "cancros": .20},
  desc="Desorden común en palto: frutos pequeños, redondeados o deformes; en casos severos brotes con lesiones corchosas y cancros.",
  manejo=["Confirmar con análisis foliar y de suelo", "Corregir con boro según análisis (sin sobredosis: es tóxico)"], fuente="Cáritas/Portal Frutícola (2017)"),
 dict(id="D08", nombre="Estrés salino (quemadura de bordes)", cultivos={P}, cf=.75,
  sintomas={"necrosis_bordes": .60, "clorosis": .20, "defoliacion": .20}, excluye={"cancros", "raices_podridas"},
  desc="El palto es sensible a sales (cloruros/sodio): necrosis en bordes de hojas y caída.",
  manejo=["Analizar conductividad eléctrica del agua y suelo", "Riegos de lavado (lixiviación)", "Evitar fertilizantes con cloruros"],
  fuente="Criterio técnico general (validar con análisis de agua y suelo)"),
 dict(id="D09", nombre="Gomosis de los cítricos (Phytophthora spp.)", cultivos={C}, cf=.85,
  sintomas={"goma_tronco": .45, "cancros": .15, "clorosis": .10, "marchitez": .10, "mal_drenaje": .20}, excluye={"galerias_hojas"},
  desc="Exudado de goma y lesiones en la base del tronco; favorecida por humedad y agua en contacto con el cuello.",
  manejo=["Raspar la lesión y aplicar fungicida cúprico", "Evitar que el riego moje el tronco", "Mejorar drenaje"],
  fuente="ICA Colombia (manejo fitosanitario de cítricos); estudios en Chanchamayo"),
 dict(id="D10", nombre="Minador de la hoja de los cítricos (Phyllocnistis citrella)", cultivos={C}, cf=.85,
  sintomas={"galerias_hojas": .85, "defoliacion": .15}, excluye={"cancros"},
  desc="Larvas que forman galerías plateadas en brotes y hojas jóvenes; aumenta en épocas lluviosas.",
  manejo=["Monitorear brotes jóvenes", "Control biológico e insecticidas selectivos en brotación"], fuente="ICA Colombia; Chanchamayo (Dialnet)"),
 dict(id="D11", nombre="Ácaro del tostado de los cítricos (Phyllocoptruta oleivora)", cultivos={C}, cf=.82,
  sintomas={"cicatrices_fruto": .50, "bronceado": .30, "presencia_acaros": .20},
  desc="Bronceado o plateado de la cáscara del fruto y pérdida de calidad externa; presente en mandarina de la costa.",
  manejo=["Monitoreo de frutos y hojas", "Enemigos naturales y acaricidas rotando"], fuente="UNALM - Cañete (Chuchon, 2024)"),
 dict(id="D12", nombre="Mosca de la fruta (Anastrepha fraterculus / Ceratitis capitata)", cultivos={C}, cf=.88,
  sintomas={"picaduras_fruto": .70, "caida_frutos": .30},
  desc="Plaga más importante de los cítricos en varias zonas y plaga cuarentenaria para mercados de destino.",
  manejo=["Control cultural: recoger y enterrar fruta caída, poda sanitaria (puede reducir la población hasta 80%)", "Trampeo y cebos tóxicos; vigilar el índice MTD exigido por SENASA"],
  alerta="Plaga cuarentenaria: coordinar el manejo y reportar al SENASA según el plan del lugar de producción.", fuente="SENASA (2025); SENASA-APHIS cítricos"),
 dict(id="D13", nombre="Fumagina (por mosca blanca / queresas)", cultivos={P, C}, cf=.85,
  sintomas={"fumagina": .50, "insectos_blancos": .50},
  desc="Hongo saprófito que crece sobre mielecilla de insectos chupadores; reduce fotosíntesis y mancha frutos.",
  manejo=["Controlar el insecto, no solo el hollín", "Aceite agrícola y enemigos naturales; insecticidas solo si el nivel lo exige"], fuente="Cáritas/Portal Frutícola (2017); ICA Colombia"),
 dict(id="D14", nombre="Sarna de los cítricos (Elsinoë spp.)", cultivos={C}, cf=.75,
  sintomas={"costras_verrugosas": .60, "manchas_necroticas": .20, "alta_humedad": .20},
  desc="Costras corchosas en frutos y hojas.",
  manejo=["Cúpricos en brotes jóvenes y cuajado", "Poda sanitaria"],
  alerta="Enviar muestra a laboratorio SENASA: Elsinoë australis es plaga cuarentenaria para exportación a EE. UU.", fuente="SENASA (certificación de cítricos)"),
 dict(id="D15", nombre="Sospecha de Huanglongbing (HLB) - plaga cuarentenaria", cultivos={C}, cf=.60,
  sintomas={"moteado_asimetrico": .50, "psilido": .30, "frutos_deformes": .20},
  desc="Enfermedad bacteriana transmitida por el psílido Diaphorina citri. SENASA mantiene vigilancia activa; no se confirma sin laboratorio.",
  manejo=["No mover plantas ni material vegetal del lote", "Marcar el árbol y fotografiar síntomas y psílidos"],
  alerta="🚨 Notificar de inmediato a la oficina de SENASA más cercana. No tratar por cuenta propia.", fuente="SENASA - Plan HLB (informe 2025)"),
]
UMBRAL = 0.35

# ======================= AMPLIACIÓN =======================
GRUPOS["🍃 Hojas"].update(moteado_simetrico="Moteado amarillo simétrico entre nervaduras",
                          manchas_angulares="Manchas angulares pardas en hojas")
GRUPOS["🪵 Tronco, ramas y raíces"].update(aserrin_galerias="Aserrín o galerías en ramas/frutos",
                                           marchitez_ramas="Marchitez súbita de ramas aisladas")
GRUPOS["🐛 Plagas y ambiente"].update(escamas="Escamas o costras adheridas a ramas/frutos",
                                      pulgones="Colonias de pulgones en brotes",
                                      suelo_calcareo="Suelo calcáreo / pH alto")
SINTOMAS = {k: v for g in GRUPOS.values() for k, v in g.items()}
ETAPAS = ["Brotación", "Floración", "Cuajado", "Crecimiento de fruto", "Cosecha", "Poscosecha"]
# Etapas en que cada problema suele ser más relevante (sube la urgencia 10 %)
ETAPAS_CLAVE = {"D02": {"Crecimiento de fruto", "Cosecha", "Poscosecha"}, "D05": {"Floración", "Cuajado"},
                "D06": {"Brotación", "Floración", "Cuajado"}, "D10": {"Brotación"}, "D12": {"Crecimiento de fruto", "Cosecha"},
                "D14": {"Brotación", "Cuajado"}, "D21": {"Cuajado", "Crecimiento de fruto"}}
_G = "Criterio técnico general: falta fuente específica; validar con SENASA/INIA o un agrónomo"
DX += [
 dict(id="D16", nombre="Clorosis férrica (deficiencia de hierro)", cultivos={P, C}, cf=.72, evidencia="general",
  sintomas={"clorosis": .45, "suelo_calcareo": .35, "mal_drenaje": .20}, excluye={"raices_podridas"},
  desc="Amarillamiento de hojas jóvenes con nervaduras verdes, típico en suelos calcáreos, pH alto o con encharcamiento.",
  manejo=["Confirmar con análisis foliar y de suelo", "Corregir pH y drenaje; quelatos de hierro según análisis"], fuente=_G),
 dict(id="D17", nombre="Deficiencia de zinc", cultivos={P, C}, cf=.70, evidencia="general",
  sintomas={"moteado_simetrico": .50, "hojas_pequenas": .30, "clorosis": .20}, excluye={"psilido"},
  desc="Moteado simétrico entre nervaduras y hojas pequeñas en brotes nuevos. A diferencia del HLB, el moteado es simétrico.",
  manejo=["Confirmar con análisis foliar", "Aplicación foliar de zinc según análisis"], fuente=_G),
 dict(id="D18", nombre="Mancha angular / cercosporiosis (Pseudocercospora purpurea)", cultivos={P}, cf=.72, evidencia="general",
  sintomas={"manchas_angulares": .60, "alta_humedad": .20, "manchas_necroticas": .20},
  desc="Manchas angulares pardas en hojas y lesiones en fruto, favorecidas por humedad.",
  manejo=["Poda sanitaria y ventilación de copa", "Cúpricos rotando modos de acción"], fuente=_G),
 dict(id="D19", nombre="Queresas / escamas (Diaspididae)", cultivos={P, C}, cf=.78, evidencia="general",
  sintomas={"escamas": .60, "fumagina": .20, "defoliacion": .20},
  desc="Insectos fijos bajo un escudo ceroso en ramas, hojas y frutos; debilitan la planta y causan rechazo en fruta de exportación.",
  manejo=["Monitoreo de ramas y frutos", "Aceite agrícola y control biológico; insecticidas selectivos solo si el nivel lo exige"], fuente=_G),
 dict(id="D20", nombre="Pulgones (Aphis spp. / Toxoptera spp.)", cultivos={P, C}, cf=.75, evidencia="general",
  sintomas={"pulgones": .60, "fumagina": .20, "hojas_pequenas": .20},
  desc="Colonias en brotes tiernos que deforman hojas y producen mielecilla. En cítricos algunas especies transmiten virus (tristeza).",
  manejo=["Monitorear brotaciones", "Enemigos naturales y jabón/aceite agrícola; evitar exceso de nitrógeno"], fuente=_G),
 dict(id="D21", nombre="Barrenador / polilla del palto (Stenoma catenifer)", cultivos={P}, cf=.72, evidencia="general",
  sintomas={"aserrin_galerias": .50, "picaduras_fruto": .30, "caida_frutos": .20},
  desc="Larvas que perforan frutos y ramas; dejan aserrín y galerías. Puede tener relevancia cuarentenaria según el mercado.",
  manejo=["Recoger y destruir fruta dañada", "Trampeo y monitoreo; consultar el plan del lugar de producción con SENASA"], fuente=_G),
 dict(id="D22", nombre="Marchitez por Verticillium", cultivos={P}, cf=.68, evidencia="general",
  sintomas={"marchitez_ramas": .50, "muerte_regresiva": .20, "marchitez": .20, "clorosis": .10}, excluye={"raices_podridas"},
  desc="Hongo vascular de suelo: marchitez repentina de ramas con hojas secas que quedan adheridas.",
  manejo=["Confirmar con laboratorio", "Podar y retirar ramas afectadas; evitar cultivos hospederos"], fuente=_G),
]
for _d in DX: _d.setdefault("evidencia", "citada")

# ======= MOTOR =======

FACTOR_SEV = {"Leve": .8, "Moderada": 1.0, "Severa": 1.2}

def etiqueta(cert):
    return "Alta" if cert >= .70 else "Media" if cert >= .45 else "Baja"

def diagnosticar(sint, cultivo=None, severidad="Moderada", incidencia=10, etapa=None, maximo=5):
    """Devuelve hasta `maximo` diagnósticos ordenados por certeza, con explicación."""
    mem = {s for s in sint if s in SINTOMAS}
    out = []
    for d in DX:
        if cultivo and cultivo not in d["cultivos"]:
            continue
        pres = {s: p for s, p in d["sintomas"].items() if s in mem}
        match = sum(pres.values())
        if match < UMBRAL:
            continue
        contra = d.get("excluye", set()) & mem
        cert = d["cf"] * match * 0.5 ** len(contra)
        en_etapa = etapa in ETAPAS_CLAVE.get(d["id"], ())
        urg = cert * FACTOR_SEV.get(severidad, 1.0) * (1.1 if incidencia >= 30 else 1.0) * (1.1 if en_etapa else 1.0)
        nivel = "🔴 Alta" if (urg >= .6 or d.get("alerta")) else "🟠 Media" if urg >= .4 else "🟢 Monitoreo"
        falta = [SINTOMAS[s] for s in sorted((x for x in d["sintomas"] if x not in mem), key=lambda x: -d["sintomas"][x])[:3]]
        expl = [f"Coincide {match:.0%} del cuadro típico ({', '.join(SINTOMAS[s] for s in pres)})."]
        if contra: expl.append("⚠️ Síntomas que lo contradicen: " + ", ".join(SINTOMAS[s] for s in contra) + " (certeza ÷2 por cada uno).")
        if en_etapa: expl.append(f"La etapa «{etapa}» es crítica para este problema (+10 % de urgencia).")
        if incidencia >= 30: expl.append("Incidencia ≥ 30 %: urgencia aumentada.")
        out.append(dict(d=d, certeza=round(cert, 2), nivel=nivel, falta=falta, expl=expl, confianza=etiqueta(cert)))
    return sorted(out, key=lambda r: -r["certeza"])[:maximo]

def informe(ctx, sint, res):
    """Informe en Markdown."""
    L = ["# Informe de diagnóstico fitosanitario", "",
         f"- **Fecha:** {ctx['fecha']}  \n- **Lote:** {ctx['lote']}  \n- **Técnico:** {ctx['tecnico'] or '—'}",
         f"- **Cultivo:** {ctx['cultivo_txt']} {ctx['variedad']}  \n- **Etapa:** {ctx['etapa']}  \n- **Severidad:** {ctx['sev']} · **Incidencia:** {ctx['inc']}%",
         "", "**Síntomas observados:** " + ", ".join(SINTOMAS[s] for s in sint), ""]
    for i, r in enumerate(res, 1):
        d = r["d"]
        L += [f"## {i}. {d['nombre']}", f"Certeza {r['certeza']:.0%} ({r['confianza']}) · Prioridad {r['nivel']}", "", d["desc"], ""]
        if d.get("alerta"): L += [f"> **ALERTA:** {d['alerta']}", ""]
        L += [f"- {m}" for m in d["manejo"]] + ["", f"*Fuente: {d['fuente']}*", ""]
    return "\n".join(L + ["---", "Apoyo a la decisión: validar productos y dosis con un ingeniero agrónomo y la etiqueta registrada en SENASA."])

# ======= SERVICIOS =======

DB = os.getenv("AGRODIAG_DB", "agrodiag.db")  # En Streamlit Cloud el disco es temporal: exporta el CSV.

@contextmanager
def _db():
    c = sqlite3.connect(DB)
    try:
        c.execute("""CREATE TABLE IF NOT EXISTS consultas(id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, lote TEXT, tecnico TEXT,
                     cultivo TEXT, variedad TEXT, etapa TEXT, severidad TEXT, incidencia INT, sintomas TEXT, diagnostico TEXT, certeza REAL)""")
        yield c
        c.commit()
    finally:
        c.close()

def guardar(ctx, sint, r):
    with _db() as c:
        c.execute("INSERT INTO consultas(fecha,lote,tecnico,cultivo,variedad,etapa,severidad,incidencia,sintomas,diagnostico,certeza) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (datetime.now().strftime("%Y-%m-%d %H:%M"), ctx["lote"], ctx["tecnico"], ctx["cultivo_txt"], ctx["variedad"], ctx["etapa"],
                   ctx["sev"], ctx["inc"], ", ".join(SINTOMAS[s] for s in sint), r["d"]["nombre"], r["certeza"]))

def cargar_historial():
    with _db() as c:
        return pd.read_sql("SELECT * FROM consultas ORDER BY id DESC", c)

def borrar_historial():
    with _db() as c:
        c.execute("DELETE FROM consultas")

# ---------------- IA ----------------
class IAError(Exception):
    pass

def _secreto(nombre):
    try:
        return st.secrets.get(nombre) or os.getenv(nombre)
    except Exception:
        return os.getenv(nombre)

URL = "https://api.groq.com/openai/v1/chat/completions"
MODELOS = [m for m in [_secreto("GROQ_MODEL"), "qwen/qwen3.8-27b", "qwen/qwen3.6-27b", "meta-llama/llama-4-scout-17b-16e-instruct"] if m]
def ia_disponible():
    return bool(_secreto("GROQ_API_KEY"))

def _preparar(img):
    from PIL import Image
    im = Image.open(io.BytesIO(img)).convert("RGB"); im.thumbnail((1024, 1024))
    b = io.BytesIO(); im.save(b, "JPEG", quality=85)
    return base64.b64encode(b.getvalue()).decode()

def extraer_sintomas(img):
    import requests
    key = _secreto("GROQ_API_KEY")
    if not key: raise IAError("Falta GROQ_API_KEY. Agrégala en Settings → Secrets de Streamlit.")
    if len(img) > 8_000_000: raise IAError("La foto supera 8 MB. Usa una imagen más liviana.")
    try: b64 = _preparar(img)
    except Exception: raise IAError("No se pudo leer la imagen. Prueba con otra foto JPG o PNG.")
    cat = "\n".join(f"- {k}: {v}" for k, v in SINTOMAS.items())
    prompt = ("Eres fitopatólogo de palta y cítricos. Marca SOLO los síntomas claramente visibles en la foto, "
              f"usando estas claves exactas:\n{cat}\nResponde SOLO con JSON: " '{"sintomas": [claves], "observacion": "1-2 frases"}. '
              "Si no hay planta o no se ve claro, sintomas vacío.")
    msg = [{"role": "user", "content": [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}]
    ultimo = "sin respuesta"
    for modelo in MODELOS:
        try:
            r = requests.post(URL, headers={"Authorization": f"Bearer {key}"}, timeout=60,
                              json={"model": modelo, "messages": msg, "temperature": 0, "max_tokens": 1500})
        except requests.RequestException:
            raise IAError("No hay conexión con el servicio de IA. Reintenta en unos minutos.")
        if r.status_code == 200:
            try:
                txt = re.sub(r"<think>.*?</think>", "", r.json()["choices"][0]["message"]["content"], flags=re.S)
                j = json.loads(re.findall(r"\{.*\}", txt, re.S)[-1])
                return [x for x in j.get("sintomas", []) if x in SINTOMAS], j.get("observacion", "")
            except Exception:
                ultimo = f"{modelo}: respuesta con formato inesperado"; continue
        if r.status_code in (401, 403): raise IAError("La API key de Groq no es válida o no tiene permiso.")
        if r.status_code == 429: raise IAError("Se alcanzó el límite de uso de la IA. Espera un momento y reintenta.")
        ultimo = f"{modelo}: HTTP {r.status_code}"
    raise IAError(f"Ningún modelo pudo analizar la foto ({ultimo}).")

# ======= INTERFAZ =======
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:wght@600;700&display=swap');
.block-container{padding-top:1.4rem;max-width:1180px}
.hero{background:linear-gradient(115deg,#173f2a,#4b6b1f);color:#fff;padding:24px 30px;border-radius:12px;margin-bottom:18px}
.hero h1{font-family:'Fraunces',serif;font-size:2rem;margin:0;color:#fff;padding:0}
.hero p{margin:6px 0 0;opacity:.92;max-width:70ch}
.card{border:1px solid rgba(128,128,128,.28);border-left:6px solid var(--c);border-radius:10px;padding:16px 20px;margin:14px 0 6px;background:rgba(128,128,128,.07)}
.dx{font-family:'Fraunces',serif;font-size:1.2rem;font-weight:700}
.sub{opacity:.75;font-size:.9rem;margin:4px 0 8px}
.bar{background:rgba(128,128,128,.25);border-radius:6px;height:10px;overflow:hidden}.bar div{height:100%}
.badge{float:right;font-size:.8rem;font-weight:600;border:1px solid rgba(128,128,128,.4);border-radius:12px;padding:2px 10px}
</style>""", unsafe_allow_html=True)

st.markdown("""<div class="hero"><h1>🥑 AgroDiag · Palta y cítricos</h1>
<p>Marca los síntomas que ves en campo y obtén un diagnóstico fitosanitario explicado, con manejo recomendado y un informe descargable.</p></div>""", unsafe_allow_html=True)

# ---------------- Barra lateral ----------------
with st.sidebar:
    st.header("📋 Datos de la consulta")
    ctx = dict(lote=st.text_input("Lote / fundo", "Lote 1").strip() or "Sin nombre", tecnico=st.text_input("Técnico").strip(), fecha=str(date.today()))
    cult = st.radio("Cultivo", ["Palta", "Cítricos", "No sé"], horizontal=True)
    ctx["cultivo"] = {"Palta": P, "Cítricos": C, "No sé": None}[cult]; ctx["cultivo_txt"] = cult
    ctx["variedad"] = st.text_input("Variedad", "Hass" if cult == "Palta" else "").strip()
    ctx["etapa"] = st.selectbox("Etapa fenológica", ETAPAS)
    ctx["sev"] = st.select_slider("Severidad del daño", ["Leve", "Moderada", "Severa"], "Moderada")
    ctx["inc"] = st.slider("Incidencia (% de plantas afectadas)", 0, 100, 10)
    if cult == "No sé": st.caption("Sin cultivo definido se evalúan palta y cítricos a la vez.")
    st.divider(); st.caption("Apoyo a la decisión. Valida productos y dosis con un ingeniero agrónomo y la etiqueta SENASA.")

CASOS = {"Tristeza del palto": ["raices_podridas", "marchitez", "clorosis", "mal_drenaje"], "Antracnosis": ["manchas_necroticas", "pudricion_pedunculo", "alta_humedad"],
         "Arañita roja": ["bronceado", "presencia_acaros", "defoliacion"], "Mosca de la fruta": ["picaduras_fruto", "caida_frutos"]}
def caso(n):
    for k in SINTOMAS: st.session_state[k] = k in CASOS[n]
def limpiar():
    for k in SINTOMAS: st.session_state[k] = False
    st.session_state.pop("res", None)
def analizar_foto():
    st.session_state["ia_error"] = st.session_state["ia_obs"] = None
    try:
        det, obs = extraer_sintomas(st.session_state["foto"].getvalue())
        for k in SINTOMAS: st.session_state[k] = k in det
        st.session_state["ia_obs"] = obs or "No se detectaron síntomas claros."
    except IAError as e:
        st.session_state["ia_error"] = str(e)
    except Exception:
        st.session_state["ia_error"] = "Error inesperado al analizar la foto. Reintenta con otra imagen."

t1, t2, t3, t4, t5 = st.tabs(["🔍 Diagnóstico", "📷 Foto (IA)", "📚 Fichas técnicas", "🗂️ Historial", "ℹ️ Método"])

# ---------------- Diagnóstico ----------------
with t1:
    c = st.columns([1.1, 1, 1, 1, 1]); c[0].markdown("**Ejemplos rápidos**")
    for col, n in zip(c[1:], CASOS): col.button(n, on_click=caso, args=(n,), width="stretch")
    cols = st.columns(2)
    for i, (g, items) in enumerate(GRUPOS.items()):
        with cols[i % 2].container(border=True):
            st.markdown(f"**{g}**")
            for k, v in items.items(): st.checkbox(v, key=k)
    sint = [k for k in SINTOMAS if st.session_state.get(k)]
    m = st.columns(4); m[0].metric("Síntomas marcados", len(sint)); m[1].metric("Severidad", ctx["sev"]); m[2].metric("Incidencia", f"{ctx['inc']}%"); m[3].metric("Etapa", ctx["etapa"])
    b1, b2 = st.columns([4, 1])
    if b1.button("🔎 Diagnosticar", type="primary", width="stretch", disabled=not sint, help="Marca al menos un síntoma" if not sint else None):
        st.session_state["res"] = (diagnosticar(sint, ctx["cultivo"], ctx["sev"], ctx["inc"], ctx["etapa"]), list(sint), dict(ctx))
    b2.button("🧹 Limpiar", on_click=limpiar, width="stretch")
    if "res" in st.session_state:
        res, ssint, cx = st.session_state["res"]
        if not res: st.warning("Con estos síntomas no hay un diagnóstico confiable. Agrega síntomas más específicos o revisa el cultivo seleccionado.")
        for i, r in enumerate(res):
            d, p = r["d"], int(r["certeza"] * 100)
            col = "#16a34a" if p >= 70 else "#f59e0b" if p >= 45 else "#ef4444"
            st.markdown(f'<div class="card" style="--c:{col}"><span class="badge">Prioridad: {r["nivel"]}</span><div class="dx">{d["nombre"]}</div>'
                        f'<div class="sub">{d["desc"]}</div><div class="bar"><div style="width:{p}%;background:{col}"></div></div>'
                        f'<div class="sub">Certeza {p}% · confianza {r["confianza"].lower()}</div></div>', unsafe_allow_html=True)
            if d.get("alerta"): st.error(d["alerta"])
            with st.expander("💊 Manejo recomendado", expanded=(i == 0)):
                for x in d["manejo"]: st.markdown(f"- {x}")
                if r["falta"]: st.info("Para confirmar, revisa: " + ", ".join(r["falta"]) + ".")
            with st.expander("🧠 ¿Por qué este diagnóstico?"):
                for e in r["expl"]: st.markdown(f"- {e}")
                st.caption("Fuentes: " + d["fuente"] + ("  ·  ⚠️ ficha sin fuente específica" if d["evidencia"] == "general" else ""))
        if res:
            a, b = st.columns(2)
            if a.button("💾 Guardar en historial", width="stretch"):
                try: guardar(cx, ssint, res[0]); st.success("Consulta guardada en el historial.")
                except Exception as e: st.error(f"No se pudo guardar: {e}")
            b.download_button("📄 Descargar informe", informe(cx, ssint, res), f"informe_{cx['lote'].replace(' ', '_')}.md", mime="text/markdown", width="stretch")

# ---------------- Foto ----------------
with t2:
    st.markdown("### La IA propone síntomas y el sistema experto decide")
    if not ia_disponible(): st.warning("La IA no está configurada: define `GROQ_API_KEY` en Secrets. El diagnóstico manual sigue disponible.")
    st.file_uploader("Foto de hoja, fruto o tronco (JPG, PNG o WEBP, máx. 8 MB)", type=["jpg", "jpeg", "png", "webp"], key="foto")
    if st.session_state.get("foto"):
        st.image(st.session_state["foto"], width=340)
        st.button("🤖 Analizar con IA", type="primary", on_click=analizar_foto, disabled=not ia_disponible())
    if st.session_state.get("ia_error"): st.error(f"No se pudo analizar: {st.session_state['ia_error']}")
    if st.session_state.get("ia_obs"): st.success(f"👁️ La IA observa: {st.session_state['ia_obs']}\n\nLos síntomas se marcaron en la pestaña Diagnóstico: revísalos y pulsa Diagnosticar.")

# ---------------- Fichas ----------------
with t3:
    f1, f2 = st.columns([1, 2])
    fc = f1.radio("Cultivo", ["Todos", "Palta", "Cítricos"], horizontal=True, key="fc")
    q = f2.text_input("Buscar", placeholder="Ej.: mosca, hongo, boro…", key="fq").lower()
    lista = [d for d in DX if (fc == "Todos" or (P if fc == "Palta" else C) in d["cultivos"]) and (q in d["nombre"].lower() or q in d["desc"].lower())]
    if not lista: st.info("No hay fichas que coincidan con el filtro.")
    else:
        sel = st.selectbox(f"Enfermedad, plaga o desorden ({len(lista)})", [d["nombre"] for d in lista]); d = next(x for x in lista if x["nombre"] == sel)
        st.markdown(f"**Cultivo:** {', '.join('Palta' if x == P else 'Cítricos' for x in sorted(d['cultivos']))}  \n{d['desc']}")
        if d.get("alerta"): st.error(d["alerta"])
        st.markdown("**Síntomas y peso en el diagnóstico**")
        st.dataframe(pd.DataFrame([{"Síntoma": SINTOMAS[k], "Peso": v} for k, v in d["sintomas"].items()]), hide_index=True, width="stretch",
                     column_config={"Peso": st.column_config.ProgressColumn("Peso", min_value=0, max_value=1, format="percent")})
        st.markdown("**Manejo**")
        for x in d["manejo"]:
            st.markdown(f"- {x}")
        st.caption("Fuentes: " + d["fuente"] + ("  ·  ⚠️ ficha sin fuente específica" if d["evidencia"] == "general" else ""))

# ---------------- Historial ----------------
with t4:
    try: df = cargar_historial()
    except Exception as e: df = None; st.error(f"No se pudo leer el historial: {e}")
    if df is not None and df.empty: st.info("Aún no hay consultas. Haz un diagnóstico y pulsa «Guardar en historial».")
    elif df is not None:
        k = st.columns(3); k[0].metric("Consultas", len(df)); k[1].metric("Lotes", df["lote"].nunique()); k[2].metric("Certeza media", f"{df['certeza'].mean():.0%}")
        st.markdown("**Diagnósticos más frecuentes**"); st.bar_chart(df["diagnostico"].value_counts().head(8), horizontal=True)
        st.dataframe(df.drop(columns="id"), hide_index=True, width="stretch")
        d1, d2 = st.columns(2)
        d1.download_button("⬇️ Exportar CSV", df.to_csv(index=False), "historial_agrodiag.csv", mime="text/csv", width="stretch")
        with d2.popover("🗑️ Borrar historial", width="stretch"):
            st.warning("Se eliminarán todas las consultas. No se puede deshacer.")
            if st.button("Sí, borrar todo", type="primary"): borrar_historial(); st.rerun()
        st.caption("En Streamlit Cloud el almacenamiento es temporal: exporta el CSV para conservar tus datos.")

# ---------------- Método ----------------
with t5:
    st.markdown("""### Cómo se calcula el diagnóstico
1. Cada problema tiene **síntomas con peso** (suman 100 %) y una **certeza máxima** según la solidez de su fuente.
2. **Certeza = certeza máxima × peso de los síntomas presentes.** Si aparecen síntomas que lo contradicen, se divide entre 2 por cada uno.
3. La **prioridad** combina la certeza con la severidad, la incidencia y la etapa fenológica. Las plagas cuarentenarias siempre son prioridad alta.
4. Solo se muestran problemas con al menos 35 % de coincidencia, máximo cinco.

### Límites
Es una herramienta de apoyo, no reemplaza el análisis de laboratorio ni a un ingeniero agrónomo. Las fichas marcadas con ⚠️ usan criterio técnico general y deben respaldarse con una fuente específica.""")
    st.caption(f"{len(DX)} problemas · {len(SINTOMAS)} síntomas en la base de conocimiento.")
