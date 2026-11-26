<template>
  <section class="page delay-page" data-testid="delay-board">
    <header class="page-head">
      <div>
        <h2>延误办理视图（按真实送达）</h2>
        <p class="page-desc">
          按业务时间窗口 × 订阅实体，用分发任务时间与实际签收时刻计算送达延误和回执滞后；
          支持窗口核对、异常批次重办、迟到回执补报与双入口核销。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="refresh-delay" @click="reloadAll">刷新延误视图</button>
      </div>
    </header>

    <p v-if="generatedAt" class="refresh-hint">视图口径生成于 {{ generatedAt }}，延误按真实送达时刻实时重算</p>

    <!-- 窗口查询条件 -->
    <form class="filter-bar" @submit.prevent="reloadWindows">
      <label class="filter-item">
        <span>业务窗口</span>
        <select v-model="filterWindow" data-testid="filter-window">
          <option value="">全部窗口</option>
          <option v-for="w in windowOptions" :key="w" :value="w">{{ w.slice(11, 16) }} 窗口</option>
        </select>
      </label>
      <label class="filter-item">
        <span>订阅实体</span>
        <select v-model="filterEntity" data-testid="filter-entity">
          <option value="">全部实体</option>
          <option v-for="e in entityOptions" :key="e" :value="e">{{ e }}</option>
        </select>
      </label>
      <button class="btn primary" data-testid="query-delay" type="submit">查询窗口</button>
      <button class="btn ghost" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div v-if="errorMessage" class="error-banner" data-testid="delay-error">{{ errorMessage }}</div>

    <!-- 总量卡片 -->
    <div class="stat-row">
      <article v-for="card in totalCards" :key="card.label" class="stat-card" :class="card.tone">
        <span class="stat-label">{{ card.label }}</span>
        <strong class="stat-value">{{ card.value }}</strong>
      </article>
    </div>

    <!-- 窗口分组指标 -->
    <article v-for="block in windows" :key="`${block.业务窗口}-${block.实体编码}`" class="window-card">
      <header class="window-head" @click="toggle(block)">
        <div>
          <strong>{{ block.业务窗口 }} 窗口 · {{ block.实体编码 }}</strong>
          <span class="muted">截止 {{ block.窗口截止 }}</span>
          <span v-if="block.延误批次数" class="badge danger">延误 {{ block.延误批次数 }}</span>
          <span v-if="block.迟到回执数" class="badge warn">迟到回执 {{ block.迟到回执数 }}</span>
        </div>
        <span class="link">{{ expandedKey === keyOf(block) ? '收起明细' : '展开核对/重办' }}</span>
      </header>

      <div class="window-metrics">
        <span>分发 <b>{{ block.分发总数 }}</b></span>
        <span>已送达 <b>{{ block.已送达 }}</b></span>
        <span>等待回执 <b>{{ block.等待回执 }}</b></span>
        <span>未送达 <b>{{ block.未送达 }}</b></span>
        <span>平均送达延误 <b>{{ block.平均送达延误分钟 }} 分</b></span>
        <span>平均回执滞后 <b>{{ block.平均回执滞后分钟 }} 分</b></span>
        <span>在途延误合计 <b>{{ block.在途延误分钟合计 }} 分</b></span>
        <span>可加回待交付 <b>{{ block.可加回待交付数 }}</b></span>
      </div>

      <div v-if="expandedKey === keyOf(block)" class="window-body">
        <!-- 批次明细表 -->
        <table class="data-table">
          <thead>
            <tr>
              <th>分发批次</th><th>订阅方</th><th>发布批次</th><th>实际送达</th>
              <th>回执上报</th><th>送达状态</th><th>回执状态</th>
              <th>送达延误(分)</th><th>回执滞后(分)</th><th>在途延误(分)</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in block.批次明细" :key="m.分发批次" :data-status="m.送达状态"
                :class="{ delayed: m.是否延误 }">
              <td>{{ m.分发批次 }}<span v-if="m.迟到回执" class="badge warn">迟到</span></td>
              <td>{{ m.订阅方 }}</td>
              <td>{{ m.发布批次 }}</td>
              <td>{{ m.实际送达时间 ?? '—' }}</td>
              <td>{{ m.回执上报时间 ?? '—' }}</td>
              <td>{{ m.送达状态 }}</td>
              <td>{{ m.回执状态 }}</td>
              <td>{{ m.送达延误分钟 ?? '—' }}</td>
              <td>{{ m.回执滞后分钟 ?? '—' }}</td>
              <td>{{ m.在途延误分钟 ?? '—' }}</td>
              <td class="row-actions">
                <button class="link" type="button" @click="openFollowupModal(m)">发起重办</button>
                <button class="link" type="button" @click="openReportModal(m)">补报回执</button>
                <button class="link" type="button" @click="openEvents(m.分发批次)">回执事件</button>
              </td>
            </tr>
          </tbody>
        </table>

        <!-- 未回执明细 + 待交付范围 -->
        <div class="two-col">
          <div>
            <h4>未回执明细（继续跟进依据）</h4>
            <ul class="plain-list">
              <li v-for="m in pendingReceipts(block)" :key="m.分发批次">
                {{ m.分发批次 }} · {{ m.订阅方 }} ·
                <span :class="m.未送达 ? 'text-danger' : 'text-warn'">
                  {{ m.未送达 ? '未送达' : '等待回执' }}
                </span>
                <template v-if="m.在途延误分钟 !== null"> · 在途已延误 {{ m.在途延误分钟 }} 分</template>
              </li>
              <li v-if="!pendingReceipts(block).length" class="muted">本窗口批次均已回收回执</li>
            </ul>
          </div>
          <div>
            <h4>可加回本实体待交付范围（{{ block.可加回待交付数 }}）</h4>
            <ul class="plain-list">
              <li v-for="item in addBackScope(block)" :key="item.分发批次">
                {{ item.分发批次 }} · {{ item.订阅方 }} · 加回原因：{{ item.加回原因 }}
              </li>
            </ul>
          </div>
        </div>

        <!-- 窗口操作 -->
        <div class="window-actions">
          <button class="btn primary" type="button" :data-testid="`check-${block.实体编码}`"
                  @click="openCheckModal(block)">核对本窗口（固化当时数字）</button>
          <button class="btn" type="button" @click="loadChecks(block)">回查历史核对快照</button>
        </div>
        <ul v-if="checksFor(block).length" class="check-list">
          <li v-for="c in checksFor(block)" :key="c.核对编号">
            <b>{{ c.核对编号 }}</b> · {{ c.核对时间 }} · {{ c.核对人 }} ·
            当时已送达 {{ c.当时指标['已送达'] }} / 未送达 {{ c.当时指标['未送达'] }}
            / 延误 {{ c.当时指标['延误批次'] }}
            <span class="muted">（迟到回执不改写此快照）</span>
          </li>
        </ul>

        <!-- 重办凭据 -->
        <h4>回执重办凭据</h4>
        <table class="data-table">
          <thead>
            <tr>
              <th>重办编号</th><th>分发批次</th><th>状态</th><th>发起人/时间</th>
              <th>受理人/时间</th><th>发出时间</th><th>核销人/入口/时间</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="t in followupsFor(block)" :key="t.重办编号" :data-ticket-status="t.状态">
              <td>{{ t.重办编号 }}</td>
              <td>{{ t.分发批次 }}</td>
              <td><span class="badge" :class="ticketTone(t.状态)">{{ t.状态 }}</span>
                <span v-if="t.是否在途" class="badge warn">在途请求</span></td>
              <td>{{ t.发起人 }}<br /><span class="muted">{{ t.发起时间 }}</span></td>
              <td>{{ t.受理人 ?? '—' }}<br /><span class="muted">{{ t.受理时间 ?? '—' }}</span></td>
              <td>{{ t.发出时间 ?? '未发出' }}</td>
              <td>
                <template v-if="t.核销人">{{ t.核销人 }} · {{ t.核销入口 }}<br />
                  <span class="muted">{{ t.核销时间 }}</span></template>
                <template v-else>—</template>
              </td>
              <td class="row-actions">
                <button v-if="t.状态 === '待受理'" class="link" type="button"
                        @click="doAccept(t)">分发任务受理</button>
                <button v-if="t.状态 === '已受理'" class="link" type="button"
                        @click="doSend(t)">发出催办请求</button>
                <button v-if="['待受理', '已受理', '在途'].includes(t.状态)" class="link"
                        type="button" @click="openCloseModal(t, 'board')">看板凭据核销</button>
                <button v-if="['待受理', '已受理', '在途'].includes(t.状态)" class="link"
                        type="button" @click="openCloseModal(t, 'task')">分发任务核销</button>
              </td>
            </tr>
            <tr v-if="!followupsFor(block).length">
              <td colspan="8" class="empty-state">该窗口暂无重办凭据，可在上方批次行发起</td>
            </tr>
          </tbody>
        </table>
      </div>
    </article>

    <!-- 迟到回执更正依据 -->
    <section class="correction-panel">
      <h3>迟到回执更正依据 <button class="btn" type="button" @click="loadCorrections">刷新</button></h3>
      <table v-if="corrections.length" class="data-table">
        <thead>
          <tr><th>更正编号</th><th>分发批次</th><th>实际送达</th><th>回执上报</th>
            <th>送达延误(分)</th><th>回执滞后(分)</th><th>记录时间/操作人</th><th>说明</th></tr>
        </thead>
        <tbody>
          <tr v-for="c in corrections" :key="c.更正编号">
            <td>{{ c.更正编号 }}</td><td>{{ c.分发批次 }}</td>
            <td>{{ c.实际送达时间 }}</td><td>{{ c.回执上报时间 }}</td>
            <td>{{ c.送达延误分钟 }}</td><td>{{ c.回执滞后分钟 }}</td>
            <td>{{ c.记录时间 }}<br /><span class="muted">{{ c.操作人 }}</span></td>
            <td>{{ c.备注 }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">暂无迟到回执更正记录。</p>
    </section>

    <!-- 发起重办弹窗 -->
    <div v-if="followupModal" class="modal-backdrop" data-testid="followup-modal">
      <form class="modal" @submit.prevent="submitFollowup">
        <h3>为 {{ followupModal.batch.分发批次 }} 发起回执重办</h3>
        <p class="muted">同一批次存在进行中凭据时后端拒绝重复发起；已回收有效回执的批次无需重办。</p>
        <label class="create-field"><span>值班操作人</span>
          <input v-model="followupModal.operator" required placeholder="如：当班值班员" /></label>
        <label class="create-field"><span>关联核对编号（可选）</span>
          <input v-model="followupModal.sourceCheck" placeholder="如：CHK-0900" /></label>
        <label class="create-field"><span>重办理由</span>
          <input v-model="followupModal.reason" placeholder="如：窗口交接后仍未收到签收" /></label>
        <div class="page-actions">
          <button class="btn" type="button" @click="followupModal = null">取消</button>
          <button class="btn primary" type="submit">确认发起</button>
        </div>
      </form>
    </div>

    <!-- 补报回执弹窗 -->
    <div v-if="reportModal" class="modal-backdrop" data-testid="report-modal">
      <form class="modal" @submit.prevent="submitReport">
        <h3>补报签收回执：{{ reportModal.batch.分发批次 }}</h3>
        <p class="muted">重复回传只记事件不计入，每个分发只有一条有效确认；迟到回执自动生成更正依据。</p>
        <label class="create-field"><span>实际送达时间</span>
          <input v-model="reportModal.deliveredAt" required placeholder="2026-11-26T09:58:00" /></label>
        <label class="create-field"><span>回执上报时间</span>
          <input v-model="reportModal.reportedAt" required placeholder="2026-11-26T10:12:00" /></label>
        <label class="create-field"><span>操作人</span>
          <input v-model="reportModal.operator" placeholder="当班值班员" /></label>
        <label class="create-field"><span>备注</span>
          <input v-model="reportModal.note" placeholder="如：收件方补来签收" /></label>
        <div class="page-actions">
          <button class="btn" type="button" @click="reportModal = null">取消</button>
          <button class="btn primary" type="submit">提交回执</button>
        </div>
      </form>
    </div>

    <!-- 核销弹窗 -->
    <div v-if="closeModal" class="modal-backdrop" data-testid="close-modal">
      <form class="modal" @submit.prevent="submitClose">
        <h3>核销重办 {{ closeModal.ticket.重办编号 }}</h3>
        <p class="muted">
          核销入口：{{ closeModal.entry === 'board' ? '看板办理凭据' : '分发任务核销' }} ·
          当前状态：{{ closeModal.ticket.状态 }}
          <template v-if="closeModal.ticket.是否在途">（存在在途催办，核销后收件方不会再收到重复催办）</template>
        </p>
        <label class="create-field"><span>核销操作人</span>
          <input v-model="closeModal.operator" required placeholder="如：当班值班员 / 接单员" /></label>
        <label class="create-field"><span>核销依据</span>
          <input v-model="closeModal.basis" placeholder="如：10:12 补到有效签收" /></label>
        <div class="page-actions">
          <button class="btn" type="button" @click="closeModal = null">取消</button>
          <button class="btn primary" type="submit">确认核销</button>
        </div>
      </form>
    </div>

    <!-- 窗口核对弹窗 -->
    <div v-if="checkModal" class="modal-backdrop" data-testid="check-modal">
      <form class="modal" @submit.prevent="submitCheck">
        <h3>核对窗口 {{ checkModal.block.业务窗口 }} · {{ checkModal.block.实体编码 }}</h3>
        <p class="muted">提交后固化当前显示数字，后续迟到回执只写更正依据，不改写这份快照。</p>
        <label class="create-field"><span>核对人</span>
          <input v-model="checkModal.operator" required placeholder="如：交班值班员" /></label>
        <label class="create-field"><span>核对备注</span>
          <input v-model="checkModal.remark" placeholder="如：值班交接，决定对 D-9 发起重办" /></label>
        <div class="page-actions">
          <button class="btn" type="button" @click="checkModal = null">取消</button>
          <button class="btn primary" type="submit">确认核对</button>
        </div>
      </form>
    </div>

    <!-- 回执事件抽屉 -->
    <div v-if="eventsModal" class="modal-backdrop" data-testid="events-modal" @click.self="eventsModal = null">
      <div class="modal">
        <h3>{{ eventsModal.batch }} 回执事件流</h3>
        <table class="data-table">
          <thead><tr><th>事件编号</th><th>上报时间</th><th>类型</th><th>是否计入</th><th>备注</th></tr></thead>
          <tbody>
            <tr v-for="e in eventsModal.events" :key="e.事件编号">
              <td>{{ e.事件编号 }}</td><td>{{ e.上报时间 }}</td>
              <td><span class="badge" :class="e.事件类型 === '有效确认' ? 'ok' : 'warn'">{{ e.事件类型 }}</span></td>
              <td>{{ e.是否计入 ? '计入' : '忽略' }}</td><td>{{ e.备注 }}</td>
            </tr>
          </tbody>
        </table>
        <div class="page-actions"><button class="btn primary" type="button" @click="eventsModal = null">关闭</button></div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  acceptFollowup,
  closeFollowup,
  createCheck,
  fetchChecks,
  fetchCorrections,
  fetchFollowups,
  fetchReceiptEvents,
  fetchWindows,
  openFollowup,
  reportReceipt,
  sendFollowup,
} from '@/api/delay-board'
import type {
  BatchMetric,
  FollowupTicket,
  ReceiptCorrection,
  ReceiptEvent,
  WindowBlock,
  WindowCheck,
  WindowList,
} from '@/api/delay-board'

