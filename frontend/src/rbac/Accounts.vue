<script setup lang="ts">
import Changes from './Changes.vue'
import ReviewDialog from './ReviewDialog.vue'
import { ref, computed, onMounted, nextTick } from 'vue'
import {
  all,
  assignment,
  assignmentBody,
  groupSources,
  range,
  root,
  id,
  message,
  reduction,
  scopes,
  type Account,
  type Permission,
  type Room,
  type Role,
  type Assignment,
  type Effective,
  type Grant,
  type Page,
} from './access'
import type { Request } from '../m1/workspace'
const props = defineProps<{
  roles: Role[]
  actions: Permission[]
  rooms: Room[]
  request: Request
  target?: Account
  add: string
  label: (code: string) => string
  roleName: (code: string) => string
}>()
const emit = defineEmits<{
  saved: [note: string, account: Account]
  saving: [busy: boolean]
  editing: []
}>()
const keyword = ref(''),
  filter = ref(''),
  room = ref(''),
  loading = ref(false),
  failure = ref(''),
  page = ref(1),
  more = ref(false)
const users = ref<(Account & Assignment)[]>([]),
  selected = ref<Account>(),
  draft = ref<Assignment>(),
  effective = ref<Effective>(),
  allowed = ref<Record<string, string[]>>({})
const reason = ref(''),
  error = ref(''),
  tab = ref(0),
  adding = ref(''),
  saving = ref(false),
  grant = ref<Grant>(),
  keep = ref<string[]>([]),
  places = ref<string[]>([]),
  panel = ref<HTMLElement>()
const current = (rid: string) => props.roles.find((r) => r.roleId === rid)
const available = computed(() =>
  props.roles.filter(
    (r) => !r.protected && r.enabled && !draft.value?.roleScopes.some((s) => s.roleId === r.roleId),
  ),
)
const locked = computed(() => selected.value?.accountType === 'IDENTITY_ADMIN')
const floors = computed(() => [...new Set(props.rooms.map((r) => r.roomId.slice(0, -2)))])
const full = (rid: string) =>
  current(rid)?.permissions.includes('ROOM_POLICY_EDIT') || !allowed.value[rid]?.length
