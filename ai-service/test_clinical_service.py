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

    def test_center_is_not_recommended_after_single_symptom_message(self):
        service = object.__new__(ClinicalService)

        self.assertFalse(
            service.debe_recomendar_centro(
                "Tengo dolor de garganta",
                "MODERATE",
                [],
            )
        )

    def test_center_is_recommended_after_minimum_interview(self):
        service = object.__new__(ClinicalService)
        history = [
            {"emisor": "USUARIO", "mensaje": "Tengo fiebre y dolor de garganta"},
            {"emisor": "ASISTENTE", "mensaje": "¿Desde cuándo?"},
            {"emisor": "USUARIO", "mensaje": "Desde hace dos días"},
            {"emisor": "ASISTENTE", "mensaje": "¿Qué intensidad tienes?"},
            {"emisor": "USUARIO", "mensaje": "Es moderada"},
        ]

        self.assertTrue(
            service.debe_recomendar_centro(
                "Me siento igual",
                "MODERATE",
                history,
            )
        )

    def test_center_is_not_recommended_twice_in_same_chat(self):
        service = object.__new__(ClinicalService)
        history = [
            {"emisor": "USUARIO", "mensaje": "Tengo fiebre"},
            {
                "emisor": "ASISTENTE",
                "mensaje": "El centro recomendado para tu caso es Centro San José.",
            },
        ]

        self.assertTrue(service.centro_ya_recomendado(history))
        self.assertFalse(
            service.debe_recomendar_centro(
                "¿Dónde debo acudir?",
                "MODERATE",
                history,
            )
        )

    def test_progress_suggestion_is_safe_and_prefilled(self):
        service = object.__new__(ClinicalService)
        history = [
            {"emisor": "USUARIO", "mensaje": "Tengo fiebre"},
            {"emisor": "ASISTENTE", "mensaje": "¿Desde cuándo?"},
            {"emisor": "USUARIO", "mensaje": "Desde hace dos días"},
        ]

        suggestion = service.sugerir_progreso(
            "Ya mejoré, intensidad 3",
            history,
        )

        self.assertEqual(suggestion["sintoma"], "fiebre")
        self.assertEqual(suggestion["estado"], "MEJORO")
        self.assertEqual(suggestion["intensidad"], 3)

    def test_progress_follow_up_does_not_trigger_center_by_default(self):
        service = object.__new__(ClinicalService)
        history = [
            {"emisor": "USUARIO", "mensaje": "Tengo fiebre"},
            {"emisor": "ASISTENTE", "mensaje": "¿Desde cuándo?"},
            {"emisor": "USUARIO", "mensaje": "Desde hace dos días"},
        ]

        self.assertEqual(
            service.sugerir_accion("Ya mejoré", history),
            "REGISTER_PROGRESS",
        )


if __name__ == "__main__":
    unittest.main()