const windows = ref<WindowBlock[]>([])
const generatedAt = ref('')
const filterWindow = ref('')
const filterEntity = ref('')
const expandedKey = ref('')
const errorMessage = ref('')
const checks = ref<WindowCheck[]>([])
const corrections = ref<ReceiptCorrection[]>([])
const followups = ref<FollowupTicket[]>([])

const followupModal = ref<{
  batch: BatchMetric
  operator: string
  sourceCheck: string
  reason: string
} | null>(null)
const reportModal = ref<{
  batch: BatchMetric
  deliveredAt: string
  reportedAt: string
  operator: string
  note: string
} | null>(null)
const closeModal = ref<{
  ticket: FollowupTicket
  entry: 'board' | 'task'
  operator: string
  basis: string
} | null>(null)
const checkModal = ref<{ block: WindowBlock; operator: string; remark: string } | null>(null)
const eventsModal = ref<{ batch: string; events: ReceiptEvent[] } | null>(null)

const windowOptions = ref<string[]>([])
const entityOptions = ref<string[]>([])

async function loadFilterOptions() {
  try {
    const all = await fetchWindows()
    windowOptions.value = Array.from(
      new Set(all.windows.map((w) => `${apiWin(w)}:00`)),
    ).sort()
    entityOptions.value = Array.from(new Set(all.windows.map((w) => w.实体编码))).sort()
  } catch {
    // 下拉项加载失败不阻塞主查询
  }
}

