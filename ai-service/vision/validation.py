from typing import Tuple


MAX_IMAGE_BYTES = 10 * 1024 * 1024
_TIPOS_IMAGEN = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF", b"WEBP"),
    "image/gif": (b"GIF87a", b"GIF89a"),
}

def _detectar_mime(image_bytes: bytes, mime_type: str) -> str:
    if mime_type not in {"", "application/octet-stream", "binary/octet-stream"}:
        return mime_type
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(image_bytes) >= 12 and image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return "image/webp"
    if image_bytes.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    return mime_type


def validar_imagen(image_bytes: bytes, mime_type: str) -> Tuple[str, bytes]:
    if not image_bytes:
        raise ValueError("La imagen está vacía.")
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("La imagen no debe superar 10 MB.")

    mime_type = _detectar_mime(image_bytes, mime_type)
    firmas = _TIPOS_IMAGEN.get(mime_type)
    if firmas is None:
        raise ValueError("Usa una imagen JPG, PNG, WEBP o GIF.")

    if mime_type == "image/webp":
        valido = len(image_bytes) >= 12 and image_bytes[:4] == firmas[0] and image_bytes[8:12] == firmas[1]
    else:
        valido = any(image_bytes.startswith(firma) for firma in firmas)

    if not valido:
        raise ValueError("El contenido no corresponde al tipo de imagen indicado.")
    return mime_type, image_bytes
