from typing import List, Optional

from fastapi import APIRouter, Cookie, Depends, File, Form, Request, Response, UploadFile
from sqlalchemy.orm import Session

from app.legacy.auth import service as auth_service
from app.legacy.auth.deps import current_hospital, get_current_user
from app.legacy.auth.rbac import Permission, require_permission
from app.legacy.errors import ApiError, not_found
from app.legacy.infra.sqlalchemy.config.database import get_db
from app.legacy.infra.sqlalchemy.models.models import AlertState, User, UserPreference, WorkforceRecord
from app.legacy.infra.sqlalchemy.repositories.hospital import HospitalRepository
from app.legacy.infra.sqlalchemy.repositories.laudo import LaudoFileRepository
from app.legacy.infra.sqlalchemy.repositories.patient import PatientRepository
from app.legacy.infra.sqlalchemy.repositories.professional import ProfessionalRepository
from app.legacy.schema.schemas import (
    FinanceSummary,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    Hospital,
    LaudoFileOut,
    LaudoSignRequest,
    LaudoSignResponse,
    LaudoVerifyResponse,
    LoginRequest,
    Patient,
    Professional,
    RegisterRequest,
    ResetPasswordRequest,
    AuthResponse,
    UserOut,
    PreferenceOut,
    PreferenceUpsert,
    AlertStateOut,
    AlertStateUpsert,
    WorkforceRecordIn,
    WorkforceRecordOut,
)
from app.legacy.services import storage

router = APIRouter()

REFRESH_COOKIE_NAME = "gc_refresh_token"

def _refresh_cookie_path() -> str:
    from app.core.config import settings as app_settings
    return app_settings.api_v1_prefix.rstrip("/") + "/auth"



def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    from app.core.config import settings as app_settings
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        secure=app_settings.environment in {"staging", "production"},
        samesite="lax",
        path=_refresh_cookie_path(),
        max_age=app_settings.refresh_token_expire_days * 24 * 60 * 60,
    )


def _validate_auth_origin(request: Request) -> None:
    from app.core.config import settings as app_settings
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") not in {item.rstrip("/") for item in app_settings.cors_origins}:
        raise ApiError(403, "FORBIDDEN", "Origem não autorizada para operação de sessão")


def _clear_refresh_cookie(response: Response) -> None:
    from app.core.config import settings as app_settings
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=_refresh_cookie_path(),
        httponly=True,
        secure=app_settings.environment in {"staging", "production"},
        samesite="lax",
    )




# ---------- AUTH (GC-3) ----------

