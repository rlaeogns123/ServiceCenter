import { useEffect, useState } from 'react'

const prefix = '/api/service-center'
export type Role = 'customer' | 'center' | 'technician'
export type Actor = { id: string; name: string; role: Role }
export type Model = { id: number; code: string; name: string; category: string }
export type Catalog = {
  actors: Actor[]; models: Model[]; zones: { id: number; name: string }[];
  publicText?: { issue: string[]; diagnosis: string[]; repair: string[]; replacement: string[] } | null;
}
export const labels = {
  submitted: '접수 대기', assigned: '기사 배정', en_route: '방문 이동 중', on_site: '현장 도착',
  quoting: '견적 준비', awaiting_payment: '모의 결제 대기', paid: '모의 결제 완료',
  completed: '수리 완료', unrepairable: '수리 불가',
}
export type Ticket = {
  id: number; status: keyof typeof labels; issue: string; customer: string; technician: string | null;
  technicianId: string | null; modelId: number; modelCode: string; model: string; category: string;
  zone: string; labor: number; createdAt: string;
}
export type Part = { id: number; code: string; name: string; bin: string; available: number; reserved: number; price: number }
export type TicketList = { tickets: Ticket[]; total: number }
export type Detail = {
  ticket: Ticket;
  quote: { partId: number | null; part: string | null; quantity: number; unitPrice: number; labor: number; amount: number; revision: number } | null;
  payment: { amount: number; paidAt: string } | null;
  recommendation: { name: string; code: string; reason: string } | null;
  events: { id: number; message: string; actor: string; at: string }[];
  work: { id: number; note: string; phase: 'diagnosis' | 'repair'; technician: string; part: string | null; quantity: number | null }[];
  parts?: Part[];
}
export type Dashboard = {
  counts: { total: number; completed: number; unrepairable: number };
  payments: { count: number; amount: number };
  stock: Part[];
  usage: { name: string; code: string; used: number }[];
  recent: { id: number; ticketId: number; message: string; actor: string; at: string }[];
}
const currency = new Intl.NumberFormat('ko-KR')
const localTime = new Intl.DateTimeFormat('ko-KR', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Seoul' })
export const won = (amount: number) => currency.format(amount) + '원'
export const timeAt = (value: string) => localTime.format(new Date(value.endsWith('Z') ? value : value + 'Z'))
export const receiptNo = (id: number) => 'SC-' + String(id).padStart(5, '0')

export async function centerRequest<T>(path: string, role: string, body?: object, signal?: AbortSignal): Promise<T> {
  const headers = new Headers({ 'X-RepairLens-Center-Role': role })
  if (body) headers.set('Content-Type', 'application/json')
  const response = await fetch(prefix + path, {
    method: body ? 'POST' : 'GET', headers, signal, body: body ? JSON.stringify(body) : undefined,
  })
  const data = await response.json().catch(() => null)
  if (!response.ok || data === null) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : '시연 입력값과 서버 연결을 확인해 주세요.')
  }
  return data as T
}

let workspace: Promise<unknown> | undefined

export function openServiceCenterWorkspace() {
  workspace ??= centerRequest('/session', 'customer-a', {}).catch((error: unknown) => {
    workspace = undefined
    throw error
  })
  return workspace
}

export function useCenterData<T>(path: string | null, role: string, revision: number, poll = false) {
  const [current, setCurrent] = useState<{ key: string; data?: T; error?: string } | null>(null)
  const key = path && role + path
  useEffect(() => {
    if (!path || !key) return
    const controller = new AbortController()
    let busy = false
    async function refresh(target: string, lookup: string) {
      if (busy) return
      busy = true
      try {
        const data = await centerRequest<T>(target, role, undefined, controller.signal)
        if (!controller.signal.aborted) setCurrent({ key: lookup, data })
      } catch (error) {
        if (!controller.signal.aborted) setCurrent({ key: lookup, error: error instanceof Error ? error.message : '시연 서버에 연결할 수 없습니다.' })
      } finally {
        busy = false
      }
    }
    void refresh(path, key)
    const timer = poll ? window.setInterval(() => {
      if (document.visibilityState === 'visible') void refresh(path, key)
    }, 5000) : undefined
    return () => {
      controller.abort()
      window.clearInterval(timer)
    }
  }, [path, role, key, revision, poll])
  return { data: key && current?.key === key ? current.data : undefined,
    error: key && current?.key === key ? current.error : undefined, pending: Boolean(path && current?.key !== key) }
}
