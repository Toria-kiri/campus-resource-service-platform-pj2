import test from 'node:test'
import assert from 'node:assert/strict'
import { rebook, reportSeat } from '../src/m1/history.ts'

test('再约只复用原教室和座位，重新选择整点时段', () => {
  const old = { roomId: '101', seatId: '10101', reservationId: 'old', status: 'CANCELLED' }
  assert.deepEqual(rebook(old, '2035-01-03','09:00','10:00'), {
    roomId:'101',seatId:'10101',startAt:'2035-01-03T09:00:00+08:00',endAt:'2035-01-03T10:00:00+08:00',
  })
  assert.throws(()=>rebook(old,'2035-01-03','09:30','10:00'))
  assert.throws(()=>rebook(old,'2035-01-03','10:00','09:00'))
  assert.throws(()=>rebook(old,'','09:00','10:00'))
})
test('按教室拼接座位号，拒绝越界',()=>{
  assert.equal(reportSeat('101','1'),'10101')
  assert.equal(reportSeat('303','50'),'30350')
  assert.throws(()=>reportSeat('101','51'))
  assert.throws(()=>reportSeat('101','00'))
})
