import React, { useState, useEffect } from 'react';
import { AlertTriangle, CheckCircle, Eye, Clock, Filter, Search, RefreshCw, Download, Star, MessageSquare } from 'lucide-react';

interface Alert {
  id: number;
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
}

interface AlertsDashboardProps {
  watchlistId?: number;
}

const AlertsDashboard: React.FC<AlertsDashboardProps> = ({ watchlistId }) => {
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selectedAlert, setSelectedAlert] = useState<Alert | null>(null);
  const [filters, setFilters] = useState({
    status: '',
    severity: '',
    search: ''
  });
  const [reviewForm, setReviewForm] = useState({
    status: '' as Alert['status'],
    review_notes: '',
    action_taken: ''
  });

  useEffect(() => {
    fetchAlerts();
  }, [watchlistId, filters]);

  const fetchAlerts = async () => {
    try {
      const token = localStorage.getItem('access_token');
      const params = new URLSearchParams();
      
      if (filters.status) params.append('status', filters.status);
      if (filters.severity) params.append('severity', filters.severity);
      if (watchlistId) params.append('watchlist_id', watchlistId.toString());
      
      const response = await fetch(`/api/v1/monitoring/alerts?${params}`, {
        headers: { 'Authorization': `Bearer ${token}` }
      });

      if (!response.ok) throw new Error('Failed to fetch alerts');

      const data = await response.json();
      
      // Filter by search term on frontend
      let filteredData = data;
      if (filters.search) {
        const searchLower = filters.search.toLowerCase();
        filteredData = data.filter((alert: Alert) =>
          alert.title.toLowerCase().includes(searchLower) ||
          alert.matched_entity_name.toLowerCase().includes(searchLower) ||
          alert.description?.toLowerCase().includes(searchLower)
        );
      }
      
      setAlerts(filteredData);
    } catch (err) {
      setError('Failed to load alerts');
      console.error('Error fetching alerts:', err);
    } finally {
      setLoading(false);
    }
  };

  const updateAlert = async (alertId: number, updates: any) => {
    try {
      const token = localStorage.getItem('access_token');
      const response = await fetch(`/api/v1/monitoring/alerts/${alertId}`, {
        method: 'PUT',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify(updates)
      });

      if (!response.ok) throw new Error('Failed to update alert');

      const updatedAlert = await response.json();
      setAlerts(alerts.map(a => a.id === alertId ? updatedAlert : a));
      setSelectedAlert(updatedAlert);
      
      // Reset review form
      setReviewForm({
        status: '' as Alert['status'],
        review_notes: '',
        action_taken: ''
      });
      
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

  const formatDate = (dateString: string) => {
    const date = new Date(dateString);
    return date.toLocaleDateString() + ' ' + date.toLocaleTimeString();
  };

  const getTimeAgo = (dateString: string) => {
    const date = new Date(dateString);
    const now = new Date();
    const diffHours = Math.floor((now.getTime() - date.getTime()) / (1000 * 60 * 60));
    
    if (diffHours < 1) return 'Just now';
    if (diffHours < 24) return `${diffHours}h ago`;
    return `${Math.floor(diffHours / 24)}d ago`;
  };

  const handleReviewAlert = async () => {
    if (!selectedAlert || !reviewForm.status) return;
    
    await updateAlert(selectedAlert.id, reviewForm);
  };

  const exportAlerts = () => {
    const csvContent = [
      ['ID', 'Title', 'Entity', 'Match', 'Score', 'Severity', 'Status', 'Source', 'Triggered At'],
      ...alerts.map(alert => [
        alert.id,
        alert.title,
        alert.matched_entity_name,
        alert.matched_entity_name,
        alert.match_score,
        alert.severity,
        alert.status,
        alert.data_source || '',
        alert.triggered_at
      ])
    ].map(row => row.join(',')).join('\n');

    const blob = new Blob([csvContent], { type: 'text/csv' });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `alerts_${new Date().toISOString().split('T')[0]}.csv`;
    a.click();
    window.URL.revokeObjectURL(url);
  };

  const getAlertsSummary = () => {
    const summary = {
      total: alerts.length,
      new: alerts.filter(a => a.status === 'new').length,
      critical: alerts.filter(a => a.severity === 'critical').length,
      high: alerts.filter(a => a.severity === 'high').length,
      pending: alerts.filter(a => ['new', 'reviewed'].includes(a.status)).length
    };
    return summary;
  };

  const summary = getAlertsSummary();

  if (loading) {
    return (
      <div className="p-6">
        <div className="flex items-center justify-center">
          <RefreshCw className="w-6 h-6 animate-spin mr-2" />
          <span>Loading alerts...</span>
        </div>
      </div>
    );
  }

  return (
    <div className="p-6">
      <div className="flex justify-between items-center mb-6">
        <div>
          <h2 className="text-2xl font-bold">Alerts Dashboard</h2>
          <p className="text-gray-600">Monitor and manage screening alerts</p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={fetchAlerts}
            className="bg-blue-500 text-white px-4 py-2 rounded-lg flex items-center gap-2 hover:bg-blue-600"
          >
            <RefreshCw className="w-4 h-4" />
            Refresh
          </button>
          <button
            onClick={exportAlerts}
            className="bg-green-500 text-white px-4 py-2 rounded-lg flex items-center gap-2 hover:bg-green-600"
          >
            <Download className="w-4 h-4" />
            Export
          </button>
        </div>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-600 px-4 py-3 rounded-lg mb-4">
          {error}
        </div>
      )}

      {/* Summary Cards */}
      <div className="grid grid-cols-1 md:grid-cols-5 gap-4 mb-6">
        <div className="bg-white border border-gray-200 rounded-lg p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-600">Total Alerts</p>
              <p className="text-2xl font-bold">{summary.total}</p>
            </div>
            <AlertTriangle className="w-8 h-8 text-gray-400" />
          </div>
        </div>
        
        <div className="bg-white border border-gray-200 rounded-lg p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-600">New</p>
              <p className="text-2xl font-bold text-red-600">{summary.new}</p>
            </div>
            <div className="w-8 h-8 bg-red-100 rounded-full flex items-center justify-center">
              <span className="text-red-600 font-bold">{summary.new}</span>
            </div>
          </div>
        </div>
        
        <div className="bg-white border border-gray-200 rounded-lg p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-600">Critical</p>
              <p className="text-2xl font-bold text-red-600">{summary.critical}</p>
            </div>
            <AlertTriangle className="w-8 h-8 text-red-500" />
          </div>
        </div>
        
        <div className="bg-white border border-gray-200 rounded-lg p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-600">High Priority</p>
              <p className="text-2xl font-bold text-orange-600">{summary.high}</p>
            </div>
            <AlertTriangle className="w-8 h-8 text-orange-500" />
          </div>
        </div>
        
        <div className="bg-white border border-gray-200 rounded-lg p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-600">Pending Review</p>
              <p className="text-2xl font-bold text-yellow-600">{summary.pending}</p>
            </div>
            <Clock className="w-8 h-8 text-yellow-500" />
          </div>
        </div>
      </div>

      {/* Filters */}
      <div className="bg-white border border-gray-200 rounded-lg p-4 mb-6">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Search</label>
            <div className="relative">
              <Search className="w-4 h-4 absolute left-3 top-3 text-gray-400" />
              <input
                type="text"
                value={filters.search}
                onChange={(e) => setFilters({ ...filters, search: e.target.value })}
                className="w-full pl-10 pr-3 py-2 border border-gray-300 rounded-lg"
                placeholder="Search alerts..."
              />
            </div>
          </div>
          
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Status</label>
            <select
              value={filters.status}
              onChange={(e) => setFilters({ ...filters, status: e.target.value })}
              className="w-full border border-gray-300 rounded-lg px-3 py-2"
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
            <label className="block text-sm font-medium text-gray-700 mb-1">Severity</label>
            <select
              value={filters.severity}
              onChange={(e) => setFilters({ ...filters, severity: e.target.value })}
              className="w-full border border-gray-300 rounded-lg px-3 py-2"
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
              onClick={() => setFilters({ status: '', severity: '', search: '' })}
              className="w-full bg-gray-500 text-white px-4 py-2 rounded-lg hover:bg-gray-600"
            >
              Clear Filters
            </button>
          </div>
        </div>
      </div>

      {/* Alerts List */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="space-y-4">
          {alerts.map((alert) => (
            <div
              key={alert.id}
              className={`bg-white border rounded-lg p-4 cursor-pointer transition-all ${
                selectedAlert?.id === alert.id 
                  ? 'border-blue-500 shadow-lg' 
                  : 'border-gray-200 hover:border-gray-300 hover:shadow-md'
              }`}
              onClick={() => setSelectedAlert(alert)}
            >
              <div className="flex items-start justify-between mb-3">
                <div className="flex items-center gap-2">
                  {getSeverityIcon(alert.severity)}
                  <span className={`px-2 py-1 text-xs rounded-full ${getSeverityColor(alert.severity)}`}>
                    {alert.severity.toUpperCase()}
                  </span>
                  <span className={`px-2 py-1 text-xs rounded-full ${getStatusColor(alert.status)}`}>
                    {alert.status.replace('_', ' ').toUpperCase()}
                  </span>
                </div>
                <span className="text-xs text-gray-500">{getTimeAgo(alert.triggered_at)}</span>
              </div>
              
              <h4 className="font-semibold mb-2">{alert.title}</h4>
              
              <div className="text-sm text-gray-600 space-y-1">
                <div><strong>Match:</strong> {alert.matched_entity_name}</div>
                <div><strong>Score:</strong> {alert.match_score.toFixed(1)}%</div>
                {alert.data_source && (
                  <div><strong>Source:</strong> {alert.data_source}</div>
                )}
                {alert.list_type && (
                  <div><strong>List:</strong> {alert.list_type}</div>
                )}
              </div>
              
              {alert.description && (
                <p className="text-sm text-gray-600 mt-2 line-clamp-2">
                  {alert.description}
                </p>
              )}
            </div>
          ))}
        </div>

        {/* Alert Detail Panel */}
        <div className="bg-white border border-gray-200 rounded-lg p-6">
          {selectedAlert ? (
            <div>
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-lg font-semibold">Alert Details</h3>
                <div className="flex gap-2">
                  {getSeverityIcon(selectedAlert.severity)}
                  <span className={`px-2 py-1 text-xs rounded-full ${getSeverityColor(selectedAlert.severity)}`}>
                    {selectedAlert.severity.toUpperCase()}
                  </span>
                </div>
              </div>

              <div className="space-y-4">
                <div>
                  <h4 className="font-medium">{selectedAlert.title}</h4>
                  <p className="text-sm text-gray-600">{selectedAlert.description}</p>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
                  <div>
                    <strong>Matched Entity:</strong>
                    <div>{selectedAlert.matched_entity_name}</div>
                  </div>
                  <div>
                    <strong>Match Score:</strong>
                    <div className="font-medium text-orange-600">{selectedAlert.match_score.toFixed(1)}%</div>
                  </div>
                  <div>
                    <strong>Data Source:</strong>
                    <div>{selectedAlert.data_source || 'Unknown'}</div>
                  </div>
                  <div>
                    <strong>List Type:</strong>
                    <div>{selectedAlert.list_type || 'Unknown'}</div>
                  </div>
                  <div>
                    <strong>Triggered:</strong>
                    <div>{formatDate(selectedAlert.triggered_at)}</div>
                  </div>
                  <div>
                    <strong>Status:</strong>
                    <div className={`inline-block px-2 py-1 text-xs rounded-full ${getStatusColor(selectedAlert.status)}`}>
                      {selectedAlert.status.replace('_', ' ').toUpperCase()}
                    </div>
                  </div>
                </div>

                {selectedAlert.risk_assessment && (
                  <div>
                    <strong>Risk Assessment:</strong>
                    <div className="mt-1 p-3 bg-gray-50 rounded text-sm whitespace-pre-line">
                      {selectedAlert.risk_assessment}
                    </div>
                  </div>
                )}

                {(selectedAlert.review_notes || selectedAlert.action_taken) && (
                  <div>
                    <strong>Review History:</strong>
                    <div className="mt-1 p-3 bg-blue-50 rounded text-sm">
                      {selectedAlert.review_notes && (
                        <div><strong>Notes:</strong> {selectedAlert.review_notes}</div>
                      )}
                      {selectedAlert.action_taken && (
                        <div><strong>Action Taken:</strong> {selectedAlert.action_taken}</div>
                      )}
                      {selectedAlert.reviewed_at && (
                        <div className="text-xs text-gray-500 mt-1">
                          Reviewed: {formatDate(selectedAlert.reviewed_at)}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* Review Form */}
                {['new', 'reviewed'].includes(selectedAlert.status) && (
                  <div className="border-t pt-4">
                    <h4 className="font-medium mb-3">Review Alert</h4>
                    
                    <div className="space-y-3">
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">Status</label>
                        <select
                          value={reviewForm.status}
                          onChange={(e) => setReviewForm({ ...reviewForm, status: e.target.value as Alert['status'] })}
                          className="w-full border border-gray-300 rounded-lg px-3 py-2"
                        >
                          <option value="">Select status...</option>
                          <option value="reviewed">Reviewed</option>
                          <option value="acknowledged">Acknowledged</option>
                          <option value="dismissed">Dismissed</option>
                          <option value="escalated">Escalated</option>
                        </select>
                      </div>
                      
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">Review Notes</label>
                        <textarea
                          value={reviewForm.review_notes}
                          onChange={(e) => setReviewForm({ ...reviewForm, review_notes: e.target.value })}
                          className="w-full border border-gray-300 rounded-lg px-3 py-2"
                          rows={3}
                          placeholder="Add your review notes..."
                        />
                      </div>
                      
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">Action Taken</label>
                        <input
                          type="text"
                          value={reviewForm.action_taken}
                          onChange={(e) => setReviewForm({ ...reviewForm, action_taken: e.target.value })}
                          className="w-full border border-gray-300 rounded-lg px-3 py-2"
                          placeholder="Describe the action taken..."
                        />
                      </div>
                      
                      <button
                        onClick={handleReviewAlert}
                        disabled={!reviewForm.status}
                        className="w-full bg-blue-500 text-white px-4 py-2 rounded-lg hover:bg-blue-600 disabled:opacity-50"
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
              <Eye className="w-16 h-16 mx-auto text-gray-400 mb-4" />
              <h3 className="text-lg font-medium text-gray-600 mb-2">Select an Alert</h3>
              <p className="text-gray-500">Click on an alert to view its details and take action.</p>
            </div>
          )}
        </div>
      </div>

      {alerts.length === 0 && !loading && (
        <div className="text-center py-12">
          <div className="text-gray-400 mb-4">
            <CheckCircle className="w-16 h-16 mx-auto" />
          </div>
          <h3 className="text-lg font-medium text-gray-600 mb-2">No Alerts Found</h3>
          <p className="text-gray-500">
            {Object.values(filters).some(f => f) 
              ? 'No alerts match your current filters.' 
              : 'No alerts have been generated yet.'
            }
          </p>
        </div>
      )}
    </div>
  );
};

export default AlertsDashboard;