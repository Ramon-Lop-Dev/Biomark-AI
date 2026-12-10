import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from rag.retriever import RagRetriever, _titulo_visible_pdf


class RagPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.mock_manifest_path = os.path.join(self.temp_dir.name, "indexed_files.json")

    def tearDown(self):
        self.temp_dir.cleanup()

    def crear_retriever(self, mock_supabase):
        with patch("rag.retriever.SentenceTransformer", return_value=MagicMock()), patch(
            "rag.retriever.chromadb", None
        ):
            return RagRetriever(mock_supabase)

    def test_manifiesto_carga_y_guarda_correctamente(self):
        mock_supabase = MagicMock()
        retriever = self.crear_retriever(mock_supabase)
        retriever.manifest = {
            "guia_dengue.pdf": {
                "updated_at": "2026-09-01T10:00:00Z",
                "size": 2048,
                "chunks": 12,
            }
        }

        with patch("rag.retriever._MANIFEST_PATH", self.mock_manifest_path):
            retriever._guardar_manifiesto()
            self.assertTrue(os.path.exists(self.mock_manifest_path))

            cargado = retriever._cargar_manifiesto()
            self.assertIn("guia_dengue.pdf", cargado)
            self.assertEqual(cargado["guia_dengue.pdf"]["chunks"], 12)

    def test_esta_indexado_detecta_archivos_existentes_y_nuevos(self):
        mock_supabase = MagicMock()
        retriever = self.crear_retriever(mock_supabase)
        mock_collection = MagicMock()
        mock_collection.count.return_value = 10
        mock_collection.get.return_value = {"ids": ["guia_dengue.pdf_p0_c0"]}
        retriever.collection = mock_collection

        retriever.manifest = {
            "guia_dengue.pdf": {
                "updated_at": "2026-09-01T10:00:00Z",
                "size": 2048,
                "chunks": 12,
            }
        }

        # Mismo archivo sin cambios: debe retornar True
        self.assertTrue(retriever._esta_indexado("guia_dengue.pdf", "2026-09-01T10:00:00Z", 2048))

        # Archivo que no existe en el manifiesto: debe retornar False
        self.assertFalse(retriever._esta_indexado("guia_nueva.pdf", "2026-09-01T10:00:00Z", 1024))

        # Archivo con fecha actualizada en Supabase: debe retornar False (requiere re-indexar)
        self.assertFalse(retriever._esta_indexado("guia_dengue.pdf", "2026-09-20T12:00:00Z", 2048))

        # Archivo con tamaño alterado: debe retornar False
        self.assertFalse(retriever._esta_indexado("guia_dengue.pdf", "2026-09-01T10:00:00Z", 5000))

    def test_sincronizar_omite_descarga_si_ya_esta_en_chroma(self):
        mock_supabase = MagicMock()
        mock_storage_bucket = MagicMock()
        mock_supabase.storage.from_.return_value = mock_storage_bucket

        # Simular lista de Supabase con un archivo ya indexado
        mock_storage_bucket.list.return_value = [
            {
                "name": "normativa_004.pdf",
                "id": "storage-file-id",
                "updated_at": "2026-08-15T00:00:00Z",
                "metadata": {"size": 4096},
            }
        ]

        retriever = self.crear_retriever(mock_supabase)
        mock_collection = MagicMock()
        mock_collection.count.return_value = 5
        mock_collection.get.return_value = {"ids": ["normativa_004.pdf_p0_c0"]}
        retriever.collection = mock_collection
        retriever.embedder = MagicMock()
        retriever.manifest = {
            "normativa_004.pdf": {
                "updated_at": "2026-08-15T00:00:00Z",
                "size": 4096,
                "chunks": 5,
                "source_label": "Normativa MINSA No. 004",
            }
        }

        with patch("rag.retriever.RAG_DEPS_AVAILABLE", True):
            retriever.sincronizar_y_indexar_bucket()

        # NO debe haber llamado a download
        mock_storage_bucket.download.assert_not_called()

    def test_lista_pdfs_en_subcarpetas_con_ruta_completa(self):
        mock_supabase = MagicMock()
        storage_bucket = MagicMock()
        storage_bucket.list.side_effect = lambda path="": {
            "": [
                {"name": "Normativas", "id": None},
                {"name": "guia_raiz.PDF", "id": "root-file"},
            ],
            "Normativas": [
                {"name": "2026", "id": None},
                {"name": "ley.pdf", "id": "file-ley"},
            ],
            "Normativas/2026": [
                {"name": "guia_minsa.pdf", "id": "file-guia"},
            ],
        }.get(path, [])
        mock_supabase.storage.from_.return_value = storage_bucket
        retriever = self.crear_retriever(mock_supabase)

        pdfs = retriever._listar_archivos_pdf()

        self.assertEqual(
            {pdf["_storage_path"] for pdf in pdfs},
            {
                "guia_raiz.PDF",
                "Normativas/ley.pdf",
                "Normativas/2026/guia_minsa.pdf",
            },
        )

    def test_manifiesto_no_omite_documento_con_chunks_faltantes(self):
        retriever = self.crear_retriever(MagicMock())
        retriever.collection = MagicMock()
        retriever.collection.get.return_value = {"ids": []}
        retriever.manifest = {
            "Normativas/guia.pdf": {
                "updated_at": "2026-09-01T10:00:00Z",
                "size": 2048,
                "chunks": 12,
            }
        }

        self.assertFalse(
            retriever._esta_indexado("Normativas/guia.pdf", "2026-09-01T10:00:00Z", 2048)
        )

    def test_manifiesto_recuerda_pdf_escaneado_sin_chunks(self):
        retriever = self.crear_retriever(MagicMock())
        retriever.manifest = {
            "Normativas/escaneado.pdf": {
                "updated_at": "2026-09-01T10:00:00Z",
                "size": 2048,
                "chunks": 0,
                "no_indexable_chunks": True,
            }
        }

        self.assertTrue(
            retriever._esta_indexado("Normativas/escaneado.pdf", "2026-09-01T10:00:00Z", 2048)
        )

    def test_stats_resume_documentos_y_chunks_sin_nombres(self):
        retriever = self.crear_retriever(MagicMock())
        retriever.manifest = {
            "norma.pdf": {"chunks": 4},
            "escaneado.pdf": {"chunks": 0, "no_extractable_text": True},
        }
        retriever._sync_stats = {
            "pdfs_found": 2,
            "indexed_this_run": 1,
            "skipped": 0,
            "failed": 0,
            "sync_error": False,
        }

        stats = retriever.get_stats()

        self.assertEqual(stats["documents_indexed"], 1)
        self.assertEqual(stats["total_chunks"], 4)
        self.assertEqual(stats["documents_without_text"], 1)
        self.assertNotIn("norma.pdf", str(stats))

    def test_indexa_pdf_anidado_por_ruta_completa(self):
        mock_supabase = MagicMock()
        storage_bucket = MagicMock()
        storage_bucket.list.side_effect = lambda path="": (
            [{"name": "Normativas", "id": None}]
            if path == ""
            else [{
                "name": "guia.pdf",
                "id": "nested-file",
                "updated_at": "2026-09-01T10:00:00Z",
                "metadata": {"size": 7},
            }]
        )
        storage_bucket.download.return_value = b"%PDF fake"
        mock_supabase.storage.from_.return_value = storage_bucket
        retriever = self.crear_retriever(mock_supabase)
        retriever.collection = MagicMock()
        retriever.embedder = MagicMock()
        retriever.embedder.encode.return_value = [[0.1, 0.2]]
        retriever.manifest = {}

        with patch("rag.retriever.RAG_DEPS_AVAILABLE", True), patch(
            "rag.retriever.PdfReader",
            return_value=SimpleNamespace(
                pages=[
                    SimpleNamespace(
                        extract_text=lambda: "Texto clínico de ejemplo para validar la indexación RAG anidada."
                    )
                ]
            ),
        ), patch("rag.retriever._MANIFEST_PATH", self.mock_manifest_path):
            retriever.sincronizar_y_indexar_bucket()

        storage_bucket.download.assert_called_once_with("Normativas/guia.pdf")
        self.assertEqual(retriever.get_stats()["documents_indexed"], 1)
        self.assertEqual(retriever.get_stats()["total_chunks"], 1)
        self.assertEqual(
            retriever.collection.upsert.call_args.kwargs["metadatas"][0]["source"],
            "Normativas/guia.pdf",
        )

    def test_fuente_con_hash_muestra_normativa_legible(self):
        ruta = "MINSA-017/16174ca7d1d74ce55b8f9a45aba319710f111bb22fac6d6dd3fab12466b17867.pdf"
        portada = "Ministerio de Salud\nNormativa No. 017 Guía para la Atención Clínica de las Enfermedades y Accidentes más comunes de la Infancia"

        etiqueta = _titulo_visible_pdf(ruta, portada)

        self.assertIn("Normativa No. 017", etiqueta)
        self.assertIn("Guía para la Atención Clínica", etiqueta)
        self.assertNotIn("16174ca7d1d74ce5", etiqueta)

    def test_fuente_hash_antigua_no_se_expone_en_respuesta(self):
        retriever = self.crear_retriever(MagicMock())
        retriever.embedder = MagicMock()
        retriever.embedder.encode.return_value.tolist.return_value = [0.1, 0.2]
        retriever.collection = MagicMock()
        retriever.collection.query.return_value = {
            "documents": [["contenido MINSA suficientemente largo"]],
            "distances": [[0.1]],
            "ids": [["abc123_p1_c0"]],
            "metadatas": [[{"source": "MINSA-017/16174ca7d1d74ce55b8f9a45aba319710f111bb22fac6d6dd3fab12466b17867.pdf"}]],
        }
        retriever.manifest = {}

        _, fuentes = retriever.buscar_contexto_relevante("pregunta de salud")

        self.assertEqual(fuentes, ["Normativa MINSA"])
        self.assertNotIn("16174ca7d1d74ce5", str(fuentes))

    def test_backfill_guarda_titulo_legible_en_chunks_existentes(self):
        ruta = "MINSA-017/16174ca7d1d74ce55b8f9a45aba319710f111bb22fac6d6dd3fab12466b17867.pdf"
        storage = MagicMock()
        storage.download.return_value = b"pdf"
        supabase = MagicMock()
        supabase.storage.from_.return_value = storage
        retriever = self.crear_retriever(supabase)
        retriever.collection = MagicMock()
        retriever.collection.get.return_value = {
            "ids": ["chunk-1"],
            "metadatas": [{"source": ruta, "page": 1, "chunk": 0}],
        }
        retriever.manifest = {ruta: {"chunks": 1}}

        with patch(
            "rag.retriever.PdfReader",
            return_value=SimpleNamespace(
                pages=[SimpleNamespace(extract_text=lambda: "Normativa No. 017 Guía para la Atención Clínica de la infancia")]
            ),
        ), patch("rag.retriever._MANIFEST_PATH", self.mock_manifest_path):
            label = retriever._actualizar_etiqueta_fuente(ruta)

        self.assertIn("Normativa No. 017", label)
        self.assertNotIn("16174ca7d1d74ce5", label)
        retriever.collection.update.assert_called_once()
        self.assertEqual(
            retriever.collection.update.call_args.kwargs["metadatas"][0]["source_label"],
            label,
        )


if __name__ == "__main__":
    unittest.main()
