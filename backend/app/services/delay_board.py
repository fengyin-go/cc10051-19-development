"""延误办理领域服务：按业务时间窗口，用真实送达与签收回执计算延误指标。

数据链路位置：治理看板的办理端，消费分发任务（dist_task）的分发时间、
实际送达时间与回执上报时间，输出每个「业务窗口 × 订阅实体」的延误指标、
未回执明细与可加回待交付范围，并承接：

- 窗口核对（固化当时显示的数字，供交接后回查）；
- 回执重办凭据（看板发起、分发任务核销，两处可对账，杜绝重复催办）；
- 迟到回执补报（幂等：同一分发只承认一条有效确认，重复回传不计入、
  不虚构第二段延误；迟到回执单独留更正依据，不改写历史快照）。

口径约定：
- 送达延误 = max(0, 实际送达时间 - 窗口截止)，窗口截止 = 业务窗口 + 60 分钟；
- 回执滞后 = 回执上报时间 - 实际送达时间（仅在两者都存在时计算）；
- 同一分发只进入它的发布实体与业务时间窗口，不跨窗口/实体聚合。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.seed_delay import SCENARIO_NOW, WINDOW_DEADLINE_MINUTES
from app.store import store

VALID_TICKET_STATUS = ("待受理", "已受理", "在途", "已核销", "已关闭")


def _parse(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    text = str(value).strip().replace("Z", "")
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _fmt(value: datetime | None) -> str | None:
    return value.strftime("%Y-%m-%d %H:%M") if value else None


def _minutes(delta: timedelta) -> int:
    return int(round(delta.total_seconds() / 60))


class DelayBoardService:
    """无状态服务：所有数据落在内存仓库的场景表上。"""

    MODULE = "dist_task"

    # ------------------------------------------------------------------
    # 基础读取
    # ------------------------------------------------------------------
    def _scenario_tasks(self) -> list[dict[str, Any]]:
        """只取带业务窗口的场景分发任务，通用示例数据不参与延误口径。"""
        return [t for t in store.rows("dist_task") if t.get("业务窗口")]

    def _find_task(self, batch: str) -> dict[str, Any] | None:
        return next((t for t in self._scenario_tasks()
                     if t.get("分发批次") == batch), None)

    @staticmethod
    def _window_end(window: datetime) -> datetime:
        return window + timedelta(minutes=WINDOW_DEADLINE_MINUTES)

    def _deadline(self, task: dict[str, Any]) -> datetime | None:
        window = _parse(task.get("业务窗口"))
        return self._window_end(window) if window else None

    # ------------------------------------------------------------------
    # 单批次延误指标（实时口径，迟到回执到达后自动按真实时刻重算）
    # ------------------------------------------------------------------
    def _task_metrics(self, task: dict[str, Any], now: datetime) -> dict[str, Any]:
        window = _parse(task.get("业务窗口"))
        deadline = self._window_end(window) if window else None
        delivered_at = _parse(task.get("实际送达时间"))
        reported_at = _parse(task.get("回执上报时间"))

        delivery_delay: int | None = None
        receipt_lag: int | None = None
        if delivered_at and deadline:
            delivery_delay = max(0, _minutes(delivered_at - deadline))
        if delivered_at and reported_at:
            receipt_lag = max(0, _minutes(reported_at - delivered_at))

        is_delivered = delivered_at is not None
        waiting_receipt = is_delivered and reported_at is None
        in_delivery = not is_delivered
        # 未送达且已过窗口截止 → 实时延误；已送达 → 按真实送达是否越线。
        overdue = (delivery_delay or 0) > 0 or (
            in_delivery and deadline is not None and now > deadline
        )
        pending_overdue_minutes = (
            _minutes(now - deadline) if in_delivery and deadline and now > deadline else None
        )
        return {
            "id": task.get("id"),
            "分发批次": task.get("分发批次"),
            "订阅方": task.get("订阅方"),
            "实体编码": task.get("实体编码"),
            "发布批次": task.get("发布批次"),
            "业务窗口": _fmt(window),
            "窗口截止": _fmt(deadline),
            "分发时间": _fmt(_parse(task.get("分发时间"))),
            "实际送达时间": _fmt(delivered_at),
            "回执上报时间": _fmt(reported_at),
            "送达状态": "已送达" if is_delivered else "未送达",
            "回执状态": "已回收" if reported_at else ("等待回执" if is_delivered else "未回收"),
            "送达延误分钟": delivery_delay,
            "回执滞后分钟": receipt_lag,
            "在途延误分钟": pending_overdue_minutes,
            "是否延误": overdue,
            "迟到回执": bool(task.get("迟到回执")),
            "等待回执": waiting_receipt,
            "未送达": in_delivery,
            "可加回待交付": is_delivered or in_delivery,
        }

    # ------------------------------------------------------------------
    # 窗口聚合：延误视图主查询
    # ------------------------------------------------------------------
    def list_windows(
        self,
        *,
        window: str | None = None,
        entity: str | None = None,
        now_value: str | None = None,
    ) -> dict[str, Any]:
        now = _parse(now_value) or _parse(SCENARIO_NOW)
        tasks = self._scenario_tasks()
        if window:
            tasks = [t for t in tasks if str(t.get("业务窗口", "")).startswith(window)]
        if entity:
            tasks = [t for t in tasks if t.get("实体编码") == entity]

        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for task in tasks:
            key = (str(task.get("业务窗口", "")), str(task.get("实体编码", "")))
            groups.setdefault(key, []).append(task)

        windows: list[dict[str, Any]] = []
        for (win, ent), rows in sorted(groups.items()):
            metrics = [self._task_metrics(t, now) for t in rows]
            delivered = [m for m in metrics if m["送达状态"] == "已送达"]
            waiting = [m for m in metrics if m["等待回执"]]
            undelivered = [m for m in metrics if m["未送达"]]
            delay_values = [m["送达延误分钟"] for m in metrics
                            if m["送达延误分钟"] is not None]
            lag_values = [m["回执滞后分钟"] for m in metrics
                          if m["回执滞后分钟"] is not None]
            in_flight = [m for m in metrics if m["在途延误分钟"] is not None]
            windows.append({
                "业务窗口": _fmt(_parse(win)),
                "实体编码": ent,
                "窗口截止": _fmt(self._window_end(_parse(win))) if _parse(win) else None,
                "分发总数": len(metrics),
                "已送达": len(delivered),
                "等待回执": len(waiting),
                "未送达": len(undelivered),
                "延误批次数": sum(1 for m in metrics if m["是否延误"]),
                "迟到回执数": sum(1 for m in metrics if m["迟到回执"]),
                "平均送达延误分钟": round(sum(delay_values) / len(delay_values), 1)
                if delay_values else 0,
                "平均回执滞后分钟": round(sum(lag_values) / len(lag_values), 1)
                if lag_values else 0,
                "在途延误分钟合计": sum(m["在途延误分钟"] or 0 for m in in_flight),
                # 已送达（含等待回执）+ 未送达，都能加回本实体的待交付范围。
                "可加回待交付数": sum(1 for m in metrics if m["可加回待交付"]),
                "批次明细": metrics,
            })

        totals = {
            "窗口数": len(windows),
            "分发总数": sum(w["分发总数"] for w in windows),
            "已送达": sum(w["已送达"] for w in windows),
            "等待回执": sum(w["等待回执"] for w in windows),
            "未送达": sum(w["未送达"] for w in windows),
            "延误批次数": sum(w["延误批次数"] for w in windows),
            "可加回待交付数": sum(w["可加回待交付数"] for w in windows),
        }
        return {"generated_at": _fmt(now), "totals": totals, "windows": windows}

    def window_detail(
        self, window: str, entity: str, *, now_value: str | None = None
    ) -> dict[str, Any] | None:
        payload = self.list_windows(window=window, entity=entity, now_value=now_value)
        if not payload["windows"]:
            return None
        block = payload["windows"][0]
        # 未回执明细：等待回执 + 未送达，直接对应看板要继续跟进的批次。
        block["未回执明细"] = [
            m for m in block["批次明细"] if m["回执状态"] != "已回收"
        ]
        block["待交付范围"] = [
            {
                "分发批次": m["分发批次"],
                "加回原因": (
                    "等待回执" if m["等待回执"]
                    else ("未送达" if m["未送达"] else "已送达")
                ),
                "订阅方": m["订阅方"],
            }
            for m in block["批次明细"] if m["可加回待交付"]
        ]
        block["跟进凭据"] = [
            self._ticket_summary(t)
            for t in store.rows("delay_followup")
            if t.get("业务窗口", "").startswith(window)
            and (not entity or t.get("实体编码") == entity)
        ]
        return block

    # ------------------------------------------------------------------
    # 窗口核对：固化当时显示的数字（迟到回执不改写它）
    # ------------------------------------------------------------------
    def check_window(
        self, window: str, entity: str, operator: str, remark: str | None
    ) -> dict[str, Any]:
        detail = self.window_detail(window, entity)
        if detail is None:
            return {"ok": False, "message": "窗口或订阅实体下没有分发任务，无法核对"}
        snapshot_metrics = {
            "分发总数": detail["分发总数"],
            "已送达": detail["已送达"],
            "等待回执": detail["等待回执"],
            "未送达": detail["未送达"],
            "延误批次": detail["延误批次数"],
            "平均送达延误分钟": detail["平均送达延误分钟"],
            "平均回执滞后分钟": detail["平均回执滞后分钟"],
        }
        rows = store.rows("delay_window_check")
        check_id = max((int(r.get("id", 0)) for r in rows), default=300) + 1
        record = {
            "id": check_id,
            "status": "已核对",
            "pending": False,
            "abnormal": False,
            "核对编号": f"CHK-{window[11:13].replace(':', '')}{entity[-4:]}-{check_id}",
            "业务窗口": window,
            "实体编码": entity,
            "核对时间": SCENARIO_NOW,
            "核对人": operator or "当班值班员",
            "当时指标": snapshot_metrics,
            "当时任务": [m["分发批次"] for m in detail["批次明细"]],
            "备注": remark or "",
        }
        rows.append(record)
        return {"ok": True, "message": "窗口已核对，当时数字已固化", "entry": record}

    def list_checks(self, window: str | None = None) -> list[dict[str, Any]]:
        rows = store.rows("delay_window_check")
        if window:
            rows = [r for r in rows if str(r.get("业务窗口", "")).startswith(window)]
        return sorted(rows, key=lambda r: str(r.get("核对时间", "")))

    # ------------------------------------------------------------------
    # 回执重办凭据
    # ------------------------------------------------------------------
    def _ticket_summary(self, ticket: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": ticket.get("id"),
            "重办编号": ticket.get("重办编号"),
            "分发批次": ticket.get("分发批次"),
            "业务窗口": _fmt(_parse(ticket.get("业务窗口"))),
            "实体编码": ticket.get("实体编码"),
            "订阅方": ticket.get("订阅方"),
            "状态": ticket.get("status"),
            "发起人": ticket.get("发起人"),
            "发起时间": _fmt(_parse(ticket.get("发起时间"))),
            "受理人": ticket.get("受理人"),
            "受理时间": _fmt(_parse(ticket.get("受理时间"))),
            "发出时间": _fmt(_parse(ticket.get("发出时间"))),
            "核销人": ticket.get("核销人"),
            "核销时间": _fmt(_parse(ticket.get("核销时间"))),
            "核销入口": ticket.get("核销入口"),
            "核销依据": ticket.get("核销依据"),
            "跟进结论": ticket.get("跟进结论"),
            "来源核对": ticket.get("来源核对"),
            "是否在途": ticket.get("status") == "在途",
        }

    def list_followups(self, batch: str | None = None) -> list[dict[str, Any]]:
        rows = store.rows("delay_followup")
        if batch:
            rows = [r for r in rows if r.get("分发批次") == batch]
        return [self._ticket_summary(t) for t in rows]

    def open_followup(
        self, batch: str, operator: str, source_check: str | None, reason: str | None
    ) -> dict[str, Any]:
        task = self._find_task(batch)
        if task is None:
            return {"ok": False, "message": f"分发批次 {batch} 不存在或不在延误办理范围"}
        if task.get("回执上报时间"):
            return {"ok": False, "message": "该批次已有有效签收回执，无需发起重办"}
        open_status = ("待受理", "已受理", "在途")
        existing = next((t for t in store.rows("delay_followup")
                         if t.get("分发批次") == batch and t.get("status") in open_status), None)
        if existing:
            return {"ok": False, "message": f"已有进行中的重办凭据 {existing.get('重办编号')}，不能重复发起"}
        rows = store.rows("delay_followup")
        ticket_id = max((int(r.get("id", 0)) for r in rows), default=400) + 1
        ticket = {
            "id": ticket_id,
            "status": "待受理",
            "pending": True,
            "abnormal": False,
            "重办编号": f"RB-{batch}-{ticket_id}",
            "分发批次": batch,
            "业务窗口": task.get("业务窗口"),
            "实体编码": task.get("实体编码"),
            "订阅方": task.get("订阅方"),
            "来源核对": source_check or "",
            "发起时间": SCENARIO_NOW,
            "发起人": operator or "当班值班员",
            "受理时间": None,
            "受理人": None,
            "发出时间": None,
            "核销时间": None,
            "核销人": None,
            "核销入口": None,
            "核销依据": None,
            "关闭备注": reason or "",
            "跟进结论": "待受理",
        }
        rows.append(ticket)
        return {"ok": True, "message": "回执重办已发起，等待分发任务受理", "entry": ticket}

    def accept_followup(self, ticket_id: int, acceptor: str) -> dict[str, Any]:
        ticket = store.find("delay_followup", ticket_id)
        if ticket is None:
            return {"ok": False, "message": "重办凭据不存在"}
        if ticket["status"] != "待受理":
            return {"ok": False, "message": f"凭据当前为「{ticket['status']}」，无需重复受理"}
        ticket["status"] = "已受理"
        ticket["受理人"] = acceptor or "分发任务接单员"
        ticket["受理时间"] = SCENARIO_NOW
        ticket["跟进结论"] = "已受理，尚未向收件方发出请求"
        return {"ok": True, "message": "分发任务已受理重办，请求尚未发出", "entry": ticket}

    def send_request(self, ticket_id: int, operator: str) -> dict[str, Any]:
        ticket = store.find("delay_followup", ticket_id)
        if ticket is None:
            return {"ok": False, "message": "重办凭据不存在"}
        if ticket["status"] not in ("已受理",):
            if ticket["status"] == "在途":
                return {"ok": False, "message": "催办请求已在途，禁止重复催办收件方"}
            return {"ok": False, "message": f"凭据当前为「{ticket['status']}」，不能发出请求"}
        ticket["status"] = "在途"
        ticket["发出时间"] = SCENARIO_NOW
        ticket["abnormal"] = True
        ticket["跟进结论"] = "催办请求已发出，等待收件方回传"
        return {"ok": True, "message": "回执催办请求已发出，在途期间不会重复催办", "entry": ticket}

    def close_followup(
        self,
        ticket_id: int,
        operator: str,
        entry: str,
        basis: str | None,
        note: str | None,
    ) -> dict[str, Any]:
        """核销重办。看板凭据与分发任务两个入口走同一段状态机，同一核销人留痕。"""
        ticket = store.find("delay_followup", ticket_id)
        if ticket is None:
            return {"ok": False, "message": "重办凭据不存在"}
        if ticket["status"] in ("已核销", "已关闭"):
            return {"ok": False, "message": "凭据已核销，不能重复核销"}
        source = "看板办理凭据" if entry == "board" else "分发任务核销"
        task = self._find_task(str(ticket.get("分发批次")))
        has_receipt = bool(task and task.get("回执上报时间"))
        in_flight = ticket["status"] == "在途"

        ticket["status"] = "已核销"
        ticket["pending"] = False
        ticket["abnormal"] = False
        ticket["核销时间"] = SCENARIO_NOW
        ticket["核销人"] = operator or "当班值班员"
        ticket["核销入口"] = source
        ticket["核销依据"] = basis or ("补到有效签收回执" if has_receipt else "人工核销")
        ticket["关闭备注"] = note or ""
        ticket["跟进结论"] = (
            "凭迟到签收回执核销，收件方不会再收到重复催办"
            if has_receipt else "人工核销关闭"
        )
        return {
            "ok": True,
            "message": f"重办已从{source}核销",
            "entry": self._ticket_summary(ticket),
            "audit": {
                "核销人": ticket["核销人"],
                "核销入口": source,
                "核销时间": ticket["核销时间"],
                "核销依据": ticket["核销依据"],
                "关闭前是否在途": in_flight,
                "关闭后是否仍有在途请求": False,
                "批次是否已有有效回执": has_receipt,
            },
        }

    # ------------------------------------------------------------------
    # 回执补报（含迟到回执）：幂等的唯一有效确认
    # ------------------------------------------------------------------
    def report_receipt(
        self,
        batch: str,
        delivered_at: str,
        reported_at: str,
        operator: str | None,
        note: str | None,
    ) -> dict[str, Any]:
        task = self._find_task(batch)
        if task is None:
            return {"ok": False, "message": f"分发批次 {batch} 不在延误办理范围"}
        delivered = _parse(delivered_at)
        reported = _parse(reported_at)
        if delivered is None or reported is None:
            return {"ok": False, "message": "送达时间或回执上报时间格式无法识别"}
        if reported < delivered:
            return {"ok": False, "message": "回执上报时间不能早于实际送达时间"}

        events = store.rows("receipt_event")
        # 幂等：同一分发只承认一条有效确认。
        valid = next((e for e in events
                      if e.get("分发批次") == batch and e.get("事件类型") == "有效确认"), None)
        event_id = max((int(e.get("id", 0)) for e in events), default=200) + 1
        if valid is not None:
            events.append({
                "id": event_id,
                "status": "已记账",
                "pending": False,
                "abnormal": False,
                "事件编号": f"RE-{event_id}",
                "分发批次": batch,
                "上报时间": reported_at,
                "事件类型": "重复回传",
                "是否计入": False,
                "备注": note or "重复回传已忽略：已送达计数不变，不产生第二段延误",
            })
            return {
                "ok": True,
                "duplicate": True,
                "message": "重复回传未计入：该批次只有一条有效确认，已送达计数与延误口径不变",
                "有效回执事件": valid.get("事件编号"),
            }

        # 首条有效确认：按真实送达时刻重算延误，并写更正依据（若指标相对核对时变化）。
        deadline = self._deadline(task)
        delivery_delay = max(0, _minutes(delivered - deadline)) if deadline else 0
        receipt_lag = max(0, _minutes(reported - delivered))
        before = {
            "实际送达时间": task.get("实际送达时间"),
            "回执上报时间": task.get("回执上报时间"),
            "送达延误分钟": task.get("送达延误分钟"),
            "回执滞后分钟": task.get("回执滞后分钟"),
            "分发状态": task.get("分发状态"),
            "回执状态": task.get("回执状态"),
        }
        is_late = bool(deadline and reported > deadline)
        task["实际送达时间"] = delivered_at
        task["回执上报时间"] = reported_at
        task["送达延误分钟"] = delivery_delay
        task["回执滞后分钟"] = receipt_lag
        task["有效回执事件"] = event_id
        task["迟到回执"] = is_late
        task["status"] = "已送达"
        task["分发状态"] = "已送达"
        task["回执状态"] = "已回收"
        task["pending"] = False
        task["abnormal"] = delivery_delay > 0

        events.append({
            "id": event_id,
            "status": "已记账",
            "pending": False,
            "abnormal": False,
            "事件编号": f"RE-{event_id}",
            "分发批次": batch,
            "上报时间": reported_at,
            "事件类型": "有效确认",
            "是否计入": True,
            "备注": note or ("迟到回执补报" if is_late else "签收确认"),
        })

        correction = None
        if is_late:
            corrections = store.rows("receipt_correction")
            corr_id = max((int(c.get("id", 0)) for c in corrections), default=500) + 1
            correction = {
                "id": corr_id,
                "status": "已更正",
                "pending": False,
                "abnormal": False,
                "更正编号": f"CR-{batch}-{corr_id}",
                "分发批次": batch,
                "业务窗口": task.get("业务窗口"),
                "实体编码": task.get("实体编码"),
                "发布批次": task.get("发布批次"),
                "实际送达时间": delivered_at,
                "回执上报时间": reported_at,
                "送达延误分钟": delivery_delay,
                "回执滞后分钟": receipt_lag,
                "更正前口径": before,
                "更正后口径": {
                    "实际送达时间": delivered_at,
                    "回执上报时间": reported_at,
                    "送达延误分钟": delivery_delay,
                    "回执滞后分钟": receipt_lag,
                },
                "记录时间": SCENARIO_NOW,
                "操作人": operator or "当班值班员",
                "备注": note or "迟到回执到达，按真实送达与上报时间更正延误指标",
            }
            corrections.append(correction)

        open_ticket = next((t for t in store.rows("delay_followup")
                            if t.get("分发批次") == batch
                            and t.get("status") in ("待受理", "已受理", "在途")), None)
        return {
            "ok": True,
            "duplicate": False,
            "message": "有效签收已记账，延误指标已按真实送达时刻重算",
            "送达延误分钟": delivery_delay,
            "回执滞后分钟": receipt_lag,
            "迟到回执": is_late,
            "待核销重办": self._ticket_summary(open_ticket) if open_ticket else None,
            "correction": correction,
        }

    def list_corrections(self, batch: str | None = None) -> list[dict[str, Any]]:
        rows = store.rows("receipt_correction")
        if batch:
            rows = [r for r in rows if r.get("分发批次") == batch]
        return rows

    def list_receipt_events(self, batch: str) -> list[dict[str, Any]]:
        return [e for e in store.rows("receipt_event") if e.get("分发批次") == batch]


delay_board_service = DelayBoardService()