@router.post("/auth/register", status_code=201, response_model=AuthResponse)
def register(body: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    _validate_auth_origin(request)
    from app.core.config import settings as app_settings
    if app_settings.environment == "production" or not app_settings.auth_allow_public_registration:
        raise ApiError(403, "FORBIDDEN", "Cadastro público desabilitado")
    tokens = auth_service.register_user(
        db,
        hospital_id=body.hospital_id,
        name=body.name,
        email=body.email,
        password=body.password,
        role=body.role,
    )
    _set_refresh_cookie(response, tokens.refresh_token)
    return tokens


@router.post("/auth/login", response_model=AuthResponse)
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    _validate_auth_origin(request)
    tokens = auth_service.login(db, body.email, body.password, request.client.host if request.client else None)
    _set_refresh_cookie(response, tokens.refresh_token)
    return tokens


@router.post("/auth/refresh", response_model=AuthResponse)
def refresh_token(
    request: Request, response: Response,
    refresh_token: Optional[str] = Cookie(None, alias=REFRESH_COOKIE_NAME),
    db: Session = Depends(get_db),
):
    _validate_auth_origin(request)
    if not refresh_token:
        raise ApiError(401, "UNAUTHORIZED", "Cookie de renovação ausente")
    tokens = auth_service.refresh(db, refresh_token)
    _set_refresh_cookie(response, tokens.refresh_token)
    return tokens


@router.post("/auth/logout")
def logout(
    request: Request, response: Response,
    refresh_token: Optional[str] = Cookie(None, alias=REFRESH_COOKIE_NAME),
    db: Session = Depends(get_db),
):
    _validate_auth_origin(request)
    if refresh_token:
        auth_service.logout(db, refresh_token)
    _clear_refresh_cookie(response)
    return {"message": "Sessão encerrada"}


@router.post("/auth/forgot-password", response_model=ForgotPasswordResponse)
def forgot_password(body: ForgotPasswordRequest, db: Session = Depends(get_db)):
    return auth_service.forgot_password(db, body.email)


@router.post("/auth/reset-password")
def reset_password(body: ResetPasswordRequest, db: Session = Depends(get_db)):
    auth_service.reset_password(db, body.token, body.new_password)
    return {"message": "Senha alterada com sucesso"}


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


# ---------- FINANCE (GC-4) ----------

@router.get("/finance/summary-legacy", response_model=FinanceSummary)
def finance_summary(
    hospital_id: int = Depends(current_hospital),
    user: User = Depends(require_permission(Permission.FINANCE_READ.value)),
):
    return FinanceSummary(
        hospital_id=hospital_id,
        receita_mes=185_420.50,
        despesa_mes=112_300.00,
        margem=round(185_420.50 - 112_300.00, 2),
    )


# ---------- LAUDOS: text sign (GC-4) ----------

@router.post("/laudos/sign", response_model=LaudoSignResponse)
def sign_laudo(
    body: LaudoSignRequest,
    user: User = Depends(require_permission(Permission.LAUDO_SIGN.value)),
):
    return LaudoSignResponse(
        exam_id=body.exam_id,
        signed_by=user.name,
        role=user.role,
        conclusion=body.conclusion,
        message="Laudo assinado com sucesso",
    )


# ---------- LAUDOS: upload + hash + digital signature (base) ----------

@router.post("/laudos/upload", status_code=201, response_model=LaudoFileOut)
async def upload_laudo(
    file: UploadFile = File(...),
    exam_id: Optional[str] = Form(None),
    patient_id: Optional[int] = Form(None),
    notes: Optional[str] = Form(None),
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.LAB_WRITE.value)),
):
    if patient_id is not None and PatientRepository(db, hospital_id).get(patient_id) is None:
        raise ApiError(404, "NOT_FOUND", "Paciente não encontrado")

    allowed_types = {"application/pdf", "image/png", "image/jpeg", "text/plain", "application/octet-stream"}
    if file.content_type not in allowed_types:
        raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "Tipo de arquivo não permitido")
    from app.core.config import settings as app_settings
    data = await file.read(app_settings.max_upload_bytes + 1)
    if len(data) > app_settings.max_upload_bytes:
        raise ApiError(413, "PAYLOAD_TOO_LARGE", "Arquivo excede o tamanho máximo permitido")
    safe_original_filename = (file.filename or "laudo.bin")[:255]
    try:
        detected_type = storage.detect_content_type(data)
        declared_type = "image/jpeg" if file.content_type == "image/jpg" else file.content_type
        if declared_type not in {detected_type, "application/octet-stream"}:
            raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "O conteúdo não corresponde ao tipo declarado")
        stored_path, file_hash, size_bytes = storage.save_upload(
            data, safe_original_filename, hospital_id
        )
    except ValueError as exc:
        code = str(exc)
        if code == "empty":
            raise ApiError(400, "BAD_REQUEST", "Arquivo vazio")
        if code == "too_large":
            raise ApiError(413, "PAYLOAD_TOO_LARGE", "Arquivo excede o tamanho máximo permitido")
        if code == "unsupported_type":
            raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "Tipo de arquivo não permitido")
        raise ApiError(400, "BAD_REQUEST", "Falha ao salvar o arquivo")

    row = LaudoFileRepository(db, hospital_id).create(
        uploaded_by=user.id,
        original_filename=safe_original_filename,
        stored_path=stored_path,
        content_type=detected_type,
        size_bytes=size_bytes,
        file_hash=file_hash,
        patient_id=patient_id,
        exam_id=exam_id,
        notes=notes,
    )
    return row


@router.get("/laudos/files", response_model=List[LaudoFileOut])
def list_laudo_files(
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.LAUDO_READ.value)),
):
    return LaudoFileRepository(db, hospital_id).list_all()


@router.get("/laudos/files/{laudo_id}", response_model=LaudoFileOut)
def get_laudo_file(
    laudo_id: int,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.LAUDO_READ.value)),
):
    row = LaudoFileRepository(db, hospital_id).get(laudo_id)
    if row is None:
        raise not_found("Laudo")
    return row


@router.post("/laudos/files/{laudo_id}/sign", response_model=LaudoFileOut)
def sign_laudo_file(
    laudo_id: int,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.LAUDO_SIGN.value)),
):
    repo = LaudoFileRepository(db, hospital_id)
    row = repo.get(laudo_id)
    if row is None:
        raise not_found("Laudo")
    if row.signature:
        raise ApiError(409, "CONFLICT", "Este laudo já foi assinado")

    signature = storage.sign_hash(row.file_hash, user.id)
    return repo.apply_signature(row, user.id, signature, storage.signing_key_id())


