<script setup lang="ts">
import { onMounted, ref } from 'vue'
import type { Request } from '../m1/workspace'
import { root, message, type Page } from './access'
const props = defineProps<{ request: Request; subjectId?: string }>()
const types = { role: '角色设置', assignment: '角色分配', grant: '历史直接授权' }
type RecordItem = {
  actor: string
  target: string
  action: keyof typeof types
  occurredAt: string
  reason: string
  before: string[]
  after: string[]
  result: 'SUCCEEDED'
}
const page = ref<Page<RecordItem>>(),
  busy = ref(false),
  error = ref('')
const keyword = ref(''),
  action = ref(''),
  dateFrom = ref(''),
  dateTo = ref('')
async function search(n = 1) {
  if (busy.value) return
  error.value = ''
  if (dateFrom.value && dateTo.value && dateTo.value < dateFrom.value) {
    error.value = '结束日期不能早于开始日期'
    return
  }
  busy.value = true
  page.value = undefined
  const params = new URLSearchParams({ page: String(n), size: '8' })
  for (const [key, value] of Object.entries({
    keyword: keyword.value.trim(),
    action: action.value,
    dateFrom: dateFrom.value,
    dateTo: dateTo.value,
    subjectId: props.subjectId,
  }))
    if (value) params.set(key, value)
  try {
    page.value = await props.request<Page<RecordItem>>(root + 'permission-changes?' + params)
  } catch (e) {
    error.value = message(e)
  } finally {
    busy.value = false
  }
}
onMounted(() => search())
</script>
<template>
  <section class="rb-card">
    <p>
      按北京时间查看已保存的变更。{{
        subjectId
          ? '此处只列对该账号的直接调整。'
          : '按账号查询只匹配直接分配和授权，角色设置请按类型查找。'
      }}
    </p>
    <form class="rb-filters" @submit.prevent="search()">
      <input v-if="!subjectId" v-model="keyword" aria-label="变更对象" placeholder="姓名或账号" />
      <select v-model="action" aria-label="操作类型">
        <option value="">全部操作</option>
        <template v-for="(name, key) in types" :key="key"
          ><option v-if="!subjectId || key !== 'role'" :value="key">{{ name }}</option></template
        >
      </select>
      <label>开始日期<input v-model="dateFrom" type="date" /></label
      ><label>结束日期<input v-model="dateTo" type="date" /></label>
      <button class="rb-primary" :disabled="busy">查询记录</button>
    </form>
    <p v-if="busy" role="status">查询中…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <template v-else-if="page">
      <p v-if="!page.items.length">没有符合条件的变更记录。</p>
      <details v-for="(item, i) in page.items" :key="page.page + '-' + i">
        <summary>
          {{ item.occurredAt.slice(0, 19).replace('T', ' ') }} · {{ types[item.action] }} ·
          {{ item.target }} · 成功
        </summary>
        <p>操作人　{{ item.actor }}</p>
        <p>变更前　{{ item.before.join('、') || '无' }}</p>
        <p>变更后　{{ item.after.join('、') || '无' }}</p>
        <p>修改原因　{{ item.reason }}</p>
      </details>
      <div class="rb-head">
        <button :disabled="page.page === 1" @click="search(page.page - 1)">上一页</button>第
        {{ page.page }} 页<button :disabled="!page.hasMore" @click="search(page.page + 1)">
          下一页
        </button>
      </div>
    </template>
  </section>
</template>
