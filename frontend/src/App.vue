<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import ReportForm from './m3/ReportForm.vue'
import MyOrders from './m3/MyOrders.vue'
import OrderDetail from './m3/OrderDetail.vue'

const hash = ref(location.hash)
const submittedId = ref('')
const route = computed(() => hash.value.split('?')[0])
const isList = computed(() => route.value === '#/my')
const detail = computed(() => {
  if (!route.value.startsWith('#/my/')) return ''
  try {
    return decodeURIComponent(route.value.slice(5))
  } catch {
    return ''
  }
})
function navigate() {
  hash.value = location.hash
  if (detail.value !== submittedId.value) submittedId.value = ''
  window.scrollTo(0, 0)
}
onMounted(() => window.addEventListener('hashchange', navigate))
onUnmounted(() => window.removeEventListener('hashchange', navigate))
</script>
<template>
  <a href="#main" class="skip" @click.prevent="($refs.main as HTMLElement).focus()">跳至正文</a>
  <header class="mast">
    <div class="bar">
      <a class="brand" href="#/report" aria-label="校园服务，教室报修">
        <span class="seal" aria-hidden="true">修</span>
        校园服务
      </a>
      <nav aria-label="报修导航">
        <a href="#/report" :aria-current="!isList && !detail ? 'page' : undefined">故障报修</a>
        <a href="#/my" :aria-current="isList || detail ? 'page' : undefined">我的报修</a>
      </nav>
    </div>
  </header>
  <main id="main" ref="main" tabindex="-1">
    <p v-if="submittedId && submittedId === detail" role="status" class="success">
      报修已提交。
      <button class="text-btn" @click="submittedId = ''">关闭</button>
    </p>
    <OrderDetail v-if="detail" :key="detail" :id="detail" />
    <MyOrders v-else-if="isList" />
    <ReportForm v-else @submitted="submittedId = $event" />
  </main>
</template>