const totalCards = computed(() => {
  const totals = windows.value.reduce(
    (acc, w) => {
      acc.分发总数 += w.分发总数
      acc.已送达 += w.已送达
      acc.等待回执 += w.等待回执
      acc.未送达 += w.未送达
      acc.延误 += w.延误批次数
      acc.可加回 += w.可加回待交付数
      return acc
    },
    { 分发总数: 0, 已送达: 0, 等待回执: 0, 未送达: 0, 延误: 0, 可加回: 0 },
  )
  return [
    { label: '窗口分发总数', value: totals.分发总数, tone: '' },
    { label: '已送达', value: totals.已送达, tone: 'ok' },
    { label: '等待回执', value: totals.等待回执, tone: 'warn' },
    { label: '未送达', value: totals.未送达, tone: 'warn' },
    { label: '延误批次', value: totals.延误, tone: totals.延误 ? 'danger' : 'ok' },
    { label: '可加回待交付', value: totals.可加回, tone: '' },
  ]
})

function keyOf(block: WindowBlock): string {
  return `${block.业务窗口}-${block.实体编码}`
}

/** 统一成「2026-11-26 09:00」16 位前缀，兼容后端带 T 与页面带空格两种时间格式。 */
function normWin(value: string | null): string {
  return (value ?? '').replace('T', ' ').slice(0, 16)
}

