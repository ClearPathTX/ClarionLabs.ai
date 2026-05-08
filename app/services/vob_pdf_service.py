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
    HRFlowable, PageBreak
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


# Singleton instance
vob_pdf_service = VOBPDFService()
