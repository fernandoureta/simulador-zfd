# -*- coding: utf-8 -*-
"""
Simulador de intervención territorial.

Por defecto recalcula el modelo completo de la tesis al agregar un establecimiento
(2SFCA, rango percentil, IFO e IDH con coeficientes congelados; ver sim_2sfca.py).
En "Opciones avanzadas" se puede usar el modelo simplificado de la sección 3.11
(reducción fija con decaimiento lineal; ver sim_core.py).

Dos criterios de ubicación:
  · Donde más se necesita: centroide de la ZFD-A con mayor IDH de la comuna.
  · Donde más personas rescata: centroide de la zona de la comuna que saca más personas de la falla.
"""
import os

import folium
import geopandas as gpd
import numpy as np
import pandas as pd
import streamlit as st
from branca.element import MacroElement
from jinja2 import Template

import sim_core as sc
import sim_2sfca as s2

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")

# Misma paleta y nombres que la portada
COLORES = {"ZFD-A": "#E2434A", "ZFD-B": "#F27186", "LL": "#2F6FA8", "Resto": "#1E293B"}
OPACIDAD = {"ZFD-A": 0.88, "ZFD-B": 0.80, "LL": 0.50, "Resto": 0.30}
CATEGORIA = {"ZFD-A": "ZFD-A · exclusión periférica", "ZFD-B": "ZFD-B · sustitución privada",
             "LL": "Acceso adecuado", "Resto": "Sin falla doble"}
VERDE, NARANJO = "#3FD07E", "#F5A524"
TILES_URL = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}"
TILES_ATTR = "Esri, HERE, Garmin, &copy; OpenStreetMap contributors"

TIPOS_UI = {  # etiqueta del botón → clave de sim_core.TIPOS
    "CESFAM": "CESFAM (primaria, radio 1,5 km)",
    "SAPU / SAR": "SAPU / SAR (urgencia, radio 2 km)",
    "Hospital": "Hospital (radio 5 km)",
}
NOMBRE = {"primaria": "CESFAM", "urgencia": "SAPU/SAR", "hospital": "hospital"}
UBICACION = {"Donde más se necesita": "afectada", "Donde más personas rescata": "impacto"}
TAMANOS = {"Pequeño": "p25", "Mediano": "mediana", "Grande": "p75"}
ADJETIVO = {"p25": "pequeño", "mediana": "mediano", "p75": "grande"}
MODELOS = {"2SFCA recalculado (recomendado)": "2sfca", "Simplificado (sección 3.11 de la tesis)": "simple"}
NIVELES_ORDEN = [("hospital", "Hospital"), ("primaria", "At. primaria"), ("urgencia", "Urgencia")]

miles = lambda x: f"{int(round(x)):,}".replace(",", ".")
dec = lambda x, k=3: f"{x:.{k}f}".replace(".", ",")
signo = lambda x, k=3: f"{x:+.{k}f}".replace(".", ",").replace("-", "−")


