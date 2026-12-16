import type { ReactNode } from 'react'
import { AlertCircle, ChevronDown, LoaderCircle, type LucideIcon } from 'lucide-react'

type Option = { id: string; label: string }

export function PageHeading({ title, description }: { title: string; description: string }) {
  return <div className="page-heading"><h1>{title}</h1><p>{description}</p></div>
}

export function Panel({ title, description, action, children, className = '' }: {
  title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string
}) {
  return (
    <section className={'panel ' + className}>
      <div className="panel-header">
        <div><h2>{title}</h2>{description && <p>{description}</p>}</div>
        {action}
      </div>
      {children}
    </section>
  )
}

export function Kpi({ icon: Icon, label, value, unit, tone = 'teal' }: {
  icon: LucideIcon; label: string; value: string; unit?: string; tone?: 'teal' | 'blue' | 'orange' | 'purple'
}) {
  return (
    <div className="kpi">
      <div className={'kpi-icon ' + tone}><Icon size={19} strokeWidth={1.8} aria-hidden="true" /></div>
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}{unit && <span className="kpi-unit">{unit}</span>}</div>
    </div>
  )
}

export function Loading({ text = '수리 데이터를 불러오는 중입니다.' }: { text?: string }) {
  return <div className="message" role="status"><LoaderCircle size={20} className="spinner" aria-hidden="true" />{text}</div>
}

export function Failure({ text, retry }: { text: string; retry: () => void }) {
  return (
    <div className="message error-message" role="alert">
      <AlertCircle size={20} aria-hidden="true" /><span>{text}</span>
      <button className="button small secondary" type="button" onClick={retry}>다시 시도</button>
    </div>
  )
}

export function SelectField({ label, value, options, prompt, onChange, required = false }: {
  label: string; value: string; options: Option[]; prompt: string; onChange: (value: string) => void; required?: boolean
}) {
  return (
    <label className="field">
      <span>{label}{required && <small>필수</small>}</span>
      <span className="select-wrap">
        <select value={value} required={required} onChange={(event) => onChange(event.target.value)}>
          <option value="">{prompt}</option>
          {options.map((option) => <option key={option.id} value={option.id}>{option.label}</option>)}
        </select>
        <ChevronDown size={16} aria-hidden="true" />
      </span>
    </label>
  )
}
