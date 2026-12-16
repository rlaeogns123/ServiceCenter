"""Service center simulator with an independent MySQL schema."""

from contextlib import closing
from hashlib import sha256
from hmac import compare_digest, digest
import logging
import os
import re
from secrets import token_bytes
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from mysql.connector import Error as MySQLError, IntegrityError, connect
from mysql.connector.cursor import MySQLCursorDict
from pydantic import BaseModel, Field, PositiveInt, StringConstraints, UUID4, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = "/api/service-center"
DATABASE = "repairlens_service_center"
COOKIE = "__Host-repairlens-center-demo"
TOTAL_LIMIT = 1000
WORKSPACE_LIMIT = 30
PUBLIC_TEXT = {
    "issue": (
        "배수가 되지 않아 세탁통에 물이 남습니다.",
        "전원이 켜지지 않습니다.",
        "작동 중 소음이 납니다.",
        "냉장고 온도가 내려가지 않습니다.",
        "청소기의 흡입력이 약해졌습니다.",
    ),
    "diagnosis": (
        "시연 점검에서 교체가 필요한 부품을 확인했습니다.",
        "시연 점검에서 부품을 확보하기 어려운 상태를 확인했습니다.",
    ),
    "repair": ("시연 부품 교체 후 동작을 확인했습니다.", "시연 점검과 조정 후 동작을 확인했습니다."),
    "replacement": ("같은 제품군에서 사용할 수 있는 시연용 대체 모델입니다.",),
}
log = logging.getLogger(__name__)
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


def public_host() -> str | None:
    return os.environ.get("SERVICE_CENTER_PUBLIC_HOST") or None


def service_center_access(request: Request, response: Response):
    host = public_host()
    if host:
        if request.url.scheme != "https" or request.url.hostname != host:
            raise HTTPException(404, "수리센터 공개 주소에서 시연해 주세요.")
        origins = {f"https://{host}"}
    else:
        if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
            raise HTTPException(404, "로컬 수리센터 시연에서만 사용할 수 있습니다.")
        port = os.environ.get("SERVICE_CENTER_WEB_PORT", "5186")
        origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and origin not in origins:
        raise HTTPException(403, "수리센터 시연 화면에서 다시 요청해 주세요.")
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix=ROOT, dependencies=[Depends(service_center_access)])
app = FastAPI(title="수리센터 시연")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"] + ([host] if (host := public_host()) else []))


@app.exception_handler(MySQLError)
async def mysql_failure(_request: Request, error: MySQLError) -> JSONResponse:
    log.error("Service center database error (%s)", error.errno)
    return JSONResponse({"detail": "수리센터 데이터베이스에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요."}, 503)


def database():
    with closing(connect(
        host="127.0.0.1", port=int(os.environ.get("SERVICE_CENTER_PORT", "3326")),
        user=os.environ.get("SERVICE_CENTER_USER", "repairlens_center_app"), password=os.environ["SERVICE_CENTER_PASSWORD"],
        database=os.environ.get("SERVICE_CENTER_DATABASE", DATABASE),
        charset="utf8mb4", autocommit=False, connection_timeout=3, read_timeout=8, write_timeout=8,
        time_zone="+00:00",
    )) as connection, closing(connection.cursor(dictionary=True)) as cursor:
        try:
            connection.start_transaction(isolation_level="READ COMMITTED")
            yield cursor
            connection.commit()
        except Exception:
            connection.rollback()
            raise


DB = Annotated[MySQLCursorDict, Depends(database, scope="function")]


def rows(db: DB, statement: str, params: tuple = ()) -> list[dict]:
    db.execute(statement, params)
    return db.fetchall()


def one(db: DB, statement: str, params: tuple = ()) -> dict | None:
    return next(iter(rows(db, statement, params)), None)


def signature(value: str) -> str:
    secret = os.environ.get("SERVICE_CENTER_SECRET", "")
    if len(secret) < 32:
        raise HTTPException(503, "공개 시연 세션 설정을 확인해 주세요.")
    return digest(secret.encode(), value.encode(), "sha256").hex()


def workspace_for(request: Request) -> bytes | None:
    cookie = request.cookies.get(COOKIE, "")
    if re.fullmatch(r"[a-f0-9]{32}\.[a-f0-9]{64}", cookie):
        value, proof = cookie.split(".")
        if compare_digest(proof, signature(value)):
            return bytes.fromhex(value)
    return None


