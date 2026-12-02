"""
Endpoints de Tarifas
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import and_
from datetime import date
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

from app.core.deps import get_db, get_current_user, get_contador_or_admin
from app.core.sucursal_scope import assert_sucursal_in_tenant, assert_user_may_operate_sucursal
from app.models.usuario import Usuario, RolEnum
from app.models.tarifa import Tarifa, ComisionSOAT
from app.models.tenant import Tenant
from app.services.motocarro_alcance import activar_motocarro_en_tenant, es_tipo_motocarro
from app.schemas.tarifa import (
    TarifaCreate,
    TarifaUpdate,
    TarifaResponse,
    TarifasPorAno,
    ComisionSOATCreate,
    ComisionSOATUpdate,
    ComisionSOATResponse
)

router = APIRouter()


def _assert_puede_escribir_precio(db: Session, user: Usuario, sucursal_id: Optional[UUID]) -> None:
    if sucursal_id is None:
        if user.rol not in (RolEnum.GERENTE, RolEnum.CONTADOR):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo gerente o contador pueden editar el catálogo de tarifas del CDA.",
            )
        return
    assert_sucursal_in_tenant(db, sucursal_id, user.tenant_id)
    if user.rol in (RolEnum.GERENTE, RolEnum.CONTADOR):
        return
    assert_user_may_operate_sucursal(db, user, sucursal_id)


def _filtro_sucursal_tarifa(query, sucursal_id: Optional[UUID]):
    if sucursal_id is None:
        return query.filter(Tarifa.sucursal_id.is_(None))
    return query.filter(Tarifa.sucursal_id == sucursal_id)


def _filtro_sucursal_soat(query, sucursal_id: Optional[UUID]):
    if sucursal_id is None:
        return query.filter(ComisionSOAT.sucursal_id.is_(None))
    return query.filter(ComisionSOAT.sucursal_id == sucursal_id)


def _suma_terceros_desglose(
    runt: Decimal,
    sicov: Decimal,
    bancar: Decimal,
    ansv: Decimal,
) -> Decimal:
    return Decimal(runt) + Decimal(sicov) + Decimal(bancar) + Decimal(ansv)


def _ranges_overlap(min_a: int, max_a: Optional[int], min_b: int, max_b: Optional[int]) -> bool:
    upper_a = float("inf") if max_a is None else max_a
    upper_b = float("inf") if max_b is None else max_b
    return min_a <= upper_b and min_b <= upper_a


def _dates_overlap(start_a: date, end_a: date, start_b: date, end_b: date) -> bool:
    return start_a <= end_b and start_b <= end_a


_CAMPOS_DINERO = (
    "valor_rtm",
    "valor_terceros_runt",
    "valor_terceros_sicov",
    "valor_terceros_bancarizacion",
    "valor_terceros_ansv",
)


def _decimal_igual(nuevo, actual) -> bool:
    """True si el valor enviado es el mismo que ya está guardado."""
    if nuevo is None or actual is None:
        return nuevo is None and actual is None
    return Decimal(nuevo) == Decimal(actual)


def _pidio_cambiar_dinero(tarifa_data: TarifaUpdate, tarifa: Tarifa) -> bool:
    """El precio solo se reescribe si algún monto enviado es distinto al guardado.

    Desactivar (o corregir el año) reenvía los mismos números. En tarifas viejas
    el desglose a veces no suma el total guardado: no hay que recalcularlo.
    """
    campos = tarifa_data.model_fields_set
    for nombre in _CAMPOS_DINERO:
        if nombre not in campos:
            continue
        if not _decimal_igual(getattr(tarifa_data, nombre), getattr(tarifa, nombre)):
            return True
    return False


@router.get("/vigentes", response_model=List[TarifaResponse])
def obtener_tarifas_vigentes(
    sucursal_id: Optional[UUID] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    """
    Catálogo del CDA (sucursal_id vacío) u overrides de una sede.
    """
    hoy = date.today()
    q = db.query(Tarifa).filter(
        and_(
            Tarifa.activa == True,
            Tarifa.tenant_id == current_user.tenant_id,
            Tarifa.vigencia_inicio <= hoy,
            Tarifa.vigencia_fin >= hoy
        )
    )
    tarifas = _filtro_sucursal_tarifa(q, sucursal_id).order_by(Tarifa.tipo_vehiculo, Tarifa.antiguedad_min).all()
    
    return tarifas


@router.get("/por-ano/{ano}", response_model=TarifasPorAno)
def obtener_tarifas_por_ano(
    ano: int,
    sucursal_id: Optional[UUID] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    """
    Tarifas de un año: catálogo del CDA o overrides de sede.
    """
    q = db.query(Tarifa).filter(
        Tarifa.ano_vigencia == ano,
        Tarifa.tenant_id == current_user.tenant_id
    )
    tarifas = _filtro_sucursal_tarifa(q, sucursal_id).order_by(Tarifa.tipo_vehiculo, Tarifa.antiguedad_min).all()
    
    return TarifasPorAno(
        ano=ano,
        tarifas=tarifas
    )


@router.post("/", response_model=TarifaResponse, status_code=status.HTTP_201_CREATED)
def crear_tarifa(
    tarifa_data: TarifaCreate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_contador_or_admin)
):
    if tarifa_data.antiguedad_max is not None and tarifa_data.antiguedad_max < tarifa_data.antiguedad_min:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La antigüedad máxima no puede ser menor a la antigüedad mínima.",
        )

    valor_terceros = _suma_terceros_desglose(
        tarifa_data.valor_terceros_runt,
        tarifa_data.valor_terceros_sicov,
        tarifa_data.valor_terceros_bancarizacion,
        tarifa_data.valor_terceros_ansv,
    )
    es_pruebas_auditoria = tarifa_data.tipo_vehiculo == "pruebas_auditoria"
    if es_pruebas_auditoria:
        if tarifa_data.valor_rtm != 0 or valor_terceros != 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Para 'pruebas_auditoria' el valor RTM y terceros deben ser 0.",
            )
    elif valor_terceros <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La suma de RUNT + SICOV + Bancarización + ANSV (terceros) debe ser mayor a cero.",
        )
    valor_total = tarifa_data.valor_rtm + valor_terceros
    _assert_puede_escribir_precio(db, admin, tarifa_data.sucursal_id)

    # Verificar conflictos de vigencia + antigüedad en el mismo tenant/tipo/año/sede.
    candidatas = _filtro_sucursal_tarifa(
        db.query(Tarifa).filter(
            and_(
                Tarifa.ano_vigencia == tarifa_data.ano_vigencia,
                Tarifa.tenant_id == admin.tenant_id,
                Tarifa.tipo_vehiculo == tarifa_data.tipo_vehiculo,
                Tarifa.activa == True
            )
        ),
        tarifa_data.sucursal_id,
    ).all()

    conflicto = next(
        (
            tarifa
            for tarifa in candidatas
            if _dates_overlap(
                tarifa.vigencia_inicio,
                tarifa.vigencia_fin,
                tarifa_data.vigencia_inicio,
                tarifa_data.vigencia_fin,
            )
            and _ranges_overlap(
                tarifa.antiguedad_min,
                tarifa.antiguedad_max,
                tarifa_data.antiguedad_min,
                tarifa_data.antiguedad_max,
            )
        ),
        None,
    )

    if conflicto:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Ya existe una tarifa activa con vigencia y rango de antigüedad solapados para este tipo de vehículo "
                f"(rango existente: {conflicto.antiguedad_min}-{conflicto.antiguedad_max or '∞'} años)."
            ),
        )
    
    nueva_tarifa = Tarifa(
        tenant_id=admin.tenant_id,
        sucursal_id=tarifa_data.sucursal_id,
        ano_vigencia=tarifa_data.ano_vigencia,
        vigencia_inicio=tarifa_data.vigencia_inicio,
        vigencia_fin=tarifa_data.vigencia_fin,
        tipo_vehiculo=tarifa_data.tipo_vehiculo,
        antiguedad_min=tarifa_data.antiguedad_min,
        antiguedad_max=tarifa_data.antiguedad_max,
        valor_rtm=tarifa_data.valor_rtm,
        valor_terceros=valor_terceros,
        valor_terceros_runt=tarifa_data.valor_terceros_runt,
        valor_terceros_sicov=tarifa_data.valor_terceros_sicov,
        valor_terceros_bancarizacion=tarifa_data.valor_terceros_bancarizacion,
        valor_terceros_ansv=tarifa_data.valor_terceros_ansv,
        valor_total=valor_total,
        activa=True,
        created_by=admin.id
    )
    
    db.add(nueva_tarifa)
    if es_tipo_motocarro(tarifa_data.tipo_vehiculo):
        tenant = db.query(Tenant).filter(Tenant.id == admin.tenant_id).first()
        activar_motocarro_en_tenant(tenant)
    db.commit()
    db.refresh(nueva_tarifa)
    
    return nueva_tarifa


@router.put("/{tarifa_id}", response_model=TarifaResponse)
def actualizar_tarifa(
    tarifa_id: str,
    tarifa_data: TarifaUpdate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_contador_or_admin)
):
    """
    Actualizar tarifa existente (solo administrador)
    """
    tarifa = db.query(Tarifa).filter(
        Tarifa.id == tarifa_id,
        Tarifa.tenant_id == admin.tenant_id
    ).first()
    
    if not tarifa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tarifa no encontrada"
        )
    _assert_puede_escribir_precio(db, admin, tarifa.sucursal_id)
    campos = tarifa_data.model_fields_set

    if "ano_vigencia" in campos and tarifa_data.ano_vigencia is not None:
        tarifa.ano_vigencia = tarifa_data.ano_vigencia
    if "vigencia_inicio" in campos:
        if tarifa_data.vigencia_inicio is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La fecha de inicio de vigencia es obligatoria.",
            )
        tarifa.vigencia_inicio = tarifa_data.vigencia_inicio
    if "vigencia_fin" in campos:
        if tarifa_data.vigencia_fin is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La fecha de fin de vigencia es obligatoria.",
            )
        tarifa.vigencia_fin = tarifa_data.vigencia_fin
    if "antiguedad_min" in campos:
        if tarifa_data.antiguedad_min is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La antigüedad mínima es obligatoria.",
            )
        tarifa.antiguedad_min = tarifa_data.antiguedad_min
    if "antiguedad_max" in campos:
        tarifa.antiguedad_max = tarifa_data.antiguedad_max

    if tarifa.vigencia_fin <= tarifa.vigencia_inicio:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La fecha fin de vigencia tiene que ser posterior a la fecha de inicio.",
        )
    if tarifa.antiguedad_max is not None and tarifa.antiguedad_max < tarifa.antiguedad_min:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La antigüedad máxima no puede ser menor que la mínima.",
        )

    cambia_rango = bool(
        {"vigencia_inicio", "vigencia_fin", "antiguedad_min", "antiguedad_max"} & campos
    )
    activa_final = tarifa_data.activa if tarifa_data.activa is not None else tarifa.activa
    activar_solicitado = tarifa_data.activa is True and tarifa.activa is False
    # El año solo agrupa la lista. Las fechas y la antigüedad son las que cobran.
    # Por eso un cambio de año no busca solape; un cambio de fechas o de edad sí.
    if activa_final and (cambia_rango or activar_solicitado):
        candidatas = _filtro_sucursal_tarifa(
            db.query(Tarifa).filter(
                and_(
                    Tarifa.tenant_id == admin.tenant_id,
                    Tarifa.id != tarifa.id,
                    Tarifa.tipo_vehiculo == tarifa.tipo_vehiculo,
                    Tarifa.activa == True,
                )
            ),
            tarifa.sucursal_id,
        ).all()

        conflicto = next(
            (
                existente
                for existente in candidatas
                if _dates_overlap(
                    existente.vigencia_inicio,
                    existente.vigencia_fin,
                    tarifa.vigencia_inicio,
                    tarifa.vigencia_fin,
                )
                and _ranges_overlap(
                    existente.antiguedad_min,
                    existente.antiguedad_max,
                    tarifa.antiguedad_min,
                    tarifa.antiguedad_max,
                )
            ),
            None,
        )
        if conflicto:
            verbo = "activar" if activar_solicitado and not cambia_rango else "guardar"
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"No se puede {verbo} esta tarifa porque se solapa con otra tarifa activa "
                    f"({conflicto.vigencia_inicio.isoformat()} a {conflicto.vigencia_fin.isoformat()}, "
                    f"rango {conflicto.antiguedad_min}-{conflicto.antiguedad_max or '∞'} años)."
                ),
            )

    if _pidio_cambiar_dinero(tarifa_data, tarifa):
        runt = (
            tarifa_data.valor_terceros_runt
            if tarifa_data.valor_terceros_runt is not None
            else tarifa.valor_terceros_runt
        )
        sicov = (
            tarifa_data.valor_terceros_sicov
            if tarifa_data.valor_terceros_sicov is not None
            else tarifa.valor_terceros_sicov
        )
        bancar = (
            tarifa_data.valor_terceros_bancarizacion
            if tarifa_data.valor_terceros_bancarizacion is not None
            else tarifa.valor_terceros_bancarizacion
        )
        ansv = (
            tarifa_data.valor_terceros_ansv
            if tarifa_data.valor_terceros_ansv is not None
            else tarifa.valor_terceros_ansv
        )
        valor_terceros_efectivo = _suma_terceros_desglose(runt, sicov, bancar, ansv)
        es_pruebas_auditoria = (tarifa.tipo_vehiculo or "").strip().lower() == "pruebas_auditoria"
        if es_pruebas_auditoria:
            if valor_terceros_efectivo != 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Para 'pruebas_auditoria' la suma de terceros debe ser 0.",
                )
        elif valor_terceros_efectivo <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La suma de terceros (RUNT + SICOV + Bancarización + ANSV) debe ser mayor a cero.",
            )

        valor_rtm_efectivo = tarifa_data.valor_rtm if tarifa_data.valor_rtm is not None else tarifa.valor_rtm
        if es_pruebas_auditoria:
            if valor_rtm_efectivo != 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Para 'pruebas_auditoria' el valor RTM debe ser 0.",
                )
        elif valor_rtm_efectivo <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El valor RTM debe ser mayor a cero.",
            )
        total_calculado = valor_rtm_efectivo + valor_terceros_efectivo

        tarifa.valor_rtm = valor_rtm_efectivo
        tarifa.valor_terceros_runt = runt
        tarifa.valor_terceros_sicov = sicov
        tarifa.valor_terceros_bancarizacion = bancar
        tarifa.valor_terceros_ansv = ansv
        tarifa.valor_terceros = valor_terceros_efectivo
        tarifa.valor_total = total_calculado

    if tarifa_data.activa is not None:
        tarifa.activa = tarifa_data.activa
    
    db.commit()
    db.refresh(tarifa)
    
    return tarifa


@router.get("/comisiones-soat", response_model=List[ComisionSOATResponse])
def obtener_comisiones_soat(
    sucursal_id: Optional[UUID] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user)
):
    """
    Comisiones SOAT del catálogo CDA o de una sede.
    """
    hoy = date.today()
    q = db.query(ComisionSOAT).filter(
        and_(
            ComisionSOAT.activa == True,
            ComisionSOAT.tenant_id == current_user.tenant_id,
            ComisionSOAT.vigencia_inicio <= hoy,
            (ComisionSOAT.vigencia_fin >= hoy) | (ComisionSOAT.vigencia_fin == None)
        )
    )
    comisiones = _filtro_sucursal_soat(q, sucursal_id).all()
    
    return comisiones


@router.post("/comisiones-soat", response_model=ComisionSOATResponse, status_code=status.HTTP_201_CREATED)
def crear_comision_soat(
    comision_data: ComisionSOATCreate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_contador_or_admin)
):
    """
    Crear nueva comisión SOAT (solo administrador)
    """
    _assert_puede_escribir_precio(db, admin, comision_data.sucursal_id)
    nueva_comision = ComisionSOAT(
        tenant_id=admin.tenant_id,
        sucursal_id=comision_data.sucursal_id,
        tipo_vehiculo=comision_data.tipo_vehiculo,
        valor_comision=comision_data.valor_comision,
        vigencia_inicio=comision_data.vigencia_inicio,
        vigencia_fin=comision_data.vigencia_fin,
        activa=True,
        created_by=admin.id
    )
    
    db.add(nueva_comision)
    db.commit()
    db.refresh(nueva_comision)
    
    return nueva_comision


@router.put("/comisiones-soat/{comision_id}", response_model=ComisionSOATResponse)
def actualizar_comision_soat(
    comision_id: str,
    comision_data: ComisionSOATUpdate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_contador_or_admin)
):
    """
    Actualizar comisión SOAT existente (solo administrador)
    """
    comision = db.query(ComisionSOAT).filter(
        ComisionSOAT.id == comision_id,
        ComisionSOAT.tenant_id == admin.tenant_id
    ).first()
    
    if not comision:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Comisión no encontrada"
        )
    _assert_puede_escribir_precio(db, admin, comision.sucursal_id)
    
    # Actualizar campos
    if comision_data.tipo_vehiculo is not None:
        comision.tipo_vehiculo = comision_data.tipo_vehiculo
    if comision_data.valor_comision is not None:
        comision.valor_comision = comision_data.valor_comision
    if comision_data.vigencia_inicio is not None:
        comision.vigencia_inicio = comision_data.vigencia_inicio
    if comision_data.vigencia_fin is not None:
        comision.vigencia_fin = comision_data.vigencia_fin
    if comision_data.activa is not None:
        comision.activa = comision_data.activa
    
    db.commit()
    db.refresh(comision)
    
    return comision


@router.delete("/comisiones-soat/{comision_id}")
def eliminar_comision_soat(
    comision_id: str,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_contador_or_admin)
):
    """
    Eliminar comisión SOAT (solo administrador)
    """
    comision = db.query(ComisionSOAT).filter(
        ComisionSOAT.id == comision_id,
        ComisionSOAT.tenant_id == admin.tenant_id
    ).first()
    
    if not comision:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Comisión no encontrada"
        )
    _assert_puede_escribir_precio(db, admin, comision.sucursal_id)
    
    db.delete(comision)
    db.commit()
    
    return {"message": "Comisión eliminada exitosamente"}


@router.get("/", response_model=List[TarifaResponse])
def listar_todas_tarifas(
    sucursal_id: Optional[UUID] = Query(default=None),
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_contador_or_admin)
):
    """
    Listar tarifas (catálogo CDA por defecto; sucursal_id = overrides de esa sede).
    """
    q = db.query(Tarifa).filter(Tarifa.tenant_id == admin.tenant_id)
    tarifas = _filtro_sucursal_tarifa(q, sucursal_id).order_by(
        Tarifa.ano_vigencia.desc(),
        Tarifa.tipo_vehiculo,
        Tarifa.antiguedad_min
    ).all()
    
    return tarifas