@router.get("/laudos/files/{laudo_id}/verify", response_model=LaudoVerifyResponse)
def verify_laudo_file(
    laudo_id: int,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.LAUDO_READ.value)),
):
    row = LaudoFileRepository(db, hospital_id).get(laudo_id)
    if row is None:
        raise not_found("Laudo")

    try:
        current_hash = storage.read_and_hash(row.stored_path)
    except FileNotFoundError:
        return LaudoVerifyResponse(
            id=row.id,
            file_hash=row.file_hash,
            hash_matches_file=False,
            is_signed=bool(row.signature),
            signature_valid=None,
            message="Arquivo não encontrado no disco",
        )

    hash_ok = current_hash == row.file_hash
    sig_ok = None
    if row.signature and row.signed_by:
        sig_ok = storage.verify_signature(row.file_hash, row.signed_by, row.signature)

    if hash_ok and (sig_ok is True or sig_ok is None):
        message = "Integridade OK" + (" e assinatura válida" if sig_ok else "")
    elif not hash_ok:
        message = "Hash não confere — arquivo pode ter sido alterado"
    else:
        message = "Assinatura inválida"

    return LaudoVerifyResponse(
        id=row.id,
        file_hash=row.file_hash,
        hash_matches_file=hash_ok,
        is_signed=bool(row.signature),
        signature_valid=sig_ok,
        message=message,
    )


# ---------- HOSPITALS ----------

@router.post("/hospitals", status_code=201, response_model=Hospital)
def create_hospital(hospital: Hospital, db: Session = Depends(get_db)):
    from app.core.config import settings as app_settings
    if app_settings.environment == "production":
        raise ApiError(403, "FORBIDDEN", "Provisionamento institucional deve ser realizado por administrador")
    return HospitalRepository(db).create(hospital)


@router.get("/hospitals", response_model=List[Hospital])
def list_hospitals(db: Session = Depends(get_db)):
    from app.core.config import settings as app_settings
    if app_settings.environment == "production":
        raise ApiError(403, "FORBIDDEN", "Listagem pública de instituições desabilitada")
    return HospitalRepository(db).list_all()


# ---------- PATIENTS ----------

@router.get("/patients", response_model=List[Patient])
def list_patients(
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.PATIENTS_READ.value)),
):
    return PatientRepository(db, hospital_id).list_all()


@router.get("/patients/{id}", response_model=Patient)
def get_patient(
    id: int,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.PATIENTS_READ.value)),
):
    patient = PatientRepository(db, hospital_id).get(id)
    if patient is None:
        raise not_found("Paciente")
    return patient


@router.post("/patients", status_code=201, response_model=Patient)
def create_patient(
    patient: Patient,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.PATIENTS_WRITE.value)),
):
    return PatientRepository(db, hospital_id).create(patient)


@router.put("/patients/{id}", response_model=Patient)
def update_patient(
    id: int,
    patient: Patient,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.PATIENTS_WRITE.value)),
):
    updated = PatientRepository(db, hospital_id).update(id, patient)
    if updated is None:
        raise not_found("Paciente")
    return updated


@router.delete("/patients/{id}")
def delete_patient(
    id: int,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.PATIENTS_WRITE.value)),
):
    if PatientRepository(db, hospital_id).deactivate(id) is None:
        raise not_found("Paciente")
    return {"message": "Paciente desativado"}


# ---------- PROFESSIONALS ----------

@router.get("/professionals", response_model=List[Professional])
def list_professionals(
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.PROFESSIONALS_READ.value)),
):
    return ProfessionalRepository(db, hospital_id).list_all()


@router.get("/professionals/{id}", response_model=Professional)
def get_professional(
    id: int,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.PROFESSIONALS_READ.value)),
):
    professional = ProfessionalRepository(db, hospital_id).get(id)
    if professional is None:
        raise not_found("Profissional")
    return professional


@router.post("/professionals", status_code=201, response_model=Professional)
def create_professional(
    professional: Professional,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.PROFESSIONALS_WRITE.value)),
):
    return ProfessionalRepository(db, hospital_id).create(professional)


@router.put("/professionals/{id}", response_model=Professional)
def update_professional(
    id: int,
    professional: Professional,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.PROFESSIONALS_WRITE.value)),
):
    updated = ProfessionalRepository(db, hospital_id).update(id, professional)
    if updated is None:
        raise not_found("Profissional")
    return updated


