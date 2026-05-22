import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'
import { ChevronDown } from 'lucide-react'

// Stable identities matter here: the previous implementation defined Inp/Txt/Chk/PSec
// inside an IIFE in the parent JSX, so every keystroke -> parent re-render -> new
// function references -> React remounted each input and PSec, dropping focus and
// collapsing expanded sections. Module-scope helpers fix that.

type FormState = Record<string, any>
type SetForm = React.Dispatch<React.SetStateAction<FormState>>

interface CtxValue {
  form: FormState
  setField: (key: string, value: any) => void
}

const PreScreenCtx = createContext<CtxValue | null>(null)

function useFormCtx(): CtxValue {
  const ctx = useContext(PreScreenCtx)
  if (!ctx) throw new Error('PreScreen helpers must be used inside <PreScreenForm>')
  return ctx
}

const IC =
  'mt-1 w-full px-2 py-1.5 rounded-lg bg-(--surface) border border-(--hairline) text-(--ink) text-xs focus:outline-none focus:border-violet-500/40'
const LC = 'text-[10px] uppercase tracking-wider text-(--ink-mute)'

function Inp({ label, k, type = 'text' }: { label: string; k: string; type?: string }) {
  const { form, setField } = useFormCtx()
  return (
    <div>
      <label className={LC}>{label}</label>
      <input
        type={type}
        value={form[k] ?? ''}
        onChange={(e) =>
          setField(
            k,
            type === 'number' ? (e.target.value ? Number(e.target.value) : '') : e.target.value
          )
        }
        className={IC}
      />
    </div>
  )
}

function Txt({ label, k }: { label: string; k: string }) {
  const { form, setField } = useFormCtx()
  return (
    <div>
      <label className={LC}>{label}</label>
      <textarea
        rows={2}
        value={form[k] ?? ''}
        onChange={(e) => setField(k, e.target.value)}
        className={IC + ' resize-none'}
      />
    </div>
  )
}

function Chk({ label, k }: { label: string; k: string }) {
  const { form, setField } = useFormCtx()
  return (
    <label className="flex items-center gap-2 text-xs text-(--ink-soft) cursor-pointer">
      <input
        type="checkbox"
        checked={!!form[k]}
        onChange={(e) => setField(k, e.target.checked)}
        className="rounded border-(--hairline-2) bg-(--surface-2) text-(--accent-2)"
      />
      {label}
    </label>
  )
}

function CGrid({ jk, items }: { jk: string; items: { key: string; label: string }[] }) {
  const { form, setField } = useFormCtx()
  const obj = (form[jk] || {}) as Record<string, boolean>
  return (
    <div className="grid grid-cols-2 md:grid-cols-3 gap-2">
      {items.map((it) => (
        <label
          key={it.key}
          className="flex items-center gap-2 text-xs text-(--ink-soft) cursor-pointer"
        >
          <input
            type="checkbox"
            checked={!!obj[it.key]}
            onChange={(e) => setField(jk, { ...obj, [it.key]: e.target.checked })}
            className="rounded border-(--hairline-2) bg-(--surface-2) text-(--accent-2)"
          />
          {it.label}
        </label>
      ))}
    </div>
  )
}

function PSec({
  title,
  children,
  open = false,
}: {
  title: string
  children: ReactNode
  open?: boolean
}) {
  const [isOpen, setIsOpen] = useState(open)
  return (
    <div className="border border-(--hairline) rounded-lg overflow-hidden">
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className="w-full flex items-center justify-between px-3 py-2 bg-(--surface-2) text-xs font-semibold text-(--ink-soft) hover:text-(--ink) transition-colors"
      >
        {title}
        <ChevronDown
          className={`w-3.5 h-3.5 transition-transform ${isOpen ? 'rotate-180' : ''}`}
        />
      </button>
      {isOpen && <div className="p-3 space-y-3">{children}</div>}
    </div>
  )
}

function RiskLevelSelect() {
  const { form, setField } = useFormCtx()
  return (
    <div>
      <label className={LC}>Suicide Risk Level</label>
      <select
        value={form.suicide_risk_level ?? ''}
        onChange={(e) => setField('suicide_risk_level', e.target.value)}
        className={IC}
      >
        <option value="">— Select —</option>
        <option value="none">None</option>
        <option value="low">Low</option>
        <option value="moderate">Moderate</option>
        <option value="high">High</option>
      </select>
    </div>
  )
}

