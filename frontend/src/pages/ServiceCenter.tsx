import { useEffect, useRef, useState, type FormEvent } from 'react'
import { CarFront, ClipboardList, CreditCard, HardHat, MapPin, Package, Wrench } from 'lucide-react'
import { Failure, Kpi, Loading, PageHeading, Panel, SelectField } from '../components'
import {
  centerRequest, labels, openServiceCenterWorkspace, receiptNo, timeAt, useCenterData, won,
  type Actor, type Catalog, type Dashboard, type Detail, type Part, type Ticket, type TicketList,
} from '../serviceCenter'
import { ServiceCenterActions, type SaveAction } from './ServiceCenterActions'
import './serviceCenter.css'

const storageKey = 'repairlens.service-center.role'

function Status({ ticket }: { ticket: Ticket }) {
  const tone = ticket.status === 'completed' ? 'done' : ticket.status === 'unrepairable' ? 'closed' : 'progress'
  return <span className={'sc-status ' + tone}>{labels[ticket.status]}</span>
}

function Intake({ catalog, busy, register }: {
  catalog: Catalog; busy: boolean; register: (path: string, body: object) => Promise<boolean>;
}) {
  const [model, setModel] = useState('')
  const [zone, setZone] = useState('')
  const [issue, setIssue] = useState('')
  const submission = useRef('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    submission.current ||= crypto.randomUUID()
    if (await register('/requests', { submission: submission.current, model_id: Number(model), zone_id: Number(zone), issue })) {
      submission.current = ''
      setIssue('')
    }
  }

  return <Panel title="고장 문의 접수">
    <form className="sc-action sc-action-start" onSubmit={(event) => void submit(event)}>
      <div className="sc-fields">
        <SelectField label="고장 제품" value={model} onChange={setModel} required prompt="시연 제품 선택"
          options={catalog.models.map((item) => ({
            id: String(item.id), label: item.category + ' · ' + item.code,
          }))} />
        <SelectField label="방문 구역" value={zone} onChange={setZone} required prompt="시연 구역 선택"
          options={catalog.zones.map((item) => ({ id: String(item.id), label: item.name }))} />
      </div>
      {catalog.publicText ? <SelectField label="고장 증상" value={issue} onChange={setIssue} required prompt="시연 증상 선택"
        options={catalog.publicText.issue.map((text) => ({ id: text, label: text }))} /> : <label className="field"><span>고장 증상</span>
        <textarea value={issue} maxLength={240} rows={2} required onChange={(event) => setIssue(event.target.value)}
          placeholder="예시 · 세탁이 끝나도 세탁통에 물이 남아요." aria-describedby="sc-no-personal-info" />
        <small id="sc-no-personal-info">가상의 증상을 입력하고 이름과 연락처는 입력하지 마세요.</small>
      </label>}
      <div><button className="button primary" disabled={busy || !model || !zone || !issue.trim()} type="submit">
        <ClipboardList size={16} aria-hidden="true" />문의 접수
      </button></div>
    </form>
  </Panel>
}

function RequestButton({ id, open }: { id: number; open: (id: number) => void }) {
  return <button className="sc-ticket-link" type="button" onClick={() => open(id)}>{receiptNo(id)}</button>
}

function Requests({ list, profile, selected, offset, open, paginate }: {
  list: TicketList; profile: Actor; selected: number | null; offset: number;
  open: (id: number) => void; paginate: (next: number) => void;
}) {
  const title = profile.role === 'center' ? '수리 접수 대장' : profile.role === 'technician' ? '배정된 작업' : '내 문의'
  return <Panel title={title} action={<span className="sc-muted">{list.total}건</span>}>
    {list.tickets.length ? <div className="table-wrap"><table className="sc-table">
      <thead><tr><th scope="col">접수번호</th><th scope="col">제품</th><th scope="col">담당 기사</th><th scope="col">상태</th></tr></thead>
      <tbody>{list.tickets.map((ticket) => <tr key={ticket.id} className={ticket.id === selected ? 'sc-selected' : undefined}>
        <th scope="row"><RequestButton id={ticket.id} open={open} /></th>
        <td>{ticket.category}<small>{ticket.modelCode}</small></td>
        <td>{ticket.technician ?? '미배정'}</td><td><Status ticket={ticket} /></td>
      </tr>)}</tbody>
    </table></div> : <p className="sc-muted">조회할 접수가 없습니다.</p>}
    {list.total > 20 && <div className="sc-buttons">
      <button className="button secondary small" disabled={!offset} onClick={() => paginate(offset - 20)}>이전</button>
      <span className="sc-muted">{offset + 1}–{Math.min(offset + 20, list.total)} / {list.total}건</span>
      <button className="button secondary small" disabled={offset + 20 >= list.total} onClick={() => paginate(offset + 20)}>다음</button>
    </div>}
  </Panel>
}