/** 调后端接口时使用带 T 的 ISO 前缀。 */
function apiWin(block: WindowBlock): string {
  return (block.业务窗口 ?? '').replace(' ', 'T')
}

function toggle(block: WindowBlock) {
  const key = keyOf(block)
  expandedKey.value = expandedKey.value === key ? '' : key
  if (expandedKey.value) {
    void loadChecks(block)
    void loadFollowups()
  }
}

function pendingReceipts(block: WindowBlock): BatchMetric[] {
  return block.批次明细.filter((m) => m.回执状态 !== '已回收')
}

function addBackScope(block: WindowBlock) {
  return block.待交付范围 ?? block.批次明细
    .filter((m) => m.可加回待交付)
    .map((m) => ({
      分发批次: m.分发批次,
      订阅方: m.订阅方,
      加回原因: m.等待回执 ? '等待回执' : m.未送达 ? '未送达' : '已送达',
    }))
}

function followupsFor(block: WindowBlock): FollowupTicket[] {
  const winPrefix = normWin(block.业务窗口)
  return followups.value.filter(
    (t) => normWin(t.业务窗口).startsWith(winPrefix) && t.实体编码 === block.实体编码,
  )
}

function checksFor(block: WindowBlock): WindowCheck[] {
  const winPrefix = normWin(block.业务窗口)
  return checks.value.filter(
    (c) => normWin(c.业务窗口).startsWith(winPrefix) && c.实体编码 === block.实体编码,
  )
}