def actor(request: Request, db: DB, role_id: Annotated[str, Header(alias="X-RepairLens-Center-Role", max_length=24)]) -> dict:
    workspace = workspace_for(request) if public_host() else None
    if public_host() and workspace is None:
        raise HTTPException(401, "시연 화면을 새로고침해 주세요.")
    value = one(db, "SELECT actor_id AS id, role FROM demo_actors WHERE actor_id = %s", (role_id,))
    if value is None:
        raise HTTPException(403, "시연 역할을 다시 선택해 주세요.")
    return {**value, "workspace": workspace}


Actor = Annotated[dict, Depends(actor)]


def preset_text(viewer: Actor, kind: str, value: str):
    if viewer["workspace"] is not None and value not in PUBLIC_TEXT[kind]:
        raise HTTPException(422, "공개 시연의 입력 예시를 선택해 주세요.")


class Input(BaseModel):
    model_config = {"extra": "forbid"}


class Intake(Input):
    submission: UUID4
    model_id: PositiveInt
    zone_id: PositiveInt
    issue: Text


class Assignment(Input):
    technician_id: Literal["tech-a", "tech-b"]


class Visit(Input):
    stage: Literal["en_route", "on_site"]


class Diagnosis(Input):
    note: Text
    repairable: bool


class Quote(Input):
    part_id: PositiveInt | None = None
    quantity: Annotated[int, Field(ge=0, le=5, strict=True)]

    @model_validator(mode="after")
    def check_quantity(self):
        if (self.part_id is None) != (self.quantity == 0):
            raise ValueError("부품 선택과 수량을 확인해 주세요.")
        return self


class Payment(Input):
    revision: PositiveInt


class Completion(Input):
    note: Text
    used: Annotated[int, Field(ge=0, le=5, strict=True)]


class Recommendation(Input):
    model_id: PositiveInt
    reason: Text


TICKET = """
    SELECT r.request_id AS id, r.status, r.issue, r.customer_id AS customerId, c.name AS customer,
           r.technician_id AS technicianId, t.name AS technician,
           m.model_id AS modelId, m.model_code AS modelCode, m.name AS model, m.category, m.labor_fee AS labor,
           z.name AS zone, r.created_at AS createdAt
    FROM service_requests r JOIN models m USING (model_id) JOIN service_zones z USING (zone_id)
    JOIN demo_actors c ON c.actor_id = r.customer_id
    LEFT JOIN demo_actors t ON t.actor_id = r.technician_id
"""
QUOTE = """
    SELECT q.part_id AS partId, p.name AS part, q.part_quantity AS quantity, q.part_unit_price AS unitPrice,
           q.labor_fee AS labor, q.labor_fee + q.part_quantity * q.part_unit_price AS amount, q.revision
    FROM repair_quotes q LEFT JOIN parts p USING (part_id) WHERE q.request_id = %s
"""


def scope(viewer: Actor) -> tuple[str, tuple]:
    condition, params = "TRUE", ()
    if viewer["role"] == "customer":
        condition, params = "r.customer_id = %s", (viewer["id"],)
    if viewer["role"] == "technician":
        condition, params = "r.technician_id = %s", (viewer["id"],)
    if viewer["workspace"] is not None:
        condition += """ AND EXISTS (
            SELECT 1 FROM service_request_spaces AS sp WHERE sp.request_id = r.request_id AND sp.workspace_key = %s
        )"""
        params += (viewer["workspace"],)
    return condition, params


def stock_rows(db: DB, viewer: Actor, model_id: int | None = None) -> list[dict]:
    quantity, reserved = "s.quantity", "s.reserved"
    tables = "parts p JOIN part_stock s USING (part_id)"
    params = ()
    if viewer["workspace"] is not None:
        quantity, reserved = "COALESCE(w.quantity, s.quantity)", "COALESCE(w.reserved, 0)"
        tables += " LEFT JOIN service_workspace_stock w ON w.part_id = p.part_id AND w.workspace_key = %s"
        params += (viewer["workspace"],)
    if model_id is not None:
        tables += " JOIN model_parts mp ON mp.part_id = p.part_id AND mp.model_id = %s"
        params += (model_id,)
    return rows(db, f"""
        SELECT p.part_id AS id, p.part_code AS code, p.name, p.unit_price AS price, s.bin_code AS bin,
               {quantity} AS quantity, {reserved} AS reserved, {quantity} - {reserved} AS available
        FROM {tables} ORDER BY s.bin_code
    """, params)