function scopeLabel(code: string) {
  const action = props.actions.find((a) => a.permission === code)
  return action ? scopes[action.scopeType] : '请刷新目录'
}
const sources = computed(() => groupSources(effective.value?.sources ?? []))
const dialog = ref<InstanceType<typeof ReviewDialog>>()
const pendingRole = ref(false)
let version = 0
async function search(n = 1) {
  if (loading.value) return
  loading.value = true
  failure.value = ''
  const params = new URLSearchParams({ page: String(n), size: '6' })
  if (keyword.value.trim()) params.set('keyword', keyword.value.trim())
  if (filter.value) params.set('roleId', filter.value)
  if (room.value) params.set('roomId', room.value)
  try {
    const result = await props.request<Page<Account>>(root + 'users?' + params)
    users.value = await Promise.all(
      result.items.map(async (a) => ({ ...a, ...(await assignment(props.request, a.userId)) })),
    )
    more.value = result.hasMore
    page.value = n
  } catch (e) {
    failure.value = message(e)
  } finally {
    loading.value = false
  }
}
async function roomsFor(rid: string) {
  return (await all<Room>(props.request, 'role-scope-rooms?roleId=' + id(rid))).map((r) => r.roomId)
}
async function manage(account: Account, initial = false) {
  const rev = ++version
  if (!initial) emit('editing')
  selected.value = account
  draft.value = undefined
  effective.value = undefined
  tab.value = 0
  grant.value = undefined
  error.value = reason.value = adding.value = ''
  await nextTick()
  panel.value?.focus()
  try {
    const [data, access] = await Promise.all([
      assignment(props.request, account.userId),
      props.request<Effective>(root + 'users/' + id(account.userId) + '/effective-access'),
    ])
    const pairs = await Promise.all(
      data.roleScopes.map(async (s) => [s.roleId, await roomsFor(s.roleId)] as const),
    )
    if (rev !== version) return
    allowed.value = Object.fromEntries(pairs)
    draft.value = data
    effective.value = access
    if (available.value.some((r) => r.roleId === props.add)) adding.value = props.add
  } catch (e) {
    if (rev === version) error.value = message(e)
  }
}
async function addRole() {
  const rid = adding.value,
    rev = version
  if (!rid || !draft.value || locked.value || pendingRole.value) return
  pendingRole.value = true
  error.value = ''
  try {
    const ids = await roomsFor(rid)
    if (
      rev !== version ||
      adding.value !== rid ||
      saving.value ||
      !available.value.some((r) => r.roleId === rid)
    )
      return
    allowed.value[rid] = ids
    draft.value.roleScopes.push({ roleId: rid, scope: full(rid) ? 'ALL' : 'SELECTED', roomIds: [] })
    adding.value = ''
  } catch (e) {
    if (rev === version) error.value = message(e)
  } finally {
    pendingRole.value = false
  }
}
function limit(g: Grant) {
  grant.value = g
  keep.value = [...g.permissions]
  places.value = [...g.roomIds]
  reason.value = error.value = ''
}
async function save() {
  const a = selected.value
  if (!a || !draft.value || pendingRole.value || saving.value || locked.value || !reason.value.trim())
    return
  const g = tab.value === 1 ? grant.value : undefined
  if (tab.value === 1 && !g) return
  saving.value = true
  emit('saving', true)
  error.value = ''
  try {
    const path = g ? 'grants/' + id(g.grantId) : 'users/' + id(a.userId) + '/roles'
    const body = g
      ? reduction(g, keep.value, places.value, reason.value)
      : assignmentBody(a.userId, draft.value, reason.value)
    if (
      !(await dialog.value?.review(
        path,
        g?.grantId ?? a.userId,
        body,
        a.displayName + ' · ' + a.account,
      ))
    )
      return
    emit('saved', '已更新 ' + a.displayName + ' 的' + (g ? '历史授权' : '角色分配') + '。', a)
  } catch (e) {
    error.value = message(e)
  } finally {
    saving.value = false
    emit('saving', false)
  }
}
function switchTab(n: number) {
  if (tab.value === n) return
  tab.value = n
  reason.value = error.value = ''
  grant.value = undefined
}
onMounted(() => {
  void search()
  if (props.target) void manage(props.target, true)
})
function closePanel() {
  selected.value = undefined
  version++
}
</script>
<template>
  <ReviewDialog ref="dialog" :request="request" :label="label" />
  <div v-if="add" class="rb-note">选择要加入「{{ roleName(add) }}」的账号，再添加角色并保存范围。</div>
  <div class="rb-grid" :class="{ opened: selected }">
    <div class="rb-card">
      <form class="rb-filters" @submit.prevent="search()">
        <input v-model="keyword" aria-label="姓名或账号" placeholder="搜索姓名或账号" /><button
          class="rb-primary"
          :disabled="loading"
        >
          查询
        </button>
        <select v-model="filter" aria-label="按角色筛选" @change="search()" :disabled="loading">
          <option value="">全部角色</option>
          <option v-for="r in roles" :key="r.roleId" :value="r.roleId">{{ r.name }}</option>
        </select>
        <select v-model="room" aria-label="按教室筛选" @change="search()" :disabled="loading">
          <option value="">全部教室</option>
          <option v-for="r in rooms" :key="r.roomId" :value="r.roomId">{{ r.roomId }} 教室</option>
        </select>
      </form>
      <p v-if="loading" role="status">正在查询账号…</p>
      <p v-else-if="failure" role="alert">{{ failure }}</p>
      <template v-else>
        <div
          class="rb-item"
          v-for="a in users"
          :key="a.userId"
          :class="{ chosen: a.userId === selected?.userId }"
        >
          <div class="rb-head">
            <div>
              <b>{{ a.displayName }}</b> <small>{{ a.account }}</small>
            </div>
            <button :disabled="saving" @click="manage(a)">管理</button>
          </div>
          <small v-if="a.accountType !== 'STAFF'">{{
            a.accountType === 'STUDENT' ? '学生 · 全部适用教室' : '最高管理员 · 系统保护'
          }}</small>
          <small v-else-if="!a.roleScopes.length">未分配角色</small>
          <p v-for="s in a.roleScopes" :key="s.roleId">
            {{ roleName(s.roleId) }}{{ current(s.roleId)?.enabled ? '' : '（停用）' }} · {{ range(s) }}
          </p>
        </div>
        <p v-if="!users.length">未找到符合条件的账号。</p>
        <div class="rb-head">
          <button :disabled="page === 1" @click="search(page - 1)">上一页</button>第 {{ page }} 页<button
            :disabled="!more"
            @click="search(page + 1)"
          >
            下一页
          </button>
        </div>
      </template>
    </div>
    <section class="rb-card" v-if="selected" ref="panel" tabindex="-1">
      <div class="rb-head">
        <div>
          <h2>{{ selected.displayName }}</h2>
          <small>{{ selected.account }}</small>
        </div>
        <button :disabled="saving" @click="closePanel">返回列表</button>
      </div>
      <p v-if="!draft && !error">正在读取分配…</p>
      <template v-if="draft && effective">
        <div class="rb-tabs">
          <button
            v-for="(title, i) in ['角色分配', '有效权限', '变更记录']"
            :key="title"
            :disabled="saving"
            :aria-pressed="tab === i"
            @click="switchTab(i)"
          >
            {{ title }}
          </button>
        </div>
        <p v-if="locked" class="rb-note">最高管理员受系统保护，不能给自己授权。</p>
        <p v-if="selected.accountType === 'STUDENT'" class="rb-note">
          学生基础权益随学生账号自动获得，不能手动移除。
        </p>
        <Changes
          v-if="tab === 2"
          :request="request"
          :subject-id="selected.userId"
          :key="selected.userId"
        />
        <form v-else @submit.prevent="save">
          <fieldset :disabled="saving || locked">
            <template v-if="tab === 0 && !locked">
              <div v-for="(s, index) in draft.roleScopes" :key="s.roleId" class="rb-item">
                <div class="rb-head">
                  <b>{{ roleName(s.roleId) }} {{ current(s.roleId)?.enabled ? '' : '（停用）' }}</b
                  ><button type="button" @click="draft.roleScopes.splice(index, 1)">移除</button>
                </div>
                <small>{{ current(s.roleId)?.permissions.map(label).join('、') }}</small>
                <label
                  ><input v-model="s.scope" :name="s.roleId" type="radio" value="ALL" />
                  全部适用教室（含以后新增）</label
                >
                <label v-if="!full(s.roleId)"
                  ><input v-model="s.scope" :name="s.roleId" type="radio" value="SELECTED" /> 指定教室 ·
                  已选 {{ s.roomIds.length }} 间</label
                >
                <p v-else class="rb-note">此角色不按单间教室限定，请核对全校影响。</p>
                <template v-if="s.scope === 'SELECTED'">
                  <div class="rb-floor" v-for="floor in floors" :key="floor">
                    <b>{{ floor }} 层</b>
                    <label
                      v-for="r in rooms.filter((r) => r.roomId.slice(0, -2) === floor)"
                      :key="r.roomId"
                      ><input
                        type="checkbox"
                        v-model="s.roomIds"
                        :value="r.roomId"
                        :disabled="
                          !allowed[s.roleId].includes(r.roomId) && !s.roomIds.includes(r.roomId)
                        "
                      />{{ r.roomId }}{{ r.disabled ? '（停用）' : '' }}</label
                    >
                  </div>
                  <small v-if="allowed[s.roleId].length < rooms.length"
                    >灰色教室的用途不支持该角色，例如只供自习的教室不能整室审批。</small
                  >
                </template>
              </div>
              <div class="rb-filters">
                <select v-model="adding" aria-label="选择角色">
                  <option value="">选择要添加的角色</option>
                  <option v-for="r in available" :value="r.roleId" :key="r.roleId">
                    {{ r.name }}
                  </option></select
                ><button type="button" :disabled="!adding || pendingRole" @click="addRole">
                  添加角色
                </button>
              </div>
              <p v-if="adding" class="rb-note">
                {{ current(adding)?.permissions.map(label).join('、') || '该角色暂未配置权限' }}
              </p>
            </template>
            <template v-if="tab === 1">
              <p>以下为已保存的权限，展开可核对来源。</p>
              <details v-for="[code, items] in sources" :key="code">
                <summary>{{ label(code) }} · {{ scopeLabel(code) }} · {{ items.length }} 个来源</summary>
                <p v-for="s in items" :key="s.sourceType + s.sourceId">
                  {{
                    s.sourceType === 'ROLE'
                      ? roleName(s.sourceId)
                      : s.sourceType === 'GRANT'
                        ? '历史授权 ' + s.sourceId
                        : s.sourceType === 'STUDENT'
                          ? '学生基础权益'
                          : '系统内置'
                  }}　{{ s.roomIds.join('、') }}
                </p>
              </details>
              <h3>历史直接授权</h3>
              <p v-if="!effective.grants.length">没有历史直接授权。</p>
              <div v-for="g in effective.grants" :key="g.grantId" class="rb-item">
                <b>{{ g.grantId }}</b>
                <p>{{ g.permissions.map(label).join('、') || '已撤销' }}　{{ g.roomIds.join('、') }}</p>
                <button v-if="!locked && g.permissions.length" type="button" @click="limit(g)">
                  缩减或撤销
                </button>
              </div>
              <div v-if="grant && !locked" class="rb-note">
                <b>保留以下授权 · {{ grant.grantId }}</b>
                <label v-for="p in grant.permissions" :key="p"
                  ><input v-model="keep" type="checkbox" :value="p" />{{ label(p) }}</label
                >
                <label v-for="r in grant.roomIds" :key="r"
                  ><input v-model="places" type="checkbox" :value="r" />{{ r }} 教室</label
                >
                <button type="button" @click="keep = []">全部撤销</button>
                <p v-if="!keep.length || !places.length">保存后将撤销这条直接授权，其他来源不变。</p>
              </div>
            </template>
            <template v-if="!locked && (tab === 0 || grant)">
              <label>修改原因<input required v-model="reason" /></label>
              <button class="rb-primary" :disabled="saving || pendingRole || !reason.trim()">
                {{ tab === 0 ? '保存分配' : '保存历史授权' }}
              </button>
            </template>
          </fieldset>
        </form>
      </template>
      <p role="alert" v-if="error">{{ error }}</p>
    </section>
    <div v-else class="rb-placeholder">选择账号，管理角色和教室范围，或查看权限来源。</div>
  </div>
</template>