function ticketTone(status: string): string {
  if (status === '已核销' || status === '已关闭') return 'ok'
  if (status === '在途') return 'warn'
  return ''
}

async function reloadWindows() {
  errorMessage.value = ''
  try {
    const payload: WindowList = await fetchWindows(
      filterWindow.value || undefined,
      filterEntity.value || undefined,
    )
    windows.value = payload.windows
    generatedAt.value = payload.generated_at
    if (windows.value.length && !expandedKey.value) expandedKey.value = keyOf(windows.value[0])
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '延误视图读取失败'
  }
}

function resetFilters() {
  filterWindow.value = ''
  filterEntity.value = ''
  void reloadWindows()
}

async function reloadAll() {
  await reloadWindows()
  await Promise.all([loadFollowups(), loadCorrections()])
  checks.value = []
}

async function loadChecks(block: WindowBlock) {
  const winPrefix = apiWin(block)
  try {
    const payload = await fetchChecks(winPrefix)
    const others = checks.value.filter((c) => !c.业务窗口.startsWith(winPrefix))
    const merged = [...others]
    for (const item of payload.items) {
      if (!merged.some((c) => c.核对编号 === item.核对编号)) merged.push(item)
    }
    checks.value = merged
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '核对快照读取失败'
  }
}

async function loadFollowups() {
  try {
    followups.value = (await fetchFollowups()).items
  } catch {
    followups.value = []
  }
}

