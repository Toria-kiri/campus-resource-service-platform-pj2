const CAMPUS_TIME_ZONE = 'Asia/Shanghai'
const CAMPUS_DAY = new Intl.DateTimeFormat('en-CA', {
  timeZone: CAMPUS_TIME_ZONE, year: 'numeric', month: '2-digit', day: '2-digit',
})

export type OpeningWindow = { start: string; end: string }
export type Room = {
  roomId: string
  name: string
  building: string
  effectiveCapacity: number
  openingWindows: OpeningWindow[]
  disabled: boolean
  archived: boolean
}

function campusDate(day: string, days: number) {
  const date = new Date(day + 'T00:00:00Z')
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

export function bookingDates(now: number) {
  const parts = new Map(CAMPUS_DAY.formatToParts(now).map(part => [part.type, part.value]))
  const today = `${parts.get('year')}-${parts.get('month')}-${parts.get('day')}`
  return Array.from({ length: 5 }, (_, i) => campusDate(today, i + 3))
}

export function finalConfirmationDeadline(day: string) {
  return day ? campusDate(day, -1) + ' 22:00' : ''
}

function minutes(value: string) {
  const match = /^(\d{2}):(\d{2})$/.exec(value)
  if (!match || Number(match[1]) >= 24 || Number(match[2]) >= 60) return NaN
  return Number(match[1]) * 60 + Number(match[2])
}

export function durationMinutes(start: string, end: string) {
  return minutes(end) - minutes(start)
}

export function validateBookingWindow(
  room: Room | undefined, day: string, start: string, end: string, dates: string[],
) {
  if (!room) return '请选择教室。'
  if (room.disabled || room.archived) return '该教室当前不能申请。'
  if (!dates.includes(day)) return '请选择校园日期之后第 3 至第 7 天。'
  const from = minutes(start)
  const to = minutes(end)
  const duration = to - from
  if (!(from >= 7 * 60 && to <= 22 * 60 && duration >= 60 && duration <= 480 &&
    from % 30 === 0 && to % 30 === 0)) {
    return '请选择 07:00 至 22:00 内的整点或半点，申请时长须为 1 至 8 小时。'
  }
  if (!room.openingWindows.some(window => minutes(window.start) <= from && to <= minutes(window.end))) {
    return '所选时段不在该教室的连续开放时间内。'
  }
  return ''
}

export function validateParticipantCount(room: Room | undefined, count: number) {
  const capacity = room?.effectiveCapacity
  if (capacity === undefined || !Number.isInteger(capacity) || capacity < 1) {
    return '暂时无法确认教室容量，请重新查询教室。'
  }
  return Number.isInteger(count) && count >= 1 && count <= capacity
    ? '' : `预计人数须为 1 至 ${capacity} 的整数。`
}
