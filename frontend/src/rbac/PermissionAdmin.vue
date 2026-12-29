<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { Request } from '../m1/workspace'
import {
  all,
  root,
  group,
  groups,
  message,
  scopes,
  type Role,
  type Room,
  type Permission,
  type Account,
} from './access'
import Changes from './Changes.vue'
import Accounts from './Accounts.vue'
import Roles from './Roles.vue'
import './admin.css'
const props = defineProps<{ request: Request }>()
const tabs = ['账号管理', '角色管理', '权限目录', '变更记录']
const tab = ref(0),
  busy = ref(false),
  error = ref(''),
  success = ref(''),
  saving = ref(false)
const roles = ref<Role[]>([]),
  rooms = ref<Room[]>([]),
  actions = ref<Permission[]>([])
const keyword = ref(''),
  category = ref(''),
  target = ref<Account>(),
  add = ref('')
const visible = computed(() =>
  actions.value.filter(
    (a) =>
      (!category.value || group(a.permission) === category.value) &&
      (a.description + a.permission).toLowerCase().includes(keyword.value.trim().toLowerCase()),
  ),
)
const roleName = (code: string) => roles.value.find((r) => r.roleId === code)?.name ?? code
const label = (code: string) => actions.value.find((a) => a.permission === code)?.description ?? code
function open(index: number, account?: Account, role = '') {
  tab.value = index
  target.value = account
  add.value = role
  success.value = ''
}
async function load(note = '', account?: Account) {
  busy.value = true
  error.value = ''
  success.value = note
  target.value = account
  add.value = ''
  try {
    const [list, places, permissions] = await Promise.all([
      all<Role>(props.request, 'roles'),
      all<Room>(props.request, 'role-scope-rooms'),
      props.request<{ items: Permission[] }>(root + 'permissions'),
    ])
    roles.value = list
    rooms.value = places
    actions.value = permissions.items
  } catch (e) {
    error.value = message(e)
  } finally {
    busy.value = false
  }
}
onMounted(() => load())
</script>
<template>
  <section class="rbac">
    <div class="rb-head">
      <h1>权限管理</h1>
      <button :disabled="busy || saving" @click="load()">刷新数据</button>
    </div>
    <div class="rb-tabs">
      <button
        v-for="(title, i) in tabs"
        :key="title"
        :aria-pressed="tab === i"
        :disabled="saving || busy"
        @click="open(i)"
      >
        {{ title }}
      </button>
    </div>
    <p v-if="success" class="rb-note" role="status">{{ success }}</p>
    <p v-if="busy" role="status">正在加载角色和权限…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <Accounts
      v-else-if="tab === 0"
      v-bind="{ roles, actions, rooms, request, target, add, label, roleName }"
      @saving="saving = $event"
      @saved="load"
      @editing="success = ''"
    />
    <Roles
      v-else-if="tab === 1"
      v-bind="{ roles, actions, request, label }"
      @saving="saving = $event"
      @saved="load"
      @editing="success = ''"
      @manage="(account, role) => open(0, account, role)"
    />
    <Changes v-else-if="tab === 3" :request="request" />
    <div v-else class="rb-card">
      <div class="rb-filters">
        <input aria-label="搜索权限" v-model="keyword" placeholder="搜索权限名称或编号" /><select
          v-model="category"
          aria-label="业务模块"
        >
          <option value="">全部模块</option>
          <option v-for="g in groups" :key="g">{{ g }}</option></select
        ><small>共 {{ visible.length }} 项</small>
      </div>
      <div class="rb-item" v-for="a in visible" :key="a.permission">
        <div class="rb-head">
          <b>{{ a.description }}</b><span class="rb-tag"
            >{{ group(a.permission) }} · {{ scopes[a.scopeType] }}</span
          >
        </div>
        <small>{{ a.permission }} {{ a.assignable ? '' : ' · 系统内置，不可分配' }}</small>
        <p v-if="a.requires.length">需先具备 {{ a.requires.map(label).join('、') }}</p>
        <p>关联角色　{{ a.roleIds.map(roleName).join('、') || '暂无' }}</p>
      </div>
      <p v-if="!visible.length">没有符合条件的权限。</p>
    </div>
  </section>
</template>
