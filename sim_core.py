# -*- coding: utf-8 -*-
"""
sim_core.py: cálculo del simulador, separado de la interfaz para poder probarlo.

Modelo (sección 3.11 y Tabla 8 de la tesis):
  ΔIFO(zona i) = reduccion_max × max(0, 1 − d(i, nuevo) / radio)
  IDH'(i)      = IFO'(i) − (B0 + B1 × IDS(i))       coeficientes OLS congelados
  Una ZFD-A dentro del radio "sale de la falla" si IDH' ≤ 0.

Criterios de ubicación:
  "afectada": centroide de la ZFD-A con mayor IDH de la comuna (regla de la tesis).
  "impacto":  centroide de la zona de la comuna que saca más personas de la falla.
"""
import numpy as np

B0, B1 = 0.9640, -1.0213

TIPOS = {
    "CESFAM (primaria, radio 1,5 km)":   {"radio": 1500, "reduccion_max": 0.10, "grupo": "primaria"},
    "SAPU / SAR (urgencia, radio 2 km)": {"radio": 2000, "reduccion_max": 0.08, "grupo": "urgencia"},
    "Hospital (radio 5 km)":             {"radio": 5000, "reduccion_max": 0.15, "grupo": "hospital"},
}

NIVELES = {"hospital": "hospital", "primaria": "atención primaria", "urgencia": "urgencia"}


def dist_m(lat1, lon1, lat2_arr, lon2_arr):
    """Distancia aproximada en metros (equirectangular; error < 0,2% en el Gran Santiago)."""
    dlat = (np.asarray(lat2_arr) - lat1) * 111_320
    dlon = (np.asarray(lon2_arr) - lon1) * 111_320 * 0.832
    return np.sqrt(dlat ** 2 + dlon ** 2)


def simular(df, lat, lon, radio, red_max):
    """Aplica un establecimiento nuevo en (lat, lon) a todas las zonas."""
    d = dist_m(lat, lon, df["lat"].values, df["lon"].values)
    decay = np.clip(1 - d / radio, 0, None)
    ifo_sim = np.clip(df["IFO_v2"].values - red_max * decay, 0, None)
    idh_sim = ifo_sim - (B0 + B1 * df["IDS"].values)
    dentro = d <= radio
    zfda = (df["tipo"] == "ZFD-A").values
    rescata = dentro & zfda & (idh_sim <= 0)
    return dict(d=d, decay=decay, ifo_sim=ifo_sim, idh_sim=idh_sim, dentro=dentro,
                zfda_radio=dentro & zfda, rescata=rescata,
                n_rescata=int(rescata.sum()),
                pob_rescata=int(df["n_per"].values[rescata].sum()))


def zona_mas_afectada(df, comuna):
    """Índice (etiqueta) de la ZFD-A con mayor IDH de la comuna."""
    zc = df[(df["tipo"] == "ZFD-A") & (df["COMUNA"] == comuna)]
    return zc["IDH"].idxmax()


def mejor_ubicacion(df, comuna, radio, red_max):
    """Prueba el centroide de cada zona de la comuna y devuelve la que saca más personas de la falla.
    Empate en personas: la primera en el orden de la tabla. Si ninguna saca a nadie, devuelve None."""
    cand = df[df["COMUNA"] == comuna]
    lat = df["lat"].values; lon = df["lon"].values
    dlat = (lat[None, :] - cand["lat"].values[:, None]) * 111_320
    dlon = (lon[None, :] - cand["lon"].values[:, None]) * 111_320 * 0.832
    d = np.sqrt(dlat ** 2 + dlon ** 2)                                  # candidatos × zonas
    decay = np.clip(1 - d / radio, 0, None)
    ifo_sim = np.clip(df["IFO_v2"].values[None, :] - red_max * decay, 0, None)
    idh_sim = ifo_sim - (B0 + B1 * df["IDS"].values)[None, :]
    rescata = (d <= radio) & (df["tipo"] == "ZFD-A").values[None, :] & (idh_sim <= 0)
    personas = (rescata * df["n_per"].values[None, :]).sum(axis=1)
    k = int(np.argmax(personas))
    if personas[k] <= 0:
        return None
    return cand.index[k]


def diagnostico(fila, grupo, red_max):
    """Por qué una zona sale o no sale de la falla con un establecimiento del nivel 'grupo'.
    techo = cuánto podría bajar el IFO si ese nivel pasara a ser el mejor de Santiago
            (los rangos de los otros dos niveles no cambian): (1 − rango) / 3."""
    idh = float(fila["IDH"])
    out = dict(idh=idh, falta=max(idh - red_max, 0.0))
    cols = {g: f"rank_{g}" for g in NIVELES}
    if all(c in fila.index for c in cols.values()):
        rangos = {g: float(fila[c]) for g, c in cols.items()}
        techo = (1 - rangos[grupo]) / 3
        out.update(rangos=rangos, nivel_debil=min(rangos, key=rangos.get), techo=techo,
                   imposible=idh > techo)
    return out
