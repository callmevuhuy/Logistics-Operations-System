"""Shared catalog service layer (ADM-03, BR-16)."""

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.clock import local_today, now
from app.core.db import check_expected_version, set_db_session_context, translate_db_error
from app.core.errors import ConflictError, FieldError, NotFoundError, ValidationAppError
from app.core.permissions import Actor, ActorType, RoleCode, require_any_role, require_authenticated
from app.modules.catalogs.models import (
    CatalogService,
    CatalogUnit,
    CatalogVehicleType,
    CompanyContact,
    WarehouseInfo,
)
from app.modules.catalogs.schemas import (
    CompanyContactCreate,
    CompanyContactUpdate,
    UnitCreate,
    UnitUpdate,
    VehicleTypeCreate,
    VehicleTypeUpdate,
    WarehouseInfoCreate,
    WarehouseInfoUpdate,
)


def _require_catalog_reader(actor: Actor) -> None:
    if actor.actor_type == ActorType.SERVICE:
        for sc in ("read:fleet", "read:warehouse", "read:requests", "read:quotes", "read:orders"):
            if actor.has_scope(sc):
                return
        require_any_role(actor, RoleCode.SAL, required_scope="read:fleet")
    require_authenticated(actor)


def _require_adm(actor: Actor) -> None:
    require_any_role(actor, RoleCode.ADM)


def list_services(session: Session, *, actor: Actor) -> list[CatalogService]:
    _require_catalog_reader(actor)
    return list(session.scalars(select(CatalogService).order_by(CatalogService.code.asc())).all())


def list_vehicle_types(
    session: Session, *, actor: Actor, active_only: bool = False
) -> list[CatalogVehicleType]:
    _require_catalog_reader(actor)
    stmt = select(CatalogVehicleType)
    if active_only:
        stmt = stmt.where(CatalogVehicleType.status == "ACTIVE")
    return list(session.scalars(stmt.order_by(CatalogVehicleType.code.asc())).all())


