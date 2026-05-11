"""
VOB PDF Export Service for B.E.N.

Generates professional PDF Verification of Benefits reports.
"""

import io
from datetime import datetime
from typing import Optional, Any
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, PageBreak, Image
)
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from loguru import logger


class VOBPDFService:
    """Generate professional VOB PDF reports."""

    def __init__(self):
        self.styles = getSampleStyleSheet()
        self._setup_custom_styles()

    def _setup_custom_styles(self):
        """Create custom paragraph styles."""
        # Title style
        self.styles.add(ParagraphStyle(
            name='VOBTitle',
            parent=self.styles['Heading1'],
            fontSize=18,
            textColor=colors.HexColor('#1e3a5f'),
            spaceAfter=12,
            alignment=TA_CENTER,
        ))

        # Section header
        self.styles.add(ParagraphStyle(
            name='SectionHeader',
            parent=self.styles['Heading2'],
            fontSize=12,
            textColor=colors.white,
            backColor=colors.HexColor('#1e3a5f'),
            spaceBefore=12,
            spaceAfter=6,
            leftIndent=6,
            rightIndent=6,
        ))

        # Subsection header
        self.styles.add(ParagraphStyle(
            name='SubsectionHeader',
            parent=self.styles['Heading3'],
            fontSize=10,
            textColor=colors.HexColor('#1e3a5f'),
            spaceBefore=8,
            spaceAfter=4,
            fontName='Helvetica-Bold',
        ))

        # Field label
        self.styles.add(ParagraphStyle(
            name='FieldLabel',
            parent=self.styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#666666'),
        ))

        # Field value
        self.styles.add(ParagraphStyle(
            name='FieldValue',
            parent=self.styles['Normal'],
            fontSize=10,
            textColor=colors.black,
            fontName='Helvetica-Bold',
        ))

        # Warning text
        self.styles.add(ParagraphStyle(
            name='Warning',
            parent=self.styles['Normal'],
            fontSize=9,
            textColor=colors.HexColor('#cc0000'),
            fontName='Helvetica-Bold',
        ))

        # Success text
        self.styles.add(ParagraphStyle(
            name='Success',
            parent=self.styles['Normal'],
            fontSize=10,
            textColor=colors.HexColor('#008000'),
            fontName='Helvetica-Bold',
        ))

        # Footer style
        self.styles.add(ParagraphStyle(
            name='Footer',
            parent=self.styles['Normal'],
            fontSize=8,
            textColor=colors.HexColor('#999999'),
            alignment=TA_CENTER,
        ))

    def _format_currency(self, value: Optional[float]) -> str:
        """Format a value as currency."""
        if value is None:
            return "N/A"
        return f"${value:,.2f}"

    def _format_percent(self, value: Optional[int]) -> str:
        """Format a value as percentage."""
        if value is None:
            return "N/A"
        return f"{value}%"

    def _format_days(self, value: Optional[int], unlimited_text: str = "Unlimited") -> str:
        """Format days value."""
        if value is None:
            return unlimited_text
        return str(value)

    def _format_date(self, value: Optional[Any]) -> str:
        """Format a date value."""
        if value is None:
            return "N/A"
        if isinstance(value, str):
            return value
        return value.strftime("%m/%d/%Y")

    def _create_info_table(self, data: list, col_widths: list = None) -> Table:
        """Create a formatted info table."""
        if col_widths is None:
            col_widths = [2 * inch, 2.5 * inch]

        table = Table(data, colWidths=col_widths)
        table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica'),
            ('FONTNAME', (1, 0), (1, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#666666')),
            ('TEXTCOLOR', (1, 0), (1, -1), colors.black),
            ('ALIGN', (0, 0), (0, -1), 'RIGHT'),
            ('ALIGN', (1, 0), (1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
        ]))
        return table

    def _create_benefits_table(self, headers: list, data: list) -> Table:
        """Create a formatted benefits comparison table."""
        all_data = [headers] + data
        col_widths = [2.5 * inch, 1.5 * inch, 1.5 * inch]

        table = Table(all_data, colWidths=col_widths)
        table.setStyle(TableStyle([
            # Header row
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1e3a5f')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 9),
            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
            # Data rows
            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 1), (-1, -1), 9),
            ('ALIGN', (1, 1), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            # Borders
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cccccc')),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            # Alternating row colors
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8f9fa')]),
        ]))
        return table

    def generate_vob_pdf(
        self,
        check: Any,
        patient: Any,
        policy: Any,
        facility_name: str = "B.E.N. Benefits Verification",
    ) -> bytes:
        """
        Generate a professional VOB PDF report.

        Args:
            check: BenEligibilityCheck model instance
            patient: BenPatient model instance
            policy: BenInsurancePolicy model instance
            facility_name: Facility name for header

        Returns:
            PDF file as bytes
        """
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            rightMargin=0.5 * inch,
            leftMargin=0.5 * inch,
            topMargin=0.5 * inch,
            bottomMargin=0.5 * inch,
        )

        story = []

        # =====================================================================
        # HEADER
        # =====================================================================
        story.append(Paragraph("VERIFICATION OF BENEFITS", self.styles['VOBTitle']))
        story.append(Paragraph(facility_name, self.styles['Normal']))
        story.append(Paragraph(
            f"Generated: {datetime.now().strftime('%m/%d/%Y %I:%M %p')}",
            self.styles['Footer']
        ))
        story.append(Spacer(1, 12))

        # Coverage status banner. Mirrors the four end-states the UI surfaces:
        #   ACTIVE         — matched plan is active
        #   INACTIVE       — matched plan is terminated
        #   NEEDS FOLLOW-UP — Mixed/Unknown matcher verdict
        #   PAYER REJECTED — AAA error (e.g. subscriber not found)
        coverage_status = (getattr(check, 'coverage_status', '') or '').lower()
        if coverage_status == 'payer rejected':
            story.append(Paragraph("✗ PAYER REJECTED THE LOOKUP — VERIFY ENTERED DETAILS", self.styles['Warning']))
        elif coverage_status.startswith('mixed') or coverage_status == 'unknown':
            story.append(Paragraph("⚠ COVERAGE NEEDS FOLLOW-UP — VERIFY MANUALLY WITH PAYER", self.styles['Warning']))
        elif check.is_active:
            story.append(Paragraph("✓ COVERAGE ACTIVE", self.styles['Success']))
        else:
            story.append(Paragraph("✗ COVERAGE INACTIVE", self.styles['Warning']))

        story.append(Spacer(1, 12))
        story.append(HRFlowable(width="100%", thickness=2, color=colors.HexColor('#1e3a5f')))
        story.append(Spacer(1, 12))

        # =====================================================================
        # PATIENT & INSURANCE INFO (Side by side)
        # =====================================================================
        patient_data = [
            ["Patient Name:", f"{patient.last_name}, {patient.first_name}"],
            ["Date of Birth:", self._format_date(patient.date_of_birth)],
            ["Gender:", patient.gender or "N/A"],
            ["Phone:", patient.phone or "N/A"],
        ]

        insurance_data = [
            ["Payer:", policy.payer_name],
            ["Member ID:", policy.member_id],
            ["Group #:", policy.group_number or "N/A"],
            ["Plan Name:", check.plan_name or "N/A"],
            ["Plan Type:", check.plan_type or "N/A"],
        ]

        # Create side-by-side tables
        combined_data = [[
            self._create_info_table(patient_data),
            self._create_info_table(insurance_data),
        ]]
        combined_table = Table(combined_data, colWidths=[3.7 * inch, 3.8 * inch])
        combined_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        story.append(combined_table)
        story.append(Spacer(1, 12))

        # Verification details
        story.append(Paragraph("VERIFICATION DETAILS", self.styles['SectionHeader']))
        verification_data = [
            ["Verification Date:", self._format_date(check.created_at)],
            ["Coverage Status:", check.coverage_status or "N/A"],
            ["Plan Begin Date:", self._format_date(check.plan_begin_date)],
            ["Plan End Date:", self._format_date(check.plan_end_date)],
            ["Reference ID:", check.stedi_eligibility_search_id or "N/A"],
        ]
        story.append(self._create_info_table(verification_data, [2 * inch, 5 * inch]))
        story.append(Spacer(1, 12))

        # =====================================================================
        # DEDUCTIBLES & OUT-OF-POCKET
        # =====================================================================
        story.append(Paragraph("DEDUCTIBLES & OUT-OF-POCKET", self.styles['SectionHeader']))

        deductible_data = [
            ["Individual Deductible",
             self._format_currency(check.ind_deductible_remaining),
             self._format_currency(check.ind_deductible_oon_remaining)],
            ["Family Deductible",
             self._format_currency(check.fam_deductible_remaining),
             self._format_currency(check.fam_deductible_oon_remaining)],
            ["Individual OOP Max",
             self._format_currency(check.ind_oop_remaining),
             self._format_currency(check.ind_oop_oon_remaining)],
            ["Family OOP Max",
             self._format_currency(check.fam_oop_remaining),
             self._format_currency(check.fam_oop_oon_remaining)],
        ]
        story.append(self._create_benefits_table(
            ["Benefit", "In-Network (Remaining)", "Out-of-Network (Remaining)"],
            deductible_data
        ))
        story.append(Spacer(1, 12))

        # =====================================================================
        # MENTAL HEALTH BENEFITS
        # =====================================================================
        story.append(Paragraph("MENTAL HEALTH BENEFITS", self.styles['SectionHeader']))

        mh_data = [
            ["Copay",
             self._format_currency(check.mh_copay),
             self._format_currency(check.mh_copay_oon)],
            ["Coinsurance",
             self._format_percent(check.mh_coinsurance_percent),
             self._format_percent(check.mh_coinsurance_oon_percent)],
            ["Inpatient Days (Remaining)",
             self._format_days(check.mh_inpatient_days_remaining),
             self._format_days(check.mh_inpatient_days_oon_remaining)],
            ["Outpatient Visits (Remaining)",
             self._format_days(check.mh_outpatient_visits_remaining),
             self._format_days(check.mh_outpatient_visits_oon_remaining)],
        ]
        story.append(self._create_benefits_table(
            ["Benefit", "In-Network", "Out-of-Network"],
            mh_data
        ))

        # MH Carve-out info if present
        if check.mh_carveout_name:
            story.append(Spacer(1, 6))
            story.append(Paragraph(
                f"⚠ Mental Health Carve-Out: {check.mh_carveout_name} - {check.mh_carveout_phone or 'N/A'}",
                self.styles['Warning']
            ))

        story.append(Spacer(1, 12))

        # =====================================================================
        # SUBSTANCE ABUSE BENEFITS
        # =====================================================================
        story.append(Paragraph("SUBSTANCE ABUSE BENEFITS", self.styles['SectionHeader']))

        sa_data = [
            ["Copay",
             self._format_currency(check.sa_copay),
             self._format_currency(check.sa_copay_oon)],
            ["Coinsurance",
             self._format_percent(check.sa_coinsurance_percent),
             self._format_percent(check.sa_coinsurance_oon_percent)],
            ["Inpatient Days (Remaining)",
             self._format_days(check.sa_inpatient_days_remaining),
             self._format_days(check.sa_inpatient_days_oon_remaining)],
            ["Detox Days (Remaining)",
             self._format_days(check.sa_detox_days_remaining),
             self._format_days(check.sa_detox_days_oon_remaining)],
        ]
        story.append(self._create_benefits_table(
            ["Benefit", "In-Network", "Out-of-Network"],
            sa_data
        ))

        # SA Carve-out info if present
        if check.sa_carveout_name:
            story.append(Spacer(1, 6))
            story.append(Paragraph(
                f"⚠ Substance Abuse Carve-Out: {check.sa_carveout_name} - {check.sa_carveout_phone or 'N/A'}",
                self.styles['Warning']
            ))

        story.append(Spacer(1, 12))

        # =====================================================================
        # RESIDENTIAL / PHP / IOP
        # =====================================================================
        story.append(Paragraph("RESIDENTIAL / PHP / IOP BENEFITS", self.styles['SectionHeader']))

        residential_data = [
            ["Residential Days (Remaining)", self._format_days(check.residential_days_remaining), ""],
            ["Residential Copay", self._format_currency(check.residential_copay), ""],
            ["Residential Coinsurance", self._format_percent(check.residential_coinsurance), ""],
            ["PHP Days (Remaining)", self._format_days(check.php_days_remaining), ""],
            ["PHP Copay", self._format_currency(check.php_copay), ""],
            ["IOP Days (Remaining)", self._format_days(check.iop_days_remaining), ""],
            ["IOP Copay", self._format_currency(check.iop_copay), ""],
        ]
        story.append(self._create_benefits_table(
            ["Benefit", "Value", "Notes"],
            residential_data
        ))
        story.append(Spacer(1, 12))

        # =====================================================================
        # AUTHORIZATION REQUIREMENTS
        # =====================================================================
        story.append(Paragraph("AUTHORIZATION REQUIREMENTS", self.styles['SectionHeader']))

        auth_info = []
        if check.prior_auth_required is not None:
            auth_status = "YES - Required" if check.prior_auth_required else "No"
            auth_info.append(["Prior Authorization:", auth_status])
            if check.prior_auth_phone:
                auth_info.append(["Prior Auth Phone:", check.prior_auth_phone])

        if check.referral_required is not None:
            ref_status = "YES - Required" if check.referral_required else "No"
            auth_info.append(["Referral Required:", ref_status])

        if not auth_info:
            auth_info.append(["Authorization Info:", "Not specified in response"])

        story.append(self._create_info_table(auth_info, [2.5 * inch, 4 * inch]))
        story.append(Spacer(1, 12))

        # =====================================================================
        # PAYER CONTACT INFO
        # =====================================================================
        if check.payer_contact_info:
            story.append(Paragraph("PAYER CONTACT INFORMATION", self.styles['SectionHeader']))
            contact = check.payer_contact_info
            contact_data = []
            if contact.get('phone'):
                contact_data.append(["Phone:", contact['phone']])
            if contact.get('fax'):
                contact_data.append(["Fax:", contact['fax']])
            if contact.get('url'):
                contact_data.append(["Website:", contact['url']])
            if contact_data:
                story.append(self._create_info_table(contact_data, [2 * inch, 5 * inch]))
            story.append(Spacer(1, 12))

        # =====================================================================
        # NOTES
        # =====================================================================
        if check.payer_notes:
            story.append(Paragraph("PAYER NOTES", self.styles['SectionHeader']))
            story.append(Paragraph(check.payer_notes, self.styles['Normal']))
            story.append(Spacer(1, 12))

        # =====================================================================
        # FOOTER / DISCLAIMER
        # =====================================================================
        story.append(Spacer(1, 24))
        story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor('#cccccc')))
        story.append(Spacer(1, 6))
        story.append(Paragraph(
            "DISCLAIMER: This verification is for estimation purposes only and does not guarantee payment. "
            "Benefits are subject to the terms of the patient's insurance policy. Always verify benefits "
            "directly with the insurance company before treatment.",
            self.styles['Footer']
        ))
        story.append(Paragraph(
            f"Reference ID: {check.id} | Generated by B.E.N. (Benefits Eligibility Navigator)",
            self.styles['Footer']
        ))

        # Build PDF
        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()


    def generate_crm_vob_pdf(
        self,
        vob: Any,
        lead: Any,
        ben_row: Optional[dict] = None,
        pulled_by_name: Optional[str] = None,
        approved_by_name: Optional[str] = None,
        logo_url: Optional[str] = None,
    ) -> bytes:
        """
        Generate a VOB summary PDF from CRM data (VOB record + lead + optional B.E.N.).

        Args:
            vob: CRMVOBRecord model instance
            lead: CRMEnhancement model instance (for patient/insurance context)
            ben_row: Optional dict of B.E.N. eligibility check fields (from raw SQL)
            pulled_by_name: Display name of the user who pulled the VOB
            approved_by_name: Display name of the approver (if approved/denied)

        Returns:
            PDF file as bytes
        """
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            rightMargin=0.5 * inch,
            leftMargin=0.5 * inch,
            topMargin=0.5 * inch,
            bottomMargin=0.5 * inch,
        )

        story = []

        # =====================================================================
        # HEADER
        # =====================================================================
        # Org logo (if configured in org settings branding.logo_url)
        if logo_url:
            try:
                import urllib.request
                logo_data = io.BytesIO(urllib.request.urlopen(logo_url, timeout=5).read())
                img = Image(logo_data, width=1.5 * inch, height=0.75 * inch)
                img.hAlign = 'CENTER'
                story.append(img)
                story.append(Spacer(1, 6))
            except Exception:
                pass  # Skip logo on fetch failure — don't break PDF generation

        story.append(Paragraph("VERIFICATION OF BENEFITS", self.styles['VOBTitle']))

        facility = vob.facility_name or (lead.facility_name if lead else None) or "CRM VOB Report"
        story.append(Paragraph(facility, ParagraphStyle(
            'FacilityCenter', parent=self.styles['Normal'], alignment=TA_CENTER,
            fontSize=11, textColor=colors.HexColor('#444444'),
        )))
        story.append(Paragraph(
            f"Generated: {datetime.now().strftime('%m/%d/%Y %I:%M %p')}",
            self.styles['Footer'],
        ))
        story.append(Spacer(1, 8))

        # Status banner
        status_label = (vob.status or "unknown").replace("_", " ").title()
        status_colors = {
            "sent": ("#1e40af", "#dbeafe"),
            "in_progress": ("#92400e", "#fef3c7"),
            "pending_approval": ("#c2410c", "#ffedd5"),
            "approved": ("#166534", "#dcfce7"),
            "approved_with_funds": ("#065f46", "#d1fae5"),
            "denied": ("#991b1b", "#fee2e2"),
            "expired": ("#6b7280", "#f3f4f6"),
        }
        fg, bg = status_colors.get(vob.status, ("#333333", "#f0f0f0"))
        status_style = ParagraphStyle(
            'StatusBanner', parent=self.styles['Normal'], alignment=TA_CENTER,
            fontSize=12, fontName='Helvetica-Bold', textColor=colors.HexColor(fg),
            backColor=colors.HexColor(bg), spaceBefore=4, spaceAfter=4,
            leftIndent=6, rightIndent=6,
        )
        story.append(Paragraph(f"STATUS: {status_label}", status_style))
        story.append(Spacer(1, 8))
        story.append(HRFlowable(width="100%", thickness=2, color=colors.HexColor('#1e3a5f')))
        story.append(Spacer(1, 12))

        # =====================================================================
        # PATIENT & INSURANCE (from lead)
        # =====================================================================
        if lead:
            story.append(Paragraph("PATIENT INFORMATION", self.styles['SectionHeader']))

            patient_name = lead.patient_name or lead.contact_name or "N/A"
            patient_data = [
                ["Patient Name:", str(patient_name)],
                ["Date of Birth:", self._format_date(lead.patient_dob)],
                ["Gender:", lead.patient_gender or "N/A"],
                ["Phone:", str(lead.contact_phone or "N/A")],
                ["Email:", str(lead.contact_email or "N/A")],
            ]
            story.append(self._create_info_table(patient_data, [2 * inch, 5 * inch]))
            story.append(Spacer(1, 10))

            # Primary insurance
            if lead.insurance_name or lead.insurance_picklist:
                story.append(Paragraph("PRIMARY INSURANCE", self.styles['SectionHeader']))
                ins_data = [
                    ["Payer:", lead.insurance_name or lead.insurance_picklist or "N/A"],
                    ["Member / Policy #:", lead.policy_number or "N/A"],
                    ["Group #:", lead.group_id or "N/A"],
                    ["Subscriber:", lead.primary_subscriber or "N/A"],
                    ["Subscriber DOB:", self._format_date(lead.subscriber_dob)],
                    ["Employer:", lead.subscriber_employer or "N/A"],
                ]
                story.append(self._create_info_table(ins_data, [2 * inch, 5 * inch]))
                story.append(Spacer(1, 10))

            # Secondary insurance
            if lead.sec_insurance_provider:
                story.append(Paragraph("SECONDARY INSURANCE", self.styles['SectionHeader']))
                sec_data = [
                    ["Payer:", lead.sec_insurance_provider],
                    ["Member ID:", lead.sec_member_id or "N/A"],
                    ["Group #:", lead.sec_group_number or "N/A"],
                ]
                story.append(self._create_info_table(sec_data, [2 * inch, 5 * inch]))
                story.append(Spacer(1, 10))

        # =====================================================================
        # B.E.N. ELIGIBILITY (if linked)
        # =====================================================================
        if ben_row:
            is_active = ben_row.get("is_active")
            if is_active is not None:
                if is_active:
                    story.append(Paragraph("✓ COVERAGE ACTIVE (Stedi/B.E.N.)", self.styles['Success']))
                else:
                    story.append(Paragraph("✗ COVERAGE INACTIVE (Stedi/B.E.N.)", self.styles['Warning']))
                story.append(Spacer(1, 6))

            payer_display = ben_row.get("payer_name_from_response") or ""
            plan_display = ben_row.get("plan_name") or ""
            plan_type = ben_row.get("plan_type") or ""
            if payer_display or plan_display:
                story.append(Paragraph(
                    f"{payer_display}{' • ' + plan_display if plan_display else ''}"
                    f"{' (' + plan_type + ')' if plan_type else ''}",
                    self.styles['Normal'],
                ))
                story.append(Spacer(1, 6))

            story.append(Paragraph("ELIGIBILITY — DEDUCTIBLES & OUT-OF-POCKET", self.styles['SectionHeader']))
            _bf = lambda v: self._format_currency(float(v)) if v is not None else "N/A"
            elig_data = [
                ["Individual Deductible (Remaining)", _bf(ben_row.get("ind_deductible_remaining")),
                 _bf(ben_row.get("ind_deductible_oon_remaining"))],
                ["Individual OOP (Remaining)", _bf(ben_row.get("ind_oop_remaining")),
                 _bf(ben_row.get("ind_oop_oon_remaining"))],
                ["Copay", _bf(ben_row.get("copay_amount")),
                 _bf(ben_row.get("copay_oon_amount"))],
                ["Coinsurance", self._format_percent(ben_row.get("coinsurance_percent")),
                 self._format_percent(ben_row.get("coinsurance_oon_percent"))],
            ]
            story.append(self._create_benefits_table(
                ["Benefit", "In-Network", "Out-of-Network"], elig_data,
            ))
            story.append(Spacer(1, 8))

            # Treatment days
            mh_days = ben_row.get("mh_inpatient_days_remaining")
            sa_days = ben_row.get("sa_detox_days_remaining")
            res_days = ben_row.get("residential_days_remaining")
            if mh_days is not None or sa_days is not None or res_days is not None:
                story.append(Paragraph("TREATMENT DAYS REMAINING", self.styles['SectionHeader']))
                days_data = []
                if mh_days is not None:
                    days_data.append(["MH Inpatient", str(mh_days), ""])
                if sa_days is not None:
                    days_data.append(["SA Detox", str(sa_days), ""])
                if res_days is not None:
                    days_data.append(["Residential", str(res_days), ""])
                story.append(self._create_benefits_table(["Benefit", "Days", ""], days_data))
                story.append(Spacer(1, 8))

            # Prior auth
            if ben_row.get("prior_auth_required") is not None:
                auth_text = "YES — Required" if ben_row["prior_auth_required"] else "Not Required"
                phone = ben_row.get("prior_auth_phone") or ""
                story.append(Paragraph(
                    f"Prior Authorization: {auth_text}" + (f"  |  Phone: {phone}" if phone else ""),
                    self.styles['Warning'] if ben_row["prior_auth_required"] else self.styles['Normal'],
                ))
                story.append(Spacer(1, 8))

            # Check date
            check_date = ben_row.get("response_received_at")
            if check_date:
                story.append(Paragraph(
                    f"Eligibility checked: {self._format_date(check_date)}",
                    self.styles['Footer'],
                ))
                story.append(Spacer(1, 8))

        # =====================================================================
        # BILLER REVIEW (from VOB record)
        # =====================================================================
        story.append(Paragraph("BILLER REVIEW", self.styles['SectionHeader']))

        def _vf(val):
            """Format VOB numeric field."""
            if val is None:
                return "N/A"
            return f"${float(val):,.2f}"

        biller_data = [
            ["Deductible:", _vf(vob.deductible)],
            ["Deductible Met:", _vf(vob.deductible_met)],
            ["OOP Max:", _vf(vob.out_of_pocket_max)],
            ["OOP Met:", _vf(vob.oop_met)],
            ["Coinsurance:", self._format_percent(vob.coinsurance_percent)],
            ["Copay:", _vf(vob.copay)],
            ["Min Amount Needed:", _vf(vob.minimum_amount_needed)],
            ["Plan Type:", vob.plan_type or "N/A"],
            ["Program:", vob.program or "N/A"],
            ["Priority:", (vob.file_priority or "N/A").title()],
        ]
        story.append(self._create_info_table(biller_data, [2 * inch, 5 * inch]))
        story.append(Spacer(1, 10))

        # =====================================================================
        # WORKFLOW & APPROVAL
        # =====================================================================
        story.append(Paragraph("WORKFLOW", self.styles['SectionHeader']))

        workflow_data = [
            ["Pulled By:", pulled_by_name or ("User #" + str(vob.pulled_by_user_id) if vob.pulled_by_user_id else "N/A")],
            ["Pulled At:", self._format_date(vob.pulled_at)],
            ["Status:", status_label],
        ]
        if vob.status in ("approved", "approved_with_funds"):
            workflow_data.append(["Approved By:", approved_by_name or ("User #" + str(vob.approved_by_user_id) if vob.approved_by_user_id else "N/A")])
            workflow_data.append(["Approved At:", self._format_date(vob.approved_at)])
        if vob.status == "denied":
            workflow_data.append(["Denial Reason:", vob.denial_reason or "N/A"])

        story.append(self._create_info_table(workflow_data, [2 * inch, 5 * inch]))
        story.append(Spacer(1, 10))

        # =====================================================================
        # NOTES
        # =====================================================================
        has_notes = vob.notes or vob.approval_notes or vob.pa_approval_notes
        if has_notes:
            story.append(Paragraph("NOTES", self.styles['SectionHeader']))
            if vob.notes:
                story.append(Paragraph(f"<b>Biller Notes:</b> {vob.notes}", self.styles['Normal']))
                story.append(Spacer(1, 4))
            if vob.approval_notes:
                story.append(Paragraph(f"<b>Approval Notes:</b> {vob.approval_notes}", self.styles['Normal']))
                story.append(Spacer(1, 4))
            if vob.pa_approval_notes:
                story.append(Paragraph(f"<b>Prior Auth Notes:</b> {vob.pa_approval_notes}", self.styles['Normal']))
            story.append(Spacer(1, 10))

        # =====================================================================
        # FOOTER
        # =====================================================================
        story.append(Spacer(1, 24))
        story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor('#cccccc')))
        story.append(Spacer(1, 6))
        story.append(Paragraph(
            "DISCLAIMER: This verification is for estimation purposes only and does not guarantee payment. "
            "Benefits are subject to the terms of the patient's insurance policy.",
            self.styles['Footer'],
        ))
        story.append(Paragraph(
            f"VOB ID: {vob.id} | Generated by ClarionLabs CRM",
            self.styles['Footer'],
        ))

        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()


    def generate_patient_summary_pdf(self, lead) -> bytes:
        """Generate a patient summary PDF for refer-out emails.

        Args:
            lead: CRMEnhancement ORM instance with patient/insurance/clinical data.

        Returns:
            PDF bytes ready for email attachment or download.
        """
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter,
                                topMargin=0.75 * inch, bottomMargin=0.75 * inch,
                                leftMargin=0.75 * inch, rightMargin=0.75 * inch)
        story = []

        # Title
        story.append(Paragraph("Patient Summary — Referral", self.styles['VOBTitle']))
        story.append(Spacer(1, 6))
        story.append(Paragraph(
            f"Generated {datetime.now().strftime('%B %d, %Y at %I:%M %p')}",
            self.styles['Footer'],
        ))
        story.append(Spacer(1, 12))

        def _row(label: str, value) -> list:
            v = str(value) if value else "—"
            return [Paragraph(label, self.styles['FieldLabel']),
                    Paragraph(v, self.styles['FieldValue'])]

        # Patient Information
        story.append(Paragraph("Patient Information", self.styles['SectionHeader']))
        story.append(Spacer(1, 6))
        patient_data = [
            _row("Name", getattr(lead, 'contact_name', None) or getattr(lead, 'patient_name', None)),
            _row("Phone", getattr(lead, 'contact_phone', None)),
            _row("Email", getattr(lead, 'contact_email', None)),
            _row("Date of Birth", getattr(lead, 'date_of_birth', None)),
            _row("Gender", getattr(lead, 'gender', None)),
            _row("State", getattr(lead, 'contact_state', None)),
        ]
        t = Table(patient_data, colWidths=[2.5 * inch, 4.5 * inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#f0f4f8')),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e0e0e0')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(t)
        story.append(Spacer(1, 12))

        # Insurance Information
        story.append(Paragraph("Insurance Information", self.styles['SectionHeader']))
        story.append(Spacer(1, 6))
        insurance_data = [
            _row("Insurance Provider", getattr(lead, 'insurance_name', None)),
            _row("Member ID", getattr(lead, 'policy_number', None)),
            _row("Group #", getattr(lead, 'group_id', None)),
            _row("Subscriber", getattr(lead, 'primary_subscriber', None)),
            _row("Subscriber Employer", getattr(lead, 'subscriber_employer', None)),
            _row("VOB Status", getattr(lead, 'vob_status', None)),
        ]
        t = Table(insurance_data, colWidths=[2.5 * inch, 4.5 * inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#f0f4f8')),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e0e0e0')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(t)
        story.append(Spacer(1, 12))

        # Clinical Notes (if any)
        clinical_note = getattr(lead, 'call_note', None) or getattr(lead, 'refer_out_note', None)
        if clinical_note:
            story.append(Paragraph("Clinical Notes", self.styles['SectionHeader']))
            story.append(Spacer(1, 6))
            story.append(Paragraph(str(clinical_note)[:2000], self.styles['Normal']))
            story.append(Spacer(1, 12))

        # Referral Info
        referral_org = getattr(lead, 'outbound_referral_org', None)
        if referral_org:
            story.append(Paragraph("Referral Details", self.styles['SectionHeader']))
            story.append(Spacer(1, 6))
            ref_data = [
                _row("Referred To", referral_org),
                _row("Representative", getattr(lead, 'outbound_representative', None)),
                _row("Reason", getattr(lead, 'reason_for_refer_out', None)),
            ]
            t = Table(ref_data, colWidths=[2.5 * inch, 4.5 * inch])
            t.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#f0f4f8')),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e0e0e0')),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ]))
            story.append(t)

        # Footer
        story.append(Spacer(1, 20))
        story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor('#cccccc')))
        story.append(Spacer(1, 6))
        story.append(Paragraph(
            "CONFIDENTIAL — This document contains protected health information.",
            self.styles['Warning'],
        ))
        story.append(Paragraph(
            "Generated by ClarionLabs CRM",
            self.styles['Footer'],
        ))

        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()


# Singleton instance
vob_pdf_service = VOBPDFService()
