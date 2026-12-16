import { useState, type FormEvent } from 'react'
import { SelectField } from '../components'
import { won, type Actor, type Catalog, type Detail } from '../serviceCenter'

export type SaveAction = (suffix: string, body: object) => Promise<void>
type Props = { detail: Detail; catalog: Catalog; profile: Actor; busy: boolean; save: SaveAction }

function formAction(save: SaveAction, suffix: string, fields: (data: FormData) => object) {
  return (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    void save(suffix, fields(new FormData(event.currentTarget)))
  }
}

function Note({ label, options }: { label: string; options?: string[] }) {
  return <label className="field"><span>{label}</span>
    {options ? <select name="note" required defaultValue="">
      <option value="">시연 예시 선택</option>
      {options.map((text) => <option key={text}>{text}</option>)}
    </select> : <textarea name="note" rows={2} maxLength={240} required placeholder="시연용 내용을 입력하세요." />}
  </label>
}

function AssignForm({ detail, catalog, busy, save }: Props) {
  const [technician, setTechnician] = useState(detail.ticket.technicianId ?? '')
  return <form className="sc-action" onSubmit={formAction(save, '/assign', () => ({ technician_id: technician }))}>
    <h3>방문 기사 배정</h3>
    <SelectField label="담당 기사" value={technician} onChange={setTechnician} prompt="기사를 선택하세요" required
      options={catalog.actors.filter((item) => item.role === 'technician').map((item) => ({ id: item.id, label: item.name }))} />
    <button className="button primary" type="submit" disabled={busy || !technician || technician === detail.ticket.technicianId}>기사 배정</button>
  </form>
}

function QuoteForm({ detail, busy, save }: Props) {
  const [part, setPart] = useState(detail.quote?.partId?.toString() ?? '')
  const [quantity, setQuantity] = useState(String(detail.quote?.quantity || 1))
  const selected = detail.parts?.find((item) => String(item.id) === part)
  const max = Math.min(5, selected?.available ?? 0)
  const valid = !part || (Number(quantity) >= 1 && Number(quantity) <= max)
  return <form className="sc-action" onSubmit={formAction(save, '/quote', () => ({
    part_id: selected?.id ?? null, quantity: selected ? Number(quantity) : 0,
  }))}>
    <h3>수리 견적</h3>
    <div className="sc-fields">
      <SelectField label="필요 부품" value={part} onChange={(value) => { setPart(value); setQuantity('1') }}
        prompt="부품 없이 작업" options={(detail.parts ?? []).map((item) => ({
          id: String(item.id), label: item.name + ' · ' + item.available + '개 예약 가능',
        }))} />
      {selected && <label className="field"><span>견적 수량</span>
        <input type="number" min={1} max={max} step={1} required value={quantity}
          onChange={(event) => setQuantity(event.target.value)} />
      </label>}
    </div>
    <p className="sc-muted">시연 공임 {won(detail.ticket.labor)} · 예상 합계 {won(detail.ticket.labor + (selected?.price ?? 0) * Number(quantity))}</p>
    <button className="button primary" type="submit" disabled={busy || !valid}>{detail.quote ? '견적 갱신' : '견적 보내기'}</button>
  </form>
}

function RecommendationForm({ detail, catalog, busy, save }: Props) {
  const candidates = catalog.models.filter((model) => model.category === detail.ticket.category && model.id !== detail.ticket.modelId)
  const [model, setModel] = useState(String(candidates.find((item) => item.code === detail.recommendation?.code)?.id ?? ''))
  return <form className="sc-action" onSubmit={formAction(save, '/recommend', (data) => ({
    model_id: Number(model), reason: String(data.get('note') ?? ''),
  }))}>
    <h3>대체 제품 안내</h3>
    <SelectField label="대체 시연 모델" value={model} onChange={setModel} prompt="대체 제품을 선택하세요" required
      options={candidates.map((item) => ({ id: String(item.id), label: item.name + ' · ' + item.code }))} />
    <Note label="추천 이유" options={catalog.publicText?.replacement} />
    <button className="button primary" type="submit" disabled={busy || !model}>고객에게 추천 보내기</button>
  </form>
}

function TechAction({ detail, catalog, busy, save }: Props) {
  const { ticket, quote } = detail
  if (ticket.status === 'assigned' || ticket.status === 'en_route') {
    const departing = ticket.status === 'assigned'
    return <div className="sc-action">
      <button className="button primary" type="button" disabled={busy}
        onClick={() => void save('/visit', { stage: departing ? 'en_route' : 'on_site' })}>
        {departing ? '센터 출발 등록' : '고객 구역 도착 등록'}
      </button>
    </div>
  }
  if (ticket.status === 'on_site') return <form className="sc-action" onSubmit={(event) => {
    event.preventDefault()
    const button = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null
    const note = String(new FormData(event.currentTarget).get('note') ?? '')
    void save('/diagnose', { note, repairable: button?.value !== 'unrepairable' })
  }}>
    <h3>점검 결과</h3>
    <Note label="진단 내용" options={catalog.publicText?.diagnosis} />
    <div className="sc-buttons">
      <button className="button primary" type="submit" value="repairable" disabled={busy}>수리 가능으로 기록</button>
      <button className="button secondary" type="submit" value="unrepairable" disabled={busy}>수리 불가로 기록</button>
    </div>
  </form>
  if (ticket.status === 'paid' && quote) return <form className="sc-action" onSubmit={formAction(save, '/complete', (data) => ({
    note: String(data.get('note') ?? ''), used: quote.partId ? Number(data.get('used')) : 0,
  }))}>
    <h3>수리 작업과 부품 사용</h3>
    <Note label="조치 내용" options={catalog.publicText?.repair} />
    {quote.part && <label className="field"><span>{quote.part} 사용 수량</span>
      <input type="number" name="used" min={0} max={quote.quantity} step={1} required />
      <small>이 접수의 예약 수량 {quote.quantity}개</small>
    </label>}
    <button className="button primary" type="submit" disabled={busy}>부품 사용 등록 및 수리 완료</button>
  </form>
  return null
}

export function ServiceCenterActions(props: Props) {
  const { detail: { ticket, quote }, profile, busy, save } = props
  if (profile.role === 'technician') return <TechAction {...props} />
  if (profile.role === 'center') {
    if (ticket.status === 'submitted' || ticket.status === 'assigned') return <AssignForm {...props} />
    if (ticket.status === 'quoting' || ticket.status === 'awaiting_payment') return <QuoteForm {...props} />
    if (ticket.status === 'unrepairable') return <RecommendationForm {...props} />
  }
  if (profile.role === 'customer' && ticket.status === 'awaiting_payment' && quote) return <div className="sc-action">
    <button className="button primary" type="button" disabled={busy}
      onClick={() => void save('/payment', { revision: quote.revision })}>모의 결제하기 · {won(quote.amount)}</button>
  </div>
  return null
}
