export const labels = {
  RESERVED: '已预约', CHECKED_IN: '已签到', CANCELLED: '本人取消',
  NO_SHOW: '未签到取消', EARLY_FINISHED: '提前结束', COMPLETED: '已完成',
  SYSTEM_CANCELLED: '系统取消',
}

export interface RecordItem {
  reservationId: string
  roomId: string
  seatId: string
  status: keyof typeof labels
  version: number
  allowedActions: string[]
  resourceOperation?: { requestId: string; operationType: string }
  startAt: string
  endAt: string
  actualEndAt?: string
  checkedInAt?: string
  cancelReason?: string
}

export function rebook(row: Pick<RecordItem, 'roomId' | 'seatId'>, day: string, start: string, end: string) {
  if (!day || !/^(?:[01]\d|2[0-3]):00$/.test(start) ||
      !/^(?:[01]\d|2[0-3]):00$/.test(end) || start >= end)
    throw new Error('请重新选择日期和有效的整点时段。')
  return { roomId: row.roomId, seatId: row.seatId,
    startAt: day + 'T' + start + ':00+08:00', endAt: day + 'T' + end + ':00+08:00' }
}

export function reportSeat(room: string, seat: string) {
  if (!/^(?:[1-9]|0[1-9]|[1-4]\d|50)$/.test(seat)) throw new Error('请输入 1 至 50 号座位。')
  return room + seat.padStart(2, '0')
}
