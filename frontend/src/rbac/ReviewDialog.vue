<script setup lang="ts">
import { ref, nextTick } from 'vue'
import { root, writer } from './access'
import type { Request } from '../m1/workspace'
type Item = { permission: string; roomIds: string[] }
type Preview = {
  before: string[]
  after: string[]
  previewHash: string
  members: { name: string; account: string; added: Item[]; removed: Item[]; retained: Item[] }[]
}
const props = defineProps<{ request: Request; label: (code: string) => string }>()
const modal = ref<HTMLDialogElement>(),
  data = ref<Preview>(),
  reason = ref(''),
  title = ref('')
const write = writer(props.request)
const describe = (list: Item[]) =>
  list
    .map((i) => props.label(i.permission) + (i.roomIds.length ? '（' + i.roomIds.join('、') + '）' : ''))
    .join('，') || '无'
async function review(path: string, targetId: string, body: { reason: string }, subject: string) {
  const result = await props.request<Preview>(
    root + 'permission-preview',
    { targetId, change: body },
    crypto.randomUUID(),
  )
  data.value = result
  reason.value = body.reason
  title.value = subject
  await nextTick()
  const dialog = modal.value
  if (!dialog) return false
  dialog.returnValue = ''
  dialog.showModal()
  await new Promise<void>((resolve) => dialog.addEventListener('close', () => resolve(), { once: true }))
  if (dialog.returnValue !== 'confirm' || !dialog.isConnected) return false
  await write(path, { ...body, previewHash: result.previewHash })
  return true
}
defineExpose({ review })
</script>
<template>
  <dialog ref="modal" aria-labelledby="review-title">
    <template v-if="data">
      <h2 id="review-title">确认权限变更</h2>
      <b>{{ title }}</b>
      <p>修改原因　{{ reason }}</p>
      <p>原设置　{{ data.before.join('、') || '无' }}</p>
      <p>新设置　{{ data.after.join('、') || '无' }}</p>
      <p v-if="data.after.some((v) => !data!.before.includes(v))">
        新增设置　{{ data.after.filter((v) => !data!.before.includes(v)).join('、') }}
      </p>
      <p v-if="data.before.some((v) => !data!.after.includes(v))">
        移除设置　{{ data.before.filter((v) => !data!.after.includes(v)).join('、') }}
      </p>
      <p
        v-if="
          [...data.before, ...data.after].includes(label('ROOM_POLICY_EDIT')) ||
          data.members.some((m) =>
            [...m.added, ...m.removed].some((i) => i.permission === 'ROOM_POLICY_EDIT'),
          )
        "
        class="rb-note"
      >
        涉及全校预约时长设置权限，请核对全局影响。
      </p>
      <h3>涉及 {{ data.members.length }} 位成员</h3>
      <div class="rb-item" v-for="m in data.members" :key="m.account">
        <b>{{ m.name }} · {{ m.account }}</b>
        <p>新增　{{ describe(m.added) }}</p>
        <p>失去　{{ describe(m.removed) }}</p>
        <details>
          <summary>仍保留的权限</summary>
          {{ describe(m.retained) }}
        </details>
      </div>
      <form method="dialog" class="rb-head">
        <button autofocus value="cancel">返回修改</button
        ><button class="rb-primary" value="confirm">确认保存</button>
      </form>
    </template>
  </dialog>
</template>
<style scoped>
dialog {
  width: min(560px, 94vw);
  max-height: 85dvh;
  border: 0;
  border-radius: 14px;
  color: inherit;
  padding: 22px;
}
dialog::backdrop {
  background: #102f26aa;
}
form {
  position: sticky;
  bottom: -22px;
  background: white;
  padding: 12px 0;
}
</style>
