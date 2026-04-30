// Synth Report shared: top header strip — date controls (row 1) + platform tabs (row 2)
import type React from 'react';
import { Calendar, Download, RefreshCw } from 'lucide-react';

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
  } = props;

  const pdfBtnDisabled = Boolean(pdfDisabled || pdfLoading);

  return (
    <div className="syn-strip">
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