function StockTable({ stock, label }: { stock: Part[]; label: string }) {
  return <div className="table-wrap"><table className="sc-table" aria-label={label}>
    <thead><tr><th scope="col">부품</th><th scope="col">선반 위치</th><th scope="col">예약 가능</th><th scope="col">예약 중</th></tr></thead>
    <tbody>{stock.map((part) => <tr key={part.id}>
      <th scope="row">{part.name}<small>{part.code}</small></th>
      <td>{part.bin}</td><td>{part.available}개</td><td>{part.reserved}개</td>
    </tr>)}</tbody>
  </table></div>
}

function CenterStats({ data, open }: { data: Dashboard; open: (id: number) => void }) {
  return <>
    <div className="kpi-grid sc-kpis">
      <Kpi icon={ClipboardList} label="전체 접수" value={String(data.counts.total)} unit="건" />
      <Kpi icon={Wrench} label="수리 완료" value={String(data.counts.completed)} unit="건" />
      <Kpi icon={Package} label="수리 불가" value={String(data.counts.unrepairable)} unit="건" tone="orange" />
      <Kpi icon={CreditCard} label={'모의 결제 ' + data.payments.count + '건'} value={won(data.payments.amount)} tone="blue" />
    </div>
    <div className="sc-two">
      <Panel title="부품 재고와 선반 위치">
        <StockTable stock={data.stock} label="센터 부품 재고" />
      </Panel>
      <Panel title="누적 부품 사용">
        {data.usage.length ? <div className="table-wrap"><table>
          <thead><tr><th scope="col">부품</th><th scope="col">사용 합계</th></tr></thead>
          <tbody>{data.usage.map((part) => <tr key={part.code}>
            <th scope="row">{part.name}</th><td>{part.used}개</td>
          </tr>)}</tbody>
        </table></div> : <p className="sc-muted">저장된 사용 내역이 없습니다.</p>}
      </Panel>
    </div>
    <Panel title="최근 처리 기록" description="시연 접수·배정·견적·결제·수리 단계의 최근 16개 기록입니다.">
      {data.recent.length ? <div className="table-wrap"><table className="sc-table">
        <thead><tr><th scope="col">접수</th><th scope="col">담당 역할</th><th scope="col">기록</th><th scope="col">저장 시각</th></tr></thead>
        <tbody>{data.recent.map((item) => <tr key={item.id}>
          <th scope="row"><RequestButton id={item.ticketId} open={open} /></th>
          <td>{item.actor}</td><td>{item.message}</td><td>{timeAt(item.at)}</td>
        </tr>)}</tbody>
      </table></div> : <p className="sc-muted">첫 문의를 등록하면 처리 기록이 표시됩니다.</p>}
    </Panel>
  </>
}

function Location({ ticket }: { ticket: Ticket }) {
  const onVisit = !['submitted', 'assigned', 'en_route'].includes(ticket.status)
  const status = ticket.status === 'submitted' ? '기사 배정 대기' : ticket.status === 'assigned' ? '시연 센터에서 출발 준비'
    : ticket.status === 'en_route' ? ticket.zone + '으로 이동 중'
      : ticket.status === 'completed' || ticket.status === 'unrepairable' ? '방문 점검 종료' : ticket.zone + '에 도착'
  return <section className="sc-location" aria-label="시연 방문 위치">
    <div><MapPin size={19} aria-hidden="true" /><strong>{status}</strong></div>
    <ol>
      <li data-reached={Boolean(ticket.technician)}>시연 센터</li>
      <li data-reached={onVisit || ticket.status === 'en_route'}><CarFront size={16} aria-hidden="true" />이동</li>
      <li data-reached={onVisit}>{ticket.zone}</li>
    </ol>
  </section>
}