def stock_target(db: DB, viewer: Actor, part_id: int, *, initialize: bool = False) -> tuple[str, str, tuple]:
    workspace = viewer["workspace"]
    if workspace is None:
        return "part_stock", "part_id = %s", (part_id,)
    if initialize:
        db.execute("""
            INSERT INTO service_workspace_stock (workspace_key, part_id, quantity)
            SELECT %s, part_id, quantity FROM part_stock WHERE part_id = %s
            ON DUPLICATE KEY UPDATE quantity = service_workspace_stock.quantity
        """, (workspace, part_id))
    return "service_workspace_stock", "workspace_key = %s AND part_id = %s", (workspace, part_id)


def get_ticket(db: DB, viewer: Actor, number: int, *, lock: bool = False) -> dict:
    predicate, params = scope(viewer)
    if lock:
        db.execute(f"SELECT r.request_id FROM service_requests r WHERE r.request_id = %s AND {predicate} FOR UPDATE",
                   (number, *params))
        if not db.fetchall():
            raise HTTPException(404, "조회할 수 있는 접수가 없습니다.")
    value = one(db, f"{TICKET} WHERE r.request_id = %s AND {predicate}", (number, *params))
    if value is None:
        raise HTTPException(404, "조회할 수 있는 접수가 없습니다.")
    return value


def require(viewer: Actor, role: str):
    if viewer["role"] != role:
        raise HTTPException(403, "이 작업을 수행할 수 있는 역할을 선택해 주세요.")


def at_stage(ticket: dict, *allowed: str):
    if ticket["status"] not in allowed:
        raise HTTPException(409, "현재 처리 단계에서 이 작업을 할 수 없습니다. 접수 상태를 확인해 주세요.")


def event(db: DB, viewer: Actor, number: int, kind: str, message: str):
    db.execute("INSERT INTO request_events (request_id, actor_id, kind, message) VALUES (%s, %s, %s, %s)",
               (number, viewer["id"], kind, message))


def transition(db: DB, viewer: Actor, number: int, status: str, message: str):
    db.execute("UPDATE service_requests SET status = %s WHERE request_id = %s", (status, number))
    event(db, viewer, number, status, message)


@router.get("/health")
def health(db: DB):
    return {"service": "service-center", "database": one(db, "SELECT DATABASE() AS name")["name"]}


@router.post("/session")
def start_session(request: Request, response: Response):
    if public_host() and workspace_for(request) is None:
        value = token_bytes(16).hex()
        response.set_cookie(COOKIE, value + "." + signature(value), max_age=30 * 86400,
                            path="/", secure=True, httponly=True, samesite="strict")
    return {"ready": True}


@router.get("/catalog")
def catalog(db: DB):
    return {
        "actors": rows(db, "SELECT actor_id AS id, name, role FROM demo_actors ORDER BY FIELD(role, 'customer', 'center', 'technician'), actor_id"),
        "zones": rows(db, "SELECT zone_id AS id, name FROM service_zones ORDER BY zone_id"),
        "models": rows(db, "SELECT model_id AS id, model_code AS code, name, category FROM models ORDER BY model_id"),
        "publicText": PUBLIC_TEXT if public_host() else None,
    }


@router.get("/requests")
def requests(db: DB, viewer: Actor, offset: Annotated[int, Query(ge=0, le=100000)] = 0):
    predicate, params = scope(viewer)
    where = f"WHERE {predicate}"
    return {
        "tickets": rows(db, f"{TICKET} {where} ORDER BY r.request_id DESC LIMIT 20 OFFSET %s", (*params, offset)),
        "total": one(db, f"SELECT COUNT(*) AS n FROM service_requests r {where}", params)["n"],
    }


