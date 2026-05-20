// Synth Report shared: top header strip — date controls (row 1) + platform tabs (row 2)
import type React from 'react';
import { Building2, Calendar, Download, RefreshCw } from 'lucide-react';

export interface DatePreset {
  label: string;
  start: string;
  end: string;
}

export interface SynthPlatformTab {
  key: string;
  label: string;
  icon?: React.ReactNode;
}

export interface SynthHeaderProps {
  presets: DatePreset[];
  startDate: string;
  endDate: string;
  onPresetClick: (start: string, end: string) => void;
  onStartDateChange: (iso: string) => void;
  onEndDateChange: (iso: string) => void;
  onDownloadPdf?: () => void;
  pdfDisabled?: boolean;
  pdfLoading?: boolean;
  tabs: SynthPlatformTab[];
  activeTab: string;
  onTabChange: (key: string) => void;
  /**
   * Currently-scoped facility name. `null` renders the org-aggregate label
   * ("All Facilities"). Phase 3.6 — populated from `useCurrentFacility`.
   */
  facilityName?: string | null;
}

function isPresetActive(preset: DatePreset, start: string, end: string): boolean {
  return preset.start === start && preset.end === end;
}

export function SynthHeader(props: SynthHeaderProps): React.JSX.Element {
  const {
    presets,
    startDate,
    endDate,
    onPresetClick,
    onStartDateChange,
    onEndDateChange,
    onDownloadPdf,
    pdfDisabled,
    pdfLoading,
    tabs,
    activeTab,
    onTabChange,
    facilityName,
  } = props;

  const pdfBtnDisabled = Boolean(pdfDisabled || pdfLoading);
  const facilityLabel = facilityName ?? 'All Facilities';

  return (
    <div className="syn-strip">
      <div
        className="syn-strip-row syn-facility-row"
        data-testid="syn-facility-row"
      >
        <span
          className="syn-facility-pill"
          aria-label="Current facility scope"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 6,
            padding: '4px 10px',
            borderRadius: 999,
            background: 'var(--accent-soft, rgba(99,102,241,0.12))',
            color: 'var(--accent, #6366f1)',
            fontSize: 12,
            fontWeight: 600,
            letterSpacing: '0.03em',
          }}
        >
          <Building2 size={14} aria-hidden="true" />
          <span className="syn-facility-pill-label">{facilityLabel}</span>
        </span>
      </div>
      <div className="syn-strip-row">
        <div className="syn-date-presets" role="group" aria-label="Date preset">
          {presets.map((p) => {
            const on = isPresetActive(p, startDate, endDate);
            return (
              <button
                key={p.label}
                type="button"
                className={`syn-date-preset ${on ? 'on' : ''}`}
                onClick={() => onPresetClick(p.start, p.end)}
              >
                {p.label}
              </button>
            );
          })}
        </div>
        <span className="syn-strip-row-spacer" />
        <span className="syn-date-field">
          <Calendar />
          <input
            type="date"
            value={startDate}
            onChange={(e) => onStartDateChange(e.target.value)}
            aria-label="Start date"
          />
        </span>
        <span className="syn-date-sep">→</span>
        <span className="syn-date-field">
          <Calendar />
          <input
            type="date"
            value={endDate}
            onChange={(e) => onEndDateChange(e.target.value)}
            aria-label="End date"
          />
        </span>
        {onDownloadPdf && (
          <button
            type="button"
            className="syn-pdf-btn"
            onClick={onDownloadPdf}
            disabled={pdfBtnDisabled}
          >
            {pdfLoading ? <RefreshCw className="syn-spin" /> : <Download />}
            PDF
          </button>
        )}
      </div>
      <div className="syn-strip-row">
        <div className="syn-platform-tabs" role="tablist">
          {tabs.map((t) => {
            const on = activeTab === t.key;
            return (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={on}
                className={`syn-platform-tab ${on ? 'on' : ''}`}
                onClick={() => onTabChange(t.key)}
              >
                {t.icon}
                {t.label}
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
