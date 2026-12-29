<script setup lang="ts">
import ReviewDialog from './ReviewDialog.vue'
import { computed, ref, nextTick } from 'vue'
import {
  root,
  id,
  groups,
  group,
  scopes,
  range,
  missing,
  message,
  type Role,
  type Account,
  type Permission,
  type Scope,
  type Page,
} from './access'
import type { Request } from '../m1/workspace'
const props = defineProps<{
  roles: Role[]
  actions: Permission[]
  request: Request
  label: (code: string) => string
}>()
const emit = defineEmits<{
  manage: [account?: Account, role?: string]
  saved: [note: string]
  saving: [busy: boolean]
  editing: []
}>()
const keyword = ref(''),
  page = ref(1),
  query = ref(''),
  reason = ref(''),
  error = ref(''),
  saving = ref(false),
  panel = ref<HTMLElement>()
const draft = ref<Role>(),
  members = ref<Page<{ account: Account; assignment: Scope }>>(),
  loading = ref(false),
  mode = ref('edit')
const filtered = computed(() =>
  props.roles.filter((r) =>
    (r.name + r.roleId).toLowerCase().includes(keyword.value.trim().toLowerCase()),
  ),
)
const choices = computed(() =>
  props.actions.filter(
    (a) =>
      a.assignable &&
      (a.description + a.permission).toLowerCase().includes(query.value.trim().toLowerCase()),
  ),
)
const needed = computed(() => missing(props.actions, draft.value?.permissions ?? []))
const dialog = ref<InstanceType<typeof ReviewDialog>>()
let revision = 0
async function edit(role?: Role, view = 'edit') {
  revision++
  loading.value = false
  emit('editing')
  mode.value = view
  members.value = undefined
  draft.value = role
    ? { ...role, permissions: [...role.permissions] }
    : {
        roleId: crypto.randomUUID(),
        name: '',
        description: '',
        version: 0,
        enabled: true,
        protected: false,
        memberCount: 0,
        permissions: [],
      }
  query.value = reason.value = error.value = ''
  if (view === 'members') void show(1)
  await nextTick()
  panel.value?.focus()
}
async function show(n: number) {
  const rev = ++revision
  loading.value = true
  error.value = ''
  try {
    const result = await props.request<NonNullable<typeof members.value>>(
      root + 'roles/' + id(draft.value!.roleId) + '/members?page=' + n + '&size=8',
    )
    if (rev === revision) members.value = result
  } catch (e) {
    if (rev === revision) error.value = message(e)
  } finally {
    if (rev === revision) loading.value = false
  }
}
async function save() {
  const r = draft.value
  if (!r || r.protected || saving.value || needed.value.length || !reason.value.trim() || !r.name.trim())
    return
  saving.value = true
  emit('saving', true)
  error.value = ''
  try {
    const body = {
      expectedVersion: r.version,
      name: r.name.trim(),
      description: r.description.trim(),
      enabled: r.enabled,
      permissions: r.permissions,
      reason: reason.value.trim(),
    }
    if (!(await dialog.value?.review('roles/' + id(r.roleId), r.roleId, body, r.name))) return
    emit('saved', '已保存角色「' + r.name + '」。')
  } catch (e) {
    error.value = message(e)
  } finally {
    saving.value = false
    emit('saving', false)
  }
}
function closePanel() {
  draft.value = undefined
  revision++
}
function addRequired() {
  draft.value?.permissions.push(...needed.value)
  query.value = ''
}
</script>
<template>
  <ReviewDialog ref="dialog" :request="request" :label="label" />
  <div class="rb-grid" :class="{ opened: draft }">
    <div class="rb-card">
      <div class="rb-filters">
        <input v-model="keyword" @input="page = 1" aria-label="搜索角色" placeholder="搜索角色" /><button
          class="rb-primary"
          :disabled="saving"
          @click="edit()"
        >
          新建角色
        </button>
      </div>
      <div
        v-for="r in filtered.slice((page - 1) * 8, page * 8)"
        :key="r.roleId"
        class="rb-item"
        :class="{ chosen: draft?.roleId === r.roleId }"
      >
        <div class="rb-head">
          <b>{{ r.name }}</b><span class="rb-tag">{{
            r.protected ? '系统保护' : r.enabled ? '已启用' : '已停用'
          }}</span>
        </div>
        <div class="rb-head">
          <small>{{ r.permissions.length }} 项权限 · {{ r.memberCount }} 位成员</small>
          <div>
            <button :disabled="saving" @click="edit(r)">{{ r.protected ? '查看' : '编辑' }}</button>
            <button :disabled="saving" @click="edit(r, 'members')">成员</button>
          </div>
        </div>
      </div>
      <p v-if="!filtered.length">未找到角色。</p>
      <div class="rb-head">
        <button :disabled="page === 1" @click="page--">上一页</button>第 {{ page }} 页<button
          :disabled="page * 8 >= filtered.length"
          @click="page++"
        >
          下一页
        </button>
      </div>
    </div>
    <section class="rb-card" v-if="draft" tabindex="-1" ref="panel">
      <div class="rb-head">
        <h2>
          {{
            mode === 'members'
              ? draft.name + ' · 成员'
              : draft.protected
                ? draft.name
                : draft.version
                  ? '编辑角色'
                  : '新建角色'
          }}
        </h2>
        <button :disabled="saving" @click="closePanel">返回列表</button>
      </div>
      <p v-if="draft.protected" class="rb-note">
        {{ draft.description }}。系统身份由账号决定，不能手动分配或编辑。
      </p>
      <template v-if="mode === 'members'">
        <button
          v-if="!draft.protected"
          class="rb-primary"
          @click="emit('manage', undefined, draft.roleId)"
        >
          添加成员
        </button>
        <p v-if="loading">正在读取成员…</p>
        <template v-else-if="members">
          <p v-if="!members.items.length">暂无成员。</p>
          <div v-for="m in members.items" :key="m.account.userId" class="rb-item rb-head">
            <div>
              <b>{{ m.account.displayName }}</b> · {{ m.account.account }}<br /><small>{{
                range(m.assignment)
              }}</small>
            </div>
            <button @click="emit('manage', m.account)">
              {{ draft.protected ? '查看账号' : '调整或移除' }}
            </button>
          </div>
          <div class="rb-head">
            <button :disabled="members.page === 1" @click="show(members.page - 1)">上一页</button>第
            {{ members.page }} 页<button :disabled="!members.hasMore" @click="show(members.page + 1)">
              下一页
            </button>
          </div>
        </template></template
      >
      <p v-else-if="draft.protected">{{ draft.permissions.map(label).join('、') }}</p>
      <form v-else @submit.prevent="save">
        <fieldset :disabled="saving">
          <label>角色名称<input v-model="draft.name" required /></label>
          <label>角色说明<input v-model="draft.description" /></label>
          <label><input type="checkbox" v-model="draft.enabled" /> 启用角色</label>
          <p class="rb-note">
            当前 {{ draft.memberCount }} 位成员。停用后保留分配，成员不再通过此角色获得权限。
          </p>
          <div class="rb-head">
            <b>选择权限</b><small>已选 {{ draft.permissions.length }} 项</small>
          </div>
          <input v-model="query" aria-label="筛选权限" placeholder="搜索权限" />
          <div class="rb-scroll">
            <template v-for="g in groups" :key="g">
              <template v-if="choices.some((a) => group(a.permission) === g)"
                ><h3>{{ g }}</h3>
                <label v-for="a in choices.filter((a) => group(a.permission) === g)" :key="a.permission"
                  ><input type="checkbox" v-model="draft.permissions" :value="a.permission" />
                  {{ a.description }} <small>{{ scopes[a.scopeType] }}</small></label
                >
              </template></template
            >
            <p v-if="!choices.length">没有匹配的权限。</p>
          </div>
          <p v-if="needed.length" role="alert">
            请补选 {{ needed.map(label).join('、') }}。<button type="button" @click="addRequired">
              补选所需权限
            </button>
          </p>
          <p v-if="draft.permissions.includes('ROOM_POLICY_EDIT')" class="rb-note">
            调整预约时长会影响全校，不能限定教室。
          </p>
          <label>修改原因<input v-model="reason" required /></label>
          <button
            class="rb-primary"
            :disabled="saving || !!needed.length || !reason.trim() || !draft.name.trim()"
          >
            保存角色
          </button>
        </fieldset>
      </form>
      <p role="alert" v-if="error">{{ error }}</p>
    </section>
    <div v-else class="rb-placeholder">选择角色查看成员，或新建角色并勾选权限。</div>
  </div>
</template>