@router.post("/requests")
def register(body: Intake, db: DB, viewer: Actor):
    require(viewer, "customer")
    preset_text(viewer, "issue", body.issue)
    workspace = viewer["workspace"]
    submission = sha256(workspace + body.submission.bytes).digest()[:16] if workspace else body.submission.bytes
    params = (viewer["id"], submission)
    if not one(db, "SELECT model_id FROM models WHERE model_id = %s", (body.model_id,)):
        raise HTTPException(422, "시연 제품을 선택해 주세요.")
    if not one(db, "SELECT zone_id FROM service_zones WHERE zone_id = %s", (body.zone_id,)):
        raise HTTPException(422, "시연 방문 구역을 선택해 주세요.")
    if workspace is not None:
        # Closing this request's connection releases the lock after commit or rollback.
        if one(db, "SELECT GET_LOCK('repairlens.center.public.intake', 2) AS acquired")["acquired"] != 1:
            raise HTTPException(503, "잠시 뒤 문의 등록을 다시 시도해 주세요.")
        existing = one(db, "SELECT request_id FROM service_requests WHERE customer_id = %s AND submission_id = %s", params)
        if existing is None:
            total = one(db, "SELECT COUNT(*) AS n FROM service_request_spaces")["n"]
            mine = one(db, "SELECT COUNT(*) AS n FROM service_request_spaces WHERE workspace_key = %s", (workspace,))["n"]
            if total >= TOTAL_LIMIT or mine >= WORKSPACE_LIMIT:
                raise HTTPException(429, "시연 접수 한도에 도달했습니다. 이미 등록한 문의는 계속 시연할 수 있습니다.")
    try:
        db.execute("""
            INSERT INTO service_requests (customer_id, submission_id, model_id, zone_id, issue)
            VALUES (%s, %s, %s, %s, %s)
        """, (*params, body.model_id, body.zone_id, body.issue))
    except IntegrityError as error:
        if error.errno != 1062:
            raise
        existing = one(db, """
            SELECT request_id AS id, model_id, zone_id, issue FROM service_requests
            WHERE customer_id = %s AND submission_id = %s FOR UPDATE
        """, params)
        if existing and (existing["model_id"], existing["zone_id"], existing["issue"]) == (
            body.model_id, body.zone_id, body.issue,
        ):
            return {"id": existing["id"]}
        raise HTTPException(409, "이미 제출한 문의입니다. 목록에서 접수를 확인해 주세요.") from None
    number = db.lastrowid
    if workspace is not None:
        db.execute("INSERT INTO service_request_spaces (request_id, workspace_key) VALUES (%s, %s)", (number, workspace))
    event(db, viewer, number, "submitted", "고객이 수리 문의를 등록했습니다.")
    return {"id": number}


@router.get("/requests/{number}")
def detail(number: PositiveInt, db: DB, viewer: Actor):
    ticket = get_ticket(db, viewer, number)
    result = {
        "ticket": ticket,
        "quote": one(db, QUOTE, (number,)),
        "payment": one(db, "SELECT amount, paid_at AS paidAt FROM demo_payments WHERE request_id = %s", (number,)),
        "recommendation": one(db, """
            SELECT m.model_code AS code, m.name, p.reason FROM replacement_recommendations p
            JOIN models m USING (model_id) WHERE p.request_id = %s
        """, (number,)),
        "events": rows(db, """
            SELECT e.event_id AS id, e.kind, e.message, a.name AS actor, e.created_at AS at
            FROM request_events e JOIN demo_actors a USING (actor_id)
            WHERE e.request_id = %s ORDER BY e.event_id
        """, (number,)),
        "work": rows(db, """
            SELECT w.work_id AS id, w.phase, w.note, t.name AS technician, p.name AS part, u.quantity
            FROM repair_work w JOIN demo_actors t ON t.actor_id = w.technician_id
            LEFT JOIN part_usage u USING (work_id) LEFT JOIN parts p USING (part_id)
            WHERE w.request_id = %s ORDER BY w.work_id
        """, (number,)),
    }
    if viewer["role"] != "customer":
        result["parts"] = stock_rows(db, viewer, ticket["modelId"])
    return result


