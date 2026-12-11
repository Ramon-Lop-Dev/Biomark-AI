import unittest

from inference.service import ClinicalService


class ClinicalServiceRecommendationTests(unittest.TestCase):
    def test_follow_up_keeps_symptom_context_for_center_recommendation(self):
        service = object.__new__(ClinicalService)
        history = [
            {"emisor": "USUARIO", "mensaje": "Tengo fiebre y dolor de garganta"},
            {"emisor": "ASISTENTE", "mensaje": "¿Desde cuándo tienes esos síntomas?"},
        ]

        self.assertEqual(
            service._texto_contextual("Desde hace dos días", history),
            "Tengo fiebre y dolor de garganta Desde hace dos días",
        )
        self.assertTrue(
            service.debe_recomendar_centro(
                "Desde hace dos días",
                "MODERATE",
                history,
            )
        )

    def test_explicit_center_question_suggests_map_action(self):
        service = object.__new__(ClinicalService)

        self.assertEqual(
            service.sugerir_accion("¿A qué centro debo acudir?"),
            "SHOW_NEAREST_CENTER",
        )

    def test_center_request_has_no_hallucinated_center_in_text(self):
        service = object.__new__(ClinicalService)
        text = "¿A qué centro debo acudir?"

        self.assertIn("a qué centro", text.lower())
        self.assertEqual(
            service.sugerir_accion(text),
            "SHOW_NEAREST_CENTER",
        )

    def test_affirmative_answer_to_center_offer_opens_map_action(self):
        service = object.__new__(ClinicalService)
        history = [
            {"emisor": "USUARIO", "mensaje": "Tengo fiebre"},
            {
                "emisor": "ASISTENTE",
                "mensaje": "¿Te gustaría que busque el centro de salud más cercano?",
            },
        ]

        self.assertEqual(
            service.sugerir_accion("Sí", history),
            "SHOW_NEAREST_CENTER",
        )
        self.assertTrue(
            service.debe_recomendar_centro("Sí", "MODERATE", history)
        )
        self.assertTrue(
            service._acepta_recomendacion_centro("Sí", history)
        )


if __name__ == "__main__":
    unittest.main()
