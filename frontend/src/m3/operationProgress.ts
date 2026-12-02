import { onUnmounted, ref } from 'vue'
import { base, orderPath, request, type Order } from './api'

export interface Operation {
  requestId: string
  status: string
  error?: { message: string }
}

export function useOperationProgress(
  orderId: string,
  saved: (order: Order, message: string) => void,
) {
  const operation = ref<Operation>(),
    error = ref('')
  const controller = new AbortController()
  let timer: ReturnType<typeof setTimeout>
  onUnmounted(() => {
    controller.abort()
    clearTimeout(timer)
  })
  async function check() {
    const current = operation.value
    if (!current || controller.signal.aborted) return
    error.value = ''
    try {
      const status = await request<Operation>(
        base + '/operations/' + encodeURIComponent(current.requestId),
        { signal: controller.signal },
      )
      const updated = await request<Order>(orderPath(orderId), {
        signal: controller.signal,
      })
      if (controller.signal.aborted) return
      if (status.status === 'FAILED' || status.status === 'SUCCEEDED') {
        operation.value = undefined
        saved(updated, status.status === 'FAILED' ? '资源同步失败。' : '资源同步已结束。')
        if (status.status === 'FAILED')
          error.value = status.error?.message || '资源同步失败，请核实资源状态。'
      } else {
        saved(updated, '资源同步中。')
        timer = setTimeout(check, 2000)
      }
    } catch (e) {
      if (!controller.signal.aborted) error.value = (e as Error).message
    }
  }
  return { operation, error, check, signal: controller.signal }
}
