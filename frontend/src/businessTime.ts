let instant: number | undefined
export const businessNow = () => instant ?? Date.now()
export const usingDemoTime = () => instant !== undefined
export function syncDemoTime(value: string, refresh: boolean) {
  instant = Date.parse(value)
  if (refresh) window.dispatchEvent(new Event('demo-change'))
}

export function localTime(ms: number) {
  return new Date(ms + 8 * 3600000).toISOString().slice(0, 19)
}

export function milestones(start: string, end: string) {
  const times: [string, number][] = [
    ['提醒前 1 秒', -901], ['提前 15 分钟', -900], ['开始', 0],
    ['未签到 10 分钟', 600], ['截止前 1 秒', 899], ['签到截止', 900], ['截止后 1 秒', 901],
  ]
  return [
    ...times.map(([label, seconds]) => ({ label, at: Date.parse(start) + seconds * 1000 })),
    {label: '结束前 1 秒', at: Date.parse(end) - 1000}, {label: '结束', at: Date.parse(end)},
  ]
}
