"""
Moroccan Entities Service

This service provides access to a custom dataset of Moroccan politically exposed persons (PEPs)
and key entities for enhanced local screening.
"""

from typing import List, Dict, Any, Optional, Tuple
import json
import re
import os
import unicodedata
from difflib import SequenceMatcher
from datetime import datetime
from pathlib import Path
import logging

try:
    from Levenshtein import ratio as _levenshtein_ratio
except ImportError:
    def _levenshtein_ratio(a: str, b: str) -> float:
        return SequenceMatcher(None, a, b).ratio()

_TOKEN_SPLIT_RE = re.compile(r"[\s,.\-_/()'\"]+")


def _normalize_text(text: str) -> str:
    """Lowercase and strip Latin diacritics while preserving Arabic/non-Latin scripts."""
    nfkd = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return stripped.lower().strip()


class MoroccanEntitiesService:
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.datasets_dir = self._find_datasets_dir()
        self.jsonl_file_path = os.path.join(self.datasets_dir, "moroccan-entities.jsonl") if self.datasets_dir else None
        self.entities = []
        self._search_index: List[List[Tuple[str, str, Tuple[str, ...]]]] = []
        self.last_modified = None
        self._load_entities_from_file()
    
    def _find_datasets_dir(self) -> Optional[str]:
        """Find the custom-datasets directory"""
        possible_dirs = [
            "/app/custom-datasets",  # Docker path
            "custom-datasets",       # Relative path
            "../custom-datasets",    # Parent dir
            "../../custom-datasets"  # Two levels up
        ]
        for d in possible_dirs:
            if os.path.isdir(d):
                self.logger.info(f"Found custom-datasets directory at: {d}")
                return d
        self.logger.warning("custom-datasets directory not found, using fallback hardcoded data")
        return None

    def _get_active_jsonl_files(self) -> List[str]:
        """Return all active *.jsonl files in custom-datasets/ (excluding backups/old/raw duplicates)"""
        if not self.datasets_dir or not os.path.isdir(self.datasets_dir):
            return []
        ignored_suffixes = ("-old.jsonl", "-backup.jsonl")
        ignored_names = {"moroccan_councillors.jsonl"}
        files = []
        for name in sorted(os.listdir(self.datasets_dir)):
            if not name.endswith(".jsonl"):
                continue
            if name in ignored_names or name.endswith(ignored_suffixes):
                continue
            full_path = os.path.join(self.datasets_dir, name)
            if os.path.isfile(full_path) and os.path.getsize(full_path) > 0:
                files.append(full_path)
        return files
    
    def _load_entities_from_file(self):
        """Load entities from all active JSONL files in custom-datasets/ (hot-reloads on change)"""
        active_files = self._get_active_jsonl_files()
        if not active_files:
            self.logger.warning("No active JSONL files available, using hardcoded fallback data")
            self.entities = self._load_fallback_entities()
            self._build_search_index()
            return
        
        try:
            current_signature = tuple((p, os.path.getmtime(p)) for p in active_files)
            
            # Only reload if files were added, removed, or modified
            if self.last_modified is not None and current_signature == self.last_modified:
                return
            
            self.logger.info(f"Loading entities from {len(active_files)} custom JSONL file(s): {[os.path.basename(p) for p in active_files]}")
            entities = []
            seen_ids = set()
            
            for file_path in active_files:
                default_dataset = Path(file_path).stem.replace("-", "_")
                with open(file_path, 'r', encoding='utf-8') as f:
                    for line_num, line in enumerate(f, 1):
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            entity_data = json.loads(line)
                            ent_id = entity_data.get("id")
                            if ent_id and ent_id in seen_ids:
                                continue
                            if ent_id:
                                seen_ids.add(ent_id)
                            if not entity_data.get("datasets"):
                                entity_data["datasets"] = [default_dataset]
                            enhanced_entity = self._enhance_jsonl_entity(entity_data)
                            entities.append(enhanced_entity)
                        except json.JSONDecodeError as e:
                            self.logger.error(f"Invalid JSON in {file_path} line {line_num}: {e}")
                            continue
            
            self.entities = entities
            self._build_search_index()
            self.last_modified = current_signature
            self.logger.info(f"Successfully loaded {len(entities)} entities from {len(active_files)} JSONL file(s)")
            
        except Exception as e:
            self.logger.error(f"Failed to load JSONL files: {e}")
            if not self.entities:
                self.entities = self._load_fallback_entities()
                self._build_search_index()

    def _build_search_index(self) -> None:
        """Pre-normalize entity names & aliases for fast in-memory fuzzy search."""
        index: List[List[Tuple[str, str, Tuple[str, ...]]]] = []
        for entity in self.entities:
            props = entity.get("properties") or {}
            raw_names = (
                (props.get("name") or [])
                + (props.get("alias") or [])
                + (props.get("weakAlias") or [])
                + (props.get("previousName") or [])
            )
            entries: List[Tuple[str, str, Tuple[str, ...]]] = []
            seen = set()
            for raw in raw_names:
                if not isinstance(raw, str):
                    continue
                norm = _normalize_text(raw)
                if not norm or norm in seen:
                    continue
                seen.add(norm)
                tokens = tuple(t for t in _TOKEN_SPLIT_RE.split(norm) if len(t) >= 2)
                nospace = "".join(tokens)
                entries.append((norm, nospace, tokens))
            index.append(entries)
        self._search_index = index
    
    def _enhance_jsonl_entity(self, entity_data: Dict[str, Any]) -> Dict[str, Any]:
        """Convert JSONL entity to full FollowTheMoney structure"""
        properties = entity_data.get("properties", {})
        
        # Create caption from name and weakAlias
        names = properties.get("name", [])
        aliases = properties.get("weakAlias", [])
        primary_name = names[0] if names else entity_data.get("id", "")
        alias_text = f" ({aliases[0]})" if aliases else ""
        caption = f"{primary_name}{alias_text}"
        
        # Determine risk level and scores
        risk_level = properties.get("riskLevel", ["MEDIUM"])[0] if properties.get("riskLevel") else "MEDIUM"
        
        # Calculate scores based on risk level and entity type
        base_score = {"HIGH": 0.95, "MEDIUM": 0.75, "LOW": 0.60}.get(risk_level, 0.75)
        morocco_risk_score = {"HIGH": 85, "MEDIUM": 60, "LOW": 35}.get(risk_level, 60)
        
        # Enhanced entity structure
        enhanced = {
            "id": entity_data.get("id"),
            "schema": entity_data.get("schema", "Person"),
            "caption": caption,
            "properties": properties,
            "datasets": entity_data.get("datasets") or ["moroccan_entities"],
            "referents": [],
            "target": True,
            "first_seen": datetime.now().isoformat(),
            "last_seen": datetime.now().isoformat(),
            "last_change": datetime.now().isoformat(),
            "score": base_score,
            "risk_level": risk_level,
            "morocco_risk_score": morocco_risk_score,
            "recommended_action": self._get_recommended_action(risk_level, properties)
        }
        
        return enhanced
    
    def _get_recommended_action(self, risk_level: str, properties: Dict[str, Any]) -> str:
        """Generate recommended action based on risk level and entity properties"""
        if risk_level == "HIGH":
            return "Enhanced Due Diligence Required - High Risk Entity"
        elif risk_level == "MEDIUM":
            if "role.pep" in properties.get("topics", []):
                return "Enhanced Due Diligence Required - PEP"
            return "Standard Due Diligence Required - Medium Risk"
        else:
            return "Standard Processing - Low Risk Entity"
    
    def _load_fallback_entities(self) -> List[Dict[str, Any]]:
        """Fallback hardcoded entities when JSONL file is not available"""
        return [
            {
                "id": "ma-person-example",
                "schema": "Person",
                "caption": "مثال شخص (Example Person)",
                "properties": {
                    "name": ["مثال شخص", "Example Person"],
                    "birthDate": ["1980-01-01"],
                    "nationality": ["ma"],
                    "citizenship": ["ma"],
                    "country": ["ma"],
                    "topics": ["role.pep"],
                    "position": ["Sample Government Position"],
                    "notes": ["Example fallback entity"],
                    "sourceUrl": ["https://example.com"],
                    "classification": ["Example classification"]
                },
                "datasets": ["moroccan_entities"],
                "referents": [],
                "target": True,
                "first_seen": "2025-08-06T16:00:00",
                "last_seen": "2025-08-06T16:00:00",
                "last_change": "2025-08-06T16:00:00",
                "score": 0.75,
                "risk_level": "MEDIUM",
                "morocco_risk_score": 60,
                "recommended_action": "Enhanced Due Diligence Required - Example Entity"
            }
        ]
    
    def search_entities(self, query: str, schema_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Search Moroccan entities by query (legacy method)
        
        Args:
            query: Search query string
            schema_filter: Optional schema filter (Person, Company, etc.)
            
        Returns:
            List of matching entities with scores
        """
        return self.search_entities_enhanced(query, schema_filter=schema_filter)
    
    def search_entities_enhanced(self, query: str, schema_filter: Optional[str] = None, 
                               risk_level: Optional[List[str]] = None,
                               political_party: Optional[str] = None,
                               region: Optional[str] = None,
                               position_type: Optional[str] = None,
                               mandate_year: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Enhanced search with comprehensive filtering for Moroccan entities
        
        Args:
            query: Search query string
            schema_filter: Optional schema filter (Person, Company, etc.)
            risk_level: Filter by risk levels (HIGH, MEDIUM, LOW)
            political_party: Filter by political party
            region: Filter by region
            position_type: Filter by position type (parliament, regional, municipal)
            mandate_year: Filter by mandate year
            
        Returns:
            List of matching entities with scores
        """
        # Check for file updates before searching (hot-reload)
        self._load_entities_from_file()
        
        if not query or len(query.strip()) < 2:
            return []
        
        query_norm = _normalize_text(query)
        query_tokens = [t for t in _TOKEN_SPLIT_RE.split(query_norm) if len(t) >= 2]
        query_nospace = "".join(query_tokens)
        results = []

        if len(self._search_index) != len(self.entities):
            self._build_search_index()

        for idx, entity in enumerate(self.entities):
            # Apply schema filter
            if schema_filter and entity.get("schema") != schema_filter:
                continue
            
            # Apply Morocco-specific filters
            if not self._passes_moroccan_filters(entity, risk_level, political_party, 
                                               region, position_type, mandate_year):
                continue
                
            # Calculate relevance score (exact + prefix + Levenshtein fuzzy)
            score = self._calculate_relevance_score(
                entity,
                query_norm,
                indexed_names=self._search_index[idx],
                query_tokens=query_tokens,
                query_nospace=query_nospace,
            )
            if score > 0.3:  # Minimum relevance threshold
                entity_copy = entity.copy()
                entity_copy["score"] = score
                results.append(entity_copy)
        
        # Sort by relevance score (descending)
        results.sort(key=lambda x: x.get("score", 0), reverse=True)
        return results
    
    def _calculate_relevance_score(
        self,
        entity: Dict[str, Any],
        query: str,
        indexed_names: Optional[List[Tuple[str, str, Tuple[str, ...]]]] = None,
        query_tokens: Optional[List[str]] = None,
        query_nospace: Optional[str] = None,
    ) -> float:
        """Calculate normalized relevance score (0.0 - 1.0) with Levenshtein fuzzy matching."""
        if indexed_names is None:
            properties = entity.get("properties", {})
            raw_names = (
                properties.get("name", [])
                + properties.get("alias", [])
                + properties.get("weakAlias", [])
                + properties.get("previousName", [])
            )
            indexed_names = []
            for name in raw_names:
                if isinstance(name, str):
                    norm = _normalize_text(name)
                    if norm:
                        toks = tuple(t for t in _TOKEN_SPLIT_RE.split(norm) if len(t) >= 2)
                        indexed_names.append((norm, "".join(toks), toks))

        if not indexed_names:
            return 0.0

        if query_tokens is None:
            query_tokens = [t for t in _TOKEN_SPLIT_RE.split(query) if len(t) >= 2]
        if query_nospace is None:
            query_nospace = "".join(query_tokens)

        q_nospace_len = len(query_nospace)
        best_score = 0.0

        for name_lower, name_nospace, name_tokens in indexed_names:
            if query == name_lower:
                return 1.0

            if query in name_lower:
                ratio = len(query) / max(len(name_lower), 1)
                best_score = max(best_score, min(0.98, 0.88 + 0.10 * ratio))
                continue

            if not query_tokens or not name_tokens:
                continue

            matched = 0.0
            for qt in query_tokens:
                qlen = len(qt)
                if qt in name_tokens:
                    matched += 1.0
                    continue

                best_tok = 0.0
                max_len_diff = max(2, qlen // 2)
                for nt in name_tokens:
                    if qlen >= 3 and nt.startswith(qt):
                        best_tok = max(best_tok, 0.85)
                        continue
                    # Fast length + shared-character guard before Levenshtein
                    if qlen >= 3 and abs(qlen - len(nt)) <= max_len_diff:
                        # Cheap character-overlap prefilter: at least half of query chars must appear
                        if len(set(qt) & set(nt)) * 2 >= min(qlen, len(nt)):
                            sim = _levenshtein_ratio(qt, nt)
                            if sim >= 0.72:
                                best_tok = max(best_tok, sim * 0.92)
                matched += best_tok

            if matched > 0:
                coverage = matched / len(query_tokens)
                if coverage >= 0.99:
                    best_score = max(best_score, 0.86)
                elif len(query_tokens) == 1 and matched >= 0.65:
                    best_score = max(best_score, 0.78 * matched)
                elif len(query_tokens) > 1 and coverage >= 0.5:
                    best_score = max(best_score, 0.42 + 0.42 * coverage)

            # Joined-name fuzzy fallback (handles split/merged typos like 'BenAli' vs 'Ben Ali')
            if best_score < 0.75 and q_nospace_len >= 5 and name_nospace:
                nlen = len(name_nospace)
                if abs(q_nospace_len - nlen) <= max(3, q_nospace_len // 3):
                    full_sim = _levenshtein_ratio(query_nospace, name_nospace)
                    if full_sim >= 0.76:
                        best_score = max(best_score, full_sim * 0.90)

        if best_score == 0.0 and len(query) >= 4:
            properties = entity.get("properties", {})
            for field in ("position", "notes", "classification"):
                for val in properties.get(field, []):
                    if isinstance(val, str) and query in val.lower():
                        best_score = max(best_score, 0.42)
                        break

        return round(min(best_score, 1.0), 4)
    
    def _passes_moroccan_filters(self, entity: Dict[str, Any], 
                               risk_level: Optional[List[str]] = None,
                               political_party: Optional[str] = None,
                               region: Optional[str] = None,
                               position_type: Optional[str] = None,
                               mandate_year: Optional[str] = None) -> bool:
        """Check if entity passes Morocco-specific filters"""
        
        properties = entity.get("properties", {})
        
        # Risk level filter
        if risk_level and entity.get("risk_level") not in risk_level:
            return False
        
        # Political party filter
        if political_party:
            entity_parties = [p.lower() for p in properties.get("politicalParty", [])]
            party_search = political_party.lower()
            if not any(party_search in party or party in party_search for party in entity_parties):
                # Also check party abbreviations
                party_abbrevs = [abbrev for abbrev, full in self.party_mappings.items() 
                               if party_search in full.lower() or full.lower() in party_search]
                if not any(abbrev.lower() in entity_parties for abbrev in party_abbrevs):
                    return False
        
        # Region filter
        if region:
            entity_regions = [r.lower() for r in properties.get("region", [])]
            region_search = region.lower()
            if not any(region_search in reg or reg in region_search for reg in entity_regions):
                return False
        
        # Position type filter (parliament, regional, municipal)
        if position_type:
            datasets = entity.get("datasets", [])
            if position_type.lower() == "parliament":
                if not any("parliament" in ds for ds in datasets):
                    return False
            elif position_type.lower() == "regional":
                if not any("regional" in ds for ds in datasets):
                    return False
            elif position_type.lower() == "municipal" or position_type.lower() == "communal":
                if not any("communal" in ds for ds in datasets):
                    return False
        
        # Mandate year filter
        if mandate_year:
            entity_mandates = properties.get("mandate", [])
            if mandate_year not in entity_mandates:
                # Also check if year appears in dataset names
                datasets = entity.get("datasets", [])
                if not any(mandate_year in ds for ds in datasets):
                    return False
        
        return True
    
    def _fuzzy_match(self, query: str, text: str) -> bool:
        """Simple fuzzy matching for names"""
        # Remove common words and characters
        query_clean = re.sub(r'[^a-zA-Z0-9\u0600-\u06FF]', ' ', query).strip()
        text_clean = re.sub(r'[^a-zA-Z0-9\u0600-\u06FF]', ' ', text).strip()
        
        query_words = [w for w in query_clean.split() if len(w) > 2]
        text_words = [w for w in text_clean.split() if len(w) > 2]
        
        if not query_words or not text_words:
            return False
            
        matches = 0
        for qword in query_words:
            for tword in text_words:
                if qword in tword or tword in qword:
                    matches += 1
                    break
                    
        return matches >= len(query_words) * 0.6  # 60% of query words should match
    
    def get_entity_by_id(self, entity_id: str) -> Optional[Dict[str, Any]]:
        """Get a specific entity by ID"""
        for entity in self.entities:
            if entity.get("id") == entity_id:
                return entity
        return None
    
    def get_all_entities(self) -> List[Dict[str, Any]]:
        """Get all Moroccan entities"""
        return self.entities.copy()

# Global instance
moroccan_entities_service = MoroccanEntitiesService()