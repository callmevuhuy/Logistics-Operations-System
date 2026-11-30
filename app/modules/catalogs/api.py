"""REST API routes for shared catalogs (ADM-03)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.permissions import Actor
from app.modules.auth.deps import get_current_actor
from app.modules.catalogs import service as catalog_service
from app.modules.catalogs.schemas import (
    CompanyContactCreate,
    CompanyContactOut,
    CompanyContactUpdate,
    ServiceCatalogOut,
    UnitCreate,
    UnitOut,
    UnitUpdate,
    VehicleTypeCreate,
    VehicleTypeOut,
    VehicleTypeUpdate,
    WarehouseInfoCreate,
    WarehouseInfoOut,
    WarehouseInfoUpdate,
)

router = APIRouter(prefix="/catalogs", tags=["catalogs"])


@router.get("/services", response_model=list[ServiceCatalogOut])
def api_list_services(
    actor: Actor = Depends(get_current_actor), db: Session = Depends(get_db)
) -> list[ServiceCatalogOut]:
    rows = catalog_service.list_services(db, actor=actor)
    return [
        ServiceCatalogOut(
            code=r.code, name=r.name, description=r.description, is_active=r.is_active
        )
        for r in rows
    ]


@router.get("/vehicle-types", response_model=list[VehicleTypeOut])
def api_list_vehicle_types(
    active_only: bool = Query(default=False),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[VehicleTypeOut]:
    rows = catalog_service.list_vehicle_types(db, actor=actor, active_only=active_only)
    return [
        VehicleTypeOut(
            id=r.id,
            code=r.code,
            name=r.name,
            description=r.description,
            default_capacity_kg=r.default_capacity_kg,
            status=r.status,
            version=r.version,
        )
        for r in rows
    ]


@router.post("/vehicle-types", response_model=VehicleTypeOut, status_code=201)
def api_create_vehicle_type(
    payload: VehicleTypeCreate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> VehicleTypeOut:
    r = catalog_service.create_vehicle_type(db, actor=actor, payload=payload)
    return VehicleTypeOut(
        id=r.id,
        code=r.code,
        name=r.name,
        description=r.description,
        default_capacity_kg=r.default_capacity_kg,
        status=r.status,
        version=r.version,
    )


@router.patch("/vehicle-types/{vt_id}", response_model=VehicleTypeOut)
def api_update_vehicle_type(
    vt_id: int,
    payload: VehicleTypeUpdate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> VehicleTypeOut:
    r = catalog_service.update_vehicle_type(db, actor=actor, vt_id=vt_id, payload=payload)
    return VehicleTypeOut(
        id=r.id,
        code=r.code,
        name=r.name,
        description=r.description,
        default_capacity_kg=r.default_capacity_kg,
        status=r.status,
        version=r.version,
    )


@router.get("/units", response_model=list[UnitOut])
def api_list_units(
    active_only: bool = Query(default=False),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[UnitOut]:
    rows = catalog_service.list_units(db, actor=actor, active_only=active_only)
    return [
        UnitOut(id=r.id, code=r.code, name=r.name, status=r.status, version=r.version) for r in rows
    ]


@router.post("/units", response_model=UnitOut, status_code=201)
def api_create_unit(
    payload: UnitCreate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> UnitOut:
    r = catalog_service.create_unit(db, actor=actor, payload=payload)
    return UnitOut(id=r.id, code=r.code, name=r.name, status=r.status, version=r.version)


@router.patch("/units/{unit_id}", response_model=UnitOut)
def api_update_unit(
    unit_id: int,
    payload: UnitUpdate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> UnitOut:
    r = catalog_service.update_unit(db, actor=actor, unit_id=unit_id, payload=payload)
    return UnitOut(id=r.id, code=r.code, name=r.name, status=r.status, version=r.version)


@router.get("/warehouses", response_model=list[WarehouseInfoOut])
def api_list_warehouses(
    active_only: bool = Query(default=False),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[WarehouseInfoOut]:
    rows = catalog_service.list_warehouse_info(db, actor=actor, active_only=active_only)
    return [
        WarehouseInfoOut(
            id=r.id,
            code=r.code,
            name=r.name,
            address=r.address,
            operating_hours=r.operating_hours,
            contact_phone=r.contact_phone,
            notes=r.notes,
            status=r.status,
            version=r.version,
        )
        for r in rows
    ]


@router.post("/warehouses", response_model=WarehouseInfoOut, status_code=201)
def api_create_warehouse(
    payload: WarehouseInfoCreate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> WarehouseInfoOut:
    r = catalog_service.create_warehouse_info(db, actor=actor, payload=payload)
    return WarehouseInfoOut(
        id=r.id,
        code=r.code,
        name=r.name,
        address=r.address,
        operating_hours=r.operating_hours,
        contact_phone=r.contact_phone,
        notes=r.notes,
        status=r.status,
        version=r.version,
    )


@router.patch("/warehouses/{wh_id}", response_model=WarehouseInfoOut)
def api_update_warehouse(
    wh_id: int,
    payload: WarehouseInfoUpdate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> WarehouseInfoOut:
    r = catalog_service.update_warehouse_info(db, actor=actor, wh_id=wh_id, payload=payload)
    return WarehouseInfoOut(
        id=r.id,
        code=r.code,
        name=r.name,
        address=r.address,
        operating_hours=r.operating_hours,
        contact_phone=r.contact_phone,
        notes=r.notes,
        status=r.status,
        version=r.version,
    )


@router.get("/contacts", response_model=list[CompanyContactOut])
def api_list_contacts(
    active_only: bool = Query(default=False),
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> list[CompanyContactOut]:
    rows = catalog_service.list_company_contacts(db, actor=actor, active_only=active_only)
    return [
        CompanyContactOut(
            id=r.id,
            contact_type=r.contact_type,
            label=r.label,
            value=r.value,
            is_primary=r.is_primary,
            status=r.status,
            version=r.version,
        )
        for r in rows
    ]


@router.post("/contacts", response_model=CompanyContactOut, status_code=201)
def api_create_contact(
    payload: CompanyContactCreate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CompanyContactOut:
    r = catalog_service.create_company_contact(db, actor=actor, payload=payload)
    return CompanyContactOut(
        id=r.id,
        contact_type=r.contact_type,
        label=r.label,
        value=r.value,
        is_primary=r.is_primary,
        status=r.status,
        version=r.version,
    )


@router.patch("/contacts/{contact_id}", response_model=CompanyContactOut)
def api_update_contact(
    contact_id: int,
    payload: CompanyContactUpdate,
    actor: Actor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> CompanyContactOut:
    r = catalog_service.update_company_contact(
        db, actor=actor, contact_id=contact_id, payload=payload
    )
    return CompanyContactOut(
        id=r.id,
        contact_type=r.contact_type,
        label=r.label,
        value=r.value,
        is_primary=r.is_primary,
        status=r.status,
        version=r.version,
    )