@router.post("/requests/{number}/assign")
def assign(number: PositiveInt, body: Assignment, db: DB, viewer: Actor):
    require(viewer, "center")
    ticket = get_ticket(db, viewer, number, lock=True)
    at_stage(ticket, "submitted", "assigned")
    if ticket["technicianId"] == body.technician_id:
        return {"id": number}
    tech = one(db, "SELECT name FROM demo_actors WHERE actor_id = %s AND role = 'technician'", (body.technician_id,))
    if tech is None:
        raise HTTPException(422, "배정 가능한 기사를 선택해 주세요.")
    db.execute("UPDATE service_requests SET technician_id = %s WHERE request_id = %s", (body.technician_id, number))
    transition(db, viewer, number, "assigned", f"{tech['name']}에게 방문을 배정했습니다.")
    return {"id": number}


@router.post("/requests/{number}/visit")
def visit(number: PositiveInt, body: Visit, db: DB, viewer: Actor):
    require(viewer, "technician")
    ticket = get_ticket(db, viewer, number, lock=True)
    if ticket["status"] == body.stage:
        return {"id": number}
    if body.stage == "en_route":
        at_stage(ticket, "assigned")
        message = f"기사가 센터를 출발해 {ticket['zone']}으로 이동 중입니다."
    else:
        at_stage(ticket, "en_route")
        message = f"기사가 {ticket['zone']}에 도착했습니다."
    transition(db, viewer, number, body.stage, message)
    return {"id": number}


@router.post("/requests/{number}/diagnose")
def diagnose(number: PositiveInt, body: Diagnosis, db: DB, viewer: Actor):
    require(viewer, "technician")
    preset_text(viewer, "diagnosis", body.note)
    at_stage(get_ticket(db, viewer, number, lock=True), "on_site")
    db.execute("INSERT INTO repair_work (request_id, technician_id, phase, note) VALUES (%s, %s, 'diagnosis', %s)",
               (number, viewer["id"], body.note))
    status, message = ("quoting", "기사 점검을 마쳤습니다. 센터에서 견적을 준비합니다.") if body.repairable else (
        "unrepairable", "기사 점검 결과 수리가 어려워 센터에서 대체 제품을 안내할 수 있습니다.",
    )
    transition(db, viewer, number, status, message)
    return {"id": number}


@router.post("/requests/{number}/quote")
def quote(number: PositiveInt, body: Quote, db: DB, viewer: Actor):
    require(viewer, "center")
    ticket = get_ticket(db, viewer, number, lock=True)
    at_stage(ticket, "quoting", "awaiting_payment")
    price = 0
    if body.part_id is not None:
        part = next((item for item in stock_rows(db, viewer, ticket["modelId"]) if item["id"] == body.part_id), None)
        if not part or part["available"] < body.quantity:
            raise HTTPException(409, "모델에 맞고 재고가 충분한 부품을 선택해 주세요.")
        price = part["price"]
    db.execute("""
        INSERT INTO repair_quotes (request_id, part_id, part_quantity, part_unit_price, labor_fee)
        VALUES (%s, %s, %s, %s, %s) AS offered
        ON DUPLICATE KEY UPDATE part_id = offered.part_id, part_quantity = offered.part_quantity,
            part_unit_price = offered.part_unit_price, revision = repair_quotes.revision + 1
    """, (number, body.part_id, body.quantity, price, ticket["labor"]))
    transition(db, viewer, number, "awaiting_payment", "센터가 고객에게 시연 견적을 보냈습니다.")
    return {"id": number}


@router.post("/requests/{number}/payment")
def pay(number: PositiveInt, body: Payment, db: DB, viewer: Actor):
    require(viewer, "customer")
    ticket = get_ticket(db, viewer, number, lock=True)
    if ticket["status"] in ("paid", "completed"):
        return {"id": number}
    at_stage(ticket, "awaiting_payment")
    offer = one(db, QUOTE, (number,))
    if offer is None or offer["revision"] != body.revision:
        raise HTTPException(409, "센터에서 갱신한 견적을 다시 확인해 주세요.")
    if offer["partId"] is not None:
        table, predicate, params = stock_target(db, viewer, offer["partId"], initialize=True)
        db.execute(f"""
            UPDATE {table} SET reserved = reserved + %s
            WHERE {predicate} AND quantity - reserved >= %s
        """, (offer["quantity"], *params, offer["quantity"]))
        if db.rowcount != 1:
            raise HTTPException(409, "부품 재고가 변경됐습니다. 센터에서 견적을 갱신해 주세요.")
    db.execute("INSERT INTO demo_payments (request_id, amount) VALUES (%s, %s)", (number, offer["amount"]))
    transition(db, viewer, number, "paid", "고객의 모의 결제와 부품 예약을 기록했습니다.")
    return {"id": number}


