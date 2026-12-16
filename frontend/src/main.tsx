import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { ServiceCenter } from './pages/ServiceCenter'
import './styles.css'

const publicDemo = import.meta.env.VITE_SERVICE_CENTER_PUBLIC === '1'

createRoot(document.getElementById('root')!).render(
  <StrictMode><ServiceCenter publicDemo={publicDemo} /></StrictMode>,
)