# ── Estilo ─────────────────────────────────────────────────────────────────────
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;700&display=swap');
.stApp { font-family: 'Inter', sans-serif; }
.block-container { max-width: 1560px; padding-top: 3.2rem; padding-bottom: 1.5rem; }
.sim-kicker { font-family:'JetBrains Mono',monospace; font-size:10.5px; letter-spacing:.2em;
  text-transform:uppercase; color:#8090A8; margin:0 0 .2rem; }
.sim-title { font-size:24px; line-height:1.2; font-weight:800; color:#F1F5F9; letter-spacing:-.5px; margin:0 0 .5rem; }
.sim-head { font-size:21px; line-height:1.3; font-weight:700; color:#F1F5F9; margin:.3rem 0 .25rem; }
.sim-head .verde { color:#3FD07E; } .sim-head .rojo { color:#F27186; }
.sim-sub { font-size:12.5px; color:#8FA0B8; margin-bottom:.6rem; }
.kpis { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin:.1rem 0 .7rem; }
.kpi { background:linear-gradient(160deg,#101728 0%,#0B101C 100%); border:1px solid #1B2740;
  border-radius:14px; padding:11px 13px; }
.kpi .v { font-family:'JetBrains Mono',monospace; font-size:26px; font-weight:700; color:#F1F5F9; line-height:1; }
.kpi .v.verde { color:#3FD07E; }
.kpi .l { font-size:9.5px; color:#7A8AA3; margin-top:7px; text-transform:uppercase; letter-spacing:.12em; }
.card { background:#0B101C; border:1px solid #1B2740; border-radius:14px; padding:12px 14px; margin-bottom:.6rem; }
.card .tit { font-size:13.5px; font-weight:700; color:#E2E8F0; margin:0 0 .35rem; }
.card .linea { font-size:12.5px; color:#CBD5E1; margin-bottom:.55rem; }
.chip { display:inline-block; font-size:10.5px; font-weight:700; border-radius:20px; padding:1px 9px; margin-left:6px; }
.chip.ok { background:rgba(63,208,126,.15); color:#3FD07E; } .chip.no { background:rgba(242,113,134,.15); color:#F27186; }
.barra { display:flex; align-items:center; gap:8px; font-size:11.5px; margin:5px 0; }
.barra .nm { width:86px; color:#94A3B8; }
.barra .tr { flex:1; height:9px; background:#1E293B; border-radius:5px; position:relative; overflow:hidden; }
.barra .a { position:absolute; left:0; top:0; height:9px; border-radius:5px; background:#7A8AA3; }
.barra .b { position:absolute; left:0; top:0; height:9px; border-radius:5px; background:#3FD07E; }
.barra .v { width:92px; text-align:right; color:#E2E8F0; font-family:'JetBrains Mono',monospace; font-size:11px; }
.nota { font-size:10.5px; color:#7A8AA3; margin-top:.45rem; line-height:1.4; }
.alerta { background:rgba(226,67,74,.12); border:1px solid rgba(226,67,74,.35); border-radius:12px;
  padding:10px 12px; font-size:12px; color:#F8C4C9; line-height:1.45; margin-bottom:.6rem; }
.alerta b { color:#FFE1E4; }
</style>
""",
    unsafe_allow_html=True,
)


# ── Datos y modelo ───────────────────────────────────────────────────────────
def firma_datos():
    """Tamaño y fecha de los archivos de datos. Va como argumento de las funciones con
    caché: si los datos cambian, Streamlit no reutiliza resultados calculados con los viejos."""
    rutas = [os.path.join(DATA_DIR, f) for f in ("zonas.parquet", "establecimientos.parquet")]
    return tuple((os.path.getsize(r), os.path.getmtime(r)) for r in rutas)


@st.cache_data
def cargar_datos(firma):
    zonas = gpd.read_parquet(os.path.join(DATA_DIR, "zonas.parquet"))
    estab = pd.read_parquet(os.path.join(DATA_DIR, "establecimientos.parquet"))
    return zonas, estab


@st.cache_resource
def modelo_2sfca(firma):
    z, e = cargar_datos(firma)
    return s2.Modelo2SFCA(z, e)


@st.cache_data
def mejor_2sfca(firma, grupo, comuna, capacidad):
    z, _ = cargar_datos(firma)
    return s2.mejor_ubicacion(z, modelo_2sfca(firma), grupo, comuna, capacidad)


@st.cache_data
def mejor_simple(firma, comuna, radio, red_max):
    z, _ = cargar_datos(firma)
    idx = sc.mejor_ubicacion(z, comuna, radio, red_max)
    return None if idx is None else int(z.index.get_loc(idx))


def selector(etiqueta, opciones, por_defecto, key):
    """Botones de selección única que nunca quedan vacíos: si se vuelve a pulsar el
    botón activo, se mantiene la opción anterior."""
    previo = key + "_previo"
    if st.session_state.get(key) not in opciones:
        st.session_state[key] = st.session_state.get(previo, por_defecto)
    st.session_state[previo] = st.session_state[key]

    def _mantener():
        if st.session_state[key] is None:
            st.session_state[key] = st.session_state[previo]

    valor = st.segmented_control(etiqueta, opciones, key=key, on_change=_mantener)
    return valor if valor is not None else st.session_state[previo]


def calcular(df, m, modelo, cfg, pos, capacidad):
    """Resultado de agregar el establecimiento en el centroide de la zona 'pos' (mismo formato en los dos modelos)."""
    if modelo == "2sfca":
        r = s2.simular(df, m, cfg["grupo"], pos, capacidad)
        r["d"] = np.sqrt((m.x - m.x[pos]) ** 2 + (m.y - m.y[pos]) ** 2)
        return r
    z = df.iloc[pos]
    r = sc.simular(df, float(z["lat"]), float(z["lon"]), cfg["radio"], cfg["reduccion_max"])
    r.update(entran=np.zeros(len(df), bool), n_entran=0, rango_nuevo=None, empeoran=0, max_empeora=0.0)
    return r


class Conmutador(MacroElement):
    """Botones Antes / Después dentro del mapa: muestran u ocultan la capa del resultado sin recargar."""
    _template = Template("""
{% macro script(this, kwargs) %}
(function() {
  var mapa = {{ this._parent.get_name() }};
  var capa = {{ this.capa }};
  var ctl = L.control({position: 'topright'});
  ctl.onAdd = function() {
    var d = L.DomUtil.create('div', 'conmutador');
    d.innerHTML = '<span data-v="antes">Antes</span><span data-v="despues" class="on">Después</span>';
    L.DomEvent.disableClickPropagation(d);
    d.addEventListener('click', function(e) {
      var v = e.target.getAttribute('data-v'); if (!v) return;
      d.querySelectorAll('span').forEach(function(s) { s.classList.toggle('on', s === e.target); });
      if (v === 'antes') { mapa.removeLayer(capa); } else { mapa.addLayer(capa); }
    });
    return d;
  };
  ctl.addTo(mapa);
})();
{% endmacro %}
""")

    def __init__(self, capa):
        super().__init__()
        self._name = "Conmutador"
        self.capa = capa.get_name()


CSS_MAPA = """
<style>
.leaflet-tile-pane { filter: brightness(.6) saturate(.55) contrast(1.08); }
.leaflet-container { background: #080B14; font-family: Inter, sans-serif; }
.conmutador { display:flex; background:rgba(8,11,20,.9); border:1px solid rgba(148,163,184,.3);
  border-radius:10px; overflow:hidden; font-size:14px; box-shadow:0 8px 24px rgba(0,0,0,.5); }
.conmutador span { padding:8px 18px; color:#94A3B8; cursor:pointer; user-select:none; }
.conmutador span.on { background:#3FD07E; color:#04130A; font-weight:700; }
.conmutador span[data-v="antes"].on { background:#475569; color:#fff; }
path.circulo-radio { pointer-events: none !important; }
.est { width:7px; height:7px; border-radius:50%; background:#E2E8F0; opacity:.85; border:1px solid #0B101C; box-sizing:border-box; }
.afectada { width:16px; height:16px; border-radius:50%; background:#94A3B8; border:3px solid #fff; box-sizing:border-box; }
.nuevo { width:30px; height:30px; border-radius:50%; background:#3FD07E; color:#04130A; font:800 22px/24px Inter,sans-serif;
  text-align:center; border:3px solid #fff; box-sizing:border-box; box-shadow:0 0 0 7px rgba(63,208,126,.28); }
.leyenda-mapa { position:absolute; left:14px; bottom:14px; z-index:900; background:rgba(8,11,20,.86);
  border:1px solid rgba(148,163,184,.18); border-radius:12px; padding:10px 13px; font-size:12px;
  color:#CBD5E1; line-height:1.85; box-shadow:0 8px 30px rgba(0,0,0,.5); }
.leyenda-mapa .fila { display:flex; align-items:center; gap:8px; }
.leyenda-mapa .caja { width:11px; height:11px; border-radius:3px; flex-shrink:0; }
.leyenda-mapa .punto { width:10px; height:10px; border-radius:50%; flex-shrink:0; box-sizing:border-box; }
.leyenda-mapa .sep { height:1px; background:rgba(148,163,184,.16); margin:5px 0; }
</style>
"""

TOOLTIP_CSS = ("background:rgba(8,11,20,.94); color:#E2E8F0; border:1px solid rgba(148,163,184,.22);"
               "border-radius:10px; padding:9px 11px; font-family:Inter,sans-serif; font-size:12px;")


try:
    firma = firma_datos()
    df, estab = cargar_datos(firma)
    m2 = modelo_2sfca(firma)
    comunas = sorted(df.loc[df["tipo"] == "ZFD-A", "COMUNA"].dropna().unique())

    izq, der = st.columns([1, 1.9], gap="medium")

    # ── Controles ────────────────────────────────────────────────────────────
    with izq:
        st.markdown('<div class="sim-kicker">Simulador · Gran Santiago</div>'
                    '<div class="sim-title">¿Dónde abrir un establecimiento?</div>', unsafe_allow_html=True)
        comuna = st.selectbox("Comuna", comunas, index=comunas.index("Maipú") if "Maipú" in comunas else 0,
                              key="comuna")
        tipo_ui = selector("Establecimiento", list(TIPOS_UI), "CESFAM", "tipo")
        ubic_ui = selector("¿Dónde ubicarlo?", list(UBICACION), "Donde más se necesita", "ubicacion")

        cfg = sc.TIPOS[TIPOS_UI[tipo_ui]]
        grupo, radio, red_max = cfg["grupo"], cfg["radio"], cfg["reduccion_max"]

        with st.expander("Opciones avanzadas"):
            modelo = MODELOS[st.radio("Modelo de cálculo", list(MODELOS), index=0, key="modelo")]
            tam = TAMANOS[st.radio("Capacidad del nuevo establecimiento", list(TAMANOS), index=1, horizontal=True,
                                   key="tam", disabled=modelo == "simple",
                                   help="Percentil 25, mediana o percentil 75 de los establecimientos "
                                        "del mismo tipo que ya existen en el Gran Santiago.")]
            capacidad = m2.cap[grupo][tam]
            if modelo == "2sfca":
                valor = dec(capacidad, 1) if grupo == "hospital" else miles(capacidad)
                st.caption(f"Capacidad: {valor} {s2.UNIDADES[grupo]}.")
            else:
                st.caption(f"Reducción fija del IFO: {dec(red_max, 2)} a distancia cero, que baja hasta 0 en el "
                           f"borde del radio ({dec(radio / 1000, 1)} km).")

    nombre, nivel = NOMBRE[grupo], sc.NIVELES[grupo]
    un_est = f"un {nombre}" + (f" {ADJETIVO[tam]}" if modelo == "2sfca" else "")
    Un_est = "U" + un_est[1:]

    # ── Ubicación y cálculo ──────────────────────────────────────────────────
    pos_afect = int(df.index.get_loc(sc.zona_mas_afectada(df, comuna)))
    pos_imp = mejor_2sfca(firma, grupo, comuna, capacidad) if modelo == "2sfca" else mejor_simple(firma, comuna, radio, red_max)
    criterio = UBICACION[ubic_ui]
    sin_impacto = criterio == "impacto" and pos_imp is None
    pos_col = pos_imp if (criterio == "impacto" and pos_imp is not None) else pos_afect

    res = calcular(df, m2, modelo, cfg, pos_col, capacidad)
    zona_col, zona_afect = df.iloc[pos_col], df.iloc[pos_afect]
    lat_col, lon_col = float(zona_col["lat"]), float(zona_col["lon"])
    salen, pob_salen = res["n_rescata"], res["pob_rescata"]
    pob_mejora = int(df["n_per"].values[res["dentro"]].sum())
    idh_sim = res["idh_sim"]

    estab_grupo = estab[estab["tipo_grupo"] == grupo].dropna(subset=["Latitud", "Longitud"])
    d_est = sc.dist_m(lat_col, lon_col, estab_grupo["Latitud"].values, estab_grupo["Longitud"].values)
    n_exist = int((d_est <= radio).sum())

    # ── Resultado (columna izquierda) ────────────────────────────────────────
    with izq:
        if salen > 0:
            frase = f'{Un_est} en {comuna} saca de la falla a <span class="verde">{miles(pob_salen)} personas</span>'
        elif sin_impacto:
            frase = f'En {comuna}, {un_est} <span class="rojo">no saca zonas de la falla</span> en ninguna ubicación'
        else:
            frase = f'{Un_est} en la zona más afectada de {comuna} <span class="rojo">no saca zonas de la falla</span>'
        if sin_impacto:
            sub = "Se muestra la zona más afectada de la comuna"
        elif pos_col == pos_afect:
            sub = "Ubicado en la zona más afectada de la comuna (mayor IDH)"
        else:
            sub = "Ubicado donde más personas saca de la falla"
        st.markdown(
            f'<div class="sim-head">{frase}</div>'
            f'<div class="sim-sub">{sub} · radio {dec(radio / 1000, 1)} km</div>'
            f'<div class="kpis">'
            f'<div class="kpi"><div class="v{" verde" if salen else ""}">{salen}</div>'
            f'<div class="l">{"zona sale" if salen == 1 else "zonas salen"} de la falla</div></div>'
            f'<div class="kpi"><div class="v">{miles(pob_mejora)}</div><div class="l">personas mejoran su acceso</div></div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        # ¿Puede salir la zona más afectada solo con este nivel de atención?
        techo = (1 - float(zona_afect[f"rank_{grupo}"])) / 3
        idh_af0, idh_af1 = float(zona_afect["IDH"]), float(idh_sim[pos_afect])
        if idh_af1 > 0 and idh_af0 > techo:
            st.markdown(
                f'<div class="alerta">La zona más afectada de {comuna} (IDH {signo(idh_af0)}) <b>no puede salir de la '
                f'falla solo con {nivel}</b>: aunque su {nivel} pasara a ser la mejor de Santiago, su IFO bajaría '
                f'como máximo {dec(techo, 2)}. Le falla más de un nivel de atención.</div>',
                unsafe_allow_html=True,
            )

        # ¿Qué pasa donde se instala?
        idh0, idh1 = float(zona_col["IDH"]), float(idh_sim[pos_col])
        if zona_col["tipo"] == "ZFD-A":
            chip = ('<span class="chip ok">sale de la falla</span>' if idh1 <= 0
                    else '<span class="chip no">sigue en falla</span>')
            linea = f"Zona {int(zona_col['ID_ZONA'])} · IDH {signo(idh0)} → {signo(idh1)} {chip}"
        else:
            linea = (f"Zona {int(zona_col['ID_ZONA'])} · no está en falla doble; desde aquí el {nombre} "
                     "alcanza a zonas vecinas que están cerca del umbral.")
        barras = ""
        for g, etiqueta in NIVELES_ORDEN:
            antes = float(zona_col[f"rank_{g}"])
            despues = float(res["rango_nuevo"][pos_col]) if (res["rango_nuevo"] is not None and g == grupo) else None
            verde = f'<span class="b" style="width:{despues * 100:.0f}%"></span>' if despues is not None else ""
            txt = f"{dec(antes, 2)} → {dec(despues, 2)}" if despues is not None else dec(antes, 2)
            barras += (f'<div class="barra"><span class="nm">{etiqueta}</span><span class="tr">{verde}'
                       f'<span class="a" style="width:{antes * 100:.0f}%"></span></span><span class="v">{txt}</span></div>')
        if modelo == "2sfca":
            nota = ("Acceso de la zona comparado con el resto de Santiago (0 = el peor, 1 = el mejor). "
                    + (f"En el radio ya hay {n_exist} {'establecimiento' if n_exist == 1 else 'establecimientos'} "
                       "de este tipo y el cálculo los considera." if n_exist
                       else "No hay otros establecimientos de este tipo en el radio."))
        else:
            nota = ("Acceso de la zona comparado con el resto de Santiago (0 = el peor, 1 = el mejor). "
                    "El modelo simplificado no recalcula estos valores: resta una reducción fija al IFO.")
        st.markdown(f'<div class="card"><div class="tit">¿Qué pasa donde se instala?</div>'
                    f'<div class="linea">{linea}</div>{barras}<div class="nota">{nota}</div></div>',
                    unsafe_allow_html=True)

    # ── Mapa (columna derecha) ───────────────────────────────────────────────
    with der:
        mapa = folium.Map(location=[lat_col, lon_col], zoom_start=12, tiles=TILES_URL, attr=TILES_ATTR,
                          attributionControl=False)
        mapa.get_root().header.add_child(folium.Element(CSS_MAPA))
        media = max(radio * 1.2, 3000)
        dlat, dlon = media / 111_320, media / (111_320 * 0.832)
        sur, norte, oeste, este = lat_col - dlat, lat_col + dlat, lon_col - dlon, lon_col + dlon
        if pos_col != pos_afect:  # que también se vea la zona más afectada
            lat_a, lon_a = float(zona_afect["lat"]), float(zona_afect["lon"])
            m_lat, m_lon = 800 / 111_320, 800 / (111_320 * 0.832)
            sur, norte = min(sur, lat_a - m_lat), max(norte, lat_a + m_lat)
            oeste, este = min(oeste, lon_a - m_lon), max(este, lon_a + m_lon)
        mapa.fit_bounds([[sur, oeste], [norte, este]])

        base = df[["geometry", "tipo", "COMUNA"]].copy()
        base["t_cat"] = base["tipo"].map(CATEGORIA)
        base["t_per"] = [miles(x) for x in df["n_per"].fillna(0)]
        base["t_idh"] = [f"{signo(a)} → {signo(b)}" for a, b in zip(df["IDH"], idh_sim)]
        base["t_res"] = np.where(res["rescata"], "Sale de la falla",
                                 np.where(res["entran"], "Cruza el umbral (efecto del ranking)",
                                          np.where(df["tipo"].values == "ZFD-A", "Sigue en falla", "Sin cambio")))
        campos = ["COMUNA", "t_cat", "t_per", "t_idh", "t_res"]
        alias = ["Comuna", "Categoría", "Personas", "IDH antes → después", "Resultado"]

        def tooltip():
            return folium.GeoJsonTooltip(fields=campos, aliases=alias, localize=False, sticky=True, style=TOOLTIP_CSS)

        for tipo in ["Resto", "LL", "ZFD-B", "ZFD-A"]:
            sub_t = base[base["tipo"] == tipo]
            if sub_t.empty:
                continue
            folium.GeoJson(
                sub_t[["geometry"] + campos],
                style_function=lambda _f, t=tipo: {"fillColor": COLORES[t], "fillOpacity": OPACIDAD[t],
                                                   "color": "transparent", "weight": 0},
                tooltip=tooltip(),
            ).add_to(mapa)

        # Establecimientos existentes del mismo tipo (referencia)
        for _, e in estab_grupo.iterrows():
            folium.Marker(
                location=[float(e["Latitud"]), float(e["Longitud"])],
                icon=folium.DivIcon(html='<div class="est"></div>', icon_size=(7, 7), icon_anchor=(3, 3)),
                tooltip=folium.Tooltip(f"{e['EstablecimientoGlosa']} (existente)",
                                       style="font-family:Inter,sans-serif;font-size:12px;"),
            ).add_to(mapa)

        if pos_col != pos_afect:
            folium.Marker(
                location=[float(zona_afect["lat"]), float(zona_afect["lon"])],
                icon=folium.DivIcon(html='<div class="afectada"></div>', icon_size=(16, 16), icon_anchor=(8, 8)),
                tooltip=f"Zona más afectada de {comuna} (IDH {signo(idh_af0)})",
            ).add_to(mapa)

        # Capa "Después": zonas que salen, zonas que cruzan el umbral, radio y nuevo establecimiento
        despues = folium.FeatureGroup(name="Después", control=False).add_to(mapa)
        for mascara, color in [(res["rescata"], VERDE), (res["entran"], NARANJO)]:
            if mascara.any():
                folium.GeoJson(
                    base[mascara][["geometry"] + campos],
                    style_function=lambda _f, c=color: {"fillColor": c, "fillOpacity": 0.92,
                                                        "color": "#ffffff", "weight": 1},
                    tooltip=tooltip(),
                ).add_to(despues)
        folium.Circle(location=[lat_col, lon_col], radius=radio, color=VERDE, weight=2, fill=True,
                      fill_color=VERDE, fill_opacity=0.06, className="circulo-radio").add_to(despues)
        folium.Marker(
            location=[lat_col, lon_col],
            icon=folium.DivIcon(html='<div class="nuevo">+</div>', icon_size=(30, 30), icon_anchor=(15, 15)),
            tooltip=f"Nuevo {nombre} · radio {dec(radio / 1000, 1)} km",
        ).add_to(despues)
        Conmutador(despues).add_to(mapa)

        leyenda = (f'<div class="fila"><span class="caja" style="background:{COLORES["ZFD-A"]}"></span>{CATEGORIA["ZFD-A"]}</div>'
                   f'<div class="fila"><span class="caja" style="background:{COLORES["ZFD-B"]}"></span>{CATEGORIA["ZFD-B"]}</div>'
                   f'<div class="fila"><span class="caja" style="background:{COLORES["LL"]}"></span>{CATEGORIA["LL"]}</div>')
        if salen:
            leyenda += f'<div class="fila"><span class="caja" style="background:{VERDE}"></span>Sale de la falla</div>'
        if res["n_entran"]:
            leyenda += (f'<div class="fila"><span class="caja" style="background:{NARANJO}"></span>'
                        'Cruza el umbral (efecto del ranking)</div>')
        leyenda += (f'<div class="sep"></div><div class="fila"><span class="punto" style="background:{VERDE};'
                    f'border:2px solid #fff"></span>Nuevo {nombre}</div>'
                    f'<div class="fila"><span class="punto" style="background:#E2E8F0"></span>'
                    f'{nombre[0].upper() + nombre[1:]} existente</div>')
        if pos_col != pos_afect:
            leyenda += ('<div class="fila"><span class="punto" style="background:#94A3B8;border:2px solid #fff">'
                        '</span>Zona más afectada</div>')
        mapa.get_root().html.add_child(folium.Element(f'<div class="leyenda-mapa">{leyenda}</div>'))

        # Documento completo: el mapa llena el alto del marco (con _repr_html_ folium fija una proporción de 60 %).
        # st.iframe reemplaza a st.components.v1.html en versiones nuevas de Streamlit.
        html_mapa = mapa.get_root().render()
        if hasattr(st, "iframe"):
            st.iframe(html_mapa, height=640)
        else:
            st.components.v1.html(html_mapa, height=640)

    # ── Detalles técnicos ────────────────────────────────────────────────────
    with st.expander("Detalles técnicos"):
        t1, t2, t3, t4 = st.tabs(["Comparaciones", "Zonas ZFD-A del radio", "Efecto del ranking", "Nota metodológica"])

        with t1:
            filas = []
            for etiqueta, pos in [("Donde más se necesita", pos_afect), ("Donde más personas rescata", pos_imp)]:
                if pos is None:
                    filas.append({"Ubicación": etiqueta, "Zona": "ninguna útil", "Zonas que salen": 0,
                                  "Personas que salen": "0"})
                    continue
                r = calcular(df, m2, modelo, cfg, pos, capacidad)
                filas.append({"Ubicación": etiqueta, "Zona": str(int(df["ID_ZONA"].iloc[pos])),
                              "Zonas que salen": r["n_rescata"], "Personas que salen": miles(r["pob_rescata"])})
            st.markdown("**Los dos criterios de ubicación** (con el modelo elegido)")
            st.dataframe(pd.DataFrame(filas), hide_index=True)

            filas = []
            for etiqueta, mod in [("2SFCA recalculado", "2sfca"), ("Simplificado (sección 3.11)", "simple")]:
                r = calcular(df, m2, mod, cfg, pos_col, capacidad)
                filas.append({"Modelo": etiqueta, "Zonas que salen": r["n_rescata"],
                              "Personas que salen": miles(r["pob_rescata"]),
                              "Baja del IFO donde se instala": dec(float(df["IFO_v2"].iloc[pos_col] - r["ifo_sim"][pos_col]))})
            st.markdown("**Los dos modelos en este mismo punto**")
            st.dataframe(pd.DataFrame(filas), hide_index=True)

        with t2:
            zr = res["zfda_radio"]
            if zr.any():
                tabla = df.loc[zr, ["ID_ZONA", "COMUNA", "n_per", "IDH"]].copy()
                tabla["ID_ZONA"] = tabla["ID_ZONA"].astype("int64").astype(str)
                tabla["IDH después"] = idh_sim[zr]
                tabla["Distancia (km)"] = res["d"][zr] / 1000
                tabla["Sale de la falla"] = tabla["IDH después"] <= 0
                tabla = tabla.rename(columns={"ID_ZONA": "Zona", "COMUNA": "Comuna", "n_per": "Personas",
                                              "IDH": "IDH antes"})
                st.dataframe(
                    tabla.sort_values("IDH antes").set_index("Zona").style.format(
                        {"Personas": "{:,.0f}", "IDH antes": "{:+.3f}", "IDH después": "{:+.3f}",
                         "Distancia (km)": "{:.2f}"}, decimal=",", thousands="."),
                )
            else:
                st.info("No hay zonas ZFD-A dentro del radio.")

        with t3:
            if modelo == "2sfca":
                st.markdown(
                    "El IFO usa **percentiles**: mide el acceso de cada zona comparado con las demás. Cuando un "
                    "establecimiento nuevo mejora a las zonas de su radio, las de fuera **no pierden acceso real** "
                    "(su oferta en el 2SFCA no cambia), pero bajan un poco de posición. "
                    f"En este caso, {miles(res['empeoran'])} zonas suben su IDH como máximo {dec(res['max_empeora'], 4)}"
                    + (f", y {res['n_entran']} {'zona' if res['n_entran'] == 1 else 'zonas'} que estaban justo bajo "
                       "el umbral lo cruzan (en naranjo en el mapa)." if res["n_entran"] else ", y ninguna cruza el umbral.")
                )
            else:
                st.markdown("El modelo simplificado no recalcula los percentiles, así que no tiene efecto de ranking.")

        with t4:
            st.markdown(f"""
**Modelo 2SFCA recalculado (por defecto).** Agrega el establecimiento a la red de su nivel y repite el cálculo
del IFO de la tesis: (1) su capacidad se divide por la población dentro de su radio; (2) esa oferta se suma a las
zonas del radio; (3) se recalcula el percentil de cada zona entre las 1.636; (4) IFO = 1 − promedio de los
percentiles de hospital, atención primaria y urgencia; (5) IDH = IFO − ({dec(sc.B0, 4)} − {dec(abs(sc.B1), 4)} × IDS),
con los coeficientes congelados. Sin establecimientos nuevos reproduce exactamente el IFO de la tesis.
La capacidad del nuevo establecimiento es el percentil 25, la mediana o el percentil 75 de los existentes del mismo tipo.

**Modelo simplificado (sección 3.11 de la tesis).** Resta al IFO una reducción fija que baja linealmente con la
distancia hasta el borde del radio (CESFAM 0,10 · SAPU/SAR 0,08 · hospital 0,15), valores fijados por criterio.

**Ubicación.** *Donde más se necesita*: centroide de la zona ZFD-A con mayor IDH de la comuna.
*Donde más personas rescata*: se prueba el centroide de cada zona de la comuna y se elige el que saca más personas
de la falla. Una zona sale de la falla cuando su IDH queda en 0 o menos.

**Supuestos.** Las categorías LISA no se recalculan. La población no cambia de inscripción: se mide accesibilidad
potencial, no uso real. Es un modelo para comparar alternativas, no una predicción operacional.
""")

except FileNotFoundError as e:
    st.error(f"Archivo no encontrado: {e}")
    st.code("Ejecuta preparar_datos_simulador.py para generar los archivos de datos.")