def create_vehicle_type(
    session: Session, *, actor: Actor, payload: VehicleTypeCreate
) -> CatalogVehicleType:
    _require_adm(actor)
    code = payload.code.strip().upper()
    name = payload.name.strip()
    if not code or not name:
        raise ValidationAppError("Vehicle type code and name are required.")
    if session.scalar(select(CatalogVehicleType).where(CatalogVehicleType.code == code)):
        raise ConflictError("Vehicle type code already exists.", code="duplicate_code")

    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    vt = CatalogVehicleType(
        code=code,
        name=name,
        description=payload.description,
        default_capacity_kg=payload.default_capacity_kg,
        status="ACTIVE",
        created_by_id=actor.user_id or 0,
        updated_by_id=actor.user_id or 0,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(vt)
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="catalog_vehicle_type",
        object_id=vt.id,
        object_code=vt.code,
        action="CREATE",
        after_data={"code": vt.code, "name": vt.name, "status": vt.status},
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(vt)
    return vt


def update_vehicle_type(
    session: Session, *, actor: Actor, vt_id: int, payload: VehicleTypeUpdate
) -> CatalogVehicleType:
    _require_adm(actor)
    vt = session.get(CatalogVehicleType, vt_id)
    if vt is None:
        raise NotFoundError("Vehicle type not found.")
    check_expected_version(vt.version, payload.version)

    before = {
        "name": vt.name,
        "status": vt.status,
        "default_capacity_kg": str(vt.default_capacity_kg),
    }
    if payload.name is not None:
        vt.name = payload.name.strip()
    if payload.description is not None:
        vt.description = payload.description
    if payload.default_capacity_kg is not None:
        vt.default_capacity_kg = payload.default_capacity_kg
    if payload.status is not None:
        vt.status = payload.status
    current = now()
    vt.updated_by_id = actor.user_id or 0
    vt.updated_at = current
    vt.version += 1
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type="catalog_vehicle_type",
        object_id=vt.id,
        object_code=vt.code,
        action="UPDATE",
        before_data=before,
        after_data={
            "name": vt.name,
            "status": vt.status,
            "default_capacity_kg": str(vt.default_capacity_kg),
        },
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(vt)
    return vt


def list_units(session: Session, *, actor: Actor, active_only: bool = False) -> list[CatalogUnit]:
    _require_catalog_reader(actor)
    stmt = select(CatalogUnit)
    if active_only:
        stmt = stmt.where(CatalogUnit.status == "ACTIVE")
    return list(session.scalars(stmt.order_by(CatalogUnit.code.asc())).all())


def create_unit(session: Session, *, actor: Actor, payload: UnitCreate) -> CatalogUnit:
    _require_adm(actor)
    code = payload.code.strip().upper()
    name = payload.name.strip()
    if not code or not name:
        raise ValidationAppError("Unit code and name are required.")
    if session.scalar(select(CatalogUnit).where(CatalogUnit.code == code)):
        raise ConflictError("Unit code already exists.", code="duplicate_code")

    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    unit = CatalogUnit(
        code=code,
        name=name,
        status="ACTIVE",
        created_by_id=actor.user_id or 0,
        updated_by_id=actor.user_id or 0,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(unit)
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="catalog_unit",
        object_id=unit.id,
        object_code=unit.code,
        action="CREATE",
        after_data={"code": unit.code, "name": unit.name, "status": unit.status},
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(unit)
    return unit


def update_unit(
    session: Session, *, actor: Actor, unit_id: int, payload: UnitUpdate
) -> CatalogUnit:
    _require_adm(actor)
    unit = session.get(CatalogUnit, unit_id)
    if unit is None:
        raise NotFoundError("Unit not found.")
    check_expected_version(unit.version, payload.version)

    before = {"name": unit.name, "status": unit.status}
    if payload.name is not None:
        clean_name = payload.name.strip()
        if not clean_name:
            raise ValidationAppError(
                "Unit name cannot be empty.",
                fields=[FieldError(field="name", message="Cannot be empty.")],
            )
        unit.name = clean_name
    if payload.status is not None:
        unit.status = payload.status
    current = now()
    unit.updated_by_id = actor.user_id or 0
    unit.updated_at = current
    unit.version += 1
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type="catalog_unit",
        object_id=unit.id,
        object_code=unit.code,
        action="UPDATE",
        before_data=before,
        after_data={"name": unit.name, "status": unit.status},
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(unit)
    return unit


def list_warehouse_info(
    session: Session, *, actor: Actor, active_only: bool = False
) -> list[WarehouseInfo]:
    _require_catalog_reader(actor)
    stmt = select(WarehouseInfo)
    if active_only:
        stmt = stmt.where(WarehouseInfo.status == "ACTIVE")
    return list(session.scalars(stmt.order_by(WarehouseInfo.code.asc())).all())


def create_warehouse_info(
    session: Session, *, actor: Actor, payload: WarehouseInfoCreate
) -> WarehouseInfo:
    _require_adm(actor)
    code = payload.code.strip().upper()
    if session.scalar(select(WarehouseInfo).where(WarehouseInfo.code == code)):
        raise ConflictError("Warehouse code already exists.", code="duplicate_code")
    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    wh = WarehouseInfo(
        code=code,
        name=payload.name.strip(),
        address=payload.address.strip(),
        operating_hours=payload.operating_hours,
        contact_phone=payload.contact_phone,
        notes=payload.notes,
        status="ACTIVE",
        created_by_id=actor.user_id or 0,
        updated_by_id=actor.user_id or 0,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(wh)
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="warehouse_info",
        object_id=wh.id,
        object_code=wh.code,
        action="CREATE",
        after_data={"code": wh.code, "name": wh.name, "status": wh.status},
    )
    session.commit()
    session.refresh(wh)
    return wh


def update_warehouse_info(
    session: Session, *, actor: Actor, wh_id: int, payload: WarehouseInfoUpdate
) -> WarehouseInfo:
    _require_adm(actor)
    wh = session.get(WarehouseInfo, wh_id)
    if wh is None:
        raise NotFoundError("Warehouse info not found.")
    check_expected_version(wh.version, payload.version)
    before = {"name": wh.name, "address": wh.address, "status": wh.status}
    if payload.name is not None:
        wh.name = payload.name.strip()
    if payload.address is not None:
        wh.address = payload.address.strip()
    if payload.operating_hours is not None:
        wh.operating_hours = payload.operating_hours
    if payload.contact_phone is not None:
        wh.contact_phone = payload.contact_phone
    if payload.notes is not None:
        wh.notes = payload.notes
    if payload.status is not None:
        wh.status = payload.status
    current = now()
    wh.updated_by_id = actor.user_id or 0
    wh.updated_at = current
    wh.version += 1
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type="warehouse_info",
        object_id=wh.id,
        object_code=wh.code,
        action="UPDATE",
        before_data=before,
        after_data={"name": wh.name, "address": wh.address, "status": wh.status},
    )
    session.commit()
    session.refresh(wh)
    return wh


def list_company_contacts(
    session: Session, *, actor: Actor, active_only: bool = False
) -> list[CompanyContact]:
    _require_catalog_reader(actor)
    stmt = select(CompanyContact)
    if active_only:
        stmt = stmt.where(CompanyContact.status == "ACTIVE")
    return list(session.scalars(stmt.order_by(CompanyContact.id.asc())).all())


def create_company_contact(
    session: Session, *, actor: Actor, payload: CompanyContactCreate
) -> CompanyContact:
    _require_adm(actor)
    current = now()
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    contact = CompanyContact(
        contact_type=payload.contact_type,
        label=payload.label.strip(),
        value=payload.value.strip(),
        is_primary=payload.is_primary,
        status="ACTIVE",
        created_by_id=actor.user_id or 0,
        updated_by_id=actor.user_id or 0,
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(contact)
    session.flush()
    record_audit(
        session,
        actor=actor,
        object_type="company_contact",
        object_id=contact.id,
        action="CREATE",
        after_data={"contact_type": contact.contact_type, "label": contact.label},
    )
    session.commit()
    session.refresh(contact)
    return contact


def update_company_contact(
    session: Session, *, actor: Actor, contact_id: int, payload: CompanyContactUpdate
) -> CompanyContact:
    _require_adm(actor)
    contact = session.get(CompanyContact, contact_id)
    if contact is None:
        raise NotFoundError("Company contact not found.")
    check_expected_version(contact.version, payload.version)
    before = {"label": contact.label, "value": contact.value, "status": contact.status}
    if payload.label is not None:
        contact.label = payload.label.strip()
    if payload.value is not None:
        contact.value = payload.value.strip()
    if payload.is_primary is not None:
        contact.is_primary = payload.is_primary
    if payload.status is not None:
        contact.status = payload.status
    current = now()
    contact.updated_by_id = actor.user_id or 0
    contact.updated_at = current
    contact.version += 1
    set_db_session_context(session, actor=actor, today_override=local_today(current))
    record_audit(
        session,
        actor=actor,
        object_type="company_contact",
        object_id=contact.id,
        action="UPDATE",
        before_data=before,
        after_data={"label": contact.label, "value": contact.value, "status": contact.status},
    )
    try:
        session.commit()
    except DBAPIError as exc:
        session.rollback()
        raise translate_db_error(exc) from exc
    session.refresh(contact)
    return contact
