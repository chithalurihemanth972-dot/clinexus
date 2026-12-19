import type { Role } from './api'

export type Route = 'home' | 'patients' | 'accuracy' | 'audit'
export const ALL_TABS = ['Timeline', 'Conditions & medicines', 'Test results', 'Documents', 'Messages'] as const
export type Tab = (typeof ALL_TABS)[number]

export interface RolePage {
  label: string
  title: string            // app bar title for the patients page
  blurb: string            // one line under the patient name
  nav: Route[]             // what this role can open from the left rail
  tabs: Tab[]              // first tab is the one shown on arrival
  summary: boolean; ask: boolean; alerts: boolean
}

/* Each role gets its own page layout. This is layout only: what a role may see is decided on the server. */
export const ROLE_PAGES: Record<Role, RolePage> = {
  doctor: {
    label: 'Doctor', title: 'Patient records', blurb: 'Full history, safety alerts and the page behind every line.',
    nav: ['patients', 'accuracy', 'audit'], tabs: ['Timeline', 'Conditions & medicines', 'Test results', 'Documents', 'Messages'],
    summary: true, ask: true, alerts: true,
  },
  nurse: {
    label: 'Nurse', title: 'Ward view', blurb: 'Medicines, allergies and recent tests first.',
    nav: ['patients', 'accuracy'], tabs: ['Conditions & medicines', 'Test results', 'Timeline', 'Documents', 'Messages'],
    summary: true, ask: true, alerts: true,
  },
  patient: {
    label: 'Patient', title: 'My health record', blurb: 'Your own records in plain language.',
    nav: ['patients'], tabs: ['Timeline', 'Conditions & medicines', 'Test results', 'Documents'],
    summary: true, ask: true, alerts: false,
  },
  reception: {
    label: 'Reception', title: 'Front desk', blurb: 'Visits and documents. Sensitive records are removed.',
    nav: ['patients'], tabs: ['Documents', 'Timeline'], summary: false, ask: false, alerts: false,
  },
  billing: {
    label: 'Billing', title: 'Billing desk', blurb: 'Hospitals, dates and document types only.',
    nav: ['patients'], tabs: ['Documents'], summary: false, ask: false, alerts: false,
  },
}
export const ROLE_ORDER: Role[] = ['doctor', 'nurse', 'patient', 'reception', 'billing']