const WITHDRAWAL_ITEMS = [
  { key: 'agitation', label: 'Agitation' },
  { key: 'hypersensitivity', label: 'Hypersensitivity' },
  { key: 'anxiety', label: 'Anxiety' },
  { key: 'insomnia', label: 'Insomnia' },
  { key: 'chills', label: 'Chills' },
  { key: 'nausea', label: 'Nausea' },
  { key: 'depression', label: 'Depression' },
  { key: 'shakes_tremors', label: 'Shakes/Tremors' },
  { key: 'diarrhea', label: 'Diarrhea' },
  { key: 'sweats', label: 'Sweats' },
  { key: 'high_blood_pressure', label: 'High BP' },
  { key: 'vomiting', label: 'Vomiting' },
]

const MH_ITEMS = [
  { key: 'anxiety', label: 'Anxiety' },
  { key: 'schizophrenia', label: 'Schizophrenia' },
  { key: 'depression', label: 'Depression' },
  { key: 'schizoaffective', label: 'Schizoaffective' },
  { key: 'bipolar', label: 'Bi-polar' },
  { key: 'ocd', label: 'OCD' },
  { key: 'ptsd', label: 'PTSD' },
  { key: 'add', label: 'ADD' },
  { key: 'adhd', label: 'ADHD' },
  { key: 'learning_disability', label: 'Learning Disability' },
]

const PHYSICAL_ITEMS = [
  { key: 'high_blood_pressure', label: 'High BP' },
  { key: 'heart_chest_pain', label: 'Heart/Chest Pain' },
  { key: 'asthma_copd', label: 'Asthma/COPD' },
  { key: 'heart_disease', label: 'Heart Disease' },
  { key: 'seizures', label: 'Seizures' },
  { key: 'hiv_aids', label: 'HIV/AIDS' },
  { key: 'liver_disease', label: 'Liver Disease' },
  { key: 'tuberculosis', label: 'Tuberculosis' },
  { key: 'chronic_pain', label: 'Chronic Pain' },
  { key: 'ulcers_gi', label: 'Ulcers/GI' },
  { key: 'hepatitis_c', label: 'Hepatitis C' },
  { key: 'bloody_cough', label: 'Bloody Cough' },
  { key: 'obesity', label: 'Obesity' },
]

export interface PreScreenFormProps {
  form: FormState
  onChange: SetForm
}

