"""Localiza centros reales priorizando la especialidad solicitada."""

import math
from typing import TYPE_CHECKING, List, Optional

from gis.specialty_mapper import codigo_servicio
from config import GIS_DB_SCHEMA_VERSION

if TYPE_CHECKING:
    from supabase import Client


def _distancia_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radio_tierra = 6371
    delta_latitud = math.radians(lat2 - lat1)
    delta_longitud = math.radians(lon2 - lon1)
    a = (
        math.sin(delta_latitud / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(delta_longitud / 2) ** 2
    )
    return radio_tierra * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


class HealthCenterLocator:
    def __init__(self, supabase_client: "Client"):
        self.supabase = supabase_client

    def buscar_mas_cercano(
        self,
        latitude: float,
        longitude: float,
        especialidades_preferidas: Optional[List[str]] = None,
        excluir_no_aptos_para_emergencia: bool = False,
    ) -> Optional[dict]:
        if GIS_DB_SCHEMA_VERSION == "v2":
            return self._buscar_mas_cercano_v2(
                latitude,
                longitude,
                especialidades_preferidas,
                excluir_no_aptos_para_emergencia,
            )

        nivel_minimo = 2 if excluir_no_aptos_para_emergencia else 1
        servicios = especialidades_preferidas or ["Atención general"]
        for especialidad in servicios:
            try:
                respuesta = self.supabase.rpc(
                    "centros_cercanos",
                    {
                        "p_lat": latitude,
                        "p_lon": longitude,
                        "p_servicio": codigo_servicio(especialidad),
                        "p_edad": None,
                        "p_nivel_min": nivel_minimo,
                        "p_radio_m": 50000,
                        "p_limite": 1,
                    },
                ).execute()
            except Exception as error:
                print(f"[GIS] Error consultando centros_cercanos: {error}")
                break

            if respuesta.data:
                centro = dict(respuesta.data[0])
                centro["distancia_km"] = round(float(centro.pop("metros", 0)) / 1000, 1)
                centro["especialidad_coincidente"] = especialidad
                centro["tipo_unidad"] = "NIVEL_" + str(centro.get("nivel_atencion", ""))
                return centro

        return None

    def _buscar_mas_cercano_v2(
        self,
        latitude: float,
        longitude: float,
        especialidades_preferidas: Optional[List[str]],
        excluir_no_aptos_para_emergencia: bool,
    ) -> Optional[dict]:
        """Consulta centros_salud v2 directamente cuando la RPC legacy no aplica."""
        try:
            respuesta = (
                self.supabase.table("centros_salud")
                .select(
                    "id,nombre,tipo,nivel_atencion,latitud,longitud,direccion,"
                    "telefono,atiende_emergencia,emergencia_especializada,"
                    "especialidades_norm,verificado"
                )
                .eq("verificado", True)
                .limit(1000)
                .execute()
            )
        except Exception as error:
            print(f"[GIS] Error consultando centros v2: {error}")
            return None

        centros = respuesta.data or []
        if excluir_no_aptos_para_emergencia:
            centros = [centro for centro in centros if centro.get("atiende_emergencia")]
        if not centros:
            return None

        servicios = especialidades_preferidas or ["Atención general"]
        codigos_preferidos = [codigo_servicio(servicio) for servicio in servicios]

        candidatos = []
        for centro in centros:
            try:
                lat = float(centro["latitud"])
                lon = float(centro["longitud"])
            except (KeyError, TypeError, ValueError):
                continue

            distancia = _distancia_km(latitude, longitude, lat, lon)
            if distancia > 50:
                continue

            servicios_centro = centro.get("especialidades_norm") or []
            if isinstance(servicios_centro, str):
                servicios_centro = [servicios_centro]
            coincidencia = next(
                (codigo for codigo in codigos_preferidos if codigo in servicios_centro),
                None,
            )
            centro_resultado = dict(centro)
            centro_resultado.update({
                "distancia_km": round(distancia, 1),
                "metros": round(distancia * 1000),
                "especialidad_coincidente": (
                    servicios[codigos_preferidos.index(coincidencia)]
                    if coincidencia in codigos_preferidos
                    else None
                ),
                "tipo_unidad": centro.get("tipo"),
            })
            candidatos.append((distancia, coincidencia is None, centro_resultado))

        if not candidatos:
            return None

        # Prefiere centros con el servicio solicitado; dentro del mismo grupo,
        # devuelve el más cercano. Si no hay coincidencias, usa el más cercano.
        candidatos.sort(key=lambda item: (item[1], item[0]))
        return candidatos[0][2]