function TicketDetails({ detail, catalog, profile, save, busy }: {
  detail: Detail; catalog: Catalog; profile: Actor; save: SaveAction; busy: boolean;
}) {
  const { ticket, quote, payment, recommendation } = detail
  return <Panel title={'접수 상세 ' + receiptNo(ticket.id)} action={<Status ticket={ticket} />}>
    <dl className="sc-facts">
      <div><dt>제품</dt><dd>{ticket.model} · {ticket.modelCode}</dd></div>
      <div><dt>담당 기사</dt><dd>{ticket.technician ?? '미배정'}</dd></div>
      <div><dt>고객</dt><dd>{ticket.customer}</dd></div>
      <div><dt>고장 증상</dt><dd>{ticket.issue}</dd></div>
    </dl>
    <Location ticket={ticket} />
    {detail.parts && <section className="sc-section">
      <h3>모델별 부품 위치</h3>
      <StockTable stock={detail.parts} label="모델별 부품 위치" />
    </section>}
    {quote && <section className="sc-section">
      <h3>시연 견적과 결제</h3>
      <dl className="sc-facts">
        <div><dt>공임</dt><dd>{won(quote.labor)}</dd></div>
        <div><dt>부품 비용</dt><dd>{quote.part ? quote.part + ' ' + quote.quantity + '개 · ' + won(quote.unitPrice * quote.quantity) : won(0)}</dd></div>
        <div><dt>합계</dt><dd>{won(quote.amount)}</dd></div>
        {payment && <div><dt>모의 결제 영수증</dt><dd>{won(payment.amount)} · {timeAt(payment.paidAt)}</dd></div>}
      </dl>
    </section>}
    {recommendation && <section className="sc-section">
      <h3>센터의 대체 제품 추천</h3>
      <p><strong>{recommendation.name}</strong> · {recommendation.code}</p>
      <p>{recommendation.reason}</p>
    </section>}
    <ServiceCenterActions key={ticket.status + ':' + (quote?.revision ?? 0)} {...{ detail, catalog, profile, save, busy }} />
    {detail.work.length > 0 && <section className="sc-section">
      <h3>점검·수리 내용</h3>
      <ul className="sc-timeline">{detail.work.map((item) => <li key={item.id}>
        <strong>{item.phase === 'diagnosis' ? '기사 진단' : '수리 조치'} · {item.technician}</strong><span>{item.note}</span>
        {item.part && <span>{item.part} {item.quantity}개 사용</span>}
      </li>)}</ul>
    </section>}
    <section className="sc-section">
      <h3>처리 타임라인</h3>
      <ol className="sc-timeline">{detail.events.map((event) => <li key={event.id}>
        <strong>{event.message}</strong><time>{timeAt(event.at)} · {event.actor}</time>
      </li>)}</ol>
    </section>
  </Panel>
}

