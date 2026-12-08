import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import {
  ResponsiveContainer,
  ScatterChart,
  Scatter,
  XAxis,
  YAxis,
  ZAxis,
  CartesianGrid,
  Tooltip as RechartsTooltip,
  Cell,
  ReferenceLine,
} from 'recharts';
import { MapContainer, TileLayer, CircleMarker, Popup, useMap } from 'react-leaflet';
import 'leaflet/dist/leaflet.css';
import cytoscape, { Core } from 'cytoscape';
import {
  Map as MapIcon,
  Grid,
  Share2,
  RefreshCw,
  Filter,
  Building2,
  AlertTriangle,
  Shield,
  Users,
  Globe,
  Search,
  ZoomIn,
  ZoomOut,
  Maximize2,
  X,
  Eye,
  Compass,
  Link2,
  UserPlus,
} from 'lucide-react';
import EntityProfile from './EntityProfile';

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface RiskMatrixEntity {
  id: number;
  denomination: string;
  commercial_name?: string | null;
  category?: string | null;
  city?: string | null;
  region?: string | null;
  status?: string | null;
  compliance_rating?: string | null;
  inherent_risk: number;
  risk_management_device: number;
  dmr_score: number;
  net_risk: number;
  risk_level: 'low' | 'medium' | 'high' | 'critical';
  inherent_band: string;
  dmr_band: string;
  matrix_cell: string;
  domain_scores: Record<string, number>;
  scoring_period?: string | null;
  scoring_date?: string | null;
  has_scores: boolean;
  pep_exposure: boolean;
  high_risk_countries_exposure: number;
  suspicious_transactions_reported: number;
  directors_count: number;
  lbc_contacts_count: number;
}

interface MatrixCell {
  inherent_level: string;
  dmr_level: string;
  cell_key: string;
  severity: 'low' | 'medium' | 'high' | 'critical';
  count: number;
  avg_net_risk: number;
  entity_ids: number[];
  entities: Array<{
    id: number;
    denomination: string;
    net_risk: number;
    risk_level: string;
  }>;
}

interface RiskMatrixResponse {
  entities: RiskMatrixEntity[];
  matrix_4x4: {
    inherent_levels: string[];
    dmr_levels: string[];
    dmr_band_labels: Record<string, string>;
    cells: MatrixCell[];
  };
  risk_level_breakdown: Record<string, number>;
  kpis: {
    total_entities: number;
    scored_entities: number;
    avg_inherent_risk: number;
    avg_dmr_score: number;
    avg_net_risk: number;
    low_count: number;
    medium_count: number;
    high_count: number;
    critical_count: number;
    high_or_critical_pct: number;
    pep_exposed_count: number;
    overdue_inspections_count: number;
  };
  available_filters: {
    categories: string[];
    cities: string[];
    statuses: string[];
    compliance_ratings: string[];
    scoring_periods: string[];
    risk_levels: string[];
  };
}

interface GeoCity {
  city: string;
  region: string;
  lat: number;
  lng: number;
  entity_count: number;
  avg_net_risk: number;
  max_net_risk: number;
  risk_level: 'low' | 'medium' | 'high' | 'critical';
  pep_exposed_count: number;
  high_risk_count: number;
  critical_count: number;
  open_alerts_count: number;
  avg_high_risk_countries_exposure: number;
  entities: Array<{
    id: number;
    denomination: string;
    category?: string | null;
    net_risk: number;
    risk_level: string;
    pep_exposure: boolean;
    open_alerts_count: number;
  }>;
}

interface GeographicResponse {
  cities: GeoCity[];
  regions: Array<{
    region: string;
    entity_count: number;
    avg_net_risk: number;
    risk_level: string;
    pep_exposed_count: number;
    high_risk_count: number;
    open_alerts_count: number;
    cities: string[];
  }>;
  cross_border_exposure: {
    entities_exposed_count: number;
    avg_exposure_pct: number;
    max_exposure_pct: number;
    top_exposed_entities: Array<{
      entity_id: number;
      denomination: string;
      city: string;
      category?: string | null;
      high_risk_countries_exposure: number;
      foreign_clients_ratio: number;
      net_risk: number;
      risk_level: string;
    }>;
    nationalities: Array<{
      country: string;
      monitored_entities_count: number;
      alerts_count: number;
      total_hits: number;
    }>;
  };
  summary: {
    total_cities: number;
    total_regions: number;
    total_entities_mapped: number;
    total_pep_exposed: number;
    total_open_alerts: number;
    highest_risk_city?: string | null;
    highest_risk_city_score: number;
  };
}

interface NetworkNode {
  id: string;
  type: 'entity' | 'director' | 'lbc_contact' | 'alert' | 'monitored_entity';
  label: string;
  subtitle?: string;
  entity_id?: number;
  alert_id?: number;
  risk_level?: string;
  net_risk?: number;
  inherent_risk?: number;
  dmr_score?: number;
  city?: string;
  category?: string;
  compliance_rating?: string;
  pep_exposure?: boolean;
  is_pep?: boolean;
  is_shared?: boolean;
  shared_entity_count?: number;
  sanctions_screening_status?: string;
  has_criminal_record?: boolean;
  positions?: Array<{
    entity_id: number;
    entity_name: string;
    position_title: string;
    is_effective_director: boolean;
  }>;
  email?: string;
  phone?: string;
  certification_status?: string;
  training_status?: string;
  severity?: string;
  alert_category?: string;
  match_score?: number;
  data_source?: string;
  open_alerts_count?: number;
  is_focus?: boolean;
  risk_flags?: string[];
}

interface NetworkEdge {
  id: string;
  source: string;
  target: string;
  type: string;
  label: string;
  is_shared_link?: boolean;
  is_pep_link?: boolean;
  severity?: string;
}

interface NetworkResponse {
  nodes: NetworkNode[];
  edges: NetworkEdge[];
  shared_directors: Array<{
    node_id: string;
    full_name: string;
    is_pep: boolean;
    entity_count: number;
    entities: Array<{ entity_id: number; denomination: string; position: string }>;
  }>;
  focus_entity_id?: number | null;
  stats: {
    total_nodes: number;
    total_edges: number;
    entity_count: number;
    director_count: number;
    lbc_contact_count: number;
    alert_count: number;
    monitored_entity_count: number;
    shared_directors_count: number;
    pep_links_count: number;
    active_alerts_count: number;
  };
}

// ---------------------------------------------------------------------------
// Helpers & Constants
// ---------------------------------------------------------------------------

const RISK_HEX: Record<string, string> = {
  low: '#10b981',
  medium: '#f59e0b',
  high: '#f97316',
  critical: '#ef4444',
};

const RISK_BADGE: Record<string, string> = {
  low: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  medium: 'bg-amber-100 text-amber-800 border-amber-200',
  high: 'bg-orange-100 text-orange-800 border-orange-200',
  critical: 'bg-red-100 text-red-800 border-red-200',
};

const CELL_BG: Record<string, string> = {
  low: 'bg-emerald-50 hover:bg-emerald-100 border-emerald-200 text-emerald-900',
  medium: 'bg-amber-50 hover:bg-amber-100 border-amber-200 text-amber-900',
  high: 'bg-orange-50 hover:bg-orange-100 border-orange-200 text-orange-900',
  critical: 'bg-red-50 hover:bg-red-100 border-red-200 text-red-900',
};

const formatCategory = (cat?: string | null) =>
  cat ? cat.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()) : 'N/A';

const MapRecenter: React.FC<{ center: [number, number]; zoom: number }> = ({ center, zoom }) => {
  const map = useMap();
  useEffect(() => {
    map.setView(center, zoom, { animate: true });
  }, [center, zoom, map]);
  return null;
};

// ---------------------------------------------------------------------------
// Cytoscape Network Sub-Component
// ---------------------------------------------------------------------------

interface NetworkCanvasProps {
  data: NetworkResponse;
  layoutName: 'cose' | 'concentric' | 'breadthfirst' | 'grid';
  searchQuery: string;
  onSelectNode: (node: NetworkNode | null) => void;
}

