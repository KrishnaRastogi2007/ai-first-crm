"""Manage CRM templates and prepare authorized WhatsApp click-to-chat links."""
from urllib.parse import urlencode


from fastapi import APIRouter, Depends, HTTPException
from app.modules.communication.schemas import EditTemplate, OpenChat, RecordId, Template
from sqlalchemy import select, text

from app.modules.communication.models import WhatsAppTemplate

from app.api.v1.compliance import audit_change
from app.core.dependencies import require_roles
from app.db.database import get_db
from app.modules.communication.templates import render

router = APIRouter(prefix="/api/v2/whatsapp", tags=["WhatsApp"])
operator = require_roles("admin", "field_representative")
admin = require_roles("admin")


@router.get("/templates")
async def templates(user=Depends(operator), db=Depends(get_db)):
    query = select(WhatsAppTemplate).order_by(WhatsAppTemplate.name, WhatsAppTemplate.id)
    if user.role != "admin":
        query = query.where(WhatsAppTemplate.active.is_(True))
    return (await db.scalars(query)).all()


@router.post("/templates", status_code=201)
async def create(data: Template, user=Depends(admin), db=Depends(get_db)):
    key = await db.scalar(text("""INSERT INTO whatsapp_templates(name,body,active)
        VALUES (:name,:body,:active) RETURNING id"""), data.model_dump())
    await audit_change(db,user.id,"whatsapp_templates",key,"INSERT",{},{"name":data.name,"version":1})
    await db.commit()
    return {"id": key}


@router.put("/templates/{key}")
async def update(key: RecordId, data: EditTemplate, user=Depends(admin), db=Depends(get_db)):
    version = await db.scalar(text("""UPDATE whatsapp_templates SET name=:name,body=:body,
        active=:active,version=version+1 WHERE id=:key AND version=:version RETURNING version"""),
        {**data.model_dump(), "key":key})
    if version is None:
        raise HTTPException(409,"Refresh the template list before editing")
    await audit_change(db,user.id,"whatsapp_templates",key,"UPDATE",{"version":data.version},{"version":version})
    await db.commit()
    return {"version":version}


async def prepare(db, user, hcp_id, template_id):
    row = (await db.execute(text("""SELECT h.id AS hcp_id,t.id,t.body,t.version,h.name AS hcp_name,h.phone,h.assigned_to
        FROM hcps h CROSS JOIN whatsapp_templates t WHERE h.id=:hcp AND t.id=:template
        AND t.active AND (:admin OR h.assigned_to=:actor) FOR SHARE OF h,t"""),
        {"hcp":hcp_id,"template":template_id,"admin":user.role=="admin","actor":user.id})).mappings().first()
    if row is None:
        raise HTTPException(404,"Assigned HCP or active template unavailable")
    return render({**row,"rep_name":user.name}), row["version"]


@router.get("/hcps/{hcp_id}/activities")
async def activities(hcp_id: RecordId, user=Depends(operator), db=Depends(get_db)):
    items = await db.execute(text("""
        SELECT a.id, a.event, a.created_at, a.template_id, a.template_version, u.name AS actor_name
        FROM communication_activities a JOIN hcps h ON h.id=a.hcp_id LEFT JOIN users u ON u.id=a.actor_id
        WHERE h.id=:hcp AND (:admin OR h.assigned_to=:actor)
        ORDER BY a.id DESC LIMIT 20
    """), {"hcp": hcp_id, "actor": user.id, "admin": user.role == "admin"})
    return items.mappings().all()


@router.get("/hcps/{hcp_id}/preview")
async def preview(hcp_id: RecordId, template_id: RecordId, user=Depends(operator), db=Depends(get_db)):
    (phone,message,fingerprint), _ = await prepare(db,user,hcp_id,template_id)
    return {"phone":phone,"message":message,"fingerprint":fingerprint}


@router.post("/hcps/{hcp_id}/open")
async def open_chat(hcp_id: RecordId,data: OpenChat,user=Depends(operator),db=Depends(get_db)):
    (phone,message,fingerprint), version = await prepare(db,user,hcp_id,data.template_id)
    if fingerprint != data.fingerprint:
        raise HTTPException(409,"Recipient or template changed. Preview again.")
    params = {"hcp":hcp_id,"actor":user.id,"template":data.template_id,"version":version,
              "request":data.request_id,"fingerprint":fingerprint}
    key = await db.scalar(text("""INSERT INTO communication_activities
        (actor_id,hcp_id,template_id,template_version,request_id,fingerprint)
        VALUES (:actor,:hcp,:template,:version,:request,:fingerprint)
        ON CONFLICT(request_id) DO NOTHING RETURNING id"""),params)
    if key:
        await audit_change(db,user.id,"communication_activities",key,"INSERT",{},
                           {"event":"click_to_chat_requested","hcp_id":hcp_id})
    else:
        key = await db.scalar(text("""SELECT id FROM communication_activities WHERE request_id=:request
            AND actor_id=:actor AND hcp_id=:hcp AND fingerprint=:fingerprint"""),params)
        if key is None:
            raise HTTPException(409,"Request ID already used")
    await db.commit()
    return {"url":"https://wa.me/"+phone[1:]+"?"+urlencode({"text":message}), "activity_id":key}
