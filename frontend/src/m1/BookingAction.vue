<script setup lang="ts">
import { nextTick, onUnmounted, ref, shallowRef, watch } from 'vue'
import { canCancel, checkResult, localStamp, submit, type Command, type Intent } from './reservation'
import type { Request } from './workspace'

const props = defineProps<{ request: Request; route: string }>()
const emit = defineEmits<{ refresh: []; lock: [locked: boolean] }>()
const dialog = ref<HTMLDialogElement>(), banner = ref<HTMLElement>()
const draft = shallowRef<Intent>(), pending = shallowRef<Command>()
const busy = ref(false), missing = ref(false), problem = ref(false)
const message = ref(''), success = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
let disposed = false
let attempts = 0
watch(() => props.route, () => {
  dialog.value?.close()
  if (!pending.value) message.value = ''
})
onUnmounted(() => { disposed = true; clearTimeout(timer) })

async function confirm(intent: Intent) {
  if (busy.value || pending.value || dialog.value?.open) return
  draft.value = intent
  message.value = ''
  await nextTick()
  dialog.value?.showModal()
}
function announce(text: string, failed = false) {
  message.value = text
  problem.value = failed
  if (!busy.value || failed) void nextTick(() => banner.value?.scrollIntoView({block:'nearest'}))
}
function send() {
  const intent = draft.value
  if (!intent || busy.value || pending.value) return
  dialog.value?.close()
  success.value = false
  if (intent.kind === 'M107' && !canCancel(intent.seat,Date.now())) {
    announce('已到取消截止时间，请刷新预约记录。',true)
    emit('refresh')
    return
  }
  pending.value = {...intent,key:crypto.randomUUID()}
  attempts = 0
  emit('lock',true)
  void execute(true)
}

async function execute(write = false) {
  const cmd = pending.value
  if (!cmd || busy.value || disposed) return
  clearTimeout(timer)
  busy.value = true
  missing.value = false
  const action = cmd.kind === 'M104' ? '预约' : '取消'
  const label = cmd.seat.roomId + ' 教室 ' + cmd.seat.seatId.slice(-2) + ' 号'
  announce(label + ' · 正在' + (write ? '提交' : '核实') + action + '…')
  try {
    const signal = AbortSignal.timeout(15000)
    const request: Request = (url,body,key) => props.request(url,body,key,signal)
    const result = await (write ? submit : checkResult)(request,cmd)
    if (disposed) return
    if (result.state === 'success' || result.state === 'failed') {
      pending.value = undefined
      emit('lock',false)
      success.value = result.state === 'success'
      void nextTick(() => banner.value?.scrollIntoView({block:'nearest'}))
      if (result.state === 'success') {
        announce(label + ' · ' + (cmd.kind === 'M104' ? '预约成功' : '已取消预约') +
          ' · ' + localStamp(Date.parse(cmd.seat.startAt)) + ' – ' + cmd.seat.endAt.slice(11,16))
      } else {
        announce(result.conflict && cmd.kind === 'M104'
          ? '预约冲突，请检查座位及本人其他预约时段。' + result.message
          : result.message,true)
      }
      emit('refresh')
      return
    }
    missing.value = result.state === 'missing'
    if (write || missing.value) void nextTick(() => banner.value?.scrollIntoView({block:'nearest'}))
    announce(label + (missing.value ? ' · 暂未查到原请求，可用相同编号重试。' : ' · ' + action + '处理中，请勿重复提交。'))
  } catch {
    announce(label + ' · 暂时无法确认' + action + '结果，请核实原请求。',true)
  } finally {
    busy.value = false
    if (!disposed && pending.value && !missing.value && attempts++ < 5)
      timer = setTimeout(() => execute(), 2000)
  }
}

function recover(command: Command) {
  if (pending.value || busy.value) return
  pending.value = command
  success.value = false
  attempts = 0
  emit('lock',true)
  void execute()
}
defineExpose({confirm,recover})
</script>

<template>
  <div v-if="message" ref="banner" :class="problem?'error':'success'" :role="problem?'alert':'status'">
    {{ message }}
    <button v-if="pending" class="text-btn" :disabled="busy" @click="execute()">核实结果</button>
    <button v-if="missing && pending" class="text-btn" :disabled="busy" @click="execute(true)">原编号重试</button>
    <a v-if="success && route!=='#/seats/my'" href="#/seats/my">查看我的预约</a>
  </div>
  <dialog ref="dialog" aria-labelledby="confirm-title">
    <template v-if="draft">
      <h2 id="confirm-title">{{ draft.kind==='M104'?'确认座位预约':'取消这笔预约？' }}</h2>
      <section>
        <strong>{{ draft.seat.roomId }} 教室 · {{ draft.seat.seatId.slice(-2) }} 号座位</strong>
        <div>{{ localStamp(Date.parse(draft.seat.startAt)) }} – {{ draft.seat.endAt.slice(11,16) }}</div>
        <small>共 {{ (Date.parse(draft.seat.endAt)-Date.parse(draft.seat.startAt))/3600000 }} 小时 · 北京时间</small>
      </section>
      <template v-if="draft.kind==='M104'">
        <p>取消须早于 {{ localStamp(Date.parse(draft.seat.startAt)-900000) }}。</p>
        <p>请在 {{ localStamp(Date.parse(draft.seat.startAt)+900000) }} 前签到，逾期未签到将取消预约并记违约。</p>
      </template>
      <p v-else>取消后座位将释放。如需使用，请重新预约。</p>
      <div class="actions">
        <button autofocus class="text-btn" @click="dialog?.close()">{{ draft.kind==='M104'?'返回修改':'保留预约' }}</button>
        <button class="primary" :class="{cancel:draft.kind==='M107'}" :disabled="busy" @click="send">
          {{ draft.kind==='M104'?'确认提交':'确认取消' }}
        </button>
      </div>
    </template>
  </dialog>
</template>

<style scoped>
dialog { width:min(440px,92vw); border:none; border-radius:16px; padding:26px; color:#20362f; box-shadow:0 15px 60px #17302333 }
dialog::backdrop { background:#102e26a8 }
section { background:#eef5ee; border-radius:9px; padding:16px; line-height:1.9 }
strong { font-size:19px }
p { font-size:14px }
.actions { gap:18px; margin-top:24px }
.cancel { background:#923928; border-color:#923928 }
a { margin-left:12px }
</style>
