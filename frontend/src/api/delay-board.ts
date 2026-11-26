/** 延误办理视图接口封装：窗口查询、核对、重办凭据、回执补报与更正依据。 */
import { request } from './client'

export type BatchMetric = {
  id: number
  分发批次: string
  订阅方: string
  实体编码: string
  发布批次: string
  业务窗口: string | null
  窗口截止: string | null
  分发时间: string | null
  实际送达时间: string | null
  回执上报时间: string | null
  送达状态: string
  回执状态: string
  送达延误分钟: number | null
  回执滞后分钟: number | null
  在途延误分钟: number | null
  是否延误: boolean
  迟到回执: boolean
  等待回执: boolean
  未送达: boolean
  可加回待交付: boolean
}

export type WindowBlock = {
  业务窗口: string | null
  实体编码: string
  窗口截止: string | null
  分发总数: number
  已送达: number
  等待回执: number
  未送达: number
  延误批次数: number
  迟到回执数: number
  平均送达延误分钟: number
  平均回执滞后分钟: number
  在途延误分钟合计: number
  可加回待交付数: number
  批次明细: BatchMetric[]
  未回执明细?: BatchMetric[]
  待交付范围?: { 分发批次: string; 加回原因: string; 订阅方: string }[]
  跟进凭据?: FollowupTicket[]
}

export type WindowList = {
  generated_at: string
  totals: Record<string, number>
  windows: WindowBlock[]
}

export type FollowupTicket = {
  id: number
  重办编号: string
  分发批次: string
  业务窗口: string | null
  实体编码: string
  订阅方: string
  状态: string
  发起人: string
  发起时间: string | null
  受理人: string | null
  受理时间: string | null
  发出时间: string | null
  核销人: string | null
  核销时间: string | null
  核销入口: string | null
  核销依据: string | null
  跟进结论: string
  来源核对: string
  是否在途: boolean
}

export type WindowCheck = {
  id: number
  核对编号: string
  业务窗口: string
  实体编码: string
  核对时间: string
  核对人: string
  当时指标: Record<string, number>
  当时任务: string[]
  备注: string
}

export type ReceiptCorrection = {
  更正编号: string
  分发批次: string
  业务窗口: string
  实体编码: string
  实际送达时间: string
  回执上报时间: string
  送达延误分钟: number
  回执滞后分钟: number
  更正前口径: Record<string, unknown>
  更正后口径: Record<string, unknown>
  记录时间: string
  操作人: string
  备注: string
}

export type ReceiptEvent = {
  事件编号: string
  分发批次: string
  上报时间: string
  事件类型: string
  是否计入: boolean
  备注: string
}

export type ActionResponse = {
  ok: boolean
  message: string
  [key: string]: unknown
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}`)
  return (await response.json()) as T
}

async function postJson<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return (await response.json()) as T
}

export function fetchWindows(window?: string, entity?: string): Promise<WindowList> {
  const params = new URLSearchParams()
  if (window) params.set('window', window)
  if (entity) params.set('entity', entity)
  return getJson(`/api/delay-board/windows?${params.toString()}`)
}

export function fetchWindowDetail(window: string, entity: string): Promise<WindowBlock> {
  const params = new URLSearchParams({ window, entity })
  return getJson(`/api/delay-board/windows/detail?${params.toString()}`)
}

export function fetchChecks(window?: string): Promise<{ items: WindowCheck[] }> {
  const params = new URLSearchParams()
  if (window) params.set('window', window)
  return getJson(`/api/delay-board/checks?${params.toString()}`)
}

export function createCheck(body: {
  window: string
  entity: string
  operator: string
  remark?: string
}): Promise<ActionResponse> {
  return postJson('/api/delay-board/checks', body)
}

export function fetchFollowups(batch?: string): Promise<{ items: FollowupTicket[] }> {
  const params = new URLSearchParams()
  if (batch) params.set('batch', batch)
  return getJson(`/api/delay-board/followups?${params.toString()}`)
}

export function openFollowup(body: {
  batch: string
  operator: string
  source_check?: string
  reason?: string
}): Promise<ActionResponse> {
  return postJson('/api/delay-board/followups', body)
}

export function acceptFollowup(id: number, acceptor: string): Promise<ActionResponse> {
  return postJson(`/api/delay-board/followups/${id}/accept`, { acceptor })
}

export function sendFollowup(id: number, operator: string): Promise<ActionResponse> {
  return postJson(`/api/delay-board/followups/${id}/send`, { operator })
}

export function closeFollowup(
  id: number,
  body: { entry: 'board' | 'task'; operator: string; basis?: string; note?: string },
): Promise<ActionResponse> {
  return postJson(`/api/delay-board/followups/${id}/close`, body)
}

export function fetchCorrections(batch?: string): Promise<{ items: ReceiptCorrection[] }> {
  const params = new URLSearchParams()
  if (batch) params.set('batch', batch)
  return getJson(`/api/delay-board/corrections?${params.toString()}`)
}

export function fetchReceiptEvents(batch: string): Promise<{ items: ReceiptEvent[] }> {
  return getJson(`/api/delay-board/receipt-events?${new URLSearchParams({ batch })}`)
}

export function reportReceipt(body: {
  batch: string
  delivered_at: string
  reported_at: string
  operator?: string
  note?: string
}): Promise<ActionResponse> {
  return postJson('/api/delay-board/receipts/report', body)
}
