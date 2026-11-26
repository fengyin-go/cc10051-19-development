"""延误办理视图路由：窗口查询、窗口核对、重办凭据与回执补报。

与通用资源路由并列注册，路径前缀 /api/delay-board 固定，
必须在 /api/{module} 动态路由之前匹配（main.py 中先注册本路由）。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.delay_board import delay_board_service

router = APIRouter(prefix="/api/delay-board", tags=["延误办理视图"])


class WindowCheckPayload(BaseModel):
    window: str
    entity: str
    operator: str = ""
    remark: str | None = None


class FollowupOpenPayload(BaseModel):
    batch: str
    operator: str = ""
    source_check: str | None = None
    reason: str | None = None


class FollowupAcceptPayload(BaseModel):
    acceptor: str = ""


class FollowupSendPayload(BaseModel):
    operator: str = ""


class FollowupClosePayload(BaseModel):
    # board = 从看板办理凭据核销；task = 由已接单的人在分发任务核销。
    entry: str = "board"
    operator: str = ""
    basis: str | None = None
    note: str | None = None


class ReceiptReportPayload(BaseModel):
    batch: str
    delivered_at: str
    reported_at: str
    operator: str = ""
    note: str | None = None


@router.get("/windows")
def get_windows(window: str | None = None, entity: str | None = None) -> dict[str, Any]:
    """按业务时间窗口（可叠加订阅实体）查询延误指标与批次明细。"""
    return delay_board_service.list_windows(window=window, entity=entity)


@router.get("/windows/detail")
def get_window_detail(window: str, entity: str) -> dict[str, Any]:
    detail = delay_board_service.window_detail(window, entity)
    if detail is None:
        raise HTTPException(status_code=404, detail="该窗口 × 订阅实体下没有分发任务")
    return detail


@router.get("/checks")
def get_checks(window: str | None = None) -> dict[str, Any]:
    """回查窗口核对时固化显示的数字。"""
    return {"items": delay_board_service.list_checks(window)}


@router.post("/checks")
def post_check(payload: WindowCheckPayload) -> dict[str, Any]:
    return delay_board_service.check_window(
        payload.window, payload.entity, payload.operator, payload.remark)


@router.get("/followups")
def get_followups(batch: str | None = None) -> dict[str, Any]:
    return {"items": delay_board_service.list_followups(batch)}


@router.post("/followups")
def open_followup(payload: FollowupOpenPayload) -> dict[str, Any]:
    return delay_board_service.open_followup(
        payload.batch, payload.operator, payload.source_check, payload.reason)


@router.post("/followups/{ticket_id}/accept")
def accept_followup(ticket_id: int, payload: FollowupAcceptPayload) -> dict[str, Any]:
    return delay_board_service.accept_followup(ticket_id, payload.acceptor)


@router.post("/followups/{ticket_id}/send")
def send_followup(ticket_id: int, payload: FollowupSendPayload) -> dict[str, Any]:
    return delay_board_service.send_request(ticket_id, payload.operator)


@router.post("/followups/{ticket_id}/close")
def close_followup(ticket_id: int, payload: FollowupClosePayload) -> dict[str, Any]:
    if payload.entry not in ("board", "task"):
        raise HTTPException(status_code=400, detail="核销入口只支持 board 或 task")
    return delay_board_service.close_followup(
        ticket_id, payload.operator, payload.entry, payload.basis, payload.note)


@router.get("/corrections")
def get_corrections(batch: str | None = None) -> dict[str, Any]:
    """迟到回执留下的更正依据。"""
    return {"items": delay_board_service.list_corrections(batch)}


@router.get("/receipt-events")
def get_receipt_events(batch: str) -> dict[str, Any]:
    return {"items": delay_board_service.list_receipt_events(batch)}


@router.post("/receipts/report")
def post_receipt(payload: ReceiptReportPayload) -> dict[str, Any]:
    """补报签收回执（含迟到回执）。重复回传幂等忽略，只有一条有效确认。"""
    return delay_board_service.report_receipt(
        payload.batch, payload.delivered_at, payload.reported_at,
        payload.operator, payload.note,
    )
