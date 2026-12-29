<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import {
  categories,
  correctionLabels,
  formatTime,
  orderPath,
  phases,
  pendingStage,
  request,
  resourceState,
  statuses,
  writeOrder,
  type Order,
  type Resource,
} from './api'
import WithdrawPlan from './WithdrawPlan.vue'
import ReschedulePlan from './ReschedulePlan.vue'
import { businessNow } from '../businessTime'
import { withdrawalTarget, pendingWithdrawal } from './withdraw'
import ImpactActions from './ImpactActions.vue'
import ReviewActions from './ReviewActions.vue'
import EvaluationForm from './EvaluationForm.vue'
import type { Context } from './dispatch'
import { correcting, hasStop, passed, releasePending, isMyOrder } from './review'
import { allowedIn } from '../permissions'
import WorkActions from './WorkActions.vue'
import DispatchActions from './DispatchActions.vue'
import { impacts, syncFailure, failureReviewHref } from './dispatch'
const props = defineProps<{
  id: string
  dispatchRooms?: string[]
  dispatchResourceAccess?: boolean
  resourceMode?: boolean
  reviewContext?: Context
  access: Context
  workerId?: string
  backHref?: string
}>()
const isDispatch = computed(() => props.dispatchRooms !== undefined)
const isWork = computed(() => props.workerId !== undefined)
const notice = ref('')
function saved(updated: Order, message: string) {
  order.value = updated
  notice.value = message
}
const order = ref<Order>(),
  loading = ref(true),
  error = ref(''),
  writeError = ref('')
const reason = ref(''),
  confirming = ref(false),
  saving = ref(false)