async function loadCorrections() {
  try {
    corrections.value = (await fetchCorrections()).items
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '更正依据读取失败'
  }
}

function openFollowupModal(batch: BatchMetric) {
  followupModal.value = { batch, operator: '当班值班员', sourceCheck: '', reason: '' }
}

async function submitFollowup() {
  if (!followupModal.value) return
  const { batch, operator, sourceCheck, reason } = followupModal.value
  const result = await openFollowup({
    batch: batch.分发批次,
    operator,
    source_check: sourceCheck || undefined,
    reason: reason || undefined,
  })
  followupModal.value = null
  if (!result.ok) {
    errorMessage.value = result.message
    return
  }
  errorMessage.value = ''
  await loadFollowups()
}

function openReportModal(batch: BatchMetric) {
  reportModal.value = {
    batch,
    deliveredAt: batch.实际送达时间 ? batch.实际送达时间.replace(' ', 'T') + ':00' : '',
    reportedAt: '',
    operator: '当班值班员',
    note: '',
  }
}

async function submitReport() {
  if (!reportModal.value) return
  const { batch, deliveredAt, reportedAt, operator, note } = reportModal.value
  const result = await reportReceipt({
    batch: batch.分发批次,
    delivered_at: deliveredAt,
    reported_at: reportedAt,
    operator: operator || undefined,
    note: note || undefined,
  })
  reportModal.value = null
  errorMessage.value = result.ok ? '' : result.message
  await reloadAll()
}

function openCloseModal(ticket: FollowupTicket, entry: 'board' | 'task') {
  closeModal.value = { ticket, entry, operator: entry === 'board' ? '当班值班员' : '分发任务接单员', basis: '' }
}