const NetworkGraphCanvas: React.FC<NetworkCanvasProps> = ({
  data,
  layoutName,
  searchQuery,
  onSelectNode,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);

  useEffect(() => {
    if (!containerRef.current) return;

    const elements = [
      ...data.nodes.map((n) => ({
        data: {
          ...n,
          id: n.id,
          label: n.label.length > 24 ? `${n.label.slice(0, 22)}…` : n.label,
          fullLabel: n.label,
          riskColor: n.risk_level ? RISK_HEX[n.risk_level] || '#0284c7' : '#0284c7',
        },
      })),
      ...data.edges.map((e) => ({
        data: {
          ...e,
          id: e.id,
          source: e.source,
          target: e.target,
          label: e.label,
        },
      })),
    ];

    const cy = cytoscape({
      container: containerRef.current,
      elements,
      style: [
        {
          selector: 'node',
          style: {
            label: 'data(label)',
            'font-size': 10,
            'font-weight': 600,
            color: '#1e293b',
            'text-valign': 'bottom',
            'text-margin-y': 6,
            'text-wrap': 'wrap',
            'text-max-width': '110px',
            'background-color': '#0284c7',
            width: 34,
            height: 34,
            'border-width': 2,
            'border-color': '#ffffff',
          },
        },
        {
          selector: 'node[type = "entity"]',
          style: {
            shape: 'round-rectangle',
            width: 44,
            height: 36,
            'background-color': '#0ea5e9',
            'border-width': 3,
            'border-color': 'data(riskColor)',
          },
        },
        {
          selector: 'node[type = "entity"][?is_focus]',
          style: {
            width: 54,
            height: 44,
            'border-width': 4,
            'background-color': '#0369a1',
          },
        },
        {
          selector: 'node[type = "director"]',
          style: {
            shape: 'ellipse',
            'background-color': '#8b5cf6',
            'border-color': '#ede9fe',
            width: 32,
            height: 32,
          },
        },
        {
          selector: 'node[type = "director"][?is_shared]',
          style: {
            'background-color': '#7c3aed',
            'border-width': 4,
            'border-color': '#f59e0b',
            width: 38,
            height: 38,
          },
        },
        {
          selector: 'node[type = "director"][?is_pep]',
          style: {
            'border-width': 4,
            'border-color': '#ef4444',
          },
        },
        {
          selector: 'node[type = "lbc_contact"]',
          style: {
            shape: 'diamond',
            'background-color': '#10b981',
            'border-color': '#d1fae5',
            width: 32,
            height: 32,
          },
        },
        {
          selector: 'node[type = "alert"]',
          style: {
            shape: 'triangle',
            'background-color': '#ef4444',
            'border-color': '#fee2e2',
            width: 34,
            height: 34,
          },
        },
        {
          selector: 'node[type = "monitored_entity"]',
          style: {
            shape: 'hexagon',
            'background-color': '#64748b',
            'border-color': '#e2e8f0',
            width: 32,
            height: 32,
          },
        },
        {
          selector: 'node:selected',
          style: {
            'overlay-color': '#0284c7',
            'overlay-opacity': 0.2,
            'overlay-padding': 6,
          },
        },
        {
          selector: 'node.dimmed',
          style: {
            opacity: 0.2,
          },
        },
        {
          selector: 'node.highlighted',
          style: {
            'border-width': 4,
            'border-color': '#0284c7',
          },
        },
        {
          selector: 'edge',
          style: {
            width: 1.8,
            'line-color': '#cbd5e1',
            'target-arrow-color': '#cbd5e1',
            'target-arrow-shape': 'triangle',
            'curve-style': 'bezier',
            label: 'data(label)',
            'font-size': 8,
            color: '#64748b',
            'text-rotation': 'autorotate',
            'text-background-color': '#ffffff',
            'text-background-opacity': 0.85,
            'text-background-padding': '2px',
          },
        },
        {
          selector: 'edge[?is_shared_link]',
          style: {
            width: 2.8,
            'line-color': '#f59e0b',
            'target-arrow-color': '#f59e0b',
            'line-style': 'dashed',
          },
        },
        {
          selector: 'edge[type = "sanctions_alert"], edge[type = "compliance_alert"]',
          style: {
            width: 2.2,
            'line-color': '#ef4444',
            'target-arrow-color': '#ef4444',
          },
        },
        {
          selector: 'edge[type = "lbc_contact"]',
          style: {
            'line-color': '#10b981',
            'target-arrow-color': '#10b981',
          },
        },
      ],
      layout: {
        name: layoutName,
        animate: false,
        padding: 36,
      } as any,
      minZoom: 0.25,
      maxZoom: 3,
    });

    cy.on('tap', 'node', (evt) => {
      const nodeId = evt.target.id();
      const matched = data.nodes.find((n) => n.id === nodeId) || null;
      onSelectNode(matched);
    });

    cy.on('tap', (evt) => {
      if (evt.target === cy) {
        onSelectNode(null);
      }
    });

    cyRef.current = cy;

    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [data, layoutName, onSelectNode]);

  // Search highlight & focus
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.nodes().removeClass('dimmed highlighted');
    const q = searchQuery.trim().toLowerCase();
    if (!q) return;

    const matching = cy.nodes().filter((ele) => {
      const full = String(ele.data('fullLabel') || '').toLowerCase();
      const sub = String(ele.data('subtitle') || '').toLowerCase();
      const city = String(ele.data('city') || '').toLowerCase();
      return full.includes(q) || sub.includes(q) || city.includes(q);
    });

    if (matching.length > 0) {
      cy.nodes().not(matching).addClass('dimmed');
      matching.addClass('highlighted');
      cy.fit(matching, 80);
    }
  }, [searchQuery]);

  const handleZoom = (factor: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({
      level: cy.zoom() * factor,
      renderedPosition: {
        x: cy.width() / 2,
        y: cy.height() / 2,
      },
    });
  };

  const handleFit = () => {
    cyRef.current?.fit(undefined, 36);
  };

  return (
    <div className="relative w-full h-[520px] bg-slate-50 rounded-lg border border-slate-200 overflow-hidden">
      <div ref={containerRef} className="w-full h-full" />
      <div className="absolute top-3 right-3 flex flex-col gap-1.5 bg-white/95 p-1.5 rounded-lg border border-slate-200 shadow-sm">
        <button
          onClick={() => handleZoom(1.25)}
          className="p-1.5 text-slate-600 hover:bg-slate-100 rounded"
          title="Zoom In"
        >
          <ZoomIn className="w-4 h-4" />
        </button>
        <button
          onClick={() => handleZoom(0.8)}
          className="p-1.5 text-slate-600 hover:bg-slate-100 rounded"
          title="Zoom Out"
        >
          <ZoomOut className="w-4 h-4" />
        </button>
        <button
          onClick={handleFit}
          className="p-1.5 text-slate-600 hover:bg-slate-100 rounded"
          title="Fit Graph"
        >
          <Maximize2 className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
};

// ---------------------------------------------------------------------------
// Main CartographyDashboard Component
// ---------------------------------------------------------------------------

