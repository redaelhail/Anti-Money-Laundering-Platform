import React, { useState, useEffect, useCallback } from 'react';
import {
  AlertTriangle,
  CheckCircle,
  Eye,
  Clock,
  Search,
  RefreshCw,
  Download,
  Play,
  Activity,
  ShieldAlert,
  Database,
  Server,
  TrendingUp,
  FileWarning,
  CalendarClock,
} from 'lucide-react';

interface Alert {
  id: number;
  watchlist_id?: number;
  monitored_entity_id?: number;
  alert_type: 'new_match' | 'score_increase' | 'status_change' | 'data_update';
  severity: 'low' | 'medium' | 'high' | 'critical';
  status: 'new' | 'reviewed' | 'acknowledged' | 'dismissed' | 'escalated';
  matched_entity_name: string;
  match_score: number;
  previous_score?: number;
  data_source?: string;
  list_type?: string;
  title: string;
  description?: string;
  risk_assessment?: string;
  triggered_at: string;
  reviewed_at?: string;
  acknowledged_at?: string;
  review_notes?: string;
  action_taken?: string;
  email_sent: boolean;
  alert_category?: 'sanctions' | 'compliance_drift';
  supervised_entity_id?: number | null;
  drift_type?: string | null;
  sanctions_data?: Record<string, any> | null;
}

interface MonitoringOverview {
  active_watchlists: number;
  total_watchlists: number;
  monitored_entities_count: number;
  supervised_entities_count: number;
  open_alerts_total: number;
  open_alerts_by_severity: {
    critical: number;
    high: number;
    medium: number;
    low: number;
  };
  open_alerts_by_category: {
    sanctions: number;
    compliance_drift: number;
  };
  compliance_drift_summary: {
    overdue_inspections: number;
    outdated_policy_or_training: number;
    risk_escalations: number;
  };
  last_run_at: string | null;
  scheduler: {
    mode: string;
    status: string;
    lightweight_mode: boolean;
    is_running_cycle: boolean;
    interval_minutes: number;
    last_run_at: string | null;
    next_run_at: string | null;
  };
}

interface DetailedHealth {
  status: string;
  mode: string;
  checked_at: string;
  components: {
    postgresql: { status: string; latency_ms?: number | null; dialect?: string };
    redis: { status: string; latency_ms?: number | null; configured?: boolean };
    opensanctions: { status: string; latency_ms?: number | null; local_records_loaded?: number };
    scheduler: { status: string; mode: string; healthy?: boolean; interval_minutes?: number };
  };
}

interface AlertsDashboardProps {
  watchlistId?: number;
}

