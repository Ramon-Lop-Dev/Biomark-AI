"""Síntesis de voz (TTS): convierte la respuesta de texto de Biomark AI en
audio, con el modelo VITS multilingüe de Meta afinado para español."""

import io

from config import AI_PROVIDER, DEVICE, OPENAI_API_KEY, OPENAI_TTS_MODEL, OPENAI_TTS_VOICE, TTS_MODEL_ID


class TTSService:
    def __init__(self, model_id: str = TTS_MODEL_ID):
        self.model_id = model_id
        self.tokenizer = None
        self.model = None
        self.client = None
        self._load()

    def _load(self):
        try:
            if AI_PROVIDER == "openai":
                if not OPENAI_API_KEY:
                    raise RuntimeError("OPENAI_API_KEY no está configurada.")
                from openai import OpenAI

                self.client = OpenAI(api_key=OPENAI_API_KEY)
                print("[Voz] Síntesis OpenAI disponible.")
                return
            import scipy.io.wavfile
            import torch
            from transformers import AutoTokenizer, VitsModel

            self._scipy_wavfile = scipy.io.wavfile
            self._torch = torch
            print(f"[Voz] Cargando TTS ({self.model_id})...")
            self.tokenizer = AutoTokenizer.from_pretrained(self.model_id)
            self.model = VitsModel.from_pretrained(self.model_id).to(DEVICE)
            print("[Voz] TTS cargado correctamente.")
        except Exception as e:
            print(f"[AVISO TTS] No disponible: {e}")
            self.tokenizer = None
            self.model = None

    @property
    def disponible(self) -> bool:
        return self.client is not None or (self.model is not None and self.tokenizer is not None)

    def sintetizar(self, texto: str) -> bytes:
        """Genera audio WAV (bytes) a partir de un texto. Lanza
        RuntimeError si el modelo no cargó."""
        if not self.disponible:
            raise RuntimeError("El servicio TTS no está cargado en esta sesión.")

        if self.client is not None:
            response = self.client.audio.speech.create(
                model=OPENAI_TTS_MODEL,
                voice=OPENAI_TTS_VOICE,
                input=texto,
                response_format="wav",
            )
            return response.content

        inputs = self.tokenizer(texto, return_tensors="pt").to(DEVICE)
        with self._torch.no_grad():
            output = self.model(**inputs).waveform

        audio_numpy = output.squeeze().cpu().numpy()
        buffer = io.BytesIO()
        self._scipy_wavfile.write(buffer, rate=self.model.config.sampling_rate, data=audio_numpy)
        buffer.seek(0)
        return buffer.read()