const CartographyDashboard: React.FC = () => {
  const [activeSubTab, setActiveSubTab] = useState<'risk' | 'geographic' | 'network'>('risk');

  // Shared filters across all 3 tabs
  const [categoryFilter, setCategoryFilter] = useState('');
  const [cityFilter, setCityFilter] = useState('');
  const [riskLevelFilter, setRiskLevelFilter] = useState('');
  const [scoringPeriodFilter, setScoringPeriodFilter] = useState('');
  const [complianceRatingFilter, setComplianceRatingFilter] = useState('');

  // Tab data states
  const [riskData, setRiskData] = useState<RiskMatrixResponse | null>(null);
  const [geoData, setGeoData] = useState<GeographicResponse | null>(null);
  const [networkData, setNetworkData] = useState<NetworkResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Interactive selections
  const [selectedMatrixCell, setSelectedMatrixCell] = useState<string | null>(null);
  const [profileEntityId, setProfileEntityId] = useState<number | null>(null);
  const [mapCenter, setMapCenter] = useState<[number, number]>([31.7917, -7.0926]);
  const [mapZoom, setMapZoom] = useState<number>(6);

  // Network tab controls
  const [networkEntityId, setNetworkEntityId] = useState<number | null>(null);
  const [networkLayout, setNetworkLayout] = useState<'cose' | 'concentric' | 'breadthfirst' | 'grid'>('cose');
  const [networkSearch, setNetworkSearch] = useState('');
  const [selectedNode, setSelectedNode] = useState<NetworkNode | null>(null);

  // Map Person to Entity modal state
  const [showMapPersonModal, setShowMapPersonModal] = useState(false);
  const [mapPersonSaving, setMapPersonSaving] = useState(false);
  const [mapPersonError, setMapPersonError] = useState('');
  const [mapPersonForm, setMapPersonForm] = useState({
    entity_id: '',
    role_kind: 'director' as 'director' | 'lbc_contact',
    full_name: '',
    position_title: 'Directeur Général',
    national_id: '',
    nationality: 'Morocco',
    is_effective_director: true,
    is_pep: false,
    sanctions_screening_status: 'pending',
    email: '',
    phone: '',
    is_primary_contact: true,
    is_compliance_officer: true,
  });

  const existingDirectorPeople = useMemo(() => {
    if (!networkData) return [];
    return networkData.nodes
      .filter((n) => n.type === 'director')
      .map((n) => ({
        full_name: n.label,
        national_id: (n as any).national_id || '',
        nationality: (n as any).nationality || 'Morocco',
        is_pep: Boolean(n.is_pep),
      }));
  }, [networkData]);

  const openMapPersonModal = (preselectedEntityId?: number | null) => {
    const defaultEntityId =
      preselectedEntityId ??
      networkEntityId ??
      riskData?.entities?.[0]?.id ??
      '';
    setMapPersonForm((prev) => ({
      ...prev,
      entity_id: defaultEntityId ? String(defaultEntityId) : '',
    }));
    setMapPersonError('');
    setShowMapPersonModal(true);
  };

  const handleMapPersonSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mapPersonForm.entity_id || !mapPersonForm.full_name.trim()) {
      setMapPersonError('Please select an entity and enter the person name.');
      return;
    }
    setMapPersonSaving(true);
    setMapPersonError('');
    try {
      const token = localStorage.getItem('access_token');
      const isDirector = mapPersonForm.role_kind === 'director';
      const url = isDirector
        ? `/api/v1/entities/${mapPersonForm.entity_id}/directors`
        : `/api/v1/entities/${mapPersonForm.entity_id}/lbc-contacts`;

      const body = isDirector
        ? {
            full_name: mapPersonForm.full_name.trim(),
            position_title: mapPersonForm.position_title.trim() || 'Director',
            national_id: mapPersonForm.national_id.trim() || null,
            nationality: mapPersonForm.nationality.trim() || null,
            is_effective_director: mapPersonForm.is_effective_director,
            is_pep: mapPersonForm.is_pep,
            sanctions_screening_status: mapPersonForm.sanctions_screening_status,
            appointment_date: new Date().toISOString(),
          }
        : {
            full_name: mapPersonForm.full_name.trim(),
            position_title: mapPersonForm.position_title.trim() || 'LBC/FT Contact',
            email: mapPersonForm.email.trim(),
            phone: mapPersonForm.phone.trim(),
            is_primary_contact: mapPersonForm.is_primary_contact,
            is_compliance_officer: mapPersonForm.is_compliance_officer,
            appointment_date: new Date().toISOString(),
          };

      const res = await fetch(url, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(body),
      });

      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(errBody?.detail || `Failed to map person (HTTP ${res.status})`);
      }

      setShowMapPersonModal(false);
      setMapPersonForm((prev) => ({
        ...prev,
        full_name: '',
        national_id: '',
        email: '',
        phone: '',
        is_pep: false,
      }));
      await fetchAllCartography();
      setActiveSubTab('network');
    } catch (err: any) {
      setMapPersonError(err.message || 'Failed to map person to entity');
    } finally {
      setMapPersonSaving(false);
    }
  };

  const fetchAllCartography = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const token = localStorage.getItem('access_token');
      const headers = { Authorization: `Bearer ${token}` };

      const riskParams = new URLSearchParams();
      const geoParams = new URLSearchParams();
      const netParams = new URLSearchParams();

      if (categoryFilter) {
        riskParams.append('category', categoryFilter);
        geoParams.append('category', categoryFilter);
        netParams.append('category', categoryFilter);
      }
      if (cityFilter) {
        riskParams.append('city', cityFilter);
        geoParams.append('city', cityFilter);
        netParams.append('city', cityFilter);
      }
      if (riskLevelFilter) {
        riskParams.append('risk_level', riskLevelFilter);
        geoParams.append('risk_level', riskLevelFilter);
        netParams.append('risk_level', riskLevelFilter);
      }
      if (scoringPeriodFilter) riskParams.append('scoring_period', scoringPeriodFilter);
      if (complianceRatingFilter) riskParams.append('compliance_rating', complianceRatingFilter);
      if (networkEntityId != null) netParams.append('entity_id', String(networkEntityId));

      const [riskRes, geoRes, netRes] = await Promise.all([
        fetch(`/api/v1/cartography/risk-matrix?${riskParams}`, { headers }),
        fetch(`/api/v1/cartography/geographic?${geoParams}`, { headers }),
        fetch(`/api/v1/cartography/network?${netParams}`, { headers }),
      ]);

      const responses = [
        { name: 'risk-matrix', res: riskRes },
        { name: 'geographic', res: geoRes },
        { name: 'network', res: netRes },
      ];

      if (responses.some((item) => item.res.status === 401 || item.res.status === 403)) {
        localStorage.removeItem('access_token');
        localStorage.removeItem('user');
        sessionStorage.setItem(
          'session_expired_notice',
          'Your session has expired. Please sign in again.'
        );
        window.location.reload();
        return;
      }

      const failed = responses.find((item) => !item.res.ok);
      if (failed) {
        const errBody = await failed.res.json().catch(() => ({}));
        const detail =
          typeof errBody?.detail === 'string' ? errBody.detail : '';
        throw new Error(
          detail
            ? `Failed to load cartography/${failed.name} (${failed.res.status}: ${detail})`
            : `Failed to load cartography/${failed.name} (HTTP ${failed.res.status})`
        );
      }

      const [rJson, gJson, nJson] = await Promise.all([
        riskRes.json(),
        geoRes.json(),
        netRes.json(),
      ]);

      setRiskData(rJson);
      setGeoData(gJson);
      setNetworkData(nJson);
    } catch (err: any) {
      setError(err.message || 'Unable to load cartography data');
    } finally {
      setLoading(false);
    }
  }, [
    categoryFilter,
    cityFilter,
    riskLevelFilter,
    scoringPeriodFilter,
    complianceRatingFilter,
    networkEntityId,
  ]);

  useEffect(() => {
    fetchAllCartography();
  }, [fetchAllCartography]);

  const filteredRiskEntities = useMemo(() => {
    if (!riskData) return [];
    if (!selectedMatrixCell) return riskData.entities;
    return riskData.entities.filter((e) => e.matrix_cell === selectedMatrixCell);
  }, [riskData, selectedMatrixCell]);

  const handleFocusInNetwork = (entityId: number) => {
    setNetworkEntityId(entityId);
    setSelectedNode(null);
    setActiveSubTab('network');
  };

  const resetFilters = () => {
    setCategoryFilter('');
    setCityFilter('');
    setRiskLevelFilter('');
    setScoringPeriodFilter('');
    setComplianceRatingFilter('');
    setSelectedMatrixCell(null);
    setNetworkEntityId(null);
  };

  const inherentRowsDesc = ['critical', 'high', 'medium', 'low'];
  const dmrColsAsc = ['low', 'medium', 'high', 'critical'];

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold text-slate-900 flex items-center gap-2.5">
            <Compass className="w-6 h-6 text-sky-600" />
            LBC/FT Cartography
          </h2>
          <p className="text-sm text-slate-600">
            Cartographie des risques (Inherent vs. DMR), Moroccan geographic risk map, and entity
            relationship network
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 self-start md:self-auto">
          <button
            onClick={() => openMapPersonModal()}
            disabled={!riskData?.entities?.length}
            className="inline-flex items-center gap-2 px-3.5 py-2 bg-sky-600 text-white rounded-lg text-sm font-medium hover:bg-sky-700 disabled:opacity-50 shadow-sm"
            title={!riskData?.entities?.length ? 'Create a supervised entity first in Sanctioned Entities' : 'Link a director or LBC contact to an entity'}
          >
            <UserPlus className="w-4 h-4" />
            Map Person to Entity
          </button>
          <button
            onClick={fetchAllCartography}
            disabled={loading}
            className="inline-flex items-center gap-2 px-3.5 py-2 bg-white border border-slate-200 text-slate-700 rounded-lg text-sm font-medium hover:bg-slate-50 shadow-sm"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh Data
          </button>
        </div>
      </div>

      {/* Shared Filter Bar */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-500 uppercase tracking-wider mr-1">
            <Filter className="w-3.5 h-3.5" />
            Filters
          </div>

          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="text-sm border border-slate-300 rounded-lg px-3 py-1.5 bg-white text-slate-700"
          >
            <option value="">All Categories</option>
            {(riskData?.available_filters.categories || [
              'insurance_company',
              'reinsurance_company',
              'insurance_intermediary',
              'broker',
              'agent',
            ]).map((cat) => (
              <option key={cat} value={cat}>
                {formatCategory(cat)}
              </option>
            ))}
          </select>

          <select
            value={cityFilter}
            onChange={(e) => setCityFilter(e.target.value)}
            className="text-sm border border-slate-300 rounded-lg px-3 py-1.5 bg-white text-slate-700"
          >
            <option value="">All Cities</option>
            {(riskData?.available_filters.cities || []).map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <select
            value={riskLevelFilter}
            onChange={(e) => setRiskLevelFilter(e.target.value)}
            className="text-sm border border-slate-300 rounded-lg px-3 py-1.5 bg-white text-slate-700"
          >
            <option value="">All Risk Levels</option>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="critical">Critical</option>
          </select>

          {activeSubTab === 'risk' && (
            <>
              <select
                value={complianceRatingFilter}
                onChange={(e) => setComplianceRatingFilter(e.target.value)}
                className="text-sm border border-slate-300 rounded-lg px-3 py-1.5 bg-white text-slate-700"
              >
                <option value="">All Ratings</option>
                {(riskData?.available_filters.compliance_ratings || ['A', 'B', 'C', 'D']).map(
                  (r) => (
                    <option key={r} value={r}>
                      Rating {r}
                    </option>
                  )
                )}
              </select>

              {(riskData?.available_filters.scoring_periods.length || 0) > 0 && (
                <select
                  value={scoringPeriodFilter}
                  onChange={(e) => setScoringPeriodFilter(e.target.value)}
                  className="text-sm border border-slate-300 rounded-lg px-3 py-1.5 bg-white text-slate-700"
                >
                  <option value="">Latest Period</option>
                  {riskData?.available_filters.scoring_periods.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </select>
              )}
            </>
          )}

          {(categoryFilter ||
            cityFilter ||
            riskLevelFilter ||
            scoringPeriodFilter ||
            complianceRatingFilter ||
            selectedMatrixCell ||
            networkEntityId != null) && (
            <button
              onClick={resetFilters}
              className="text-xs font-medium text-sky-600 hover:text-sky-800 px-2.5 py-1.5 rounded-lg hover:bg-sky-50"
            >
              Reset all
            </button>
          )}
        </div>
      </div>

      {/* Navigation Tabs */}
      <div className="bg-white border border-slate-200 rounded-xl p-1.5 inline-flex flex-wrap gap-1 shadow-sm">
        <button
          onClick={() => setActiveSubTab('risk')}
          className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
            activeSubTab === 'risk'
              ? 'bg-sky-600 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <Grid className="w-4 h-4" />
          Risk Cartography (Cartographie des Risques)
        </button>
        <button
          onClick={() => setActiveSubTab('geographic')}
          className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
            activeSubTab === 'geographic'
              ? 'bg-sky-600 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <MapIcon className="w-4 h-4" />
          Geographic Map
        </button>
        <button
          onClick={() => setActiveSubTab('network')}
          className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
            activeSubTab === 'network'
              ? 'bg-sky-600 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <Share2 className="w-4 h-4" />
          Entity Network Graph
        </button>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg text-sm">
          {error}
        </div>
      )}

      {loading && !riskData ? (
        <div className="bg-white border border-slate-200 rounded-xl p-12 text-center text-slate-500">
          <RefreshCw className="w-6 h-6 animate-spin mx-auto mb-2 text-sky-600" />
          Loading LBC/FT Cartography...
        </div>
      ) : null}

      {/* =================================================================== */}
      {/* TAB 1: RISK CARTOGRAPHY (CARTOGRAPHIE DES RISQUES)                  */}
      {/* =================================================================== */}
      {activeSubTab === 'risk' && riskData && (
        <div className="space-y-6">
          {/* KPI Cards */}
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
            <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-500 uppercase">Entities</span>
                <Building2 className="w-4 h-4 text-sky-600" />
              </div>
              <div className="text-2xl font-bold text-slate-900 mt-1">
                {riskData.kpis.total_entities}
              </div>
              <div className="text-xs text-slate-500 mt-0.5">
                {riskData.kpis.scored_entities} formally scored
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-500 uppercase">Avg Net Risk</span>
                <AlertTriangle className="w-4 h-4 text-orange-500" />
              </div>
              <div className="text-2xl font-bold text-slate-900 mt-1">
                {riskData.kpis.avg_net_risk.toFixed(1)}
                <span className="text-sm font-normal text-slate-400"> / 100</span>
              </div>
              <div className="text-xs text-slate-500 mt-0.5">
                Inherent {riskData.kpis.avg_inherent_risk.toFixed(1)} · DMR{' '}
                {riskData.kpis.avg_dmr_score.toFixed(1)}
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-500 uppercase">
                  High &amp; Critical
                </span>
                <Shield className="w-4 h-4 text-red-500" />
              </div>
              <div className="text-2xl font-bold text-red-600 mt-1">
                {riskData.kpis.high_count + riskData.kpis.critical_count}
              </div>
              <div className="text-xs text-slate-500 mt-0.5">
                {riskData.kpis.high_or_critical_pct}% of portfolio ({riskData.kpis.critical_count}{' '}
                critical)
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-500 uppercase">PEP Exposed</span>
                <Users className="w-4 h-4 text-purple-600" />
              </div>
              <div className="text-2xl font-bold text-purple-700 mt-1">
                {riskData.kpis.pep_exposed_count}
              </div>
              <div className="text-xs text-slate-500 mt-0.5">Enhanced vigilance required</div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-500 uppercase">
                  Overdue Inspections
                </span>
                <Globe className="w-4 h-4 text-amber-600" />
              </div>
              <div className="text-2xl font-bold text-amber-600 mt-1">
                {riskData.kpis.overdue_inspections_count}
              </div>
              <div className="text-xs text-slate-500 mt-0.5">Past scheduled control due date</div>
            </div>
          </div>

          {/* Heatmap + Scatter Chart Grid */}
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
            {/* 4x4 Inherent Risk vs DMR Heatmap */}
            <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h3 className="text-base font-semibold text-slate-900">
                    4×4 Risk Matrix (Inherent Risk × DMR)
                  </h3>
                  <p className="text-xs text-slate-500">
                    Click any cell to filter entities below
                  </p>
                </div>
                {selectedMatrixCell && (
                  <button
                    onClick={() => setSelectedMatrixCell(null)}
                    className="text-xs text-sky-600 hover:underline font-medium"
                  >
                    Clear cell ({selectedMatrixCell})
                  </button>
                )}
              </div>

              <div className="overflow-x-auto">
                <div className="min-w-[420px]">
                  <div className="grid grid-cols-5 gap-2 mb-2 text-center text-[11px] font-semibold text-slate-500">
                    <div className="text-left pl-1">Inherent ↓ / DMR →</div>
                    {dmrColsAsc.map((dmr) => (
                      <div key={dmr} className="leading-tight">
                        <div className="capitalize text-slate-700">{dmr}</div>
                        <div className="text-[10px] font-normal text-slate-400">
                          {riskData.matrix_4x4.dmr_band_labels[dmr]}
                        </div>
                      </div>
                    ))}
                  </div>

                  {inherentRowsDesc.map((inh) => (
                    <div key={inh} className="grid grid-cols-5 gap-2 mb-2 items-stretch">
                      <div className="flex items-center text-xs font-semibold text-slate-700 capitalize pl-1">
                        {inh}
                      </div>
                      {dmrColsAsc.map((dmr) => {
                        const cell = riskData.matrix_4x4.cells.find(
                          (c) => c.inherent_level === inh && c.dmr_level === dmr
                        );
                        const key = `${inh}-${dmr}`;
                        const isSelected = selectedMatrixCell === key;
                        return (
                          <button
                            key={key}
                            onClick={() => setSelectedMatrixCell(isSelected ? null : key)}
                            className={`rounded-lg border p-3 text-center transition-all ${
                              CELL_BG[cell?.severity || 'low']
                            } ${isSelected ? 'ring-2 ring-sky-600 shadow-md scale-[1.02]' : ''}`}
                          >
                            <div className="text-xl font-bold">{cell?.count ?? 0}</div>
                            <div className="text-[10px] opacity-75">
                              {cell && cell.count > 0 ? `Avg ${cell.avg_net_risk}` : '—'}
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* Interactive Scatter / Bubble Chart */}
            <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
              <div className="flex items-center justify-between mb-3">
                <div>
                  <h3 className="text-base font-semibold text-slate-900">
                    Inherent Risk vs. DMR Scatter Plot
                  </h3>
                  <p className="text-xs text-slate-500">
                    Bubble size = Net Risk · Click any entity point to open its profile
                  </p>
                </div>
                <div className="flex items-center gap-2 text-[11px]">
                  {(['low', 'medium', 'high', 'critical'] as const).map((lvl) => (
                    <span key={lvl} className="inline-flex items-center gap-1 capitalize">
                      <span
                        className="w-2.5 h-2.5 rounded-full"
                        style={{ backgroundColor: RISK_HEX[lvl] }}
                      />
                      {lvl}
                    </span>
                  ))}
                </div>
              </div>

              {riskData.entities.length > 0 ? (
                <div className="h-[300px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <ScatterChart margin={{ top: 12, right: 20, bottom: 20, left: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis
                        type="number"
                        dataKey="inherent_risk"
                        name="Inherent Risk"
                        domain={[0, 100]}
                        tick={{ fontSize: 11, fill: '#64748b' }}
                        label={{
                          value: 'Inherent Risk Score (0–100)',
                          position: 'insideBottom',
                          offset: -10,
                          fontSize: 11,
                          fill: '#475569',
                        }}
                      />
                      <YAxis
                        type="number"
                        dataKey="dmr_score"
                        name="DMR Score"
                        domain={[0, 100]}
                        tick={{ fontSize: 11, fill: '#64748b' }}
                        label={{
                          value: 'DMR Control Score (0–100)',
                          angle: -90,
                          position: 'insideLeft',
                          fontSize: 11,
                          fill: '#475569',
                        }}
                      />
                      <ZAxis
                        type="number"
                        dataKey="net_risk"
                        range={[80, 420]}
                        name="Net Risk"
                      />
                      <ReferenceLine x={60} stroke="#f97316" strokeDasharray="4 4" />
                      <ReferenceLine y={60} stroke="#0ea5e9" strokeDasharray="4 4" />
                      <RechartsTooltip
                        cursor={{ strokeDasharray: '3 3' }}
                        content={({ active, payload }) => {
                          if (!active || !payload || !payload.length) return null;
                          const item = payload[0].payload as RiskMatrixEntity;
                          return (
                            <div className="bg-white border border-slate-200 rounded-lg p-3 shadow-lg text-xs space-y-1">
                              <div className="font-semibold text-slate-900">
                                {item.denomination}
                              </div>
                              <div className="text-slate-500">
                                {formatCategory(item.category)} · {item.city || 'N/A'}
                              </div>
                              <div className="grid grid-cols-3 gap-2 pt-1 border-t border-slate-100">
                                <div>
                                  <span className="text-slate-400">Inherent</span>
                                  <div className="font-semibold">{item.inherent_risk}</div>
                                </div>
                                <div>
                                  <span className="text-slate-400">DMR</span>
                                  <div className="font-semibold">{item.dmr_score}</div>
                                </div>
                                <div>
                                  <span className="text-slate-400">Net Risk</span>
                                  <div
                                    className="font-bold"
                                    style={{ color: RISK_HEX[item.risk_level] }}
                                  >
                                    {item.net_risk}
                                  </div>
                                </div>
                              </div>
                              <div className="text-[10px] text-sky-600 pt-1">
                                Click point to view Entity Profile
                              </div>
                            </div>
                          );
                        }}
                      />
                      <Scatter
                        name="Supervised Entities"
                        data={filteredRiskEntities}
                        onClick={(point: any) => {
                          if (point?.id) setProfileEntityId(point.id);
                        }}
                        className="cursor-pointer"
                      >
                        {filteredRiskEntities.map((entry) => (
                          <Cell
                            key={entry.id}
                            fill={RISK_HEX[entry.risk_level] || '#0284c7'}
                            fillOpacity={0.82}
                            stroke="#ffffff"
                            strokeWidth={1.5}
                          />
                        ))}
                      </Scatter>
                    </ScatterChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-[300px] flex flex-col items-center justify-center text-slate-400 text-sm">
                  <Building2 className="w-10 h-10 mb-2 opacity-50" />
                  No supervised entities match the current filters.
                </div>
              )}
            </div>
          </div>

          {/* Entity Risk Register Table */}
          <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                Supervised Entities Risk Register ({filteredRiskEntities.length})
              </h3>
              {selectedMatrixCell && (
                <span className="text-xs px-2.5 py-0.5 rounded-full bg-sky-50 text-sky-700 border border-sky-200">
                  Filtered by matrix cell: {selectedMatrixCell}
                </span>
              )}
            </div>
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-xs text-slate-500 uppercase">
                  <tr>
                    <th className="px-4 py-3 text-left font-semibold">Entity</th>
                    <th className="px-4 py-3 text-left font-semibold">Category</th>
                    <th className="px-4 py-3 text-left font-semibold">City</th>
                    <th className="px-4 py-3 text-right font-semibold">Inherent</th>
                    <th className="px-4 py-3 text-right font-semibold">DMR</th>
                    <th className="px-4 py-3 text-right font-semibold">Net Risk</th>
                    <th className="px-4 py-3 text-center font-semibold">Level</th>
                    <th className="px-4 py-3 text-right font-semibold">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredRiskEntities.map((ent) => (
                    <tr key={ent.id} className="hover:bg-slate-50">
                      <td className="px-4 py-3">
                        <div className="font-medium text-slate-900">{ent.denomination}</div>
                        <div className="text-xs text-slate-500 flex items-center gap-2">
                          <span>Rating: {ent.compliance_rating || '—'}</span>
                          {ent.pep_exposure && (
                            <span className="px-1.5 py-0.5 rounded bg-purple-100 text-purple-700 text-[10px] font-semibold">
                              PEP
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-slate-600">{formatCategory(ent.category)}</td>
                      <td className="px-4 py-3 text-slate-600">{ent.city || '—'}</td>
                      <td className="px-4 py-3 text-right font-mono text-slate-700">
                        {ent.inherent_risk.toFixed(1)}
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-slate-700">
                        {ent.dmr_score.toFixed(1)}
                      </td>
                      <td className="px-4 py-3 text-right font-mono font-bold text-slate-900">
                        {ent.net_risk.toFixed(1)}
                      </td>
                      <td className="px-4 py-3 text-center">
                        <span
                          className={`inline-block px-2 py-0.5 text-xs font-semibold rounded-full border uppercase ${
                            RISK_BADGE[ent.risk_level] || ''
                          }`}
                        >
                          {ent.risk_level}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        <button
                          onClick={() => setProfileEntityId(ent.id)}
                          className="inline-flex items-center gap-1 text-xs font-medium text-sky-600 hover:text-sky-800 mr-3"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          Profile
                        </button>
                        <button
                          onClick={() => handleFocusInNetwork(ent.id)}
                          className="inline-flex items-center gap-1 text-xs font-medium text-violet-600 hover:text-violet-800"
                        >
                          <Share2 className="w-3.5 h-3.5" />
                          Graph
                        </button>
                      </td>
                    </tr>
                  ))}
                  {filteredRiskEntities.length === 0 && (
                    <tr>
                      <td colSpan={8} className="px-4 py-8 text-center text-slate-400 text-sm">
                        No entities available for the selected filters.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* =================================================================== */}
      {/* TAB 2: GEOGRAPHIC MAP (MOROCCO + CROSS-BORDER EXPOSURE)             */}
      {/* =================================================================== */}
      {activeSubTab === 'geographic' && geoData && (
        <div className="space-y-5">
          {/* Geo Summary Strip */}
          <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
            <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="text-xs text-slate-500 uppercase">Cities Mapped</div>
              <div className="text-2xl font-bold text-slate-900 mt-1">
                {geoData.summary.total_cities}
              </div>
              <div className="text-xs text-slate-400">
                {geoData.summary.total_regions} regions
              </div>
            </div>
            <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="text-xs text-slate-500 uppercase">Mapped Entities</div>
              <div className="text-2xl font-bold text-slate-900 mt-1">
                {geoData.summary.total_entities_mapped}
              </div>
            </div>
            <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="text-xs text-slate-500 uppercase">Highest-Risk City</div>
              <div className="text-lg font-bold text-red-600 mt-1 truncate">
                {geoData.summary.highest_risk_city || 'N/A'}
              </div>
              <div className="text-xs text-slate-500">
                Avg Net Risk: {geoData.summary.highest_risk_city_score.toFixed(1)}
              </div>
            </div>
            <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="text-xs text-slate-500 uppercase">PEP Exposed</div>
              <div className="text-2xl font-bold text-purple-700 mt-1">
                {geoData.summary.total_pep_exposed}
              </div>
            </div>
            <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="text-xs text-slate-500 uppercase">Open City Alerts</div>
              <div className="text-2xl font-bold text-orange-600 mt-1">
                {geoData.summary.total_open_alerts}
              </div>
            </div>
          </div>

          {/* Map + Side Panel */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* Leaflet Map */}
            <div className="lg:col-span-8 bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="flex items-center justify-between mb-3">
                <div>
                  <h3 className="text-base font-semibold text-slate-900">
                    Morocco LBC/FT Risk Distribution
                  </h3>
                  <p className="text-xs text-slate-500">
                    Marker size reflects entity count · Color reflects average city net risk
                  </p>
                </div>
                <button
                  onClick={() => {
                    setMapCenter([31.7917, -7.0926]);
                    setMapZoom(6);
                  }}
                  className="text-xs text-sky-600 hover:text-sky-800 font-medium"
                >
                  Reset View
                </button>
              </div>

              <div className="h-[520px] w-full rounded-lg overflow-hidden border border-slate-200 z-0 relative">
                <MapContainer
                  center={mapCenter}
                  zoom={mapZoom}
                  scrollWheelZoom={true}
                  className="h-full w-full"
                >
                  <MapRecenter center={mapCenter} zoom={mapZoom} />
                  <TileLayer
                    attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>'
                    url="https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png"
                  />
                  {geoData.cities.map((c) => {
                    const radius = Math.min(34, Math.max(9, 7 + Math.sqrt(c.entity_count) * 6));
                    const color = RISK_HEX[c.risk_level] || '#0284c7';
                    return (
                      <CircleMarker
                        key={c.city}
                        center={[c.lat, c.lng]}
                        radius={radius}
                        pathOptions={{
                          color: '#ffffff',
                          weight: 2,
                          fillColor: color,
                          fillOpacity: 0.78,
                        }}
                      >
                        <Popup maxWidth={280}>
                          <div className="text-xs space-y-2 p-0.5">
                            <div className="flex items-center justify-between gap-2 border-b border-slate-100 pb-1.5">
                              <div>
                                <div className="font-bold text-slate-900 text-sm">{c.city}</div>
                                <div className="text-slate-500 text-[11px]">{c.region}</div>
                              </div>
                              <span
                                className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                                  RISK_BADGE[c.risk_level]
                                }`}
                              >
                                {c.risk_level}
                              </span>
                            </div>

                            <div className="grid grid-cols-2 gap-1.5 text-slate-700">
                              <div>
                                Entities: <strong>{c.entity_count}</strong>
                              </div>
                              <div>
                                Avg Net Risk: <strong>{c.avg_net_risk.toFixed(1)}</strong>
                              </div>
                              <div>
                                High/Crit: <strong>{c.high_risk_count}</strong>
                              </div>
                              <div>
                                PEP Exposed: <strong>{c.pep_exposed_count}</strong>
                              </div>
                              <div className="col-span-2">
                                Open Alerts: <strong className="text-red-600">{c.open_alerts_count}</strong>
                              </div>
                            </div>

                            {c.entities.length > 0 && (
                              <div className="pt-1.5 border-t border-slate-100">
                                <div className="font-semibold text-slate-600 mb-1">
                                  Top Entities:
                                </div>
                                <div className="space-y-1 max-h-28 overflow-y-auto">
                                  {c.entities.slice(0, 5).map((ent) => (
                                    <button
                                      key={ent.id}
                                      onClick={() => setProfileEntityId(ent.id)}
                                      className="w-full flex items-center justify-between text-left hover:bg-slate-50 px-1 py-0.5 rounded text-[11px]"
                                    >
                                      <span className="text-sky-700 font-medium truncate pr-2">
                                        {ent.denomination}
                                      </span>
                                      <span className="font-mono font-semibold text-slate-700">
                                        {ent.net_risk.toFixed(0)}
                                      </span>
                                    </button>
                                  ))}
                                </div>
                              </div>
                            )}
                          </div>
                        </Popup>
                      </CircleMarker>
                    );
                  })}
                </MapContainer>
              </div>
            </div>

            {/* Side Panel: High-Risk Cities & Cross-Border Exposure */}
            <div className="lg:col-span-4 space-y-5">
              {/* High-Risk Cities */}
              <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
                <h3 className="text-sm font-semibold text-slate-900 mb-3">
                  Cities Ranked by Risk
                </h3>
                {geoData.cities.length > 0 ? (
                  <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                    {geoData.cities.map((c) => (
                      <button
                        key={c.city}
                        onClick={() => {
                          setMapCenter([c.lat, c.lng]);
                          setMapZoom(10);
                        }}
                        className="w-full text-left p-2.5 rounded-lg border border-slate-100 hover:border-sky-200 hover:bg-sky-50/40 transition-colors"
                      >
                        <div className="flex items-center justify-between">
                          <div>
                            <div className="text-sm font-semibold text-slate-900">{c.city}</div>
                            <div className="text-[11px] text-slate-500">
                              {c.entity_count} entit{c.entity_count === 1 ? 'y' : 'ies'} ·{' '}
                              {c.open_alerts_count} alert(s)
                            </div>
                          </div>
                          <div className="text-right">
                            <span
                              className={`inline-block px-2 py-0.5 text-[11px] font-bold rounded-full border ${
                                RISK_BADGE[c.risk_level]
                              }`}
                            >
                              {c.avg_net_risk.toFixed(1)}
                            </span>
                            <div className="text-[10px] text-slate-400 mt-0.5">
                              {c.pep_exposed_count} PEP
                            </div>
                          </div>
                        </div>
                      </button>
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-slate-400">No city data available.</p>
                )}
              </div>

              {/* Cross-Border High-Risk Countries Exposure */}
              <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
                <div className="flex items-center justify-between mb-2">
                  <h3 className="text-sm font-semibold text-slate-900">
                    Cross-Border Exposure
                  </h3>
                  <span className="text-xs font-medium text-orange-600">
                    {geoData.cross_border_exposure.entities_exposed_count} exposed
                  </span>
                </div>
                <p className="text-xs text-slate-500 mb-3">
                  High-risk jurisdiction exposure &amp; monitored/alert nationalities
                </p>

                {geoData.cross_border_exposure.top_exposed_entities.length > 0 && (
                  <div className="mb-4">
                    <div className="text-[11px] font-semibold uppercase text-slate-400 mb-1.5">
                      Top Exposed Supervised Entities
                    </div>
                    <div className="space-y-1.5">
                      {geoData.cross_border_exposure.top_exposed_entities
                        .slice(0, 5)
                        .map((item) => (
                          <div
                            key={item.entity_id}
                            onClick={() => setProfileEntityId(item.entity_id)}
                            className="cursor-pointer p-2 rounded-lg bg-slate-50 hover:bg-slate-100 text-xs flex items-center justify-between"
                          >
                            <div className="truncate pr-2">
                              <div className="font-medium text-slate-800 truncate">
                                {item.denomination}
                              </div>
                              <div className="text-[10px] text-slate-500">{item.city}</div>
                            </div>
                            <span className="font-mono font-bold text-orange-600 whitespace-nowrap">
                              {item.high_risk_countries_exposure.toFixed(1)}%
                            </span>
                          </div>
                        ))}
                    </div>
                  </div>
                )}

                <div>
                  <div className="text-[11px] font-semibold uppercase text-slate-400 mb-1.5">
                    Monitored &amp; Alert Nationalities
                  </div>
                  {geoData.cross_border_exposure.nationalities.length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {geoData.cross_border_exposure.nationalities.slice(0, 12).map((nat) => (
                        <span
                          key={nat.country}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-slate-100 text-slate-700 text-xs"
                        >
                          <span className="font-semibold">{nat.country}</span>
                          <span className="text-[10px] text-slate-500">
                            ({nat.alerts_count}a / {nat.monitored_entities_count}m)
                          </span>
                        </span>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-400">
                      No cross-border nationalities recorded yet.
                    </p>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* =================================================================== */}
      {/* TAB 3: ENTITY NETWORK GRAPH (CYTOSCAPE)                             */}
      {/* =================================================================== */}
      {activeSubTab === 'network' && networkData && (
        <div className="space-y-4">
          {/* Network KPI Strip */}
          <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
            <div className="bg-white border border-slate-200 rounded-lg p-3">
              <div className="text-[11px] text-slate-500 uppercase">Entities</div>
              <div className="text-xl font-bold text-sky-700">{networkData.stats.entity_count}</div>
            </div>
            <div className="bg-white border border-slate-200 rounded-lg p-3">
              <div className="text-[11px] text-slate-500 uppercase">Directors</div>
              <div className="text-xl font-bold text-violet-700">
                {networkData.stats.director_count}
              </div>
            </div>
            <div className="bg-white border border-slate-200 rounded-lg p-3">
              <div className="text-[11px] text-slate-500 uppercase">Shared Directors</div>
              <div className="text-xl font-bold text-amber-600">
                {networkData.stats.shared_directors_count}
              </div>
            </div>
            <div className="bg-white border border-slate-200 rounded-lg p-3">
              <div className="text-[11px] text-slate-500 uppercase">PEP Links</div>
              <div className="text-xl font-bold text-red-600">
                {networkData.stats.pep_links_count}
              </div>
            </div>
            <div className="bg-white border border-slate-200 rounded-lg p-3">
              <div className="text-[11px] text-slate-500 uppercase">LBC Contacts</div>
              <div className="text-xl font-bold text-emerald-700">
                {networkData.stats.lbc_contact_count}
              </div>
            </div>
            <div className="bg-white border border-slate-200 rounded-lg p-3">
              <div className="text-[11px] text-slate-500 uppercase">Active Alerts</div>
              <div className="text-xl font-bold text-red-600">
                {networkData.stats.active_alerts_count}
              </div>
            </div>
          </div>

          {/* Controls Bar */}
          <div className="bg-white border border-slate-200 rounded-xl p-3.5 shadow-sm flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <div className="relative">
                <Search className="w-4 h-4 absolute left-3 top-2.5 text-slate-400" />
                <input
                  type="text"
                  value={networkSearch}
                  onChange={(e) => setNetworkSearch(e.target.value)}
                  placeholder="Search node name..."
                  className="pl-9 pr-3 py-1.5 text-sm border border-slate-300 rounded-lg w-52 focus:ring-2 focus:ring-sky-500"
                />
              </div>

              <select
                value={networkEntityId ?? ''}
                onChange={(e) =>
                  setNetworkEntityId(e.target.value ? Number(e.target.value) : null)
                }
                className="text-sm border border-slate-300 rounded-lg px-3 py-1.5 bg-white text-slate-700"
              >
                <option value="">Full Portfolio Graph</option>
                {(riskData?.entities || []).map((e) => (
                  <option key={e.id} value={e.id}>
                    Ego-Graph: {e.denomination}
                  </option>
                ))}
              </select>

              <select
                value={networkLayout}
                onChange={(e) => setNetworkLayout(e.target.value as any)}
                className="text-sm border border-slate-300 rounded-lg px-3 py-1.5 bg-white text-slate-700"
              >
                <option value="cose">Force Layout (COSE)</option>
                <option value="concentric">Concentric</option>
                <option value="breadthfirst">Hierarchical</option>
                <option value="grid">Grid</option>
              </select>

              {networkEntityId != null && (
                <button
                  onClick={() => setNetworkEntityId(null)}
                  className="text-xs font-medium text-sky-600 hover:underline px-2 py-1"
                >
                  Back to Full Graph
                </button>
              )}
            </div>

            {/* Legend */}
            <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600">
              <span className="inline-flex items-center gap-1">
                <span className="w-3 h-3 rounded bg-sky-500 inline-block" /> Entity
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-3 h-3 rounded-full bg-violet-500 inline-block" /> Director
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-3 h-3 rounded-full bg-violet-600 ring-2 ring-amber-400 inline-block" />{' '}
                Shared Dir.
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-3 h-3 rotate-45 bg-emerald-500 inline-block" /> LBC Contact
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-3 h-3 rounded-sm bg-red-500 inline-block" /> Alert
              </span>
            </div>
          </div>

          {/* Graph + Node Detail Drawer */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            <div className="lg:col-span-8">
              {networkData.nodes.length > 0 ? (
                <NetworkGraphCanvas
                  data={networkData}
                  layoutName={networkLayout}
                  searchQuery={networkSearch}
                  onSelectNode={setSelectedNode}
                />
              ) : (
                <div className="h-[520px] bg-white border border-slate-200 rounded-xl flex flex-col items-center justify-center text-slate-400">
                  <Share2 className="w-12 h-12 mb-3 opacity-40" />
                  <p className="text-sm font-medium text-slate-600">No Network Nodes Available</p>
                  <p className="text-xs mt-1">
                    Add supervised entities, directors, LBC contacts, or alerts to explore links.
                  </p>
                </div>
              )}
            </div>

            {/* Node Detail Drawer + Shared Directors */}
            <div className="lg:col-span-4 space-y-4">
              <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
                <div className="flex items-center justify-between mb-3">
                  <h3 className="text-sm font-semibold text-slate-900">Node Inspector</h3>
                  {selectedNode && (
                    <button
                      onClick={() => setSelectedNode(null)}
                      className="text-slate-400 hover:text-slate-600"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  )}
                </div>

                {selectedNode ? (
                  <div className="space-y-3 text-xs">
                    <div>
                      <span className="inline-block px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-semibold uppercase text-[10px] mb-1">
                        {selectedNode.type.replace('_', ' ')}
                      </span>
                      <div className="text-base font-bold text-slate-900">
                        {selectedNode.label}
                      </div>
                      {selectedNode.subtitle && (
                        <div className="text-slate-500">{selectedNode.subtitle}</div>
                      )}
                    </div>

                    {selectedNode.type === 'entity' && (
                      <div className="space-y-2 pt-2 border-t border-slate-100">
                        <div className="grid grid-cols-2 gap-2">
                          <div>
                            <span className="text-slate-400">City</span>
                            <div className="font-medium text-slate-800">
                              {selectedNode.city || 'N/A'}
                            </div>
                          </div>
                          <div>
                            <span className="text-slate-400">Net Risk</span>
                            <div className="font-bold text-slate-900">
                              {selectedNode.net_risk?.toFixed(1)} (
                              {selectedNode.risk_level?.toUpperCase()})
                            </div>
                          </div>
                          <div>
                            <span className="text-slate-400">Inherent / DMR</span>
                            <div className="font-medium text-slate-800">
                              {selectedNode.inherent_risk?.toFixed(1)} /{' '}
                              {selectedNode.dmr_score?.toFixed(1)}
                            </div>
                          </div>
                          <div>
                            <span className="text-slate-400">Open Alerts</span>
                            <div className="font-semibold text-red-600">
                              {selectedNode.open_alerts_count ?? 0}
                            </div>
                          </div>
                        </div>
                        {selectedNode.entity_id != null && (
                          <div className="flex gap-2 pt-2">
                            <button
                              onClick={() => setProfileEntityId(selectedNode.entity_id!)}
                              className="flex-1 bg-sky-600 text-white py-1.5 px-3 rounded-lg hover:bg-sky-700 font-medium"
                            >
                              Open Entity Profile
                            </button>
                            <button
                              onClick={() => setNetworkEntityId(selectedNode.entity_id!)}
                              className="flex-1 bg-slate-100 text-slate-700 py-1.5 px-3 rounded-lg hover:bg-slate-200 font-medium"
                            >
                              Ego-Graph
                            </button>
                          </div>
                        )}
                      </div>
                    )}

                    {selectedNode.type === 'director' && (
                      <div className="space-y-2 pt-2 border-t border-slate-100">
                        <div className="flex flex-wrap gap-1.5">
                          {selectedNode.is_shared && (
                            <span className="px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 font-semibold">
                              Shared across {selectedNode.shared_entity_count} entities
                            </span>
                          )}
                          {selectedNode.is_pep && (
                            <span className="px-2 py-0.5 rounded-full bg-red-100 text-red-800 font-semibold">
                              PEP
                            </span>
                          )}
                          {selectedNode.sanctions_screening_status === 'flagged' && (
                            <span className="px-2 py-0.5 rounded-full bg-red-600 text-white font-semibold">
                              Sanctions Flagged
                            </span>
                          )}
                        </div>
                        {selectedNode.positions && selectedNode.positions.length > 0 && (
                          <div>
                            <div className="font-semibold text-slate-600 mb-1">
                              Board / Executive Positions:
                            </div>
                            <div className="space-y-1">
                              {selectedNode.positions.map((pos, i) => (
                                <button
                                  key={i}
                                  onClick={() => setProfileEntityId(pos.entity_id)}
                                  className="w-full text-left p-2 rounded bg-slate-50 hover:bg-sky-50 flex justify-between"
                                >
                                  <span className="font-medium text-sky-700">
                                    {pos.entity_name}
                                  </span>
                                  <span className="text-slate-500">{pos.position_title}</span>
                                </button>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    )}

                    {selectedNode.type === 'lbc_contact' && (
                      <div className="space-y-1.5 pt-2 border-t border-slate-100">
                        <div>
                          <strong>Email:</strong> {selectedNode.email || '—'}
                        </div>
                        <div>
                          <strong>Phone:</strong> {selectedNode.phone || '—'}
                        </div>
                        <div>
                          <strong>Certification:</strong> {selectedNode.certification_status}
                        </div>
                        <div>
                          <strong>Training:</strong> {selectedNode.training_status}
                        </div>
                      </div>
                    )}

                    {selectedNode.type === 'alert' && (
                      <div className="space-y-1.5 pt-2 border-t border-slate-100">
                        <div>
                          <strong>Severity:</strong>{' '}
                          <span className="uppercase font-bold text-red-600">
                            {selectedNode.severity}
                          </span>
                        </div>
                        <div>
                          <strong>Score:</strong> {selectedNode.match_score?.toFixed(1)}%
                        </div>
                        <div>
                          <strong>Category:</strong>{' '}
                          {selectedNode.alert_category === 'compliance_drift'
                            ? 'Compliance Drift'
                            : 'Sanctions / PEP'}
                        </div>
                        <div>
                          <strong>Source:</strong> {selectedNode.data_source || '—'}
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  <p className="text-xs text-slate-500 py-4 text-center">
                    Click any node in the graph to inspect attributes, risk flags, and related
                    entities.
                  </p>
                )}
              </div>

              {/* Shared Directors Spotlight */}
              <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
                <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5 mb-2.5">
                  <Link2 className="w-4 h-4 text-amber-600" />
                  Shared Directors ({networkData.shared_directors.length})
                </h3>
                {networkData.shared_directors.length > 0 ? (
                  <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                    {networkData.shared_directors.map((sd) => (
                      <div
                        key={sd.node_id}
                        className="p-2.5 rounded-lg bg-amber-50/70 border border-amber-200 text-xs"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-slate-900">{sd.full_name}</span>
                          {sd.is_pep && (
                            <span className="px-1.5 py-0.5 rounded bg-red-100 text-red-700 text-[10px] font-bold">
                              PEP
                            </span>
                          )}
                        </div>
                        <div className="text-slate-600 mt-1 space-y-0.5">
                          {sd.entities.map((ent, idx) => (
                            <div key={idx} className="flex justify-between">
                              <button
                                onClick={() => handleFocusInNetwork(ent.entity_id)}
                                className="text-sky-700 hover:underline truncate pr-2"
                              >
                                {ent.denomination}
                              </button>
                              <span className="text-slate-400">{ent.position}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-slate-400">
                    No directors currently shared across multiple supervised entities.
                  </p>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* EntityProfile Modal Overlay */}
      {profileEntityId != null && (
        <div className="fixed inset-0 bg-slate-900/50 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className="bg-slate-50 rounded-xl shadow-2xl w-full max-w-5xl max-h-[90vh] flex flex-col overflow-hidden border border-slate-200">
            <div className="bg-white border-b border-slate-200 px-5 py-3 flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                <Building2 className="w-4 h-4 text-sky-600" />
                Supervised Entity Profile
              </div>
              <button
                onClick={() => setProfileEntityId(null)}
                className="p-1.5 text-slate-500 hover:text-slate-800 hover:bg-slate-100 rounded-lg"
                aria-label="Close entity profile"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="overflow-y-auto p-4 flex-1">
              <EntityProfile
                entityId={profileEntityId}
                onEntityUpdated={fetchAllCartography}
              />
            </div>
          </div>
        </div>
      )}

      {/* Map Person to Entity Modal */}
      {showMapPersonModal && (
        <div className="fixed inset-0 bg-slate-900/50 backdrop-blur-xs z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-2xl w-full max-w-lg border border-slate-200 overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                <UserPlus className="w-4 h-4 text-sky-600" />
                Map Person to Supervised Entity
              </div>
              <button
                onClick={() => setShowMapPersonModal(false)}
                className="p-1 text-slate-400 hover:text-slate-700 rounded"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleMapPersonSubmit} className="p-5 space-y-4">
              {mapPersonError && (
                <div className="bg-red-50 border border-red-200 text-red-700 px-3 py-2 rounded-lg text-xs">
                  {mapPersonError}
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Target Entity *
                  </label>
                  <select
                    required
                    value={mapPersonForm.entity_id}
                    onChange={(e) =>
                      setMapPersonForm({ ...mapPersonForm, entity_id: e.target.value })
                    }
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
                  >
                    <option value="">Select entity...</option>
                    {(riskData?.entities || []).map((ent) => (
                      <option key={ent.id} value={ent.id}>
                        {ent.denomination}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Relationship Type *
                  </label>
                  <select
                    value={mapPersonForm.role_kind}
                    onChange={(e) =>
                      setMapPersonForm({
                        ...mapPersonForm,
                        role_kind: e.target.value as 'director' | 'lbc_contact',
                        position_title:
                          e.target.value === 'director'
                            ? 'Directeur Général'
                            : 'Responsable Conformité LBC/FT',
                      })
                    }
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg bg-white"
                  >
                    <option value="director">Director / Executive</option>
                    <option value="lbc_contact">LBC/FT Compliance Contact</option>
                  </select>
                </div>
              </div>

              {mapPersonForm.role_kind === 'director' && existingDirectorPeople.length > 0 && (
                <div>
                  <div className="text-[11px] font-medium text-slate-500 mb-1.5">
                    Quick-pick existing person (to link as Shared Director):
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {existingDirectorPeople.slice(0, 8).map((p, idx) => (
                      <button
                        key={idx}
                        type="button"
                        onClick={() =>
                          setMapPersonForm({
                            ...mapPersonForm,
                            full_name: p.full_name,
                            national_id: p.national_id,
                            nationality: p.nationality,
                            is_pep: p.is_pep,
                          })
                        }
                        className="px-2 py-1 text-xs rounded-md bg-violet-50 text-violet-700 border border-violet-200 hover:bg-violet-100"
                      >
                        {p.full_name}
                        {p.is_pep ? ' (PEP)' : ''}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Full Name *
                  </label>
                  <input
                    type="text"
                    required
                    value={mapPersonForm.full_name}
                    onChange={(e) =>
                      setMapPersonForm({ ...mapPersonForm, full_name: e.target.value })
                    }
                    placeholder="e.g., Karim Benjelloun"
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Position / Role *
                  </label>
                  <input
                    type="text"
                    required
                    value={mapPersonForm.position_title}
                    onChange={(e) =>
                      setMapPersonForm({ ...mapPersonForm, position_title: e.target.value })
                    }
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
                  />
                </div>
              </div>

              {mapPersonForm.role_kind === 'director' ? (
                <>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        National ID / CIN
                      </label>
                      <input
                        type="text"
                        value={mapPersonForm.national_id}
                        onChange={(e) =>
                          setMapPersonForm({ ...mapPersonForm, national_id: e.target.value })
                        }
                        placeholder="Optional (matches shared directors)"
                        className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Nationality
                      </label>
                      <input
                        type="text"
                        value={mapPersonForm.nationality}
                        onChange={(e) =>
                          setMapPersonForm({ ...mapPersonForm, nationality: e.target.value })
                        }
                        className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
                      />
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-4">
                    <label className="inline-flex items-center gap-2 text-xs text-slate-700">
                      <input
                        type="checkbox"
                        checked={mapPersonForm.is_effective_director}
                        onChange={(e) =>
                          setMapPersonForm({
                            ...mapPersonForm,
                            is_effective_director: e.target.checked,
                          })
                        }
                        className="rounded"
                      />
                      Effective Director
                    </label>
                    <label className="inline-flex items-center gap-2 text-xs text-slate-700">
                      <input
                        type="checkbox"
                        checked={mapPersonForm.is_pep}
                        onChange={(e) =>
                          setMapPersonForm({ ...mapPersonForm, is_pep: e.target.checked })
                        }
                        className="rounded"
                      />
                      Politically Exposed Person (PEP)
                    </label>
                  </div>
                </>
              ) : (
                <>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Email *
                      </label>
                      <input
                        type="email"
                        required
                        value={mapPersonForm.email}
                        onChange={(e) =>
                          setMapPersonForm({ ...mapPersonForm, email: e.target.value })
                        }
                        placeholder="contact@entity.ma"
                        className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Phone *
                      </label>
                      <input
                        type="text"
                        required
                        value={mapPersonForm.phone}
                        onChange={(e) =>
                          setMapPersonForm({ ...mapPersonForm, phone: e.target.value })
                        }
                        placeholder="+212 5 22 00 00 00"
                        className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg"
                      />
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-4">
                    <label className="inline-flex items-center gap-2 text-xs text-slate-700">
                      <input
                        type="checkbox"
                        checked={mapPersonForm.is_primary_contact}
                        onChange={(e) =>
                          setMapPersonForm({
                            ...mapPersonForm,
                            is_primary_contact: e.target.checked,
                          })
                        }
                        className="rounded"
                      />
                      Primary LBC/FT Contact
                    </label>
                    <label className="inline-flex items-center gap-2 text-xs text-slate-700">
                      <input
                        type="checkbox"
                        checked={mapPersonForm.is_compliance_officer}
                        onChange={(e) =>
                          setMapPersonForm({
                            ...mapPersonForm,
                            is_compliance_officer: e.target.checked,
                          })
                        }
                        className="rounded"
                      />
                      Compliance Officer
                    </label>
                  </div>
                </>
              )}

              <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowMapPersonModal(false)}
                  className="px-3.5 py-2 text-sm text-slate-600 border border-slate-300 rounded-lg hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={mapPersonSaving}
                  className="px-4 py-2 text-sm bg-sky-600 text-white rounded-lg hover:bg-sky-700 disabled:opacity-50 font-medium"
                >
                  {mapPersonSaving ? 'Linking...' : 'Link Person to Entity'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default CartographyDashboard;
