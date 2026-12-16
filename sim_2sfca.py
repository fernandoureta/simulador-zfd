# -*- coding: utf-8 -*-
"""
sim_2sfca.py: simulador con el 2SFCA recalculado (versión de prueba).

En vez de restar una reducción fija, agrega el establecimiento nuevo a la red y repite
el mismo cálculo del IFO v2 de la tesis (sección 3.6):
  1. Paso 1 del 2SFCA: R_nuevo = capacidad / población dentro de su radio.
  2. Paso 2: A_i(nivel) = A_i(nivel) + R_nuevo para cada zona dentro del radio.
  3. Rango percentil de A en las 1.636 zonas (empates promediados).
  4. IFO = 1 − promedio de los rangos de los tres niveles.
  5. IDH = IFO − (B0 + B1 × IDS), con los coeficientes congelados.
Los establecimientos existentes no cambian su R_j: agregar uno nuevo no le quita
población a los demás en el paso 1, solo suma oferta en el paso 2.
"""
import numpy as np
import pandas as pd
import geopandas as gpd
from scipy.stats import rankdata

from sim_core import B0, B1

RADIOS = {"hospital": 5000, "primaria": 1500, "urgencia": 2000}
UNIDADES = {
    "hospital": "camas libres (REM20)",
    "primaria": "personas bajo control (Serie P)",
    "urgencia": "atenciones al año (Serie A)",
}
CRS_METROS = 32719  # UTM 19S


def _rango(a):
    """Rango percentil igual a pandas rank(pct=True, method='average'); acepta matrices (por fila)."""
    a = np.atleast_2d(a)
    return rankdata(a, method="average", axis=1) / a.shape[1]


class Modelo2SFCA:
    def __init__(self, zonas, estab):
        # Centroides de la geometría ORIGINAL en metros (x_utm, y_utm). Los contornos de la app
        # están simplificados y sus centroides se mueven unos metros, lo que basta para cambiar
        # qué zonas quedan dentro de un radio de 1,5 km.
        if {"x_utm", "y_utm"} <= set(zonas.columns):
            self.x, self.y = zonas["x_utm"].values, zonas["y_utm"].values
            self.exacto = True
        else:
            c = zonas.to_crs(CRS_METROS).geometry.centroid
            self.x, self.y = c.x.values, c.y.values
            self.exacto = False
        self.pop = zonas["n_per"].fillna(0).values.astype(float)
        self.ids = zonas["IDS"].values
        self.n = len(zonas)

        e = estab[estab["tipo_grupo"].isin(RADIOS)].dropna(subset=["Latitud", "Longitud", "actividad_bruta"])
        e = e[e["actividad_bruta"] > 0]
        ge = gpd.GeoDataFrame(e, geometry=gpd.points_from_xy(e["Longitud"], e["Latitud"]), crs=4326).to_crs(CRS_METROS)

        self.A, self.rank, self.cap = {}, {}, {}
        for g, radio in RADIOS.items():
            sub = ge[ge["tipo_grupo"] == g]
            ex, ey, s = sub.geometry.x.values, sub.geometry.y.values, sub["actividad_bruta"].values
            dentro = self._dist(ex, ey) <= radio                        # establecimientos × zonas
            demanda = np.maximum((dentro * self.pop[None, :]).sum(1), 1)
            self.A[g] = (dentro * (s / demanda)[:, None]).sum(0)
            self.rank[g] = _rango(self.A[g])[0]
            self.cap[g] = {"p25": float(np.percentile(s, 25)), "mediana": float(np.median(s)),
                           "p75": float(np.percentile(s, 75)), "n": len(s)}
        self.ifo = 1 - sum(self.rank.values()) / 3

    def _dist(self, px, py):
        px, py = np.atleast_1d(px), np.atleast_1d(py)
        return np.sqrt((px[:, None] - self.x[None, :]) ** 2 + (py[:, None] - self.y[None, :]) ** 2)

    def agregar(self, grupo, px, py, capacidad):
        """Agrega uno o varios establecimientos candidatos (uno por fila, por separado).
        Devuelve (ifo_nuevo, idh_nuevo, dentro, rango_nuevo) con forma candidatos × zonas."""
        radio = RADIOS[grupo]
        dentro = self._dist(px, py) <= radio
        demanda = np.maximum((dentro * self.pop[None, :]).sum(1), 1)
        A2 = self.A[grupo][None, :] + dentro * (capacidad / demanda)[:, None]
        r2 = _rango(A2)
        otros = sum(self.rank[g] for g in RADIOS if g != grupo)
        ifo2 = 1 - (r2 + otros[None, :]) / 3
        idh2 = ifo2 - (B0 + B1 * self.ids)[None, :]
        return ifo2, idh2, dentro, r2

    def punto_de_zona(self, pos):
        """Centroide (en metros) de la zona en la posición 'pos' de la tabla."""
        return self.x[pos], self.y[pos]


def simular(df, modelo, grupo, pos, capacidad):
    """Establecimiento nuevo en el centroide de la zona en la posición 'pos'."""
    px, py = modelo.punto_de_zona(pos)
    ifo2, idh2, dentro, r2 = modelo.agregar(grupo, px, py, capacidad)
    ifo2, idh2, dentro, r2 = ifo2[0], idh2[0], dentro[0], r2[0]
    zfda = (df["tipo"] == "ZFD-A").values
    rescata = zfda & (idh2 <= 0)
    idh0 = df["IDH"].values
    # Efecto del ranking: el IFO es relativo, así que si unas zonas suben de percentil otras bajan
    entran = (df["lisa_cat"] == "HH").values & ~zfda & (idh0 <= 0) & (idh2 > 0)
    return dict(ifo_sim=ifo2, idh_sim=idh2, dentro=dentro, rango_nuevo=r2,
                zfda_radio=dentro & zfda, rescata=rescata,
                n_rescata=int(rescata.sum()), pob_rescata=int(df["n_per"].values[rescata].sum()),
                empeoran=int((idh2 > idh0 + 1e-12).sum()), max_empeora=float(np.max(idh2 - idh0)),
                entran=entran, n_entran=int(entran.sum()))


def mejor_ubicacion(df, modelo, grupo, comuna, capacidad):
    """Prueba el centroide de cada zona de la comuna; devuelve la posición que saca más personas
    de la falla (empate: la primera). None si ninguna saca a nadie."""
    cand = np.where((df["COMUNA"] == comuna).values)[0]
    px, py = modelo.x[cand], modelo.y[cand]
    _, idh2, _, _ = modelo.agregar(grupo, px, py, capacidad)
    rescata = (df["tipo"] == "ZFD-A").values[None, :] & (idh2 <= 0)
    personas = (rescata * df["n_per"].values[None, :]).sum(axis=1)
    k = int(np.argmax(personas))
    return None if personas[k] <= 0 else int(cand[k])