const history = computed(() => {
  const progress = (order.value?.progress ?? []).map((p) => ({
    at: p.occurredAt,
    label: '第 ' + p.round + ' 轮维修',
    content: p.content,
  }))
  const acceptances = (order.value?.acceptances ?? []).map((a) => ({
    at: a.decidedAt,
    label: '第 ' + a.round + ' 轮验收',
    content: [a.decision === 'PASS' ? '验收通过' : '退回返修', a.reason]
      .filter(Boolean)
      .join(' · '),
  }))
  return [...progress, ...acceptances].sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
})
const can=(...codes:string[])=>allowedIn(props.access,order.value?.roomId??'',...codes)
const manageResources = computed(
  () => props.resourceMode && can('M3_RESOURCE_CONTROL','M3_PLAN','M3_STOP'),
)
const selectedKey = ref(''), rescheduleKey = ref('')
const selectedSource = computed(() =>
  order.value?.resourceSync.find((r) => r.resourceKey === selectedKey.value),
)
const rescheduleSource = computed(() =>
  order.value?.resourceSync.find((r) => r.resourceKey === rescheduleKey.value),
)
function selectSource(key: string) {
  notice.value = ''
  rescheduleKey.value = ''
  selectedKey.value = key
}
function selectReschedule(key: string) {
  notice.value = ''
  selectedKey.value = ''
  rescheduleKey.value = key
}
function pendingReschedule(source: Resource) {
  return source.operation?.operationType === 'M321' && pendingStage(source.operation.status)
}
function canReschedule(order: Order, source: Resource) {
  if (!order.plannedWorkEnabled || order.impact !== 'PLANNED_STOP' || correcting(order)) return false
  if (!['SUBMITTED', 'ASSIGNED'].includes(order.status) || !source.plan || source.plan.startedAt)
    return false
  const now = businessNow()
  return source.status === 'ACTIVE' && source.restrictionId &&
    (now < Date.parse(source.plan.startAt) || now >= Date.parse(source.plan.endAt)) &&
    !order.resourceSync.some((item) => item.operation && pendingStage(item.operation.status))
}
let controller: AbortController | undefined
async function load() {
  notice.value = ''
  controller?.abort()
  const current = new AbortController()
  controller = current
  loading.value = true
  error.value = ''
  writeError.value = ''
  confirming.value = false
  try {
    const loaded = await request<Order>(orderPath(props.id), { signal: current.signal })
    if (props.dispatchRooms && !props.dispatchRooms.includes(loaded.roomId))
      throw new Error('该工单不在当前调度范围。')
    if (props.reviewContext && !props.reviewContext.roomScopes.includes(loaded.roomId))
      throw new Error(
        props.resourceMode ? '该工单不在当前资源管控范围。' : '该工单不在当前验收或恢复范围。',
      )
    if (isWork.value && loaded.workerId !== props.workerId)
      throw new Error('该任务未分配给当前维修人。')
    if (
      !props.reviewContext &&
      !isDispatch.value &&
      !isWork.value &&
      !(await isMyOrder(loaded, current.signal))
    )
      throw new Error('该工单不在本人的报修记录中。')
    if (!current.signal.aborted) order.value = loaded
  } catch (e) {
    if (!current.signal.aborted) error.value = (e as Error).message
  } finally {
    if (!current.signal.aborted) loading.value = false
  }
}
async function cancel() {
  if (!order.value || saving.value || !reason.value.trim()) return
  saving.value = true
  writeError.value = ''
  try {
    order.value = await writeOrder(orderPath(props.id) + '/cancel', {
      expectedVersion: order.value.version,
      reason: reason.value.trim(),
    })
    confirming.value = false
    reason.value = ''
  } catch (e) {
    writeError.value = (e as Error).message
  } finally {
    saving.value = false
  }
}
const clock = ref(businessNow())
const syncClock = () => { clock.value = businessNow() }
let timer: number
onMounted(() => {
  window.addEventListener('demo-change', syncClock)
  timer = window.setInterval(syncClock, 30000)
  void load()
})
onUnmounted(() => {
  controller?.abort()
  window.removeEventListener('demo-change', syncClock)
  window.clearInterval(timer)
})
</script>
<template>
  <p>
    <a :href="backHref || '#/my'" class="back">
      ←
      {{
        resourceMode
          ? '资源影响'
          : reviewContext
            ? '验收与恢复'
            : isDispatch
              ? '调度工作台'
              : isWork
                ? '维修工作台'
                : '我的报修'
      }}
    </a>
  </p>
  <p v-if="notice" class="success" role="status">{{ notice }}</p>
  <div v-if="loading" class="panel state" role="status">正在读取工单…</div>
  <div v-else-if="error" class="panel error" role="alert">
    {{ error }}
    <button class="text-btn" @click="load">重试</button>
  </div>
  <div v-else-if="order" class="layout">
    <article class="panel form">
      <div class="row">
        <span class="tag">{{ statuses[order.status] }}</span>
        <button class="text-btn" :disabled="saving" @click="load">刷新详情</button>
      </div>
      <h2 class="subject">{{ order.title }}</h2>
      <p class="id">工单编号 {{ order.workOrderId }}</p>
      <dl>
        <dt>提交时间</dt>
        <dd>{{ formatTime(order.createdAt) }}</dd>
        <dt>报修位置</dt>
        <dd>
          {{ order.roomId }} 教室
          <span v-if="order.seatId">· 座位 {{ order.seatId }}</span>
        </dd>
        <dt>故障类别</dt>
        <dd>{{ categories[order.category] }}</dd>
        <dt>当前阶段</dt>
        <dd>{{ phases[order.phase] }}</dd>
        <template v-if="isDispatch || isWork || reviewContext">
          <dt>资源影响</dt>
          <dd>{{ impacts[order.impact as keyof typeof impacts] }}</dd>
          <dt>紧急度</dt>
          <dd>{{ order.urgency === 'URGENT' ? '紧急' : '普通' }}</dd>
          <dt>当前维修人</dt>
          <dd>{{ order.workerId || '待分配' }}</dd>
        </template>
        <template v-if="['SUBMITTED', 'ASSIGNED', 'IN_PROGRESS'].includes(order.status)">
          <dt>预计完工</dt>
          <dd class="estimate">
            <template v-if="order.estimatedCompletionAt">
              <time :datetime="order.estimatedCompletionAt">{{ formatTime(order.estimatedCompletionAt) }}</time>
              <small v-if="Date.parse(order.estimatedCompletionAt) <= clock">已过预估时间，等待更新</small>
              <small v-else-if="hasStop(order)">恢复开放须另行确认安全</small>
            </template>
            <span v-else>待确认</span>
          </dd>
        </template>
        <template v-if="order.deadlineAt">
          <dt>阶段截止</dt>
          <dd>{{ formatTime(order.deadlineAt) }}</dd>
        </template>
        <template v-if="order.suspectedSafetyIssue">
          <dt>报修标记</dt>
          <dd>疑似影响安全</dd>
        </template>
      </dl>
      <h3>故障描述</h3>
      <p class="multiline">{{ order.description }}</p>
      <template v-if="order.terminationReason && ['CANCELLED', 'REJECTED'].includes(order.status)">
        <h3>{{ order.status === 'CANCELLED' ? '取消原因' : '驳回原因' }}</h3>
        <p class="multiline">{{ order.terminationReason }}</p>
      </template>
      <template v-if="history.length">
        <hr />
        <h3>处理记录</h3>
        <p v-for="(event, index) in history" :key="index" class="event">
          <small>{{ formatTime(event.at) }} · {{ event.label }}</small>
          {{ event.content }}
        </p>
      </template>
      <template v-if="!isWork && order.evaluation">
        <h3>{{ isDispatch || reviewContext ? '报修人评价' : '我的评价' }}</h3>
        <p>{{ order.evaluation.score }} 分 {{ order.evaluation.comment }}</p>
      </template>
      <template v-if="can('M3_CANCEL_OWN') && !reviewContext && !isWork && !isDispatch && order.status === 'SUBMITTED' && !hasStop(order)">
        <hr />
        <button v-if="!confirming" class="text-btn" @click="confirming = true">取消报修</button>
        <form v-else @submit.prevent="cancel">
          <label>
            取消原因
            <textarea v-model="reason" rows="2" required :disabled="saving"></textarea>
          </label>
          <p v-if="writeError" role="alert" class="error">{{ writeError }}</p>
          <div class="buttons">
            <button class="primary" :disabled="saving || !reason.trim()">
              {{ saving ? '正在取消…' : '确认取消' }}
            </button>
            <button type="button" class="text-btn" :disabled="saving" @click="confirming = false">
              保留工单
            </button>
          </div>
        </form>
      </template>
    </article>
    <aside class="detail-aside">
      <DispatchActions
        :can="can"
        v-if="isDispatch"
        :key="order.version"
        :order="order"
        @saved="saved"
        @pending="saving = $event"
      />
      <WorkActions
        :can="can"
        v-if="workerId"
        :order="order"
        :user-id="workerId"
        @saved="saved"
        @pending="saving = $event"
      />
      <ReschedulePlan
        v-if="manageResources && rescheduleSource && !correcting(order)"
        :key="rescheduleSource.resourceKey"
        :source="rescheduleSource"
        :order="order"
        :allowed="!!canReschedule(order, rescheduleSource)"
        @saved="saved"
        @pending="saving = $event"
        @close="selectReschedule('')"
      />
      <WithdrawPlan
        v-else-if="manageResources && selectedSource && !correcting(order)"
        :key="selectedSource.resourceKey"
        :source="selectedSource"
        :order="order"
        @saved="saved"
        @pending="saving = $event"
        @close="selectSource('')"
      />
      <ImpactActions
        :can="can"
        v-else-if="manageResources"
        :order="order"
        @saved="saved"
        @pending="saving = $event"
      />
      <ReviewActions
        v-else-if="reviewContext"
        :order="order"
        :context="reviewContext"
        @saved="saved"
        @pending="saving = $event"
      />
      <EvaluationForm
        v-if="can('M3_EVALUATE_OWN') && order.status === 'COMPLETED' && !order.evaluation"
        :order="order"
        @saved="saved"
        @pending="saving = $event"
      />
      <section class="guide">
        <h2>资源影响</h2>
        <div v-if="order.stopCorrection" class="event">
          <strong>停用更正 · {{ correctionLabels[order.stopCorrection.state] }}</strong>
          <a
            v-if="can('M3_RESTORE','M3_RESOURCE_CONTROL') && order.stopCorrection.state === 'VERIFIED'"
            :href="'#/acceptance/' + encodeURIComponent(order.workOrderId)"
          >前往确认安全恢复</a>
          <p v-if="order.stopCorrection.requestReason" class="multiline">申请原因：{{ order.stopCorrection.requestReason }}</p>
          <p v-if="order.stopCorrection.reviewReason" class="multiline">核实依据：{{ order.stopCorrection.reviewReason }}</p>
          <p v-if="order.stopCorrection.state === 'CLEARED' && order.status === 'SUBMITTED'">
            报修人可取消工单。调度人员可在确认报修无效后驳回。
          </p>
        </div>
        <p v-if="reviewContext && hasStop(order) && passed(order)">
          {{
            order.status === 'COMPLETED'
              ? '安全恢复已确认，本工单资源清理已完成。'
              : releasePending(order)
                ? '已发起资源解除，等待 D 确认。'
                : '技术验收已通过，请核对安全恢复与各来源解除结果。'
          }}
        </p>
        <p v-if="!order.resourceSync.length">
          {{ order.phase === 'TERMINAL' ? '无关联资源操作记录。' : '等待资源影响评估。' }}
        </p>
        <div v-for="r in order.resourceSync" :key="r.resourceKey" class="event">
          <small>{{ r.seatId ? '座位 ' + r.seatId : order.roomId + ' 教室' }}</small>
          {{ resourceState(r, order.impact) }}
          <p v-if="r.plan">计划窗口 {{ formatTime(r.plan.startAt) }} ～ {{ formatTime(r.plan.endAt) }}</p>
          <p v-if="r.plan?.startedAt">实际开工 {{ formatTime(r.plan.startedAt) }}</p>
          <template v-if="syncFailure(r)">
            <small v-if="isDispatch || reviewContext">操作失败 · {{ syncFailure(r) }}</small>
            <small v-else-if="r.operation?.status === 'FAILED'">资源操作失败</small>
            <a
              v-if="dispatchResourceAccess && failureReviewHref(order, r)"
              :href="failureReviewHref(order, r)"
            >核实并处理工单</a>
          </template>
          <template v-if="manageResources && can('M3_PLAN','M3_RESOURCE_CONTROL')">
            <small class="id">来源编号 {{ r.resourceKey }}</small>
            <button
              v-if="rescheduleKey !== r.resourceKey && (pendingReschedule(r) || canReschedule(order, r))"
              class="text-btn"
              :disabled="saving"
              @click="selectReschedule(r.resourceKey)"
            >
              {{ pendingReschedule(r) ? '查看改期进度' : '申请计划改期' }}
            </button>
            <button
              v-if="
                selectedKey !== r.resourceKey &&
                (pendingWithdrawal(r) || withdrawalTarget(order, r))
              "
              class="text-btn"
              :disabled="saving"
              @click="selectSource(r.resourceKey)"
            >
              {{ pendingWithdrawal(r) ? '查看撤回进度' : '申请撤回计划' }}
            </button>
          </template>
        </div>
      </section>
    </aside>
  </div>
</template>

<style scoped>
.estimate small { display: block; }
</style>
