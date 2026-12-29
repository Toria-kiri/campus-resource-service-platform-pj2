<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import BookingAvailability from '../booking/BookingAvailability.vue'
import BookingAction from './BookingAction.vue'
import RoomAdmin from './RoomAdmin.vue'
import AdminReport from './AdminReport.vue'
import SeatHistory from './SeatHistory.vue'
import SeatFinder from './SeatFinder.vue'
import { currentSection, navigation } from './workspace'

import type { Session } from '../session'
const props = defineProps<{ route: string; session:Session }>()
const links = computed(() => navigation(props.session.access))
const active = computed(() => currentSection(props.route, props.session.access))
const action = ref<InstanceType<typeof BookingAction>>()
const locked = ref(false)
const revision = ref(0)
function syncClock() { revision.value++ }
window.addEventListener('demo-change', syncClock)
onUnmounted(() => window.removeEventListener('demo-change', syncClock))
watch(active, page => {
  document.title = (page?.title ?? '座位预约') + ' · 校园服务'
}, { immediate: true })

</script>
<template>
  <section class="workspace">
      <div class="heading"><h1>座位预约</h1></div>
      <nav aria-label="座位预约功能">
        <a v-for="link in links" :key="link.href" :href="link.href"
          :aria-current="active?.mode === link.mode ? 'page' : undefined">{{ link.title }}</a>
      </nav>
      <BookingAction ref="action" :request="session.request" :route="route"
        @lock="locked = $event" @refresh="revision++" />
      <p v-if="!active" class="error" role="alert">
        没有访问权限
        <a v-if="links.length" href="#/seats">返回已授权页面</a>
      </p>
      <SeatFinder v-else-if="active.mode === 'map'" :request="session.request"
        :locked="locked" :revision="revision" @book="action?.confirm({kind:'M104',seat:$event})" />
      <BookingAvailability v-else-if="active.mode === 'availability'" :request="session.request"
        :personal="session.access.personal" :whole-room="session.access.wholeRoom"/>
      <RoomAdmin :context="session.context" v-else-if="active.mode==='settings' || active.mode==='display'"
        :key="active.mode" :display="active.mode==='display'" :request="session.request" />
      <AdminReport :context="session.context" v-else-if="active.mode==='report'" :request="session.request" />
      <SeatHistory v-else :key="active.mode" :mode="active.mode" :request="session.request"
        :locked="locked" :revision="revision" @confirm="action?.confirm($event)" @recover="action?.recover($event)"/>
  </section>
</template>

<style scoped>
.workspace { overflow-wrap:anywhere }
h1 { margin:0; font:600 clamp(30px,4vw,42px)/1.4 'Songti SC',serif; letter-spacing:.06em }
.heading { margin:32px 0 18px; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px }
nav { display:flex; flex-wrap:wrap; gap:4px 26px; border-bottom:1px solid #cad8ce; margin-bottom:22px }
nav a { padding:10px 0; min-height:44px }
.workspace :deep(.filters label) { min-width:0 }
@media(max-width:720px) {
  .heading { margin:18px 0 10px }
  nav { gap:0 16px }
  .workspace :deep(.filters) { display:grid; grid-template-columns:minmax(0,1fr) }
  .workspace :deep(input),.workspace :deep(select) { min-width:0; max-width:100%; font-size:16px }
  .workspace :deep(button) { min-height:44px }
}
</style>