@router.post("/requests/{number}/complete")
def complete(number: PositiveInt, body: Completion, db: DB, viewer: Actor):
    require(viewer, "technician")
    preset_text(viewer, "repair", body.note)
    ticket = get_ticket(db, viewer, number, lock=True)
    if ticket["status"] == "completed":
        return {"id": number}
    at_stage(ticket, "paid")
    offer = one(db, QUOTE, (number,))
    if offer is None or body.used != offer["quantity"]:
        raise HTTPException(422, "견적에서 예약된 부품 수량을 확인해 주세요.")
    db.execute("INSERT INTO repair_work (request_id, technician_id, phase, note) VALUES (%s, %s, 'repair', %s)",
               (number, viewer["id"], body.note))
    work = db.lastrowid
    if body.used:
        table, predicate, params = stock_target(db, viewer, offer["partId"])
        db.execute(f"""
            UPDATE {table} SET reserved = reserved - %s, quantity = quantity - %s
            WHERE {predicate} AND reserved >= %s
        """, (body.used, body.used, *params, body.used))
        if db.rowcount != 1:
            raise HTTPException(409, "예약 부품을 확인할 수 없습니다.")
        db.execute("INSERT INTO part_usage (work_id, part_id, quantity) VALUES (%s, %s, %s)",
                   (work, offer["partId"], body.used))
    transition(db, viewer, number, "completed", "기사가 수리와 부품 사용을 기록했습니다.")
    return {"id": number}


@router.post("/requests/{number}/recommend")
def recommend(number: PositiveInt, body: Recommendation, db: DB, viewer: Actor):
    require(viewer, "center")
    preset_text(viewer, "replacement", body.reason)
    ticket = get_ticket(db, viewer, number, lock=True)
    at_stage(ticket, "unrepairable")
    matching = one(db, "SELECT model_id FROM models WHERE model_id = %s AND category = %s AND model_id <> %s",
                   (body.model_id, ticket["category"], ticket["modelId"]))
    if matching is None:
        raise HTTPException(422, "같은 제품 종류의 대체 모델을 선택해 주세요.")
    db.execute("""
        INSERT INTO replacement_recommendations (request_id, model_id, reason) VALUES (%s, %s, %s) AS suggested
        ON DUPLICATE KEY UPDATE model_id = suggested.model_id, reason = suggested.reason
    """, (number, body.model_id, body.reason))
    event(db, viewer, number, "recommendation", "센터가 대체 제품을 안내했습니다.")
    return {"id": number}


@router.get("/dashboard")
def dashboard(db: DB, viewer: Actor):
    require(viewer, "center")
    predicate, params = scope(viewer)
    return {
        "counts": one(db, f"""
            SELECT COUNT(*) AS total, COUNT(CASE WHEN status = 'completed' THEN 1 END) AS completed,
                   COUNT(CASE WHEN status = 'unrepairable' THEN 1 END) AS unrepairable
            FROM service_requests r WHERE {predicate}
        """, params),
        "payments": one(db, f"""
            SELECT COUNT(*) AS count, COALESCE(SUM(d.amount), 0) AS amount
            FROM demo_payments d JOIN service_requests r USING (request_id) WHERE {predicate}
        """, params),
        "stock": stock_rows(db, viewer),
        "usage": rows(db, f"""
            SELECT p.part_code AS code, p.name, SUM(u.quantity) AS used
            FROM part_usage u JOIN parts p USING (part_id) JOIN repair_work w USING (work_id)
            JOIN service_requests r USING (request_id) WHERE {predicate} GROUP BY p.part_id ORDER BY used DESC, p.name
        """, params),
        "recent": rows(db, f"""
            SELECT e.event_id AS id, e.request_id AS ticketId, e.message, e.created_at AS at, a.name AS actor
            FROM request_events e JOIN demo_actors a USING (actor_id)
            JOIN service_requests r USING (request_id) WHERE {predicate} ORDER BY e.event_id DESC LIMIT 16
        """, params),
    }


app.include_router(router)
