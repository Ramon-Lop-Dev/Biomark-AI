"""
Módulo RAG de Biomark AI.

Se encarga de:
1. Sincronizar los PDFs del bucket 'documentos-minsa' de Supabase Storage
   e indexarlos en ChromaDB.
2. Buscar contexto relevante para una consulta, aplicando un umbral de
   distancia para NO inyectar contexto irrelevante en el prompt del modelo
   (el modelo ya trae conocimiento médico propio de su fine-tuning; el RAG
   es una capa adicional, no obligatoria en cada respuesta).
"""

import hashlib
import io
import json
import os
from datetime import datetime
from typing import Optional

try:
    import chromadb
    from pypdf import PdfReader
    from sentence_transformers import SentenceTransformer
    RAG_DEPS_AVAILABLE = True
except ImportError:
    chromadb = None
    PdfReader = None
    SentenceTransformer = None
    RAG_DEPS_AVAILABLE = False

try:
    from supabase import Client
except ImportError:
    Client = object

from config import UMBRAL_RELEVANCIA, SUPABASE_BUCKET_MINSA

_MANIFEST_PATH = "./chroma_db/indexed_files.json"


class RagRetriever:
    def __init__(self, supabase_client: Client):
        self.supabase = supabase_client
        self.embedder = SentenceTransformer("all-MiniLM-L6-v2") if SentenceTransformer else None
        os.makedirs("./chroma_db", exist_ok=True)
        if chromadb:
            self.chroma_client = chromadb.PersistentClient(path="./chroma_db")
            self.collection = self.chroma_client.get_or_create_collection(
                name="minsa_knowledge_base"
            )
        else:
            self.chroma_client = None
            self.collection = None
        self.manifest = self._cargar_manifiesto()
        self._sync_stats = {
            "pdfs_found": 0,
            "indexed_this_run": 0,
            "skipped": 0,
            "failed": 0,
            "sync_error": False,
        }

    def _cargar_manifiesto(self) -> dict:
        """Carga el registro de archivos ya indexados en ChromaDB."""
        if os.path.exists(_MANIFEST_PATH):
            try:
                with open(_MANIFEST_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                print(f"[RAG] Error leyendo manifiesto: {e}")
        return {}

    def _guardar_manifiesto(self) -> None:
        """Persiste el registro de archivos indexados."""
        try:
            with open(_MANIFEST_PATH, "w", encoding="utf-8") as f:
                json.dump(self.manifest, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[RAG] Error guardando manifiesto: {e}")

    def _esta_indexado(self, nombre_archivo: str, updated_at: str, size: Optional[int]) -> bool:
        """Comprueba si el documento ya fue vectorizado e indexado previamente."""
        info = self.manifest.get(nombre_archivo)
        if not info:
            return False

        # Si en Supabase cambió el timestamp o el tamaño, no está al día
        if updated_at and info.get("updated_at") and updated_at != info.get("updated_at"):
            return False
        if size is not None and info.get("size") is not None and size != info.get("size"):
            return False

        # Los documentos escaneados se notifican, pero no se descargan otra
        # vez en cada inicio mientras sus metadatos permanezcan iguales.
        if info.get("chunks", 0) == 0:
            return bool(info.get("no_indexable_chunks"))

        if self.collection is None:
            return False
        try:
            existentes = self.collection.get(where={"source": nombre_archivo}, limit=1)
            return bool(existentes and existentes.get("ids"))
        except Exception:
            return False

    def _listar_archivos_pdf(self, prefijo: str = "", profundidad: int = 0) -> list[dict]:
        """Recorre Storage recursivamente y devuelve PDFs con su ruta completa."""
        if profundidad > 8:
            print(f"[RAG] Se omitió una carpeta con anidamiento excesivo: {prefijo}")
            return []

        objetos = self.supabase.storage.from_(SUPABASE_BUCKET_MINSA).list(prefijo)
        encontrados = []
        for objeto in objetos or []:
            nombre = str(objeto.get("name") or "").strip()
            if not nombre or nombre in {".", ".."}:
                continue
            ruta = f"{prefijo}/{nombre}" if prefijo else nombre
            if nombre.lower().endswith(".pdf"):
                archivo = dict(objeto)
                archivo["_storage_path"] = ruta
                encontrados.append(archivo)
            elif objeto.get("id") is None:
                encontrados.extend(self._listar_archivos_pdf(ruta, profundidad + 1))
        return encontrados

    def get_stats(self) -> dict:
        """Devuelve contadores sin exponer texto ni nombres de documentos."""
        indexados = [info for info in self.manifest.values() if info.get("chunks", 0) > 0]
        return {
            **self._sync_stats,
            "documents_indexed": len(indexados),
            "total_chunks": sum(info.get("chunks", 0) for info in indexados),
            "documents_without_text": sum(
                1 for info in self.manifest.values() if info.get("no_extractable_text")
            ),
        }

    def sincronizar_y_indexar_bucket(self) -> None:
        """Descarga e indexa únicamente los PDFs nuevos o modificados del bucket,
        evitando re-descargar y re-vectorizar lo que ya está en ChromaDB."""
        if not RAG_DEPS_AVAILABLE or self.collection is None or self.embedder is None:
            print("[AVISO RAG] Dependencias RAG (chromadb / sentence-transformers) no disponibles. Omitiendo indexación.")
            return

        try:
            print(f"[RAG] Sincronizando documentos desde el bucket '{SUPABASE_BUCKET_MINSA}'...")
            archivos = self._listar_archivos_pdf()
            self._sync_stats = {
                "pdfs_found": len(archivos),
                "indexed_this_run": 0,
                "skipped": 0,
                "failed": 0,
                "sync_error": False,
            }
            if not archivos:
                print(
                    f"[RAG] ADVERTENCIA: el bucket '{SUPABASE_BUCKET_MINSA}' está vacío "
                    "o no contiene PDFs legibles en sus carpetas."
                )
                return

            for archivo in archivos:
                nombre_archivo = archivo["_storage_path"]
                updated_at = str(archivo.get("updated_at") or archivo.get("created_at") or "")
                metadata = archivo.get("metadata") or {}
                size = metadata.get("size") if isinstance(metadata, dict) else None

                if self._esta_indexado(nombre_archivo, updated_at, size):
                    chunks_previos = self.manifest.get(nombre_archivo, {}).get("chunks", "varios")
                    print(
                        f"[RAG] Documento ya indexado en ChromaDB: {nombre_archivo} "
                        f"({chunks_previos} fragmentos). Omitiendo re-descarga y re-vectorización."
                    )
                    self._sync_stats["skipped"] += 1
                    continue

                try:
                    print(f"[RAG] Descargando e indexando documento: {nombre_archivo}...")
                    contenido_pdf = self.supabase.storage.from_(SUPABASE_BUCKET_MINSA).download(
                        nombre_archivo
                    )
                    reader = PdfReader(io.BytesIO(contenido_pdf))
                    documentos = []
                    ids = []
                    metadatos = []
                    caracteres_extraidos = 0
                    prefijo_id = hashlib.sha256(nombre_archivo.encode("utf-8")).hexdigest()[:20]

                    for page_num, page in enumerate(reader.pages, start=1):
                        texto = (page.extract_text() or "").strip()
                        caracteres_extraidos += len(texto)
                        chunks = [texto[i:i + 500] for i in range(0, len(texto), 500)]
                        for chunk in chunks:
                            if len(chunk.strip()) <= 50:
                                continue
                            chunk_id = len(documentos)
                            documentos.append(chunk)
                            ids.append(f"{prefijo_id}_p{page_num}_c{chunk_id}")
                            metadatos.append({
                                "source": nombre_archivo,
                                "page": page_num,
                                "chunk": chunk_id,
                            })

                    if documentos:
                        vectores = self.embedder.encode(
                            documentos,
                            batch_size=32,
                            show_progress_bar=False,
                        )
                        embeddings = [
                            vector.tolist() if hasattr(vector, "tolist") else list(vector)
                            for vector in vectores
                        ]
                    else:
                        embeddings = []

                    # Sustituye chunks anteriores solo cuando la descarga,
                    # extracción y vectorización del PDF ya terminó bien.
                    try:
                        self.collection.delete(where={"source": nombre_archivo})
                    except Exception:
                        pass
                    if documentos:
                        self.collection.upsert(
                            documents=documentos,
                            embeddings=embeddings,
                            ids=ids,
                            metadatas=metadatos,
                        )

                    self.manifest[nombre_archivo] = {
                        "updated_at": updated_at,
                        "size": size,
                        "chunks": len(documentos),
                        "text_chars": caracteres_extraidos,
                        "no_extractable_text": caracteres_extraidos == 0,
                        "no_indexable_chunks": not documentos,
                        "indexed_at": datetime.now().isoformat(),
                    }
                    self._guardar_manifiesto()
                    if not documentos:
                        print(
                            f"[AVISO RAG] PDF sin fragmentos extraíbles/indexables "
                            f"(puede requerir OCR): {nombre_archivo}"
                        )
                    else:
                        print(f"[RAG] Indexado: {nombre_archivo} ({len(documentos)} fragmentos)")
                    self._sync_stats["indexed_this_run"] += 1
                except Exception as error_documento:
                    self._sync_stats["failed"] += 1
                    print(f"[AVISO RAG] No se pudo indexar {nombre_archivo}: {error_documento}")
        except Exception as e:
            self._sync_stats["sync_error"] = True
            print(f"[AVISO RAG] No se pudo sincronizar con Supabase Storage: {e}")

    def buscar_contexto_relevante(self, mensaje_usuario: str) -> tuple[Optional[str], list[str]]:
        """Busca los chunks más cercanos a la consulta y descarta los que no
        superan el umbral de relevancia. Retorna (contexto o None, fuentes)."""
        if not RAG_DEPS_AVAILABLE or self.collection is None or self.embedder is None:
            return None, []

        try:
            query_vector = self.embedder.encode(mensaje_usuario).tolist()
            resultados = self.collection.query(
                query_embeddings=[query_vector],
                n_results=2,
                include=["documents", "distances", "metadatas"],
            )
        except Exception as e:
            print(f"[RAG] Error al consultar la base vectorial: {e}")
            return None, []

        if not resultados or not resultados["documents"] or not resultados["documents"][0]:
            return None, []

        chunks_relevantes = []
        fuentes_usadas = []
        for i, distancia in enumerate(resultados["distances"][0]):
            if distancia <= UMBRAL_RELEVANCIA:
                chunks_relevantes.append(resultados["documents"][0][i])
                metadatos = resultados.get("metadatas", [[]])[0]
                nombre_fuente = (
                    metadatos[i].get("source")
                    if i < len(metadatos) and metadatos[i]
                    else resultados["ids"][0][i].split("_p")[0]
                )
                if nombre_fuente not in fuentes_usadas:
                    fuentes_usadas.append(nombre_fuente)

        if not chunks_relevantes:
            return None, []

        return "\n".join(chunks_relevantes), fuentes_usadas
