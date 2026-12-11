import unittest
from unittest.mock import patch

from gis.locator import HealthCenterLocator
from gis.specialty_mapper import especialidades_sugeridas


class FakeResponse:
    def __init__(self, data):
        self.data = data


class FakeSupabase:
    def __init__(self, centers):
        self.centers = centers

    def rpc(self, _name, _params):
        return self

    def table(self, _name):
        return self

    def select(self, _columns):
        return self

    def execute(self):
        return FakeResponse(self.centers)


class FakeSupabaseV2(FakeSupabase):
    def eq(self, _column, _value):
        return self

    def limit(self, _limit):
        return self


class GisTests(unittest.TestCase):
    def test_mapea_casos_prioritarios(self):
        self.assertEqual(especialidades_sugeridas("emergencia pediátrica")[0], "Cirugía pediátrica")
        self.assertEqual(especialidades_sugeridas("emergencia de la mujer")[0], "Gineco-obstetricia")
        self.assertEqual(especialidades_sugeridas("dolor de pecho en un niño")[0], "Pediatría")

    def test_prioriza_especialidad_con_rpc_espacial(self):
        locator = HealthCenterLocator(
            FakeSupabase(
                [
                    {"nombre": "Hospital pediátrico", "nivel_atencion": 3, "metros": 1200},
                ]
            )
        )
        result = locator.buscar_mas_cercano(
            12.0,
            -86.0,
            especialidades_preferidas=["Pediatría"],
            excluir_no_aptos_para_emergencia=True,
        )
        self.assertEqual(result["nombre"], "Hospital pediátrico")
        self.assertEqual(result["especialidad_coincidente"], "Pediatría")
        self.assertEqual(result["distancia_km"], 1.2)

    def test_v2_devuelve_centro_cercano_para_tarjeta(self):
        locator = HealthCenterLocator(
            FakeSupabaseV2([
                {
                    "id": "center-near",
                    "nombre": "Centro cercano",
                    "tipo": "CENTRO_SALUD",
                    "nivel_atencion": 1,
                    "latitud": 12.137,
                    "longitud": -86.251,
                    "direccion": "Managua",
                    "atiende_emergencia": True,
                    "especialidades_norm": ["atencion_general"],
                    "verificado": True,
                },
                {
                    "id": "center-far",
                    "nombre": "Centro lejano",
                    "tipo": "CENTRO_SALUD",
                    "nivel_atencion": 2,
                    "latitud": 12.30,
                    "longitud": -86.40,
                    "direccion": "Managua",
                    "atiende_emergencia": True,
                    "especialidades_norm": ["atencion_general"],
                    "verificado": True,
                },
            ])
        )

        with patch("gis.locator.GIS_DB_SCHEMA_VERSION", "v2"):
            result = locator.buscar_mas_cercano(
                12.1364,
                -86.2514,
                especialidades_preferidas=["Atención general"],
            )

        self.assertEqual(result["id"], "center-near")
        self.assertIsNotNone(result["distancia_km"])
        self.assertEqual(result["especialidad_coincidente"], "Atención general")

    def test_v2_filtra_puestos_no_aptos_para_urgencias(self):
        locator = HealthCenterLocator(
            FakeSupabaseV2([
                {
                    "id": "puesto",
                    "nombre": "Puesto sin emergencia",
                    "tipo": "PUESTO_MEDICO",
                    "nivel_atencion": 1,
                    "latitud": 12.1365,
                    "longitud": -86.2515,
                    "atiende_emergencia": False,
                    "especialidades_norm": ["atencion_general"],
                    "verificado": True,
                },
                {
                    "id": "hospital",
                    "nombre": "Hospital",
                    "tipo": "HOSPITAL",
                    "nivel_atencion": 3,
                    "latitud": 12.15,
                    "longitud": -86.26,
                    "atiende_emergencia": True,
                    "especialidades_norm": ["atencion_general"],
                    "verificado": True,
                },
            ])
        )

        with patch("gis.locator.GIS_DB_SCHEMA_VERSION", "v2"):
            result = locator.buscar_mas_cercano(
                12.1364,
                -86.2514,
                excluir_no_aptos_para_emergencia=True,
            )

        self.assertEqual(result["id"], "hospital")


if __name__ == "__main__":
    unittest.main()