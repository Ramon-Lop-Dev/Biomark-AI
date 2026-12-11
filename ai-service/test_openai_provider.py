import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from inference.generator import TextGenerator


class OpenAIProviderTests(unittest.TestCase):
    def test_sends_history_and_image_through_openai(self):
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="¿Desde cuándo tienes ese síntoma?"))]
        )
        generator = TextGenerator(None, None, provider="openai", openai_client=client)

        with patch("inference.generator.OPENAI_CHAT_MODEL", "gpt-test"), patch(
            "inference.generator.OPENAI_MAX_OUTPUT_TOKENS", 123
        ):
            answer = generator.generate_response(
                "Me duele la garganta",
                "Guía MINSA: señales de alarma",
                medical_context={"perfil": {"sexo": "F"}},
                conversation_history=[
                    {"emisor": "USUARIO", "mensaje": "Tengo fiebre"},
                    {"emisor": "ASISTENTE", "mensaje": "¿Desde cuándo?"},
                ],
                image_data_url="data:image/png;base64,ZmFrZQ==",
            )

        self.assertEqual(answer, "¿Desde cuándo tienes ese síntoma?")
        request = client.chat.completions.create.call_args.kwargs
        self.assertEqual(request["model"], "gpt-test")
        self.assertEqual(request["max_tokens"], 123)
        self.assertIn("Tengo fiebre", request["messages"][0]["content"])
        self.assertIn("Guía MINSA", request["messages"][0]["content"])
        self.assertEqual(request["messages"][1]["content"][1]["type"], "image_url")

    def test_openai_prompt_knows_when_location_is_available(self):
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="Centro encontrado."))]
        )
        generator = TextGenerator(None, None, provider="openai", openai_client=client)

        generator.generate_response(
            "¿Cuál es el centro más cercano?",
            None,
            location_available=True,
        )

        request = client.chat.completions.create.call_args.kwargs
        self.assertIn("ya proporcionó coordenadas GPS válidas", request["messages"][0]["content"])
        self.assertIn("No vuelvas a pedir ubicación", request["messages"][0]["content"])
        self.assertIn("nunca afirmes que no tienes acceso a direcciones", request["messages"][0]["content"])

    def test_provider_without_client_fails_clearly(self):
        with patch("inference.generator.OPENAI_API_KEY", None):
            generator = TextGenerator(None, None, provider="openai", openai_client=None)
            with self.assertRaisesRegex(RuntimeError, "OPENAI_API_KEY"):
                generator.generate_response("Hola", None)


if __name__ == "__main__":
    unittest.main()