function Workspace({ catalog, profile }: { catalog: Catalog; profile: Actor }) {
  const [selected, setSelected] = useState<number | null>(null)
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const center = profile.role === 'center'
  const list = useCenterData<TicketList>('/requests?offset=' + offset, profile.id, revision, true)
  const detail = useCenterData<Detail>(selected ? '/requests/' + selected : null, profile.id, revision, true)
  const overview = useCenterData<Dashboard>(center ? '/dashboard' : null, profile.id, revision, true)
  const refresh = () => setRevision((value) => value + 1)

  function open(id: number) {
    setSelected(id)
    setError('')
    setMessage('')
    window.requestAnimationFrame(() => document.getElementById('sc-detail')?.scrollIntoView({ block: 'start' }))
  }

  async function write(path: string, body: object) {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const result = await centerRequest<{ id: number }>(path, profile.id, body)
      if (path === '/requests') setOffset(0)
      open(result.id)
      refresh()
      setMessage(path === '/requests' ? receiptNo(result.id) + ' 문의를 등록했습니다.' : '처리 내역을 저장했습니다.')
      return true
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : '시연 기록을 저장하지 못했습니다.')
      return false
    } finally {
      setBusy(false)
    }
  }

  const failure = list.error ?? detail.error ?? overview.error
  const current = detail.data
  return <>
    <PageHeading title={center ? '센터 현황' : profile.role === 'technician' ? '기사 작업' : '고객 수리 문의'}
      description={center ? '접수 대장과 누적 부품 사용, 모의 결제 기록을 확인합니다.'
        : profile.role === 'technician' ? '배정된 문의의 방문 상태를 알리고 작업 내용을 기록합니다.'
          : '제품 고장을 문의하고 기사 배정, 견적과 처리 상태를 확인합니다.'} />
    {profile.role === 'customer' && <Intake catalog={catalog} busy={busy} register={write} />}
    {list.pending && <Loading text="수리 접수를 불러오는 중입니다." />}
    {failure && <Failure text={failure} retry={refresh} />}
    {list.data && <Requests list={list.data} {...{ profile, selected, offset, open }} paginate={setOffset} />}
    <div id="sc-detail" className="sc-detail">
      {error && <p className="message error-message" role="alert">{error}</p>}
      {message && <p className="message sc-success" role="status">{message}</p>}
      {detail.pending && <Loading text="접수 상세를 불러오는 중입니다." />}
      {current && <TicketDetails key={current.ticket.id} detail={current} {...{ catalog, profile, busy }}
        save={async (suffix, body) => { await write('/requests/' + current.ticket.id + suffix, body) }} />}
    </div>
    {overview.data && <CenterStats data={overview.data} open={open} />}
  </>
}

export function ServiceCenter({ publicDemo = false }: { publicDemo?: boolean }) {
  const [role, setRole] = useState(() => sessionStorage.getItem(storageKey) ?? 'customer-a')
  const [revision, setRevision] = useState(0)
  const [ready, setReady] = useState(!publicDemo)
  const [sessionError, setSessionError] = useState('')
  const catalog = useCenterData<Catalog>(ready ? '/catalog' : null, 'customer-a', revision)
  const profile = catalog.data?.actors.find((item) => item.id === role)
  useEffect(() => {
    if (!publicDemo) return
    let active = true
    setSessionError('')
    void openServiceCenterWorkspace().then(() => {
      if (active) setReady(true)
    }).catch((error: unknown) => {
      if (active) setSessionError(error instanceof Error ? error.message : '시연 세션을 준비하지 못했습니다.')
    })
    return () => { active = false }
  }, [publicDemo, revision])

  return <main className="sc-home">
    <header className="sc-header">
      <div className="sc-header-inner">
        <div className="brand"><span className="brand-icon"><Wrench size={20} aria-hidden="true" /></span>
          <span>수리센터 <span className="brand-name-accent">시연</span></span>
        </div>
        <span className="sc-muted">{publicDemo ? '온라인' : '로컬'} 시연 · 가상 모델과 모의 결제</span>
      </div>
    </header>
    <div className="sc-content">
      <section className="sc-roles" aria-label="시연 역할 선택">
        <strong>시연 역할</strong>
        {catalog.data?.actors.map((item) => <button key={item.id} type="button" aria-pressed={role === item.id}
          className={'button small ' + (role === item.id ? 'primary' : 'secondary')}
          onClick={() => { setRole(item.id); sessionStorage.setItem(storageKey, item.id) }}>
          {item.role === 'technician' && <HardHat size={15} aria-hidden="true" />}{item.name}
        </button>)}
      </section>
      {!ready && !sessionError && <Loading text="이 브라우저의 시연을 준비하는 중입니다." />}
      {sessionError && <Failure text={sessionError} retry={() => setRevision((value) => value + 1)} />}
      {catalog.pending && <Loading text="수리센터 시연을 불러오는 중입니다." />}
      {catalog.error && <Failure text={catalog.error} retry={() => setRevision((value) => value + 1)} />}
      {catalog.data && profile && <Workspace key={profile.id} catalog={catalog.data} profile={profile} />}
      <footer className="sc-footer">수업용 서비스 운영 시연 · 견적 금액, 모델, 방문 구역과 부품 선반은 가상 정보입니다.</footer>
    </div>
  </main>
}
