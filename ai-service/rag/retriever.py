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
import re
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
_HASHED_PDF_NAME = re.compile(r"^[0-9a-f]{32,64}\.pdf$", re.IGNORECASE)


def _titulo_visible_pdf(nombre_archivo: str, texto_portada: str = "") -> str:
    """Devuelve un título entendible y nunca revela nombres hash de Storage."""
    lineas = [re.sub(r"\s+", " ", linea).strip(" -|\t") for linea in texto_portada.splitlines()]
    lineas = [linea for linea in lineas if 12 <= len(linea) <= 150]

    # Prioriza títulos normativos explícitos que aparezcan en la portada.
    for linea in lineas[:16]:
        if re.search(r"\b(normativa|gu[ií]a|manual|protocolo|modelo de salud|estrategia)\b", linea, re.IGNORECASE):
            return linea[:140].rstrip(" .,:;-—")

    basename = nombre_archivo.rsplit("/", 1)[-1]
    if _HASHED_PDF_NAME.match(basename):
        return "Normativa MINSA"

    nombre = re.sub(r"\.pdf$", "", basename, flags=re.IGNORECASE)
    nombre = re.sub(r"^\d{1,4}[-_ ]*", "", nombre)
    nombre = re.sub(r"[_-]+", " ", nombre)
    nombre = re.sub(r"\s+", " ", nombre).strip()
    if not nombre or re.fullmatch(r"[0-9a-f]{24,64}", nombre, re.IGNORECASE):
        return "Documento MINSA"
    return nombre[:100]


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

    def _actualizar_etiqueta_fuente(self, ruta_fuente: str) -> str:
        """Backfill a public title on legacy chunks without re-embedding them."""
        info = self.manifest.setdefault(ruta_fuente, {})
        if info.get("source_label"):
            return info["source_label"]

        etiqueta = _titulo_visible_pdf(ruta_fuente)
        try:
            contenido_pdf = self.supabase.storage.from_(SUPABASE_BUCKET_MINSA).download(
                ruta_fuente
            )
            reader = PdfReader(io.BytesIO(contenido_pdf))
            portada = reader.pages[0].extract_text() if reader.pages else ""
            etiqueta = _titulo_visible_pdf(ruta_fuente, portada or "")

            existentes = self.collection.get(
                where={"source": ruta_fuente},
                include=["metadatas"],
            )
            ids = existentes.get("ids") or []
            metadatos = existentes.get("metadatas") or []
            if ids:
                nuevos_metadatos = []
                for metadata in metadatos:
                    nuevo = dict(metadata or {})
                    nuevo["source_label"] = etiqueta
                    nuevos_metadatos.append(nuevo)
                self.collection.update(ids=ids, metadatas=nuevos_metadatos)
        except Exception as error:
            print(f"[RAG] No se pudo actualizar el título público de un PDF: {error}")

        info["source_label"] = etiqueta
        self._guardar_manifiesto()
        return etiqueta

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
                    self._actualizar_etiqueta_fuente(nombre_archivo)
                    print(
                        "[RAG] Documento ya indexado en ChromaDB "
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
                    texto_portada = ""

                    for page_num, page in enumerate(reader.pages, start=1):
                        texto = (page.extract_text() or "").strip()
                        if page_num == 1:
                            texto_portada = texto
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
                                "source_label": _titulo_visible_pdf(nombre_archivo, texto_portada),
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
                    titulo_visible = _titulo_visible_pdf(nombre_archivo, texto_portada)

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
                        "source_label": titulo_visible,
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
                ruta_fuente = (
                    metadatos[i].get("source")
                    if i < len(metadatos) and metadatos[i]
                    else resultados["ids"][0][i].split("_p")[0]
                )
                nombre_fuente = (
                    metadatos[i].get("source_label")
                    if i < len(metadatos) and metadatos[i]
                    else None
                )
                if not nombre_fuente:
                    nombre_fuente = self.manifest.get(ruta_fuente, {}).get("source_label")
                if not nombre_fuente:
                    nombre_fuente = _titulo_visible_pdf(ruta_fuente)
                if nombre_fuente not in fuentes_usadas:
                    fuentes_usadas.append(nombre_fuente)

        if not chunks_relevantes:
            return None, []

        return "\n".join(chunks_relevantes), fuentes_usadas