const AlertsDashboard: React.FC<AlertsDashboardProps> = ({ watchlistId }) => {
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [overview, setOverview] = useState<MonitoringOverview | null>(null);
  const [health, setHealth] = useState<DetailedHealth | null>(null);
  const [loading, setLoading] = useState(true);
  const [runningScreening, setRunningScreening] = useState(false);
  const [runFeedback, setRunFeedback] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [selectedAlert, setSelectedAlert] = useState<Alert | null>(null);
  const [filters, setFilters] = useState({
    status: '',
    severity: '',
    category: '',
    search: '',
  });
  const [reviewForm, setReviewForm] = useState({
    status: '' as Alert['status'],
    review_notes: '',
    action_taken: '',
  });

  const fetchOverviewAndHealth = useCallback(async () => {
    const token = localStorage.getItem('access_token');
    try {
      const [ovRes, healthRes] = await Promise.all([
        fetch('/api/v1/monitoring/overview', {
          headers: { Authorization: `Bearer ${token}` },
        }),
        fetch('/api/v1/health/detailed'),
      ]);
      if (ovRes.ok) {
        setOverview(await ovRes.json());
      }
      if (healthRes.ok) {
        setHealth(await healthRes.json());
      }
    } catch (err) {
      console.error('Error fetching monitoring status:', err);
    }
  }, []);

  const fetchAlerts = useCallback(async () => {
    try {
      const token = localStorage.getItem('access_token');
      const params = new URLSearchParams();

      if (filters.status) params.append('status', filters.status);
      if (filters.severity) params.append('severity', filters.severity);
      if (filters.category) params.append('category', filters.category);
      if (watchlistId) params.append('watchlist_id', watchlistId.toString());

      const response = await fetch(`/api/v1/monitoring/alerts?${params}`, {
        headers: { Authorization: `Bearer ${token}` },
      });

      if (response.status === 401 || response.status === 403) {
        localStorage.removeItem('access_token');
        localStorage.removeItem('user');
        sessionStorage.setItem(
          'session_expired_notice',
          'Your session has expired. Please sign in again.'
        );
        window.location.reload();
        return;
      }

      if (!response.ok) {
        const errBody = await response.json().catch(() => ({}));
        throw new Error(
          errBody?.detail
            ? `Failed to load alerts (${response.status}: ${errBody.detail})`
            : `Failed to load alerts (HTTP ${response.status})`
        );
      }

      const data: Alert[] = await response.json();

      let filteredData = data;
      if (filters.search) {
        const searchLower = filters.search.toLowerCase();
        filteredData = data.filter(
          (alert) =>
            alert.title.toLowerCase().includes(searchLower) ||
            alert.matched_entity_name.toLowerCase().includes(searchLower) ||
            alert.description?.toLowerCase().includes(searchLower) ||
            alert.list_type?.toLowerCase().includes(searchLower)
        );
      }

      setAlerts(filteredData);
      setError('');
    } catch (err) {
      setError('Failed to load alerts');
      console.error('Error fetching alerts:', err);
    } finally {
      setLoading(false);
    }
  }, [watchlistId, filters]);

  useEffect(() => {
    fetchAlerts();
  }, [fetchAlerts]);

  useEffect(() => {
    fetchOverviewAndHealth();
  }, [fetchOverviewAndHealth]);

  const handleRunScreeningNow = async () => {
    setRunningScreening(true);
    setRunFeedback(null);
    setError('');
    try {
      const token = localStorage.getItem('access_token');
      const response = await fetch('/api/v1/monitoring/run-now', {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          watchlist_id: watchlistId || null,
          include_compliance_drift: true,
          force: true,
        }),
      });

      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        throw new Error(errData.detail || 'Screening run failed');
      }

      const res = await response.json();
      setRunFeedback(
        `Screening completed: ${res.watchlists_processed} watchlist(s), ${res.entities_checked} monitored entity(ies), ` +
          `${res.compliance_entities_evaluated} supervised entity(ies) evaluated — ` +
          `${res.sanctions_alerts_generated} sanctions alert(s) & ${res.compliance_alerts_generated} compliance drift alert(s) generated.`
      );
      await Promise.all([fetchAlerts(), fetchOverviewAndHealth()]);
    } catch (err: any) {
      setError(err.message || 'Failed to run screening');
    } finally {
      setRunningScreening(false);
    }
  };

  const updateAlert = async (alertId: number, updates: any) => {
    try {
      const token = localStorage.getItem('access_token');
      const response = await fetch(`/api/v1/monitoring/alerts/${alertId}`, {
        method: 'PUT',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(updates),
      });

      if (!response.ok) throw new Error('Failed to update alert');

      const updatedAlert = await response.json();
      setAlerts((prev) => prev.map((a) => (a.id === alertId ? updatedAlert : a)));
      setSelectedAlert(updatedAlert);
      setReviewForm({
        status: '' as Alert['status'],
        review_notes: '',
        action_taken: '',
      });
      fetchOverviewAndHealth();
    } catch (err) {
      setError('Failed to update alert');
      console.error('Error updating alert:', err);
    }
  };

  const getSeverityColor = (severity: string) => {
    switch (severity) {
      case 'critical':
        return 'bg-red-100 text-red-800 border-red-200';
      case 'high':
        return 'bg-orange-100 text-orange-800 border-orange-200';
      case 'medium':
        return 'bg-yellow-100 text-yellow-800 border-yellow-200';
      case 'low':
        return 'bg-blue-100 text-blue-800 border-blue-200';
      default:
        return 'bg-gray-100 text-gray-800 border-gray-200';
    }
  };

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'new':
        return 'bg-red-100 text-red-800';
      case 'reviewed':
        return 'bg-yellow-100 text-yellow-800';
      case 'acknowledged':
        return 'bg-green-100 text-green-800';
      case 'dismissed':
        return 'bg-gray-100 text-gray-800';
      case 'escalated':
        return 'bg-purple-100 text-purple-800';
      default:
        return 'bg-gray-100 text-gray-800';
    }
  };

  const getHealthBadge = (status?: string) => {
    if (!status) return 'bg-slate-100 text-slate-600';
    if (status === 'healthy' || status === 'running' || status === 'celery_configured') {
      return 'bg-emerald-50 text-emerald-700 border border-emerald-200';
    }
    if (status === 'disabled_lightweight' || status === 'not_configured' || status === 'manual_only') {
      return 'bg-sky-50 text-sky-700 border border-sky-200';
    }
    if (status.includes('degraded')) {
      return 'bg-amber-50 text-amber-700 border border-amber-200';
    }
    return 'bg-red-50 text-red-700 border border-red-200';
  };

  const getSeverityIcon = (severity: string) => {
    switch (severity) {
      case 'critical':
        return <AlertTriangle className="w-5 h-5 text-red-500" />;
      case 'high':
        return <AlertTriangle className="w-5 h-5 text-orange-500" />;
      case 'medium':
        return <AlertTriangle className="w-5 h-5 text-yellow-500" />;
      case 'low':
        return <AlertTriangle className="w-5 h-5 text-blue-500" />;
      default:
        return <AlertTriangle className="w-5 h-5 text-gray-500" />;
    }
  };

  const isComplianceAlert = (alert: Alert) =>
    alert.alert_category === 'compliance_drift' || alert.data_source === 'compliance_drift';

  const formatDate = (dateString?: string | null) => {
    if (!dateString) return 'Never';
    const date = new Date(dateString);
    return date.toLocaleDateString() + ' ' + date.toLocaleTimeString();
  };

  const getTimeAgo = (dateString?: string | null) => {
    if (!dateString) return 'Never';
    const date = new Date(dateString);
    const now = new Date();
    const diffMins = Math.floor((now.getTime() - date.getTime()) / (1000 * 60));
    if (diffMins < 1) return 'Just now';
    if (diffMins < 60) return `${diffMins}m ago`;
    const diffHours = Math.floor(diffMins / 60);
    if (diffHours < 24) return `${diffHours}h ago`;
    return `${Math.floor(diffHours / 24)}d ago`;
  };

  const handleReviewAlert = async () => {
    if (!selectedAlert || !reviewForm.status) return;
    await updateAlert(selectedAlert.id, reviewForm);
  };

  const exportAlerts = () => {
    const csvContent = [
      ['ID', 'Category', 'Title', 'Entity', 'Score', 'Severity', 'Status', 'Source', 'Triggered At'],
      ...alerts.map((alert) => [
        alert.id,
        isComplianceAlert(alert) ? 'compliance_drift' : 'sanctions',
        `"${(alert.title || '').replace(/"/g, '""')}"`,
        `"${(alert.matched_entity_name || '').replace(/"/g, '""')}"`,
        alert.match_score,
        alert.severity,
        alert.status,
        alert.data_source || '',
        alert.triggered_at,
      ]),
    ]
      .map((row) => row.join(','))
      .join('\n');

    const blob = new Blob([csvContent], { type: 'text/csv' });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `alerts_${new Date().toISOString().split('T')[0]}.csv`;
    a.click();
    window.URL.revokeObjectURL(url);
  };

  const summary = {
    total: alerts.length,
    sanctions: alerts.filter((a) => !isComplianceAlert(a)).length,
    complianceDrift: alerts.filter((a) => isComplianceAlert(a)).length,
    critical: alerts.filter((a) => a.severity === 'critical').length,
    pending: alerts.filter((a) => ['new', 'reviewed', 'escalated'].includes(a.status)).length,
  };

  if (loading) {
    return (
      <div className="p-6">
        <div className="flex items-center justify-center py-12 text-slate-600">
          <RefreshCw className="w-5 h-5 animate-spin mr-2" />
          <span>Loading monitoring &amp; alerts...</span>
        </div>
      </div>
    );
  }

  return (
    <div className="p-6 space-y-6">
      {/* Header + Actions */}
      <div className="flex flex-col md:flex-row md:justify-between md:items-center gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Monitoring &amp; Alerts Dashboard</h2>
          <p className="text-slate-600 text-sm">
            Continuous sanctions screening, ACAPS compliance drift alerts, and live scheduler telemetry
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={handleRunScreeningNow}
            disabled={runningScreening}
            className="bg-sky-600 text-white px-4 py-2 rounded-lg flex items-center gap-2 hover:bg-sky-700 disabled:opacity-60 font-medium text-sm shadow-sm transition-colors"
          >
            {runningScreening ? (
              <RefreshCw className="w-4 h-4 animate-spin" />
            ) : (
              <Play className="w-4 h-4" />
            )}
            {runningScreening ? 'Running Screening...' : 'Run Screening Now'}
          </button>
          <button
            onClick={() => {
              fetchAlerts();
              fetchOverviewAndHealth();
            }}
            className="bg-white border border-slate-200 text-slate-700 px-3.5 py-2 rounded-lg flex items-center gap-2 hover:bg-slate-50 text-sm font-medium"
          >
            <RefreshCw className="w-4 h-4" />
            Refresh
          </button>
          <button
            onClick={exportAlerts}
            className="bg-emerald-600 text-white px-3.5 py-2 rounded-lg flex items-center gap-2 hover:bg-emerald-700 text-sm font-medium"
          >
            <Download className="w-4 h-4" />
            Export CSV
          </button>
        </div>
      </div>

      {/* Live Scheduler & System Health Strip */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="flex items-start sm:items-center gap-3">
            <div className="p-2 rounded-lg bg-sky-50 text-sky-600">
              <Activity className="w-5 h-5" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm font-semibold text-slate-900">Screening Scheduler</span>
                <span
                  className={`px-2 py-0.5 text-xs font-medium rounded-full ${getHealthBadge(
                    overview?.scheduler?.status || health?.components?.scheduler?.status
                  )}`}
                >
                  {(overview?.scheduler?.status || 'idle').replace(/_/g, ' ').toUpperCase()}
                </span>
                <span className="text-xs text-slate-500">
                  Mode: <strong>{overview?.scheduler?.mode || health?.mode || 'standard'}</strong>
                  {overview?.scheduler?.interval_minutes
                    ? ` (every ${overview.scheduler.interval_minutes}m)`
                    : ''}
                </span>
              </div>
              <div className="text-xs text-slate-500 mt-1 flex flex-wrap gap-x-4 gap-y-1">
                <span>
                  Last run:{' '}
                  <strong className="text-slate-700">{getTimeAgo(overview?.last_run_at)}</strong>
                </span>
                {overview?.scheduler?.next_run_at && (
                  <span>
                    Next run:{' '}
                    <strong className="text-slate-700">
                      {formatDate(overview.scheduler.next_run_at)}
                    </strong>
                  </span>
                )}
                <span>
                  Watchlists:{' '}
                  <strong className="text-slate-700">
                    {overview?.active_watchlists ?? 0} active
                  </strong>
                </span>
                <span>
                  Monitored:{' '}
                  <strong className="text-slate-700">
                    {overview?.monitored_entities_count ?? 0}
                  </strong>{' '}
                  | Supervised:{' '}
                  <strong className="text-slate-700">
                    {overview?.supervised_entities_count ?? 0}
                  </strong>
                </span>
              </div>
            </div>
          </div>

          {/* Operational Health Pills */}
          {health && (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full font-medium ${getHealthBadge(
                  health.components.postgresql.status
                )}`}
              >
                <Database className="w-3.5 h-3.5" />
                DB: {health.components.postgresql.status}
                {health.components.postgresql.latency_ms != null &&
                  ` (${health.components.postgresql.latency_ms}ms)`}
              </span>
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full font-medium ${getHealthBadge(
                  health.components.redis.status
                )}`}
              >
                <Server className="w-3.5 h-3.5" />
                Redis:{' '}
                {health.components.redis.status === 'disabled_lightweight'
                  ? 'Lightweight'
                  : health.components.redis.status}
                {health.components.redis.latency_ms != null &&
                  ` (${health.components.redis.latency_ms}ms)`}
              </span>
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full font-medium ${getHealthBadge(
                  health.components.opensanctions.status
                )}`}
              >
                <ShieldAlert className="w-3.5 h-3.5" />
                OpenSanctions:{' '}
                {health.components.opensanctions.status === 'disabled_lightweight'
                  ? `Local (${health.components.opensanctions.local_records_loaded ?? 0})`
                  : health.components.opensanctions.status}
                {health.components.opensanctions.latency_ms != null &&
                  ` (${health.components.opensanctions.latency_ms}ms)`}
              </span>
            </div>
          )}
        </div>

        {/* Compliance Drift Breakdown Bar */}
        {overview && (
          <div className="mt-3 pt-3 border-t border-slate-100 flex flex-wrap items-center gap-4 text-xs text-slate-600">
            <span className="font-semibold text-slate-700 uppercase tracking-wide text-[11px]">
              Open Compliance Drift:
            </span>
            <span className="inline-flex items-center gap-1">
              <CalendarClock className="w-3.5 h-3.5 text-red-500" />
              Overdue Inspections:{' '}
              <strong className="text-slate-900">
                {overview.compliance_drift_summary.overdue_inspections}
              </strong>
            </span>
            <span className="inline-flex items-center gap-1">
              <FileWarning className="w-3.5 h-3.5 text-amber-500" />
              Outdated Policy / Training:{' '}
              <strong className="text-slate-900">
                {overview.compliance_drift_summary.outdated_policy_or_training}
              </strong>
            </span>
            <span className="inline-flex items-center gap-1">
              <TrendingUp className="w-3.5 h-3.5 text-orange-600" />
              Risk Score Escalations:{' '}
              <strong className="text-slate-900">
                {overview.compliance_drift_summary.risk_escalations}
              </strong>
            </span>
          </div>
        )}
      </div>

      {runFeedback && (
        <div className="bg-emerald-50 border border-emerald-200 text-emerald-800 px-4 py-3 rounded-lg text-sm flex items-center gap-2">
          <CheckCircle className="w-4 h-4 flex-shrink-0 text-emerald-600" />
          <span>{runFeedback}</span>
        </div>
      )}

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg text-sm">
          {error}
        </div>
      )}

      {/* Summary Cards */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
        <div className="bg-white border border-slate-200 rounded-lg p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-slate-500 uppercase">Total Alerts</p>
              <p className="text-2xl font-bold text-slate-900 mt-1">{summary.total}</p>
            </div>
            <AlertTriangle className="w-7 h-7 text-slate-400" />
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-lg p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-slate-500 uppercase">Sanctions / PEP</p>
              <p className="text-2xl font-bold text-blue-600 mt-1">{summary.sanctions}</p>
            </div>
            <ShieldAlert className="w-7 h-7 text-blue-500" />
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-lg p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-slate-500 uppercase">Compliance Drift</p>
              <p className="text-2xl font-bold text-indigo-600 mt-1">{summary.complianceDrift}</p>
            </div>
            <FileWarning className="w-7 h-7 text-indigo-500" />
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-lg p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-slate-500 uppercase">Critical</p>
              <p className="text-2xl font-bold text-red-600 mt-1">{summary.critical}</p>
            </div>
            <AlertTriangle className="w-7 h-7 text-red-500" />
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-lg p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs font-medium text-slate-500 uppercase">Open / Pending</p>
              <p className="text-2xl font-bold text-amber-600 mt-1">{summary.pending}</p>
            </div>
            <Clock className="w-7 h-7 text-amber-500" />
          </div>
        </div>
      </div>

      {/* Category Quick-Switch Tabs + Filters */}
      <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-4">
        <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 pb-3">
          {[
            { id: '', label: 'All Alerts' },
            { id: 'sanctions', label: 'Sanctions & PEP Hits' },
            { id: 'compliance_drift', label: 'Compliance Drift (ACAPS)' },
          ].map((cat) => (
            <button
              key={cat.id || 'all'}
              onClick={() => setFilters((prev) => ({ ...prev, category: cat.id }))}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                filters.category === cat.id
                  ? 'bg-sky-600 text-white shadow-sm'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              {cat.label}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Search</label>
            <div className="relative">
              <Search className="w-4 h-4 absolute left-3 top-2.5 text-slate-400" />
              <input
                type="text"
                value={filters.search}
                onChange={(e) => setFilters({ ...filters, search: e.target.value })}
                className="w-full pl-9 pr-3 py-2 text-sm border border-slate-300 rounded-lg focus:ring-2 focus:ring-sky-500 focus:border-sky-500"
                placeholder="Search title, entity, drift..."
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Status</label>
            <select
              value={filters.status}
              onChange={(e) => setFilters({ ...filters, status: e.target.value })}
              className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2"
            >
              <option value="">All Statuses</option>
              <option value="new">New</option>
              <option value="reviewed">Reviewed</option>
              <option value="acknowledged">Acknowledged</option>
              <option value="dismissed">Dismissed</option>
              <option value="escalated">Escalated</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Severity</label>
            <select
              value={filters.severity}
              onChange={(e) => setFilters({ ...filters, severity: e.target.value })}
              className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2"
            >
              <option value="">All Severities</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </div>

          <div className="flex items-end">
            <button
              onClick={() => setFilters({ status: '', severity: '', category: '', search: '' })}
              className="w-full bg-slate-100 text-slate-700 px-4 py-2 rounded-lg hover:bg-slate-200 text-sm font-medium"
            >
              Clear Filters
            </button>
          </div>
        </div>
      </div>

      {/* Alerts List + Detail Panel */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="space-y-3">
          {alerts.map((alert) => {
            const compliance = isComplianceAlert(alert);
            return (
              <div
                key={alert.id}
                className={`bg-white border rounded-lg p-4 cursor-pointer transition-all ${
                  selectedAlert?.id === alert.id
                    ? 'border-sky-500 ring-1 ring-sky-200 shadow-md'
                    : 'border-slate-200 hover:border-slate-300 hover:shadow-sm'
                }`}
                onClick={() => setSelectedAlert(alert)}
              >
                <div className="flex items-start justify-between mb-2 gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {getSeverityIcon(alert.severity)}
                    <span
                      className={`px-2 py-0.5 text-[11px] font-semibold rounded-full border ${getSeverityColor(
                        alert.severity
                      )}`}
                    >
                      {alert.severity.toUpperCase()}
                    </span>
                    <span
                      className={`px-2 py-0.5 text-[11px] font-medium rounded-full ${getStatusColor(
                        alert.status
                      )}`}
                    >
                      {alert.status.replace('_', ' ').toUpperCase()}
                    </span>
                    <span
                      className={`px-2 py-0.5 text-[11px] font-medium rounded-full ${
                        compliance
                          ? 'bg-indigo-100 text-indigo-800'
                          : 'bg-sky-100 text-sky-800'
                      }`}
                    >
                      {compliance ? 'COMPLIANCE DRIFT' : 'SANCTIONS / PEP'}
                    </span>
                  </div>
                  <span className="text-xs text-slate-500 whitespace-nowrap">
                    {getTimeAgo(alert.triggered_at)}
                  </span>
                </div>

                <h4 className="font-semibold text-slate-900 mb-1.5">{alert.title}</h4>

                <div className="text-xs text-slate-600 grid grid-cols-2 gap-1">
                  <div>
                    <strong>Entity:</strong> {alert.matched_entity_name}
                  </div>
                  <div>
                    <strong>{compliance ? 'Risk / Severity Score:' : 'Match Score:'}</strong>{' '}
                    {alert.previous_score != null ? (
                      <span className="text-orange-600 font-semibold">
                        {alert.previous_score.toFixed(1)} → {alert.match_score.toFixed(1)}
                      </span>
                    ) : (
                      <span>{alert.match_score.toFixed(1)}%</span>
                    )}
                  </div>
                  {alert.list_type && (
                    <div className="col-span-2">
                      <strong>Category:</strong> {alert.list_type}
                    </div>
                  )}
                </div>

                {alert.description && (
                  <p className="text-xs text-slate-600 mt-2 line-clamp-2">{alert.description}</p>
                )}
              </div>
            );
          })}
        </div>

        {/* Alert Detail Panel */}
        <div className="bg-white border border-slate-200 rounded-lg p-6 h-fit sticky top-4">
          {selectedAlert ? (
            <div>
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-lg font-semibold text-slate-900">Alert Details</h3>
                <div className="flex items-center gap-2">
                  <span
                    className={`px-2.5 py-0.5 text-xs font-medium rounded-full ${
                      isComplianceAlert(selectedAlert)
                        ? 'bg-indigo-100 text-indigo-800'
                        : 'bg-sky-100 text-sky-800'
                    }`}
                  >
                    {isComplianceAlert(selectedAlert) ? 'Compliance Drift' : 'Sanctions / PEP'}
                  </span>
                  <span
                    className={`px-2.5 py-0.5 text-xs font-semibold rounded-full border ${getSeverityColor(
                      selectedAlert.severity
                    )}`}
                  >
                    {selectedAlert.severity.toUpperCase()}
                  </span>
                </div>
              </div>

              <div className="space-y-4">
                <div>
                  <h4 className="font-medium text-slate-900">{selectedAlert.title}</h4>
                  <p className="text-sm text-slate-600 mt-1">{selectedAlert.description}</p>
                </div>

                <div className="grid grid-cols-2 gap-3 text-sm bg-slate-50 p-3.5 rounded-lg border border-slate-100">
                  <div>
                    <div className="text-xs text-slate-500">Entity / Match</div>
                    <div className="font-medium text-slate-900">
                      {selectedAlert.matched_entity_name}
                    </div>
                  </div>
                  <div>
                    <div className="text-xs text-slate-500">
                      {isComplianceAlert(selectedAlert) ? 'Score' : 'Match Score'}
                    </div>
                    <div className="font-semibold text-orange-600">
                      {selectedAlert.previous_score != null
                        ? `${selectedAlert.previous_score.toFixed(1)} → ${selectedAlert.match_score.toFixed(1)}`
                        : `${selectedAlert.match_score.toFixed(1)}%`}
                    </div>
                  </div>
                  <div>
                    <div className="text-xs text-slate-500">Source</div>
                    <div className="text-slate-800">{selectedAlert.data_source || 'Unknown'}</div>
                  </div>
                  <div>
                    <div className="text-xs text-slate-500">Classification</div>
                    <div className="text-slate-800">{selectedAlert.list_type || 'Unknown'}</div>
                  </div>
                  <div>
                    <div className="text-xs text-slate-500">Triggered</div>
                    <div className="text-slate-800">{formatDate(selectedAlert.triggered_at)}</div>
                  </div>
                  <div>
                    <div className="text-xs text-slate-500">Status</div>
                    <span
                      className={`inline-block mt-0.5 px-2 py-0.5 text-xs font-medium rounded-full ${getStatusColor(
                        selectedAlert.status
                      )}`}
                    >
                      {selectedAlert.status.replace('_', ' ').toUpperCase()}
                    </span>
                  </div>
                </div>

                {selectedAlert.risk_assessment && (
                  <div>
                    <strong className="text-xs uppercase text-slate-500 tracking-wide">
                      Risk Assessment &amp; Actions
                    </strong>
                    <div className="mt-1.5 p-3 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-700 whitespace-pre-line">
                      {selectedAlert.risk_assessment}
                    </div>
                  </div>
                )}

                {(selectedAlert.review_notes || selectedAlert.action_taken) && (
                  <div>
                    <strong className="text-xs uppercase text-slate-500 tracking-wide">
                      Review History
                    </strong>
                    <div className="mt-1.5 p-3 bg-sky-50 border border-sky-100 rounded-lg text-xs text-slate-800 space-y-1">
                      {selectedAlert.review_notes && (
                        <div>
                          <strong>Notes:</strong> {selectedAlert.review_notes}
                        </div>
                      )}
                      {selectedAlert.action_taken && (
                        <div>
                          <strong>Action Taken:</strong> {selectedAlert.action_taken}
                        </div>
                      )}
                      {selectedAlert.reviewed_at && (
                        <div className="text-slate-500 pt-1">
                          Reviewed: {formatDate(selectedAlert.reviewed_at)}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* Review Form */}
                {['new', 'reviewed', 'escalated'].includes(selectedAlert.status) && (
                  <div className="border-t border-slate-200 pt-4">
                    <h4 className="font-medium text-sm text-slate-900 mb-3">Review &amp; Disposition</h4>
                    <div className="space-y-3">
                      <div>
                        <label className="block text-xs font-medium text-slate-700 mb-1">
                          New Status
                        </label>
                        <select
                          value={reviewForm.status}
                          onChange={(e) =>
                            setReviewForm({
                              ...reviewForm,
                              status: e.target.value as Alert['status'],
                            })
                          }
                          className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2"
                        >
                          <option value="">Select status...</option>
                          <option value="reviewed">Reviewed</option>
                          <option value="acknowledged">Acknowledged</option>
                          <option value="dismissed">Dismissed</option>
                          <option value="escalated">Escalated</option>
                        </select>
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-slate-700 mb-1">
                          Review Notes
                        </label>
                        <textarea
                          value={reviewForm.review_notes}
                          onChange={(e) =>
                            setReviewForm({ ...reviewForm, review_notes: e.target.value })
                          }
                          className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2"
                          rows={3}
                          placeholder="Add compliance review notes..."
                        />
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-slate-700 mb-1">
                          Action Taken
                        </label>
                        <input
                          type="text"
                          value={reviewForm.action_taken}
                          onChange={(e) =>
                            setReviewForm({ ...reviewForm, action_taken: e.target.value })
                          }
                          className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2"
                          placeholder="e.g., Inspection scheduled, EDD requested..."
                        />
                      </div>

                      <button
                        onClick={handleReviewAlert}
                        disabled={!reviewForm.status}
                        className="w-full bg-sky-600 text-white px-4 py-2 rounded-lg hover:bg-sky-700 disabled:opacity-50 text-sm font-medium"
                      >
                        Update Alert
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className="text-center py-12">
              <Eye className="w-14 h-14 mx-auto text-slate-300 mb-3" />
              <h3 className="text-base font-medium text-slate-700 mb-1">Select an Alert</h3>
              <p className="text-sm text-slate-500">
                Click any sanctions or compliance-drift alert to inspect details and log review
                actions.
              </p>
            </div>
          )}
        </div>
      </div>

      {alerts.length === 0 && !loading && (
        <div className="text-center py-12 bg-white border border-slate-200 rounded-lg">
          <CheckCircle className="w-12 h-12 mx-auto text-emerald-400 mb-3" />
          <h3 className="text-base font-medium text-slate-700 mb-1">No Alerts Found</h3>
          <p className="text-sm text-slate-500 mb-4">
            {Object.values(filters).some((f) => f)
              ? 'No alerts match your current filters.'
              : 'Click "Run Screening Now" to evaluate active watchlists and supervised entities.'}
          </p>
        </div>
      )}
    </div>
  );
};

export default AlertsDashboard;
