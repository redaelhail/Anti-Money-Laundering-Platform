import asyncio
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import and_

from app.database import SessionLocal
from app.models import Watchlist, MonitoredEntity, Alert, User
from app.models.watchlist import WatchlistStatus
from app.models.monitored_entity import MonitoringStatus
from app.models.alert import AlertStatus, AlertSeverity, AlertType
from app.services.search_history_service import SearchService
from app.services.fuzzy_matching import FuzzyMatcher
import logging

logger = logging.getLogger(__name__)

class ContinuousScreeningService:
    """Service for performing continuous screening of monitored entities."""
    
    def __init__(self):
        self.search_service = SearchService()
        self.fuzzy_matcher = FuzzyMatcher()
        
    async def process_all_watchlists(self) -> Dict[str, Any]:
        """Process all active watchlists that are due for checking."""
        db = SessionLocal()
        try:
            # Get all active watchlists that are due for checking
            now = datetime.utcnow()
            due_watchlists = db.query(Watchlist).filter(
                and_(
                    Watchlist.status == WatchlistStatus.ACTIVE,
                    Watchlist.next_check <= now
                )
            ).all()
            
            results = {
                "processed_watchlists": 0,
                "entities_checked": 0,
                "alerts_generated": 0,
                "errors": []
            }
            
            for watchlist in due_watchlists:
                try:
                    watchlist_result = await self.process_watchlist(watchlist.id, db)
                    results["processed_watchlists"] += 1
                    results["entities_checked"] += watchlist_result["entities_checked"]
                    results["alerts_generated"] += watchlist_result["alerts_generated"]
                    
                except Exception as e:
                    error_msg = f"Error processing watchlist {watchlist.id}: {str(e)}"
                    logger.error(error_msg)
                    results["errors"].append(error_msg)
            
            return results
            
        finally:
            db.close()
    
    async def process_watchlist(self, watchlist_id: int, db: Session = None) -> Dict[str, Any]:
        """Process a specific watchlist and its monitored entities."""
        if db is None:
            db = SessionLocal()
            close_db = True
        else:
            close_db = False
            
        try:
            watchlist = db.query(Watchlist).filter(Watchlist.id == watchlist_id).first()
            if not watchlist or watchlist.status != WatchlistStatus.ACTIVE:
                return {"entities_checked": 0, "alerts_generated": 0}
            
            # Get all active monitored entities in this watchlist
            entities = db.query(MonitoredEntity).filter(
                and_(
                    MonitoredEntity.watchlist_id == watchlist_id,
                    MonitoredEntity.status == MonitoringStatus.ACTIVE
                )
            ).all()
            
            alerts_generated = 0
            
            for entity in entities:
                try:
                    entity_alerts = await self.check_entity(entity, watchlist, db)
                    alerts_generated += len(entity_alerts)
                    
                    # Update entity's last checked time
                    entity.last_checked = datetime.utcnow()
                    
                except Exception as e:
                    logger.error(f"Error checking entity {entity.id}: {str(e)}")
            
            # Update watchlist's last checked and next check times
            watchlist.last_checked = datetime.utcnow()
            watchlist.next_check = datetime.utcnow() + timedelta(hours=watchlist.check_frequency_hours)
            
            db.commit()
            
            return {
                "entities_checked": len(entities),
                "alerts_generated": alerts_generated
            }
            
        finally:
            if close_db:
                db.close()
    
    async def check_entity(self, entity: MonitoredEntity, watchlist: Watchlist, db: Session) -> List[Alert]:
        """Check a monitored entity against sanctions/PEP databases."""
        alerts = []
        
        try:
            # Prepare search parameters based on entity data
            search_params = self._prepare_search_params(entity, watchlist)
            
            # Perform search across different data sources
            for data_source in self._get_data_sources(watchlist.watchlist_type):
                try:
                    matches = await self._search_data_source(search_params, data_source)
                    
                    for match in matches:
                        # Check if this is a new match or score increase
                        alert = await self._evaluate_match(entity, match, data_source, db)
                        if alert:
                            alerts.append(alert)
                            
                except Exception as e:
                    logger.error(f"Error searching {data_source} for entity {entity.id}: {str(e)}")
            
            # Update entity's last match score if we found any matches
            if alerts:
                entity.last_match_score = max(alert.match_score for alert in alerts)
                entity.total_alerts += len(alerts)
        
        except Exception as e:
            logger.error(f"Error in check_entity for entity {entity.id}: {str(e)}")
        
        return alerts
    
    def _prepare_search_params(self, entity: MonitoredEntity, watchlist: Watchlist) -> Dict[str, Any]:
        """Prepare search parameters based on entity information."""
        params = {
            "name": entity.name,
            "entity_type": entity.entity_type.value,
            "exact_match": entity.exact_match_only,
            "minimum_score": max(entity.minimum_score, watchlist.alert_threshold)
        }
        
        # Add additional identifiers if available
        if entity.birth_date:
            params["birth_date"] = entity.birth_date
        if entity.nationality:
            params["nationality"] = entity.nationality
        if entity.country:
            params["country"] = entity.country
        if entity.passport_number:
            params["passport_number"] = entity.passport_number
        if entity.national_id:
            params["national_id"] = entity.national_id
        if entity.registration_number:
            params["registration_number"] = entity.registration_number
        if entity.aliases:
            params["aliases"] = entity.aliases
            
        return params
    
    def _get_data_sources(self, watchlist_type) -> List[str]:
        """Get appropriate data sources based on watchlist type."""
        from app.models.watchlist import WatchlistType
        
        if watchlist_type == WatchlistType.SANCTIONS:
            return ["opensanctions", "ofac", "eu_sanctions", "un_sanctions"]
        elif watchlist_type == WatchlistType.PEP:
            return ["opensanctions_pep", "worldcheck_pep"]
        elif watchlist_type == WatchlistType.ADVERSE_MEDIA:
            return ["adverse_media", "news_sources"]
        else:  # CUSTOM
            return ["opensanctions", "opensanctions_pep"]
    
    async def _search_data_source(self, search_params: Dict[str, Any], data_source: str) -> List[Dict[str, Any]]:
        """Search a specific data source for matches."""
        try:
            if data_source.startswith("opensanctions"):
                return await self._search_opensanctions(search_params, data_source)
            elif data_source == "adverse_media":
                return await self._search_adverse_media(search_params)
            else:
                # For other data sources, use the existing search service
                search_result = await self.search_service.search_entities(
                    query=search_params["name"],
                    entity_type=search_params.get("entity_type"),
                    data_sources=[data_source],
                    limit=50
                )
                return search_result.get("results", [])
                
        except Exception as e:
            logger.error(f"Error searching {data_source}: {str(e)}")
            return []
    
    async def _search_opensanctions(self, search_params: Dict[str, Any], data_source: str) -> List[Dict[str, Any]]:
        """Search OpenSanctions API for matches."""
        try:
            # Use the existing search service to query OpenSanctions
            search_result = await self.search_service.search_entities(
                query=search_params["name"],
                entity_type=search_params.get("entity_type"),
                limit=50
            )
            
            # Filter results based on minimum score
            min_score = search_params.get("minimum_score", 70)
            filtered_results = []
            
            for result in search_result.get("results", []):
                # Calculate fuzzy match score
                score = self.fuzzy_matcher.calculate_match_score(
                    search_params["name"],
                    result.get("name", ""),
                    additional_fields={
                        "birth_date": (search_params.get("birth_date"), result.get("birth_date")),
                        "nationality": (search_params.get("nationality"), result.get("nationality")),
                        "country": (search_params.get("country"), result.get("country"))
                    }
                )
                
                if score >= min_score:
                    result["match_score"] = score
                    filtered_results.append(result)
            
            return filtered_results
            
        except Exception as e:
            logger.error(f"Error searching OpenSanctions: {str(e)}")
            return []
    
    async def _search_adverse_media(self, search_params: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Search adverse media sources for mentions."""
        # This would integrate with news APIs or adverse media databases
        # For now, return empty list as this requires external API integration
        return []
    
    async def _evaluate_match(self, entity: MonitoredEntity, match: Dict[str, Any], data_source: str, db: Session) -> Optional[Alert]:
        """Evaluate if a match should generate an alert."""
        match_score = match.get("match_score", 0)
        
        # Check if score meets the minimum threshold
        if match_score < entity.minimum_score:
            return None
        
        # Check if we already have an alert for this exact match
        existing_alert = db.query(Alert).filter(
            and_(
                Alert.monitored_entity_id == entity.id,
                Alert.matched_entity_name == match.get("name", ""),
                Alert.data_source == data_source,
                Alert.status.in_([AlertStatus.NEW, AlertStatus.REVIEWED, AlertStatus.ACKNOWLEDGED])
            )
        ).first()
        
        alert_type = AlertType.NEW_MATCH
        severity = self._determine_severity(match_score)
        
        # If existing alert, check for score increase
        if existing_alert:
            if match_score > existing_alert.match_score + 5:  # Significant score increase
                alert_type = AlertType.SCORE_INCREASE
                existing_alert.previous_score = existing_alert.match_score
            else:
                return None  # No significant change
        
        # Create new alert
        alert = Alert(
            watchlist_id=entity.watchlist_id,
            monitored_entity_id=entity.id,
            alert_type=alert_type,
            severity=severity,
            matched_entity_name=match.get("name", ""),
            match_score=match_score,
            previous_score=entity.last_match_score if alert_type == AlertType.SCORE_INCREASE else None,
            sanctions_data=match,
            data_source=data_source,
            list_type=self._determine_list_type(match, data_source),
            title=self._generate_alert_title(entity, match, alert_type),
            description=self._generate_alert_description(entity, match, match_score),
            risk_assessment=self._generate_risk_assessment(match, match_score)
        )
        
        db.add(alert)
        db.commit()
        db.refresh(alert)
        
        return alert
    
    def _determine_severity(self, match_score: float) -> AlertSeverity:
        """Determine alert severity based on match score."""
        if match_score >= 95:
            return AlertSeverity.CRITICAL
        elif match_score >= 85:
            return AlertSeverity.HIGH
        elif match_score >= 75:
            return AlertSeverity.MEDIUM
        else:
            return AlertSeverity.LOW
    
    def _determine_list_type(self, match: Dict[str, Any], data_source: str) -> str:
        """Determine the type of sanctions/PEP list."""
        if "pep" in data_source.lower():
            return "PEP"
        elif "sanctions" in data_source.lower():
            return "Sanctions"
        elif "adverse" in data_source.lower():
            return "Adverse Media"
        else:
            return match.get("list_type", "Unknown")
    
    def _generate_alert_title(self, entity: MonitoredEntity, match: Dict[str, Any], alert_type: AlertType) -> str:
        """Generate alert title."""
        if alert_type == AlertType.NEW_MATCH:
            return f"New match found for {entity.name}"
        elif alert_type == AlertType.SCORE_INCREASE:
            return f"Match score increased for {entity.name}"
        else:
            return f"Alert for {entity.name}"
    
    def _generate_alert_description(self, entity: MonitoredEntity, match: Dict[str, Any], match_score: float) -> str:
        """Generate alert description."""
        return f"Entity '{entity.name}' matched with '{match.get('name', '')}' with a score of {match_score:.1f}%. " \
               f"Data source: {match.get('data_source', 'Unknown')}. " \
               f"Please review this match to determine if further action is required."
    
    def _generate_risk_assessment(self, match: Dict[str, Any], match_score: float) -> str:
        """Generate risk assessment text."""
        risk_level = "HIGH" if match_score >= 90 else "MEDIUM" if match_score >= 80 else "LOW"
        
        assessment = f"Risk Level: {risk_level} (Score: {match_score:.1f}%)\n\n"
        
        # Add details about the match
        if match.get("sanctions_lists"):
            assessment += f"Sanctions Lists: {', '.join(match.get('sanctions_lists', []))}\n"
        
        if match.get("birth_date"):
            assessment += f"Birth Date: {match.get('birth_date')}\n"
        
        if match.get("nationality"):
            assessment += f"Nationality: {', '.join(match.get('nationality', []))}\n"
        
        if match.get("addresses"):
            assessment += f"Known Addresses: {len(match.get('addresses', []))} locations\n"
        
        assessment += "\nRecommended Actions:\n"
        if match_score >= 90:
            assessment += "- Immediate review required\n- Consider transaction blocking\n- Escalate to compliance team"
        elif match_score >= 80:
            assessment += "- Review within 24 hours\n- Enhanced due diligence recommended\n- Document review decision"
        else:
            assessment += "- Standard review process\n- Consider additional screening\n- Monitor for updates"
        
        return assessment