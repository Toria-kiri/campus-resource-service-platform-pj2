<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  allItems,
  base,
  categories,
  detailHref,
  writeOrder,
  type Report,
  type Room,
  type Seat,
} from './api'
const emit = defineEmits<{ submitted: [id: string] }>()
const rooms = ref<Room[]>([]),
  seats = ref<Seat[]>([])
const roomId = ref(''),
  seatId = ref(''),
  category = ref<Report['category'] | ''>('')
const title = ref(''),
  description = ref(''),
  safety = ref(false)
const roomError = ref(false),
  seatError = ref(''),
  error = ref('')
const loadingRooms = ref(true),
  loadingSeats = ref(false),
  saving = ref(false)
const room = computed(() => rooms.value.find((r) => r.roomId === roomId.value))
const scope = new AbortController()
let seatLoad: AbortController | undefined
async function loadRooms() {
  loadingRooms.value = true
  roomError.value = false
  try {
    rooms.value = await allItems<Room>(base + '/rooms', scope.signal)
  } catch {
    if (!scope.signal.aborted) roomError.value = true
  } finally {
    loadingRooms.value = false
  }
}
async function loadSeats() {
  seatLoad?.abort()
  const loader = new AbortController()
  seatLoad = loader
  seats.value = []
  seatId.value = ''
  seatError.value = ''
  loadingSeats.value = Boolean(roomId.value)
  if (!roomId.value) return
  try {
    seats.value = await allItems<Seat>(
      '/api/v1/d/rooms/' + encodeURIComponent(roomId.value) + '/seats',
      loader.signal,
    )
  } catch (e) {
    if (!loader.signal.aborted) seatError.value = (e as Error).message
  } finally {
    if (!loader.signal.aborted) loadingSeats.value = false
  }
}
watch(roomId, loadSeats)
onMounted(loadRooms)
onUnmounted(() => {
  scope.abort()
  seatLoad?.abort()
})
async function submit() {
  if (saving.value || !category.value || loadingRooms.value || !room.value) return
  const summary = title.value.trim(),
    notes = description.value.trim()
  if (
    [...summary].length < 5 ||
    [...summary].length > 80 ||
    [...notes].length < 10 ||
    [...notes].length > 1000
  ) {
    error.value = '请填写 5～80 字的标题和 10～1000 字的故障描述。'
    return
  }
  error.value = ''
  saving.value = true
  try {
    const result = await writeOrder(base + '/work-orders', {
      roomId: roomId.value,
      ...(seatId.value ? { seatId: seatId.value } : {}),
      category: category.value,
      title: summary,
      description: notes,
      suspectedSafetyIssue: safety.value,
    })
    if (!scope.signal.aborted) {
      emit('submitted', result.workOrderId)
      location.hash = detailHref(result.workOrderId)
    }
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    saving.value = false
  }
}
</script>
<template>
  <div class="layout">
    <form class="panel form" @submit.prevent="submit">
      <fieldset :disabled="saving">
        <h2>故障位置</h2>
        <div class="pair">
          <label>
            教室
            <select v-model="roomId" required :disabled="loadingRooms || !rooms.length">
              <option value="" disabled>{{ loadingRooms ? '正在加载教室…' : '选择教室' }}</option>
              <option v-for="r in rooms" :key="r.roomId" :value="r.roomId">
                {{ r.building }} · {{ r.name }}
              </option>
            </select>
          </label>
          <label>
            座位
            <small>选填</small>
            <select v-model="seatId" :disabled="!roomId || loadingSeats || !seats.length">
              <option value="">{{ loadingSeats ? '正在加载座位…' : '整间教室 / 未指定' }}</option>
              <option v-for="s in seats" :key="s.seatId" :value="s.seatId">
                {{ s.code }} 号座位
              </option>
            </select>
          </label>
        </div>
        <div v-if="roomError" role="alert" class="error room-error">
          <strong>暂时无法加载可报修教室</strong>
          <span>请稍后重试，选好教室后才能提交。重试会保留已填写的故障信息。</span>
          <button type="button" class="text-btn" @click="loadRooms">重试教室查询</button>
        </div>
        <p v-else-if="!loadingRooms && !rooms.length" class="hint">当前账号没有可报修的教室。</p>
        <p v-if="seatError" role="alert" class="error">
          {{ seatError }}
          <button type="button" class="text-btn" @click="loadSeats">重试座位查询</button>
        </p>
        <hr />
        <h2>故障信息</h2>
        <fieldset class="types">
          <legend>故障类别</legend>
          <div class="choices">
            <label v-for="(label, key) in categories" :key="key">
              <input type="radio" v-model="category" name="category" :value="key" required />
              <span>{{ label }}</span>
            </label>
          </div>
        </fieldset>
        <label>
          报修标题
          <small>5～80 字 · 已填 {{ [...title.trim()].length }} 字</small>
          <input v-model="title" required placeholder="例如：教室后排照明灯持续闪烁" />
        </label>
        <label>
          故障描述
          <small>10～1000 字 · 已填 {{ [...description.trim()].length }} 字</small>
          <textarea
            v-model="description"
            rows="4"
            required
            placeholder="请描述故障现象、具体位置及影响。"
          ></textarea>
        </label>
        <label class="check">
          <input v-model="safety" type="checkbox" />
          <span>
            疑似影响安全
            <small>勾选后由授权人员优先评估是否需要停用。</small>
          </span>
        </label>
        <p v-if="error" role="alert" class="error">{{ error }}</p>
        <div class="actions">
          <button class="primary" :disabled="saving || loadingRooms || !room">
            {{ saving ? '正在提交…' : '提交报修' }}
          </button>
        </div>
      </fieldset>
    </form>
    <aside>
      <div v-if="room" class="location">
        <span>报修位置</span>
        <strong>{{ room.roomId }}</strong>
        <div>{{ room.building }} · {{ room.name }}</div>
        <div v-if="seatId">座位 {{ seats.find((s) => s.seatId === seatId)?.code }}</div>
      </div>
      <section class="guide">
        <h2>报修说明</h2>
        <ol>
          <li>请先选择教室。故障涉及单个座位时，可补充座位号。</li>
          <li>请写明具体位置和故障现象，提交后保存工单编号。</li>
          <li>在“我的报修”查看派单、维修与验收进展。</li>
        </ol>
        <a href="#/my">查看我的报修 →</a>
      </section>
    </aside>
  </div>
</template>


<style scoped>
.room-error { margin-top: 16px; display: grid; gap: 4px; font-size: 14px }
.room-error button { justify-self: start; padding-inline: 0 }
</style>
