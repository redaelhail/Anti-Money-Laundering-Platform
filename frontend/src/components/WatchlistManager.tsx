import React, { useState, useEffect } from 'react';
import { Plus, Eye, Settings, Trash2, Play, Pause, Bell, AlertTriangle, CheckCircle, Clock, Users, Activity, RefreshCw } from 'lucide-react';

interface Watchlist {
  id: number;
  name: string;
  description?: string;
  status: 'active' | 'paused' | 'disabled';
  watchlist_type: 'sanctions' | 'pep' | 'adverse_media' | 'custom';
  check_frequency_hours: number;
  last_checked?: string;
  next_check?: string;
  email_notifications: boolean;
  alert_threshold: number;
  created_at: string;
  updated_at: string;
  monitored_entities_count: number;
  active_alerts_count: number;
}

interface WatchlistManagerProps {
  onSelectWatchlist: (watchlist: Watchlist) => void;
  selectedWatchlistId?: number;
}

const WatchlistManager: React.FC<WatchlistManagerProps> = ({ onSelectWatchlist, selectedWatchlistId }) => {
  const [watchlists, setWatchlists] = useState<Watchlist[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [overview, setOverview] = useState<any>(null);
  const [runningNow, setRunningNow] = useState(false);
  const [runMessage, setRunMessage] = useState<string | null>(null);
  const [newWatchlist, setNewWatchlist] = useState({
    name: '',
    description: '',
    watchlist_type: 'sanctions' as const,
    check_frequency_hours: 24,
    email_notifications: true,
    alert_threshold: 70
  });

  useEffect(() => {
    fetchWatchlists();
    fetchOverview();
  }, []);

  const fetchOverview = async () => {
    try {
      const token = localStorage.getItem('access_token');
      const res = await fetch('/api/v1/monitoring/overview', {
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (res.ok) {
        setOverview(await res.json());
      }
    } catch (err) {
      console.error('Error fetching monitoring overview:', err);
    }
  };

  const handleAuthOrError = async (response: Response, fallbackMsg: string): Promise<never> => {
    if (response.status === 401 || response.status === 403) {
      localStorage.removeItem('access_token');
      localStorage.removeItem('user');
      sessionStorage.setItem('session_expired_notice', 'Your session has expired. Please sign in again.');
      window.location.reload();
      throw new Error('Session expired. Redirecting to login...');
    }
    const errBody = await response.json().catch(() => ({}));
    const detail = typeof errBody?.detail === 'string'
      ? errBody.detail
      : errBody?.detail
        ? JSON.stringify(errBody.detail)
        : '';
    throw new Error(detail ? `${fallbackMsg} (${response.status}: ${detail})` : `${fallbackMsg} (HTTP ${response.status})`);
  };

  const handleRunScreeningNow = async () => {
    setRunningNow(true);
    setRunMessage(null);
    setError('');
    try {
      const token = localStorage.getItem('access_token');
      const res = await fetch('/api/v1/monitoring/run-now', {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({ include_compliance_drift: true, force: true })
      });
      if (!res.ok) await handleAuthOrError(res, 'Failed to run continuous screening');
      const data = await res.json();
      setRunMessage(
        `Screening run finished: ${data.watchlists_processed} watchlist(s), ${data.entities_checked} monitored & ${data.compliance_entities_evaluated} supervised entities checked (${data.alerts_generated} new alert(s)).`
      );
      await Promise.all([fetchWatchlists(), fetchOverview()]);
    } catch (err: any) {
      setError(err.message || 'Failed to run screening');
    } finally {
      setRunningNow(false);
    }
  };

  const fetchWatchlists = async () => {
    try {
      const token = localStorage.getItem('access_token');
      const response = await fetch('/api/v1/monitoring/watchlists', {
        headers: { 'Authorization': `Bearer ${token}` }
      });

      if (!response.ok) await handleAuthOrError(response, 'Failed to load watchlists');

      const data = await response.json();
      setWatchlists(data);
    } catch (err: any) {
      setError(err.message || 'Failed to load watchlists');
      console.error('Error fetching watchlists:', err);
    } finally {
      setLoading(false);
    }
  };

  const createWatchlist = async () => {
    setError('');
    try {
      const token = localStorage.getItem('access_token');
      const payload = {
        ...newWatchlist,
        check_frequency_hours: Number.isFinite(newWatchlist.check_frequency_hours) ? newWatchlist.check_frequency_hours : 24,
        alert_threshold: Number.isFinite(newWatchlist.alert_threshold) ? newWatchlist.alert_threshold : 70,
      };
      const response = await fetch('/api/v1/monitoring/watchlists', {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify(payload)
      });

      if (!response.ok) await handleAuthOrError(response, 'Failed to create watchlist');

      const createdWatchlist = await response.json();
      setWatchlists([...watchlists, createdWatchlist]);
      setShowCreateForm(false);
      setNewWatchlist({
        name: '',
        description: '',
        watchlist_type: 'sanctions',
        check_frequency_hours: 24,
        email_notifications: true,
        alert_threshold: 70
      });
      fetchOverview();
    } catch (err: any) {
      setError(err.message || 'Failed to create watchlist');
      console.error('Error creating watchlist:', err);
    }
  };

  const updateWatchlistStatus = async (id: number, status: 'active' | 'paused' | 'disabled') => {
    try {
      const token = localStorage.getItem('access_token');
      const response = await fetch(`/api/v1/monitoring/watchlists/${id}`, {
        method: 'PUT',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({ status })
      });

      if (!response.ok) throw new Error('Failed to update watchlist');

      const updatedWatchlist = await response.json();
      setWatchlists(watchlists.map(w => w.id === id ? updatedWatchlist : w));
    } catch (err) {
      setError('Failed to update watchlist status');
      console.error('Error updating watchlist:', err);
    }
  };

  const deleteWatchlist = async (id: number) => {
    if (!confirm('Are you sure you want to delete this watchlist? This will remove all monitored entities and alerts.')) {
      return;
    }

    try {
      const token = localStorage.getItem('access_token');
      const response = await fetch(`/api/v1/monitoring/watchlists/${id}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${token}` }
      });

      if (!response.ok) throw new Error('Failed to delete watchlist');

      setWatchlists(watchlists.filter(w => w.id !== id));
    } catch (err) {
      setError('Failed to delete watchlist');
      console.error('Error deleting watchlist:', err);
    }
  };

  const getStatusIcon = (status: string, hasAlerts: boolean) => {
    switch (status) {
      case 'active':
        return hasAlerts ? <AlertTriangle className="w-4 h-4 text-orange-500" /> : <CheckCircle className="w-4 h-4 text-green-500" />;
      case 'paused':
        return <Pause className="w-4 h-4 text-yellow-500" />;
      case 'disabled':
        return <Clock className="w-4 h-4 text-gray-500" />;
      default:
        return <Clock className="w-4 h-4 text-gray-500" />;
    }
  };

  const getTypeIcon = (type: string) => {
    switch (type) {
      case 'sanctions':
        return '🛡️';
      case 'pep':
        return '👤';
      case 'adverse_media':
        return '📰';
      case 'custom':
        return '⚙️';
      default:
        return '📋';
    }
  };

  const formatLastChecked = (lastChecked?: string) => {
    if (!lastChecked) return 'Never';
    const date = new Date(lastChecked);
    const now = new Date();
    const diffHours = Math.floor((now.getTime() - date.getTime()) / (1000 * 60 * 60));
    
    if (diffHours < 1) return 'Just now';
    if (diffHours < 24) return `${diffHours}h ago`;
    return `${Math.floor(diffHours / 24)}d ago`;
  };

  if (loading) {
    return (
      <div className="p-6">
        <div className="flex items-center justify-center">
          <Clock className="w-6 h-6 animate-spin mr-2" />
          <span>Loading watchlists...</span>
        </div>
      </div>
    );
  }

  return (
    <div className="p-6">
      <div className="flex flex-col md:flex-row md:justify-between md:items-center gap-4 mb-6">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Continuous Screening</h2>
          <p className="text-slate-600 text-sm">Monitor entities for sanctions, PEP updates, and ACAPS compliance drift</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={handleRunScreeningNow}
            disabled={runningNow}
            className="bg-sky-600 text-white px-4 py-2 rounded-lg flex items-center gap-2 hover:bg-sky-700 disabled:opacity-60 text-sm font-medium"
          >
            {runningNow ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
            {runningNow ? 'Running...' : 'Run Screening Now'}
          </button>
          <button
            onClick={() => setShowCreateForm(true)}
            className="bg-blue-600 text-white px-4 py-2 rounded-lg flex items-center gap-2 hover:bg-blue-700 text-sm font-medium"
          >
            <Plus className="w-4 h-4" />
            New Watchlist
          </button>
        </div>
      </div>

      {overview && (
        <div className="bg-white border border-slate-200 rounded-lg p-4 mb-6 flex flex-wrap items-center justify-between gap-4 text-xs">
          <div className="flex items-center gap-2.5">
            <Activity className="w-4 h-4 text-sky-600" />
            <span className="font-semibold text-slate-800">Scheduler:</span>
            <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 font-medium uppercase">
              {(overview.scheduler?.status || 'idle').replace(/_/g, ' ')}
            </span>
            <span className="text-slate-500">
              ({overview.scheduler?.mode || 'standard'})
            </span>
          </div>
          <div className="flex flex-wrap gap-4 text-slate-600">
            <span>Open Alerts: <strong className="text-slate-900">{overview.open_alerts_total}</strong></span>
            <span>Sanctions: <strong className="text-blue-700">{overview.open_alerts_by_category?.sanctions ?? 0}</strong></span>
            <span>Compliance Drift: <strong className="text-indigo-700">{overview.open_alerts_by_category?.compliance_drift ?? 0}</strong></span>
            <span>Last Run: <strong className="text-slate-900">{formatLastChecked(overview.last_run_at)}</strong></span>
          </div>
        </div>
      )}

      {runMessage && (
        <div className="bg-emerald-50 border border-emerald-200 text-emerald-800 px-4 py-3 rounded-lg mb-4 text-sm flex items-center gap-2">
          <CheckCircle className="w-4 h-4 text-emerald-600 flex-shrink-0" />
          <span>{runMessage}</span>
        </div>
      )}

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-600 px-4 py-3 rounded-lg mb-4">
          {error}
        </div>
      )}

      {showCreateForm && (
        <div className="bg-white border border-gray-200 rounded-lg p-6 mb-6">
          <h3 className="text-lg font-semibold mb-4">Create New Watchlist</h3>
          
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Name *</label>
              <input
                type="text"
                value={newWatchlist.name}
                onChange={(e) => setNewWatchlist({ ...newWatchlist, name: e.target.value })}
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
                placeholder="Enter watchlist name"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Type</label>
              <select
                value={newWatchlist.watchlist_type}
                onChange={(e) => setNewWatchlist({ ...newWatchlist, watchlist_type: e.target.value as any })}
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
              >
                <option value="sanctions">Sanctions</option>
                <option value="pep">PEP (Politically Exposed Persons)</option>
                <option value="adverse_media">Adverse Media</option>
                <option value="custom">Custom</option>
              </select>
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Check Frequency (hours)</label>
              <input
                type="number"
                value={newWatchlist.check_frequency_hours}
                onChange={(e) => setNewWatchlist({ ...newWatchlist, check_frequency_hours: parseInt(e.target.value, 10) || 24 })}
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
                min="1"
                max="168"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Alert Threshold (%)</label>
              <input
                type="number"
                value={newWatchlist.alert_threshold}
                onChange={(e) => setNewWatchlist({ ...newWatchlist, alert_threshold: parseInt(e.target.value, 10) || 70 })}
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
                min="0"
                max="100"
              />
            </div>

            <div className="md:col-span-2">
              <label className="block text-sm font-medium text-gray-700 mb-1">Description</label>
              <textarea
                value={newWatchlist.description}
                onChange={(e) => setNewWatchlist({ ...newWatchlist, description: e.target.value })}
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
                rows={3}
                placeholder="Optional description"
              />
            </div>

            <div className="md:col-span-2">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={newWatchlist.email_notifications}
                  onChange={(e) => setNewWatchlist({ ...newWatchlist, email_notifications: e.target.checked })}
                  className="rounded"
                />
                <span className="text-sm">Enable email notifications</span>
              </label>
            </div>
          </div>

          <div className="flex gap-2 mt-4">
            <button
              onClick={createWatchlist}
              disabled={!newWatchlist.name}
              className="bg-blue-500 text-white px-4 py-2 rounded-lg hover:bg-blue-600 disabled:opacity-50"
            >
              Create Watchlist
            </button>
            <button
              onClick={() => setShowCreateForm(false)}
              className="bg-gray-500 text-white px-4 py-2 rounded-lg hover:bg-gray-600"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-6">
        {watchlists.map((watchlist) => (
          <div
            key={watchlist.id}
            className={`bg-white border rounded-lg p-6 cursor-pointer transition-all ${
              selectedWatchlistId === watchlist.id 
                ? 'border-blue-500 shadow-lg' 
                : 'border-gray-200 hover:border-gray-300 hover:shadow-md'
            }`}
            onClick={() => onSelectWatchlist(watchlist)}
          >
            <div className="flex items-start justify-between mb-4">
              <div className="flex items-center gap-2">
                <span className="text-2xl">{getTypeIcon(watchlist.watchlist_type)}</span>
                <div>
                  <h3 className="font-semibold text-lg">{watchlist.name}</h3>
                  <p className="text-sm text-gray-600 capitalize">{watchlist.watchlist_type.replace('_', ' ')}</p>
                </div>
              </div>
              <div className="flex items-center gap-1">
                {getStatusIcon(watchlist.status, watchlist.active_alerts_count > 0)}
                {watchlist.email_notifications && <Bell className="w-4 h-4 text-blue-500" />}
              </div>
            </div>

            {watchlist.description && (
              <p className="text-sm text-gray-600 mb-4">{watchlist.description}</p>
            )}

            <div className="grid grid-cols-2 gap-4 mb-4 text-sm">
              <div>
                <span className="text-gray-500">Entities:</span>
                <div className="flex items-center gap-1">
                  <Users className="w-4 h-4" />
                  <span className="font-medium">{watchlist.monitored_entities_count}</span>
                </div>
              </div>
              <div>
                <span className="text-gray-500">Alerts:</span>
                <div className="flex items-center gap-1">
                  <AlertTriangle className="w-4 h-4" />
                  <span className={`font-medium ${watchlist.active_alerts_count > 0 ? 'text-orange-600' : ''}`}>
                    {watchlist.active_alerts_count}
                  </span>
                </div>
              </div>
              <div>
                <span className="text-gray-500">Frequency:</span>
                <div className="font-medium">{watchlist.check_frequency_hours}h</div>
              </div>
              <div>
                <span className="text-gray-500">Last Check:</span>
                <div className="font-medium">{formatLastChecked(watchlist.last_checked)}</div>
              </div>
            </div>

            <div className="flex gap-2">
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  const newStatus = watchlist.status === 'active' ? 'paused' : 'active';
                  updateWatchlistStatus(watchlist.id, newStatus);
                }}
                className={`flex-1 flex items-center justify-center gap-1 px-3 py-2 rounded text-sm ${
                  watchlist.status === 'active'
                    ? 'bg-yellow-100 text-yellow-700 hover:bg-yellow-200'
                    : 'bg-green-100 text-green-700 hover:bg-green-200'
                }`}
              >
                {watchlist.status === 'active' ? (
                  <>
                    <Pause className="w-4 h-4" />
                    Pause
                  </>
                ) : (
                  <>
                    <Play className="w-4 h-4" />
                    Resume
                  </>
                )}
              </button>
              
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  deleteWatchlist(watchlist.id);
                }}
                className="px-3 py-2 bg-red-100 text-red-700 rounded hover:bg-red-200"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            </div>
          </div>
        ))}
      </div>

      {watchlists.length === 0 && !loading && (
        <div className="text-center py-12">
          <div className="text-gray-400 mb-4">
            <Users className="w-16 h-16 mx-auto" />
          </div>
          <h3 className="text-lg font-medium text-gray-600 mb-2">No Watchlists Yet</h3>
          <p className="text-gray-500 mb-4">Create your first watchlist to start monitoring entities for sanctions and PEP updates.</p>
          <button
            onClick={() => setShowCreateForm(true)}
            className="bg-blue-500 text-white px-6 py-2 rounded-lg hover:bg-blue-600"
          >
            Create Watchlist
          </button>
        </div>
      )}
    </div>
  );
};

export default WatchlistManager;