export function PreScreenForm({ form, onChange }: PreScreenFormProps) {
  const setField = useCallback(
    (key: string, value: any) => {
      onChange((prev) => ({ ...prev, [key]: value }))
    },
    [onChange]
  )
  const ctxValue = useMemo<CtxValue>(() => ({ form, setField }), [form, setField])

  return (
    <PreScreenCtx.Provider value={ctxValue}>
      <PSec title="1. Identity / Header" open>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <Inp label="Pre Screen Name" k="pre_screen_name" />
          <Inp label="First Name Last Initial" k="first_name_last_initial" />
          <Inp label="Age" k="age" type="number" />
          <Inp label="BMI" k="bmi" type="number" />
          <Inp label="Insurance Provider" k="ps_insurance_provider" />
          <Inp label="Created Date" k="created_date_custom" type="date" />
        </div>
      </PSec>
      <PSec title="2. Consequences">
        <Txt label="Consequences / Contributing Factors" k="consequences_contributing_factors" />
      </PSec>
      <PSec title="3. Alcohol Use">
        <Chk label="Alcohol Use" k="alcohol_use" />
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-2">
          <Inp label="Last Use" k="alcohol_last_use" />
          <Inp label="Amount" k="alcohol_amount" />
          <Inp label="Frequency" k="alcohol_frequency" />
          <Inp label="Length of Use" k="alcohol_length_of_use" />
        </div>
      </PSec>
      <PSec title="4. Substances">
        {[1, 2, 3].map((n) => (
          <div key={n} className="space-y-2">
            <p className="text-[10px] font-semibold text-(--ink-soft) uppercase">Substance {n}</p>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <Inp label="Substance" k={`substance_${n}_name`} />
              <Inp label="DOLU" k={`substance_${n}_dolu`} />
              <Inp label="Amount" k={`substance_${n}_amount`} />
              <Inp label="Frequency" k={`substance_${n}_frequency`} />
              <Inp label="Length of Use" k={`substance_${n}_length_of_use`} />
            </div>
          </div>
        ))}
        <Txt label="Other Substances" k="other_substances" />
      </PSec>
      <PSec title="5. Overdose / Withdrawal">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <Txt label="Ever Overdosed?" k="ever_overdosed" />
          <Txt label="Seizures/Blackouts/DTs?" k="seizures_blackouts_dts" />
          <Txt label="Current/Past Withdrawal?" k="current_past_withdrawal" />
          <Txt label="Other Addictions?" k="other_addictions" />
        </div>
        <p className="text-[10px] font-semibold text-(--ink-soft) uppercase mt-2">
          Withdrawal Symptoms
        </p>
        <CGrid jk="withdrawal_symptoms_checklist" items={WITHDRAWAL_ITEMS} />
      </PSec>
      <PSec title="6. Treatment History">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <Txt label="Been to Treatment?" k="been_to_treatment" />
          <Inp label="How Many Times?" k="treatment_times" type="number" />
          <Txt label="Last 3 Centers" k="last_3_treatment_centers" />
          <Txt label="LOC & Length of Stay" k="loc_length_of_stay" />
          <Txt label="12-Step?" k="twelve_step_involvement" />
          <Inp label="Longest Sobriety" k="longest_sobriety" />
        </div>
      </PSec>
      <PSec title="7. Mental Health">
        <Txt label="MH History (notes)" k="mental_health_history" />
        <CGrid jk="mh_conditions_checklist" items={MH_ITEMS} />
      </PSec>
      <PSec title="8. Risk Assessment" open>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <Txt label="Suicide Risk Assessment" k="suicide_risk_assessment" />
          <RiskLevelSelect />
          <Txt label="Helplessness?" k="helplessness_hopelessness" />
          <Txt label="Abuse History?" k="abuse_history" />
          <Txt label="Paranoia/Hallucinations?" k="paranoia_hallucinations" />
          <Txt label="Traumatic Events?" k="traumatic_events" />
          <Txt label="Self-Harm?" k="self_harm_history" />
          <Txt label="Eating Disorder?" k="eating_disorder" />
          <Txt label="Sex Offender?" k="sex_offender_registry" />
          <Txt label="Fire History?" k="fire_history" />
        </div>
      </PSec>
      <PSec title="9. ADLs / Social">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <Txt label="ADL Impact?" k="adl_impact" />
          <Txt label="Marital Problems?" k="marital_problems" />
          <Txt label="Employed?" k="currently_employed" />
          <Txt label="Occupation Jeopardy?" k="occupation_jeopardy" />
          <Txt label="FMLA?" k="short_term_disability_fmla" />
          <Txt label="Living Situation?" k="living_situation" />
          <Txt label="Children?" k="children" />
          <Txt label="Family Support?" k="family_support" />
          <Txt label="Family Addiction/MH?" k="family_addiction_mh_history" />
        </div>
      </PSec>
      <PSec title="10. Legal">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <Txt label="Legal History" k="legal_history" />
          <Txt label="Pending Court Cases?" k="pending_court_cases" />
        </div>
      </PSec>
      <PSec title="11. Pregnancy / Hospitalization">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <Txt label="Pregnant?" k="is_pregnant" />
          <Txt label="Recent Hospitalizations?" k="recent_hospitalizations" />
          <Txt label="Nicotine Use?" k="nicotine_use" />
          <Txt label="When/Why Hospitalized?" k="when_why_hospitalized" />
        </div>
      </PSec>
      <PSec title="12. Physical / Medical">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <Inp label="Height" k="pt_height" />
          <Inp label="Weight" k="pt_weight" />
        </div>
        <p className="text-[10px] font-semibold text-(--ink-soft) uppercase mt-2">Conditions</p>
        <CGrid jk="physical_conditions_checklist" items={PHYSICAL_ITEMS} />
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-2">
          <Txt label="Other Details" k="physical_other_details" />
          <Txt label="Rx Medications" k="prescription_medications_detail" />
          <Txt label="Allergies" k="known_allergies" />
          <Txt label="Prescribed Med History" k="prescribed_medication_history" />
          <Txt label="Dietary Restrictions?" k="dietary_restrictions" />
          <Txt label="Willing to Change Meds?" k="willing_to_change_medications" />
        </div>
      </PSec>
      <PSec title="13. Completion / Approval">
        <Chk label="Pre Screen Complete" k="pre_screen_complete" />
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-2">
          <Inp label="Program" k="ps_program" />
          <Inp label="Approval Status" k="ps_approval_status" />
          <Txt label="Clinical Info Needed" k="clinical_info_needed" />
          <Inp label="PA Reviewed By" k="pa_reviewed_by_name" />
          <Txt label="Medical Info Needed" k="medical_info_needed" />
        </div>
      </PSec>
    </PreScreenCtx.Provider>
  )
}