async function submitClose() {
  if (!closeModal.value) return
  const { ticket, entry, operator, basis } = closeModal.value
  const result = await closeFollowup(ticket.id, {
    entry,
    operator,
    basis: basis || undefined,
  })
  closeModal.value = null
  errorMessage.value = result.ok ? '' : result.message
  await Promise.all([loadFollowups(), reloadWindows()])
}

function openCheckModal(block: WindowBlock) {
  checkModal.value = { block, operator: '交班值班员', remark: '' }
}

async function submitCheck() {
  if (!checkModal.value) return
  const { block, operator, remark } = checkModal.value
  const winValue = `${apiWin(block)}:00`
  const result = await createCheck({
    window: winValue,
    entity: block.实体编码,
    operator,
    remark: remark || undefined,
  })
  checkModal.value = null
  errorMessage.value = result.ok ? '' : result.message
  if (result.ok) await loadChecks(block)
}

async function openEvents(batch: string) {
  try {
    const payload = await fetchReceiptEvents(batch)
    eventsModal.value = { batch, events: payload.items }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回执事件读取失败'
  }
}

async function doAccept(ticket: FollowupTicket) {
  const result = await acceptFollowup(ticket.id, '分发任务接单员')
  errorMessage.value = result.ok ? '' : result.message
  await loadFollowups()
}

async function doSend(ticket: FollowupTicket) {
  const result = await sendFollowup(ticket.id, '分发任务接单员')
  errorMessage.value = result.ok ? '' : result.message
  await loadFollowups()
}

onMounted(() => {
  void loadFilterOptions()
  void reloadWindows()
  void loadFollowups()
  void loadCorrections()
})
</script>

<style scoped>
.delay-page .refresh-hint { color: var(--muted); font-size: 12px; }
.window-card { background: #fff; border: 1px solid var(--border); border-radius: 8px; margin-bottom: 12px; overflow: hidden; }
.window-head { display: flex; justify-content: space-between; align-items: center; padding: 10px 14px; cursor: pointer; }
.window-head .muted { margin-left: 10px; font-size: 12px; }
.window-metrics { display: flex; flex-wrap: wrap; gap: 14px; padding: 8px 14px; border-top: 1px solid var(--border); font-size: 13px; color: var(--muted); }
.window-metrics b { color: #1f2937; }
.window-body { padding: 10px 14px 14px; border-top: 1px solid var(--border); }
.window-actions { display: flex; gap: 10px; margin: 12px 0; }
.two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin: 10px 0; }
.plain-list { margin: 6px 0; padding-left: 18px; font-size: 13px; line-height: 1.9; }
.check-list { margin: 6px 0 12px; padding-left: 18px; font-size: 13px; line-height: 1.9; color: #334155; }
.badge { display: inline-block; border-radius: 10px; padding: 1px 8px; font-size: 12px; margin-left: 6px; background: #e2e8f0; color: #334155; }
.badge.ok { background: #dcfce7; color: #166534; }
.badge.warn { background: #fef3c7; color: #92400e; }
.badge.danger { background: #fee2e2; color: #991b1b; }
tr.delayed td { background: #fff7ed; }
.text-danger { color: #b42318; font-weight: 600; }
.text-warn { color: #b45309; font-weight: 600; }
.muted { color: var(--muted); font-size: 12px; }
.correction-panel { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; }
.correction-panel h3 { display: flex; justify-content: space-between; align-items: center; margin: 0 0 10px; font-size: 15px; }
.error-banner { background: #fee2e2; color: #991b1b; border-radius: 6px; padding: 8px 12px; font-size: 13px; margin-bottom: 10px; }
.stat-card.ok { border-left: 3px solid #16a34a; }
.stat-card.warn { border-left: 3px solid #d97706; }
.stat-card.danger { border-left: 3px solid #dc2626; }
</style>
