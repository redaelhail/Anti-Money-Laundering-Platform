# backend/app/services/pdf_report_service.py
"""
PDF Report Generation Service
Generates comprehensive PDF reports for sanctions screening results and compliance documentation
"""

import logging
import hashlib
from xml.sax.saxutils import escape as xml_escape
from typing import Dict, Any, List, Optional, Union
from datetime import datetime, timedelta
from io import BytesIO
import json

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter, A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
    from reportlab.platypus import Image as RLImage
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT, TA_JUSTIFY
    REPORTLAB_AVAILABLE = True
except ImportError:
    REPORTLAB_AVAILABLE = False

from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.models.search_history import SearchHistory
from app.models.search_notes import SearchNote
from app.models.starred_entity import StarredEntity
from app.models.user import User

logger = logging.getLogger(__name__)

class PDFReportService:
    """Service for generating PDF reports from search results and user data"""
    
    def __init__(self, db: Session):
        if not REPORTLAB_AVAILABLE:
            logger.warning("ReportLab not available. PDF generation will be limited.")
        
        self.db = db
        self.styles = getSampleStyleSheet() if REPORTLAB_AVAILABLE else None
        
        if REPORTLAB_AVAILABLE:
            # Custom styles
            self.title_style = ParagraphStyle(
                'CustomTitle',
                parent=self.styles['Heading1'],
                fontSize=20,
                spaceAfter=30,
                alignment=TA_CENTER,
                textColor=colors.darkblue
            )
            
            self.heading_style = ParagraphStyle(
                'CustomHeading',
                parent=self.styles['Heading2'],
                fontSize=14,
                spaceAfter=12,
                spaceBefore=20,
                textColor=colors.darkblue
            )
            
            self.normal_style = ParagraphStyle(
                'CustomNormal',
                parent=self.styles['Normal'],
                fontSize=10,
                spaceAfter=6,
                alignment=TA_JUSTIFY
            )
    
    def generate_individual_search_report(
        self,
        search_history_id: int,
        user_id: int,
        include_full_results: bool = True,
        include_notes: bool = True,
        include_starred: bool = True
    ) -> BytesIO:
        """
        Generate a PDF report for an individual search
        
        Args:
            search_history_id: ID of the search to report on
            user_id: User ID for authorization
            include_full_results: Whether to include full search results
            include_notes: Whether to include search notes
            include_starred: Whether to include starred entities
            
        Returns:
            BytesIO containing the PDF data
        """
        if not REPORTLAB_AVAILABLE:
            raise HTTPException(status_code=500, detail="PDF generation not available - ReportLab not installed")
        
        try:
            # Get search history
            search_history = self.db.query(SearchHistory).filter(
                SearchHistory.id == search_history_id,
                SearchHistory.user_id == user_id
            ).first()
            
            if not search_history:
                raise HTTPException(status_code=404, detail="Search history not found")
            
            # Get user info
            user = self.db.query(User).filter(User.id == user_id).first()
            
            # Get notes if requested
            notes = []
            if include_notes:
                notes = self.db.query(SearchNote).filter(
                    SearchNote.search_history_id == search_history_id
                ).all()
            
            # Get starred entities if requested
            starred_entities = []
            if include_starred:
                starred_entities = self.db.query(StarredEntity).filter(
                    StarredEntity.search_history_id == search_history_id
                ).all()
            
            # Create PDF
            buffer = BytesIO()
            doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=72, leftMargin=72, topMargin=72, bottomMargin=18)
            
            # Build content
            content = []
            
            # Title
            content.append(Paragraph("SanctionsGuard Pro - Search Report", self.title_style))
            content.append(Spacer(1, 20))
            
            # Report metadata
            content.append(Paragraph("Report Information", self.heading_style))
            metadata_data = [
                ["Report Type:", "Individual Search Report"],
                ["Generated:", datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")],
                ["User:", f"{user.full_name} ({user.email})" if user else "Unknown"],
                ["Organization:", user.organization if user and user.organization else "N/A"],
                ["Search ID:", str(search_history.id)]
            ]
            
            metadata_table = Table(metadata_data, colWidths=[2*inch, 4*inch])
            metadata_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
                ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ]))
            content.append(metadata_table)
            content.append(Spacer(1, 20))
            
            # Search details
            content.append(Paragraph("Search Details", self.heading_style))
            search_data = [
                ["Query:", search_history.query],
                ["Search Type:", search_history.search_type],
                ["Data Source:", search_history.data_source],
                ["Results Count:", str(search_history.results_count)],
                ["Risk Level:", search_history.risk_level],
                ["Relevance Score:", f"{search_history.relevance_score:.2f}" if search_history.relevance_score else "N/A"],
                ["Execution Time:", f"{search_history.execution_time_ms}ms" if search_history.execution_time_ms else "N/A"],
                ["Search Date:", search_history.created_at.strftime("%Y-%m-%d %H:%M:%S UTC")]
            ]
            
            search_table = Table(search_data, colWidths=[2*inch, 4*inch])
            search_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
                ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ]))
            content.append(search_table)
            content.append(Spacer(1, 20))
            
            # Search results summary
            if include_full_results and search_history.results_data:
                content.append(Paragraph("Search Results", self.heading_style))
                results_data = search_history.results_data
                
                if isinstance(results_data, dict) and "results" in results_data:
                    results = results_data["results"][:10]  # Limit to first 10 results
                    
                    if results:
                        # Results table headers
                        results_table_data = [["Entity Name", "Score", "Risk Level", "Dataset", "Schema"]]
                        
                        for result in results:
                            entity_name = result.get("caption", "Unknown")[:50]  # Truncate long names
                            score = result.get("score", 0)
                            risk_level = self._get_risk_level_from_score(score)
                            dataset = result.get("dataset", "N/A")
                            schema = result.get("schema", "N/A")
                            
                            results_table_data.append([
                                entity_name,
                                f"{score:.2f}" if isinstance(score, (int, float)) else "N/A",
                                risk_level,
                                dataset,
                                schema
                            ])
                        
                        results_table = Table(results_table_data, colWidths=[2.5*inch, 0.8*inch, 0.8*inch, 1.2*inch, 0.7*inch])
                        results_table.setStyle(TableStyle([
                            ('BACKGROUND', (0, 0), (-1, 0), colors.darkblue),
                            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                            ('FONTSIZE', (0, 0), (-1, 0), 9),
                            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                            ('FONTSIZE', (0, 1), (-1, -1), 8),
                            ('GRID', (0, 0), (-1, -1), 1, colors.black),
                            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.lightgrey])
                        ]))
                        content.append(results_table)
                        
                        if len(results_data["results"]) > 10:
                            content.append(Spacer(1, 10))
                            content.append(Paragraph(f"Note: Only first 10 results shown out of {len(results_data['results'])} total results.", self.normal_style))
                    else:
                        content.append(Paragraph("No results found.", self.normal_style))
                
                content.append(Spacer(1, 20))
            
            # Starred entities
            if include_starred and starred_entities:
                content.append(Paragraph("Starred Entities", self.heading_style))
                starred_table_data = [["Entity Name", "Entity ID", "Risk Level", "Tags", "Starred Date"]]
                
                for starred in starred_entities:
                    starred_table_data.append([
                        starred.entity_name[:50],  # Truncate long names
                        starred.entity_id[:30],    # Truncate long IDs
                        starred.risk_level or "N/A",
                        starred.tags[:30] if starred.tags else "N/A",
                        starred.created_at.strftime("%Y-%m-%d") if starred.created_at else "N/A"
                    ])
                
                starred_table = Table(starred_table_data, colWidths=[2*inch, 1.5*inch, 0.8*inch, 1*inch, 0.7*inch])
                starred_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.darkgreen),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 9),
                    ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                    ('FONTSIZE', (0, 1), (-1, -1), 8),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.lightgrey])
                ]))
                content.append(starred_table)
                content.append(Spacer(1, 20))
            
            # Notes
            if include_notes and notes:
                content.append(Paragraph("Search Notes", self.heading_style))
                for i, note in enumerate(notes):
                    content.append(Paragraph(f"Note {i+1}: {note.entity_name}", self.heading_style))
                    
                    note_data = [
                        ["Entity:", note.entity_name],
                        ["Note:", note.note_text[:200] + "..." if len(note.note_text) > 200 else note.note_text],
                        ["Risk Assessment:", note.risk_assessment or "N/A"],
                        ["Action Taken:", note.action_taken or "N/A"],
                        ["Created:", note.created_at.strftime("%Y-%m-%d %H:%M:%S UTC") if note.created_at else "N/A"]
                    ]
                    
                    note_table = Table(note_data, colWidths=[1.5*inch, 4.5*inch])
                    note_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (0, -1), colors.lightyellow),
                        ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
                        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
                        ('FONTSIZE', (0, 0), (-1, -1), 9),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black),
                        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ]))
                    content.append(note_table)
                    content.append(Spacer(1, 15))
            
            # Footer
            content.append(Spacer(1, 30))
            content.append(Paragraph("--- End of Report ---", self.normal_style))
            content.append(Paragraph("This report is generated automatically by SanctionsGuard Pro for compliance purposes.", self.normal_style))
            
            # Build PDF
            doc.build(content)
            buffer.seek(0)
            
            return buffer
            
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error generating individual search PDF report: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Failed to generate PDF report: {str(e)}")
    
    def generate_batch_report(
        self,
        user_id: int,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        risk_levels: Optional[List[str]] = None,
        include_summary: bool = True,
        include_details: bool = False
    ) -> BytesIO:
        """
        Generate a batch PDF report covering multiple searches
        
        Args:
            user_id: User ID for authorization
            date_from: Start date for report period
            date_to: End date for report period
            risk_levels: Filter by risk levels
            include_summary: Whether to include summary statistics
            include_details: Whether to include detailed search results
            
        Returns:
            BytesIO containing the PDF data
        """
        if not REPORTLAB_AVAILABLE:
            raise HTTPException(status_code=500, detail="PDF generation not available - ReportLab not installed")
        
        try:
            # Set default date range if not provided
            if not date_to:
                date_to = datetime.utcnow()
            if not date_from:
                date_from = date_to - timedelta(days=30)
            
            # Get user info
            user = self.db.query(User).filter(User.id == user_id).first()
            if not user:
                raise HTTPException(status_code=404, detail="User not found")
            
            # Build query
            query = self.db.query(SearchHistory).filter(
                SearchHistory.user_id == user_id,
                SearchHistory.created_at >= date_from,
                SearchHistory.created_at <= date_to
            )
            
            if risk_levels:
                query = query.filter(SearchHistory.risk_level.in_(risk_levels))
            
            searches = query.order_by(SearchHistory.created_at.desc()).all()
            
            # Create PDF
            buffer = BytesIO()
            doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=72, leftMargin=72, topMargin=72, bottomMargin=18)
            
            content = []
            
            # Title
            content.append(Paragraph("SanctionsGuard Pro - Batch Search Report", self.title_style))
            content.append(Spacer(1, 20))
            
            # Report metadata
            content.append(Paragraph("Report Information", self.heading_style))
            metadata_data = [
                ["Report Type:", "Batch Search Report"],
                ["Generated:", datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")],
                ["User:", f"{user.full_name} ({user.email})"],
                ["Organization:", user.organization or "N/A"],
                ["Period:", f"{date_from.strftime('%Y-%m-%d')} to {date_to.strftime('%Y-%m-%d')}"],
                ["Total Searches:", str(len(searches))],
                ["Risk Filter:", ", ".join(risk_levels) if risk_levels else "All Levels"]
            ]
            
            metadata_table = Table(metadata_data, colWidths=[2*inch, 4*inch])
            metadata_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
                ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ]))
            content.append(metadata_table)
            content.append(Spacer(1, 20))
            
            # Summary statistics
            if include_summary and searches:
                content.append(Paragraph("Summary Statistics", self.heading_style))
                
                # Calculate statistics
                total_results = sum(search.results_count for search in searches)
                avg_results = total_results / len(searches) if searches else 0
                risk_counts = {}
                source_counts = {}
                
                for search in searches:
                    risk_counts[search.risk_level] = risk_counts.get(search.risk_level, 0) + 1
                    source_counts[search.data_source] = source_counts.get(search.data_source, 0) + 1
                
                summary_data = [
                    ["Total Searches:", str(len(searches))],
                    ["Total Results Found:", str(total_results)],
                    ["Average Results per Search:", f"{avg_results:.1f}"],
                    ["High Risk Searches:", str(risk_counts.get('HIGH', 0))],
                    ["Medium Risk Searches:", str(risk_counts.get('MEDIUM', 0))],
                    ["Low Risk Searches:", str(risk_counts.get('LOW', 0))]
                ]
                
                summary_table = Table(summary_data, colWidths=[3*inch, 3*inch])
                summary_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (0, -1), colors.lightblue),
                    ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
                    ('FONTSIZE', (0, 0), (-1, -1), 9),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ]))
                content.append(summary_table)
                content.append(Spacer(1, 20))
            
            # Search list
            if searches:
                content.append(Paragraph("Search History", self.heading_style))
                
                # Create search table
                search_table_data = [["Date", "Query", "Type", "Results", "Risk", "Source"]]
                
                for search in searches[:50]:  # Limit to 50 searches for readability
                    search_table_data.append([
                        search.created_at.strftime("%m/%d/%Y"),
                        search.query[:30] + "..." if len(search.query) > 30 else search.query,
                        search.search_type,
                        str(search.results_count),
                        search.risk_level,
                        search.data_source[:10]
                    ])
                
                search_list_table = Table(search_table_data, colWidths=[0.8*inch, 2.5*inch, 0.8*inch, 0.6*inch, 0.6*inch, 0.7*inch])
                search_list_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.darkblue),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 9),
                    ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                    ('FONTSIZE', (0, 1), (-1, -1), 8),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.lightgrey])
                ]))
                content.append(search_list_table)
                
                if len(searches) > 50:
                    content.append(Spacer(1, 10))
                    content.append(Paragraph(f"Note: Only first 50 searches shown out of {len(searches)} total searches.", self.normal_style))
            else:
                content.append(Paragraph("No searches found for the specified period and criteria.", self.normal_style))
            
            # Footer
            content.append(Spacer(1, 30))
            content.append(Paragraph("--- End of Report ---", self.normal_style))
            content.append(Paragraph("This report is generated automatically by SanctionsGuard Pro for compliance purposes.", self.normal_style))
            
            # Build PDF
            doc.build(content)
            buffer.seek(0)
            
            return buffer
            
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error generating batch PDF report: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Failed to generate PDF report: {str(e)}")
    
    def generate_lbc_ft_attestation(
        self,
        search_history_id: int,
        user_id: int,
        decision: Optional[str] = None,
        justification: Optional[str] = None,
        entity_identifier: Optional[str] = None,
        lists_checked: Optional[List[str]] = None,
        include_matches: bool = True
    ) -> Dict[str, Any]:
        """
        Generate an audit-ready French LBC/FT Compliance Certificate
        (Attestation de Filtrage LBC/FT - Loi 43-05 / ANRF / ACAPS).

        Returns a dict with:
            - buffer: BytesIO containing the PDF
            - reference_id: Unique certificate reference
            - integrity_hash: SHA-256 verification hash
            - filename: Suggested PDF filename
        """
        if not REPORTLAB_AVAILABLE:
            raise HTTPException(status_code=500, detail="PDF generation not available - ReportLab not installed")

        try:
            search_history = self.db.query(SearchHistory).filter(
                SearchHistory.id == search_history_id,
                SearchHistory.user_id == user_id
            ).first()

            if not search_history:
                raise HTTPException(status_code=404, detail="Search history not found")

            user = self.db.query(User).filter(User.id == user_id).first()
            notes = self.db.query(SearchNote).filter(
                SearchNote.search_history_id == search_history_id
            ).order_by(SearchNote.created_at.desc()).all()

            generated_at = datetime.utcnow()
            screened_at = search_history.created_at or generated_at

            # Determine default decision if not explicitly provided
            results_count = search_history.results_count or 0
            normalized_decision = (decision or ("CONFORME" if results_count == 0 else "EN_COURS")).upper()
            decision_meta = {
                "CONFORME": ("CONFORME — Aucune correspondance avérée", colors.HexColor("#14532D"), colors.HexColor("#DCFCE7")),
                "FAUX_POSITIF": ("FAUX POSITIF — Correspondance écartée après analyse", colors.HexColor("#14532D"), colors.HexColor("#DCFCE7")),
                "EN_COURS": ("EN COURS D'ANALYSE — Vérification analyste requise", colors.HexColor("#78350F"), colors.HexColor("#FEF3C7")),
                "MATCH_CONFIRME": ("CORRESPONDANCE CONFIRMÉE — Escalade / DS requise", colors.HexColor("#7F1D1D"), colors.HexColor("#FEE2E2")),
            }
            decision_label, decision_fg, decision_bg = decision_meta.get(
                normalized_decision,
                (normalized_decision, colors.HexColor("#1E3A5F"), colors.HexColor("#E0F2FE"))
            )

            # Determine lists checked
            resolved_lists = list(lists_checked) if lists_checked else [
                "CNASNU (Liste Nationale — Résolutions CSNU 1267 / 1373)",
                "Sanctions Internationales (ONU, Union Européenne, OFAC SDN, UK OFSI)",
                "PPE Maroc & International (Personnes Politiquement Exposées)"
            ]

            # Build deterministic SHA-256 integrity hash
            operator_str = f"{user.full_name} <{user.email}>" if user else f"User #{user_id}"
            hash_payload = json.dumps({
                "search_id": search_history.id,
                "query": search_history.query,
                "entity_identifier": entity_identifier or "",
                "screened_at": screened_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "generated_at": generated_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "operator": operator_str,
                "results_count": results_count,
                "risk_level": search_history.risk_level or "LOW",
                "decision": normalized_decision,
                "justification": justification or "",
                "lists_checked": resolved_lists,
            }, sort_keys=True, ensure_ascii=False)
            integrity_hash = hashlib.sha256(hash_payload.encode("utf-8")).hexdigest()
            reference_id = f"SG-LBC-{generated_at.strftime('%Y%m%d')}-{search_history.id}-{integrity_hash[:8].upper()}"

            # Styles for the certificate
            navy = colors.HexColor("#0F2942")
            slate = colors.HexColor("#475569")
            border_gray = colors.HexColor("#CBD5E1")
            light_bg = colors.HexColor("#F8FAFC")

            banner_title = ParagraphStyle(
                "AttestationBannerTitle",
                parent=self.styles["Heading1"],
                fontName="Helvetica-Bold",
                fontSize=15,
                leading=19,
                textColor=colors.white,
                alignment=TA_LEFT,
                spaceAfter=2,
            )
            banner_sub = ParagraphStyle(
                "AttestationBannerSub",
                parent=self.styles["Normal"],
                fontName="Helvetica",
                fontSize=9,
                leading=12,
                textColor=colors.HexColor("#CBD5E1"),
                alignment=TA_LEFT,
            )
            section_heading = ParagraphStyle(
                "AttestationSection",
                parent=self.styles["Heading2"],
                fontName="Helvetica-Bold",
                fontSize=11,
                leading=14,
                textColor=navy,
                spaceBefore=12,
                spaceAfter=6,
            )
            cell_label = ParagraphStyle(
                "AttestationCellLabel",
                parent=self.styles["Normal"],
                fontName="Helvetica-Bold",
                fontSize=8.5,
                leading=11,
                textColor=navy,
            )
            cell_value = ParagraphStyle(
                "AttestationCellValue",
                parent=self.styles["Normal"],
                fontName="Helvetica",
                fontSize=8.5,
                leading=11,
                textColor=colors.HexColor("#0F172A"),
            )
            small_muted = ParagraphStyle(
                "AttestationMuted",
                parent=self.styles["Normal"],
                fontName="Helvetica",
                fontSize=7.5,
                leading=10,
                textColor=slate,
                alignment=TA_JUSTIFY,
            )

            buffer = BytesIO()
            doc = SimpleDocTemplate(
                buffer,
                pagesize=A4,
                rightMargin=42,
                leftMargin=42,
                topMargin=36,
                bottomMargin=36,
            )
            page_width = A4[0] - 84  # usable width (~511pt)
            content = []

            # 1. Header Banner
            banner_table = Table(
                [[
                    Paragraph("ATTESTATION DE FILTRAGE LBC/FT", banner_title),
                    Paragraph(
                        f"<b>Réf. :</b> {xml_escape(reference_id)}<br/>"
                        f"<b>Émise le :</b> {generated_at.strftime('%Y-%m-%d %H:%M:%S UTC')}",
                        ParagraphStyle("BannerRight", parent=banner_sub, alignment=TA_RIGHT, textColor=colors.white)
                    ),
                ], [
                    Paragraph(
                        "Vérification de Conformité — Loi n° 43-05 (ANRF / ACAPS / BAM)",
                        banner_sub
                    ),
                    Paragraph("SanctionsGuard Pro", ParagraphStyle("BannerBrand", parent=banner_sub, alignment=TA_RIGHT)),
                ]],
                colWidths=[page_width * 0.62, page_width * 0.38],
            )
            banner_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), navy),
                ("TOPPADDING", (0, 0), (-1, 0), 12),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 12),
                ("LEFTPADDING", (0, 0), (0, -1), 14),
                ("RIGHTPADDING", (1, 0), (1, -1), 14),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]))
            content.append(banner_table)
            content.append(Spacer(1, 10))

            # 2. Decision Status Box
            status_table = Table(
                [[
                    Paragraph(
                        f"<b>DÉCISION / STATUT DU FILTRAGE :</b> {xml_escape(decision_label)}",
                        ParagraphStyle("StatusText", parent=cell_value, fontName="Helvetica-Bold", fontSize=10, textColor=decision_fg)
                    )
                ]],
                colWidths=[page_width],
            )
            status_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), decision_bg),
                ("BOX", (0, 0), (-1, -1), 1, decision_fg),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
            ]))
            content.append(status_table)
            content.append(Spacer(1, 8))

            # 3. Section 1: Identification de l'Entité & Opérateur
            content.append(Paragraph("1. Identification de l'Entité Filtrée & Traçabilité", section_heading))
            type_map = {
                "Person": "Personne Physique",
                "Company": "Personne Morale",
                "Organization": "Organisation",
                "LegalEntity": "Entité Juridique",
            }
            entity_type_fr = type_map.get(search_history.search_type or "", search_history.search_type or "Non spécifié")
            risk_map = {"HIGH": "ÉLEVÉ", "MEDIUM": "MOYEN", "LOW": "FAIBLE"}
            risk_fr = risk_map.get((search_history.risk_level or "LOW").upper(), search_history.risk_level or "FAIBLE")

            id_rows = [
                [Paragraph("Nom / Raison Sociale", cell_label), Paragraph(xml_escape(search_history.query or "N/A"), cell_value)],
                [Paragraph("Type d'Entité", cell_label), Paragraph(xml_escape(entity_type_fr), cell_value)],
                [Paragraph("Identifiant (CIN / RC / ICE / Passeport)", cell_label), Paragraph(xml_escape(entity_identifier or "Non renseigné"), cell_value)],
                [Paragraph("Date & Heure du Filtrage (UTC)", cell_label), Paragraph(screened_at.strftime("%Y-%m-%d %H:%M:%S UTC"), cell_value)],
                [Paragraph("Opérateur / Analyste", cell_label), Paragraph(xml_escape(operator_str), cell_value)],
                [Paragraph("Entité Assujettie (Organisation)", cell_label), Paragraph(xml_escape((user.organization if user and user.organization else None) or "Non renseignée"), cell_value)],
                [Paragraph("ID Technique du Filtrage", cell_label), Paragraph(f"#{search_history.id} (temps d'exécution : {search_history.execution_time_ms or 0} ms)", cell_value)],
            ]
            id_table = Table(id_rows, colWidths=[page_width * 0.36, page_width * 0.64])
            id_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (0, -1), light_bg),
                ("GRID", (0, 0), (-1, -1), 0.5, border_gray),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            content.append(id_table)

            # 4. Section 2: Périmètre et Listes Consultées
            content.append(Paragraph("2. Périmètre & Listes de Sanctions / PPE Consultées", section_heading))
            lists_bullets = "<br/>".join([f"• {xml_escape(item)}" for item in resolved_lists])
            scope_rows = [
                [Paragraph("Source / Moteur de Filtrage", cell_label), Paragraph(xml_escape(search_history.data_source or "opensanctions"), cell_value)],
                [Paragraph("Listes & Référentiels Vérifiés", cell_label), Paragraph(lists_bullets, cell_value)],
                [Paragraph("Correspondances Détectées", cell_label), Paragraph(f"{results_count} correspondance(s) potentielle(s) — Niveau de risque : <b>{xml_escape(risk_fr)}</b>", cell_value)],
            ]
            scope_table = Table(scope_rows, colWidths=[page_width * 0.36, page_width * 0.64])
            scope_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (0, -1), light_bg),
                ("GRID", (0, 0), (-1, -1), 0.5, border_gray),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            content.append(scope_table)

            # 5. Section 3: Résultats & Correspondances
            content.append(Paragraph("3. Détail des Correspondances", section_heading))
            raw_results = []
            if include_matches and search_history.results_data:
                if isinstance(search_history.results_data, list):
                    raw_results = search_history.results_data
                elif isinstance(search_history.results_data, dict):
                    raw_results = search_history.results_data.get("results", []) or []

            if raw_results:
                match_rows = [[
                    Paragraph("<b>Entité Détectée</b>", ParagraphStyle("TH", parent=cell_label, textColor=colors.white)),
                    Paragraph("<b>Score</b>", ParagraphStyle("TH", parent=cell_label, textColor=colors.white)),
                    Paragraph("<b>Risque</b>", ParagraphStyle("TH", parent=cell_label, textColor=colors.white)),
                    Paragraph("<b>Liste / Dataset</b>", ParagraphStyle("TH", parent=cell_label, textColor=colors.white)),
                    Paragraph("<b>Type</b>", ParagraphStyle("TH", parent=cell_label, textColor=colors.white)),
                ]]
                for res in raw_results[:10]:
                    score_val = res.get("score", 0)
                    score_str = f"{score_val:.2f}" if isinstance(score_val, (int, float)) else "N/A"
                    r_level = self._get_risk_level_from_score(score_val)
                    datasets_val = res.get("datasets") or ([res.get("dataset")] if res.get("dataset") else ["N/A"])
                    ds_str = ", ".join(str(d) for d in datasets_val[:2]) if isinstance(datasets_val, list) else str(datasets_val)
                    match_rows.append([
                        Paragraph(xml_escape(str(res.get("caption", "Inconnu"))[:60]), cell_value),
                        Paragraph(score_str, cell_value),
                        Paragraph(xml_escape(risk_map.get(r_level, r_level)), cell_value),
                        Paragraph(xml_escape(ds_str[:40]), cell_value),
                        Paragraph(xml_escape(str(res.get("schema", "N/A"))), cell_value),
                    ])
                match_table = Table(
                    match_rows,
                    colWidths=[page_width * 0.34, page_width * 0.11, page_width * 0.13, page_width * 0.28, page_width * 0.14]
                )
                match_table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), navy),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light_bg]),
                    ("GRID", (0, 0), (-1, -1), 0.5, border_gray),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]))
                content.append(match_table)
                if len(raw_results) > 10:
                    content.append(Spacer(1, 4))
                    content.append(Paragraph(
                        f"Note : Affichage limité aux 10 premières correspondances sur {len(raw_results)} détectées.",
                        small_muted
                    ))
            else:
                content.append(Paragraph(
                    "Aucune correspondance détectée dans les listes consultées à la date et l'heure du filtrage.",
                    cell_value
                ))

            # 6. Section 4: Justification & Notes d'Analyse
            content.append(Paragraph("4. Justification de l'Analyste & Notes de Conformité", section_heading))
            justification_parts = []
            if justification:
                justification_parts.append(f"<b>Note de décision :</b> {xml_escape(justification)}")
            elif search_history.notes:
                justification_parts.append(f"<b>Note de filtrage :</b> {xml_escape(search_history.notes)}")
            for n in notes[:5]:
                note_date = n.created_at.strftime("%Y-%m-%d %H:%M UTC") if n.created_at else ""
                justification_parts.append(
                    f"<b>[{xml_escape(note_date)}] {xml_escape(n.entity_name or '')} :</b> "
                    f"{xml_escape((n.note_text or '')[:300])}"
                )
            if not justification_parts:
                justification_parts.append("Aucune observation complémentaire enregistrée.")

            just_table = Table(
                [[Paragraph("<br/>".join(justification_parts), cell_value)]],
                colWidths=[page_width]
            )
            just_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), light_bg),
                ("BOX", (0, 0), (-1, -1), 0.5, border_gray),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]))
            content.append(just_table)
            content.append(Spacer(1, 14))

            # 7. Signature & Integrity Footer
            sig_table = Table(
                [[
                    Paragraph("<b>Signature du Responsable Conformité / Opérateur :</b><br/><br/><br/>______________________________", cell_value),
                    Paragraph(
                        f"<b>Empreinte d'Intégrité (SHA-256) :</b><br/>"
                        f"<font name='Courier' size='7'>{integrity_hash[:32]}<br/>{integrity_hash[32:]}</font><br/>"
                        f"<b>Référence :</b> {xml_escape(reference_id)}",
                        cell_value
                    ),
                ]],
                colWidths=[page_width * 0.48, page_width * 0.52],
            )
            sig_table.setStyle(TableStyle([
                ("BOX", (0, 0), (-1, -1), 0.5, border_gray),
                ("LINEBEFORE", (1, 0), (1, -1), 0.5, border_gray),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            content.append(sig_table)
            content.append(Spacer(1, 10))

            # Legal disclaimer
            content.append(Paragraph(
                "<b>Mention légale :</b> Ce document est généré automatiquement par SanctionsGuard Pro à des fins de traçabilité "
                "et de conservation des preuves de filtrage (Loi n° 43-05 relative à la lutte contre le blanchiment de capitaux). "
                "Cet outil constitue une aide à la décision ; l'appréciation finale, la levée de doute et la responsabilité "
                "réglementaire incombent exclusivement à l'entité assujettie et à son Responsable de la Conformité.",
                small_muted
            ))

            doc.build(content)
            buffer.seek(0)

            filename = f"attestation_lbc_ft_{search_history.id}_{generated_at.strftime('%Y%m%d_%H%M%S')}.pdf"
            return {
                "buffer": buffer,
                "reference_id": reference_id,
                "integrity_hash": integrity_hash,
                "filename": filename,
            }

        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error generating LBC/FT attestation PDF: {str(e)}")
            raise HTTPException(status_code=500, detail=f"Failed to generate LBC/FT attestation: {str(e)}")

    def _get_risk_level_from_score(self, score: Union[int, float]) -> str:
        """Convert numeric score to risk level"""
        if isinstance(score, (int, float)):
            if score >= 0.8:
                return "HIGH"
            elif score >= 0.5:
                return "MEDIUM"
            else:
                return "LOW"
        return "UNKNOWN"

# Service factory function
def get_pdf_report_service(db: Session) -> PDFReportService:
    """Get PDF report service instance"""
    return PDFReportService(db)