import type { Context } from './dispatch'

export function repairWorkspace(context?: Context) {
  const has = (permission: string) => context?.permissions.includes(permission) ?? false
  const report = has('M3_REPORT')
  const accept = has('M3_ACCEPT')
  const resource = has('M3_RESOURCE_CONTROL')
  const desks = {
    dispatch: has('M3_DISPATCH'),
    work: has('M3_WORK') && Boolean(context?.userId),
    acceptance: accept || resource,
    resource,
  }
  const links = [
    { key: 'report', title: '提交报修', visible: report },
    { key: 'my', title: '我的报修', visible: Boolean(context) },
    { key: 'dispatch', title: '调度工作台', visible: desks.dispatch },
    { key: 'work', title: '维修工作台', visible: desks.work },
    { key: 'acceptance', title: accept ? '验收与恢复' : '安全恢复', visible: desks.acceptance },
    { key: 'resource', title: '资源影响', visible: resource },
  ].filter((item) => item.visible)
  // Keep direct links intact. Only the module entrance picks a default workspace.
  const entry = !context || report ? 'report' : links.find((item) => item.key !== 'my')?.key ?? 'my'
  return { links, desks, entry, report, accept }
}

export function orderHref(section: string, query: string, id?: string) {
  return section + (id ? '/' + encodeURIComponent(id) : '') + (query ? '?' + query : '')
}
