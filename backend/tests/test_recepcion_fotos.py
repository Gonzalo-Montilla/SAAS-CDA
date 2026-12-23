"""Fotos de recepción en disco: guardar, releer y convivir con base64 viejo."""
import json
from pathlib import Path
from uuid import uuid4

import pytest

from app.services import recepcion_fotos as rf


# JPEG mínimo válido (1x1).
_JPEG_B64 = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////"
    "2wBDAf//////////////////////////////////////////////////////////////////////////////////////wAARCAABAAEDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAb/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIQAxAAAAH/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAEFAqf/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oACAEDAQE/AX//xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oACAECAQE/AX//xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAY/Ap//xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAE/IV//2Q=="
)


def _data_url() -> str:
    return f"data:image/jpeg;base64,{_JPEG_B64}"


@pytest.fixture
def fotos_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(rf.settings, "RECEPCION_FOTOS_DIR", str(tmp_path))
    return tmp_path


def test_persistir_saca_base64_y_deja_archivo(fotos_dir):
    tenant_id = uuid4()
    vehiculo_id = uuid4()
    raw = json.dumps({"texto": "rayon", "fotos": [_data_url()]})
    stored = rf.persistir_fotos_observaciones(
        raw, tenant_id=tenant_id, vehiculo_id=vehiculo_id
    )
    parsed = json.loads(stored)
    assert parsed["texto"] == "rayon"
    assert parsed["fotos"] == ["file:00.jpg"]
    assert "data:image" not in stored
    path = Path(fotos_dir) / str(tenant_id) / str(vehiculo_id) / "00.jpg"
    assert path.is_file()
    assert path.stat().st_size > 0


def test_releer_archivo_devuelve_data_url(fotos_dir):
    tenant_id = uuid4()
    vehiculo_id = uuid4()
    raw = json.dumps({"texto": "", "fotos": [_data_url()]})
    stored = rf.persistir_fotos_observaciones(
        raw, tenant_id=tenant_id, vehiculo_id=vehiculo_id
    )
    ref = json.loads(stored)["fotos"][0]
    resolved = rf.resolver_foto_data_url(
        ref, tenant_id=tenant_id, vehiculo_id=vehiculo_id
    )
    assert resolved is not None
    assert resolved.startswith("data:image/jpeg;base64,")
    rf.verificar_fotos_en_disco(
        stored, tenant_id=tenant_id, vehiculo_id=vehiculo_id
    )


def test_legado_base64_se_sigue_leyendo(fotos_dir):
    resolved = rf.resolver_foto_data_url(
        _data_url(), tenant_id=uuid4(), vehiculo_id=uuid4()
    )
    assert resolved == _data_url()


def test_persistir_no_toca_texto_plano(fotos_dir):
    assert (
        rf.persistir_fotos_observaciones(
            "nota libre", tenant_id=uuid4(), vehiculo_id=uuid4()
        )
        == "nota libre"
    )


def test_detecta_base64_pendiente():
    raw = json.dumps({"texto": "x", "fotos": [_data_url()]})
    assert rf.observaciones_tiene_base64(raw) is True
    assert rf.observaciones_tiene_base64(json.dumps({"texto": "x", "fotos": ["file:00.jpg"]})) is False