@router.delete("/professionals/{id}")
def delete_professional(
    id: int,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.PROFESSIONALS_WRITE.value)),
):
    if ProfessionalRepository(db, hospital_id).deactivate(id) is None:
        raise not_found("Profissional")
    return {"message": "Profissional desativado"}


# ---------- USER PREFERENCES ----------

@router.get("/me/preferences/{key}", response_model=PreferenceOut)
def get_preference(
    key: str,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if len(key) > 80:
        raise ApiError(422, "VALIDATION_ERROR", "Identificador de preferência inválido")
    row = db.query(UserPreference).filter(
        UserPreference.hospital_id == hospital_id,
        UserPreference.user_id == user.id,
        UserPreference.key == key,
    ).first()
    return PreferenceOut(key=key, value=row.value if row else {})


@router.put("/me/preferences/{key}", response_model=PreferenceOut)
def put_preference(
    key: str,
    body: PreferenceUpsert,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if len(key) > 80:
        raise ApiError(422, "VALIDATION_ERROR", "Identificador de preferência inválido")
    row = db.query(UserPreference).filter(
        UserPreference.hospital_id == hospital_id,
        UserPreference.user_id == user.id,
        UserPreference.key == key,
    ).first()
    if row is None:
        row = UserPreference(hospital_id=hospital_id, user_id=user.id, key=key, value=body.value)
        db.add(row)
    else:
        row.value = body.value
    db.commit()
    db.refresh(row)
    return PreferenceOut(key=key, value=row.value)


# ---------- ALERT STATES ----------

@router.get("/alerts/states", response_model=list[AlertStateOut])
def list_alert_states(
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    rows = db.query(AlertState).filter(
        AlertState.hospital_id == hospital_id,
        AlertState.user_id == user.id,
    ).all()
    return [AlertStateOut(alert_id=row.alert_id, status=row.status, updated_at=row.updated_at) for row in rows]


@router.put("/alerts/states/{alert_id}", response_model=AlertStateOut)
def upsert_alert_state(
    alert_id: str,
    body: AlertStateUpsert,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not alert_id or len(alert_id) > 100:
        raise ApiError(422, "VALIDATION_ERROR", "Identificador do alerta inválido")
    row = db.query(AlertState).filter(
        AlertState.hospital_id == hospital_id,
        AlertState.user_id == user.id,
        AlertState.alert_id == alert_id,
    ).first()
    if row is None:
        row = AlertState(hospital_id=hospital_id, user_id=user.id, alert_id=alert_id, status=body.status)
        db.add(row)
    else:
        row.status = body.status
    db.commit()
    db.refresh(row)
    return AlertStateOut(alert_id=row.alert_id, status=row.status, updated_at=row.updated_at)


# ---------- WORKFORCE / PRODUCTIVITY ----------

@router.get("/workforce/records", response_model=list[WorkforceRecordOut])
def list_workforce_records(
    kind: Optional[str] = None,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.USERS_MANAGE.value)),
):
    query = db.query(WorkforceRecord).filter(WorkforceRecord.hospital_id == hospital_id)
    if kind:
        query = query.filter(WorkforceRecord.kind == kind)
    rows = query.order_by(WorkforceRecord.created_at.asc()).all()
    return [WorkforceRecordOut(
        id=row.id, kind=row.kind, external_id=row.external_id, payload=row.payload,
        created_at=row.created_at, updated_at=row.updated_at,
    ) for row in rows]


@router.post("/workforce/records", response_model=WorkforceRecordOut)
def upsert_workforce_record(
    body: WorkforceRecordIn,
    hospital_id: int = Depends(current_hospital),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission(Permission.USERS_MANAGE.value)),
):
    row = db.query(WorkforceRecord).filter(
        WorkforceRecord.hospital_id == hospital_id,
        WorkforceRecord.kind == body.kind,
        WorkforceRecord.external_id == body.external_id,
    ).first()
    if row is None:
        row = WorkforceRecord(
            hospital_id=hospital_id, kind=body.kind, external_id=body.external_id,
            payload=body.payload, created_by=user.id, updated_by=user.id,
        )
        db.add(row)
    else:
        row.payload = body.payload
        row.updated_by = user.id
    db.commit()
    db.refresh(row)
    return WorkforceRecordOut(
        id=row.id, kind=row.kind, external_id=row.external_id, payload=row.payload,
        created_at=row.created_at, updated_at=row.updated_at,
    )
