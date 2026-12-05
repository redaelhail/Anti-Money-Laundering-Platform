import React, { useState, useEffect } from 'react';
import { Plus, User, Building, Edit, Trash2, Eye, AlertTriangle, CheckCircle, Pause, Play, Calendar, MapPin } from 'lucide-react';

interface MonitoredEntity {
  id: number;
  name: string;
  entity_type: 'person' | 'organization' | 'vessel' | 'other';
  aliases?: string[];
  birth_date?: string;
  nationality?: string;
  country?: string;
  passport_number?: string;
  national_id?: string;
  registration_number?: string;
  status: 'active' | 'paused' | 'removed';
  exact_match_only: boolean;
  minimum_score: number;
  added_at: string;
  last_checked?: string;
  last_match_score?: number;
  total_alerts: number;
  notes?: string;
  tags?: string[];
}

interface MonitoredEntitiesProps {
  watchlistId: number;
  watchlistName: string;
}

const MonitoredEntities: React.FC<MonitoredEntitiesProps> = ({ watchlistId, watchlistName }) => {
  const [entities, setEntities] = useState<MonitoredEntity[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [showAddForm, setShowAddForm] = useState(false);
  const [editingEntity, setEditingEntity] = useState<MonitoredEntity | null>(null);
  const [newEntity, setNewEntity] = useState({
    name: '',
    entity_type: 'person' as const,
    aliases: [] as string[],
    birth_date: '',
    nationality: '',
    country: '',
    passport_number: '',
    national_id: '',
    registration_number: '',
    exact_match_only: false,
    minimum_score: 70,
    notes: '',
    tags: [] as string[]
  });

  useEffect(() => {
    if (watchlistId) {
      fetchEntities();
    }
  }, [watchlistId]);

  const fetchEntities = async () => {
    try {
      const token = localStorage.getItem('access_token');
      const response = await fetch(`/api/v1/monitoring/watchlists/${watchlistId}/entities`, {
        headers: { 'Authorization': `Bearer ${token}` }
      });

      if (!response.ok) throw new Error('Failed to fetch entities');

      const data = await response.json();
      setEntities(data);
    } catch (err) {
      setError('Failed to load monitored entities');
      console.error('Error fetching entities:', err);
    } finally {
      setLoading(false);
    }
  };

  const addEntity = async () => {
    try {
      const token = localStorage.getItem('access_token');
      const response = await fetch(`/api/v1/monitoring/watchlists/${watchlistId}/entities`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          ...newEntity,
          aliases: newEntity.aliases.filter(alias => alias.trim()),
          tags: newEntity.tags.filter(tag => tag.trim())
        })
      });

      if (!response.ok) throw new Error('Failed to add entity');

      const addedEntity = await response.json();
      setEntities([...entities, addedEntity]);
      setShowAddForm(false);
      resetForm();
    } catch (err) {
      setError('Failed to add entity');
      console.error('Error adding entity:', err);
    }
  };

  const updateEntity = async (entity: MonitoredEntity) => {
    try {
      const token = localStorage.getItem('access_token');
      const response = await fetch(`/api/v1/monitoring/entities/${entity.id}`, {
        method: 'PUT',
        headers: {
          'Authorization': `Bearer ${token}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify(entity)
      });

      if (!response.ok) throw new Error('Failed to update entity');

      const updatedEntity = await response.json();
      setEntities(entities.map(e => e.id === entity.id ? updatedEntity : e));
      setEditingEntity(null);
    } catch (err) {
      setError('Failed to update entity');
      console.error('Error updating entity:', err);
    }
  };

  const removeEntity = async (id: number) => {
    if (!confirm('Are you sure you want to remove this entity from monitoring?')) {
      return;
    }

    try {
      const token = localStorage.getItem('access_token');
      const response = await fetch(`/api/v1/monitoring/entities/${id}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${token}` }
      });

      if (!response.ok) throw new Error('Failed to remove entity');

      setEntities(entities.filter(e => e.id !== id));
    } catch (err) {
      setError('Failed to remove entity');
      console.error('Error removing entity:', err);
    }
  };

  const toggleEntityStatus = async (entity: MonitoredEntity) => {
    const newStatus = entity.status === 'active' ? 'paused' : 'active';
    await updateEntity({ ...entity, status: newStatus });
  };

  const resetForm = () => {
    setNewEntity({
      name: '',
      entity_type: 'person',
      aliases: [],
      birth_date: '',
      nationality: '',
      country: '',
      passport_number: '',
      national_id: '',
      registration_number: '',
      exact_match_only: false,
      minimum_score: 70,
      notes: '',
      tags: []
    });
  };

  const getEntityIcon = (type: string) => {
    switch (type) {
      case 'person':
        return <User className="w-5 h-5" />;
      case 'organization':
        return <Building className="w-5 h-5" />;
      case 'vessel':
        return <span className="text-lg">🚢</span>;
      default:
        return <span className="text-lg">📋</span>;
    }
  };

  const getStatusColor = (status: string, alertCount: number) => {
    if (alertCount > 0) return 'text-orange-600';
    switch (status) {
      case 'active':
        return 'text-green-600';
      case 'paused':
        return 'text-yellow-600';
      default:
        return 'text-gray-600';
    }
  };

  const formatDate = (dateString?: string) => {
    if (!dateString) return 'Never';
    return new Date(dateString).toLocaleDateString();
  };

  const handleAliasesChange = (aliases: string) => {
    const aliasArray = aliases.split(',').map(alias => alias.trim());
    setNewEntity({ ...newEntity, aliases: aliasArray });
  };

  const handleTagsChange = (tags: string) => {
    const tagArray = tags.split(',').map(tag => tag.trim());
    setNewEntity({ ...newEntity, tags: tagArray });
  };

  if (loading) {
    return (
      <div className="p-6">
        <div className="flex items-center justify-center">
          <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-blue-500"></div>
          <span className="ml-2">Loading entities...</span>
        </div>
      </div>
    );
  }

  return (
    <div className="p-6">
      <div className="flex justify-between items-center mb-6">
        <div>
          <h3 className="text-xl font-semibold">Monitored Entities</h3>
          <p className="text-gray-600">Watchlist: {watchlistName}</p>
        </div>
        <button
          onClick={() => setShowAddForm(true)}
          className="bg-blue-500 text-white px-4 py-2 rounded-lg flex items-center gap-2 hover:bg-blue-600"
        >
          <Plus className="w-4 h-4" />
          Add Entity
        </button>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-600 px-4 py-3 rounded-lg mb-4">
          {error}
        </div>
      )}

      {(showAddForm || editingEntity) && (
        <div className="bg-white border border-gray-200 rounded-lg p-6 mb-6">
          <h4 className="text-lg font-semibold mb-4">
            {editingEntity ? 'Edit Entity' : 'Add New Entity'}
          </h4>
          
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Name *</label>
              <input
                type="text"
                value={editingEntity ? editingEntity.name : newEntity.name}
                onChange={(e) => 
                  editingEntity 
                    ? setEditingEntity({ ...editingEntity, name: e.target.value })
                    : setNewEntity({ ...newEntity, name: e.target.value })
                }
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
                placeholder="Enter entity name"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Type</label>
              <select
                value={editingEntity ? editingEntity.entity_type : newEntity.entity_type}
                onChange={(e) => 
                  editingEntity 
                    ? setEditingEntity({ ...editingEntity, entity_type: e.target.value as any })
                    : setNewEntity({ ...newEntity, entity_type: e.target.value as any })
                }
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
              >
                <option value="person">Person</option>
                <option value="organization">Organization</option>
                <option value="vessel">Vessel</option>
                <option value="other">Other</option>
              </select>
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Birth Date</label>
              <input
                type="date"
                value={editingEntity ? editingEntity.birth_date || '' : newEntity.birth_date}
                onChange={(e) => 
                  editingEntity 
                    ? setEditingEntity({ ...editingEntity, birth_date: e.target.value })
                    : setNewEntity({ ...newEntity, birth_date: e.target.value })
                }
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Nationality</label>
              <input
                type="text"
                value={editingEntity ? editingEntity.nationality || '' : newEntity.nationality}
                onChange={(e) => 
                  editingEntity 
                    ? setEditingEntity({ ...editingEntity, nationality: e.target.value })
                    : setNewEntity({ ...newEntity, nationality: e.target.value })
                }
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
                placeholder="e.g., US, UK, FR"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Country</label>
              <input
                type="text"
                value={editingEntity ? editingEntity.country || '' : newEntity.country}
                onChange={(e) => 
                  editingEntity 
                    ? setEditingEntity({ ...editingEntity, country: e.target.value })
                    : setNewEntity({ ...newEntity, country: e.target.value })
                }
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
                placeholder="Country of residence/operation"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Minimum Score (%)</label>
              <input
                type="number"
                value={editingEntity ? editingEntity.minimum_score : newEntity.minimum_score}
                onChange={(e) => 
                  editingEntity 
                    ? setEditingEntity({ ...editingEntity, minimum_score: parseInt(e.target.value) })
                    : setNewEntity({ ...newEntity, minimum_score: parseInt(e.target.value) })
                }
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
                min="0"
                max="100"
              />
            </div>

            <div className="md:col-span-2">
              <label className="block text-sm font-medium text-gray-700 mb-1">Aliases (comma-separated)</label>
              <input
                type="text"
                value={editingEntity ? (editingEntity.aliases || []).join(', ') : newEntity.aliases.join(', ')}
                onChange={(e) => 
                  editingEntity 
                    ? setEditingEntity({ ...editingEntity, aliases: e.target.value.split(',').map(s => s.trim()) })
                    : handleAliasesChange(e.target.value)
                }
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
                placeholder="Alternative names, separated by commas"
              />
            </div>

            <div className="md:col-span-2">
              <label className="block text-sm font-medium text-gray-700 mb-1">Notes</label>
              <textarea
                value={editingEntity ? editingEntity.notes || '' : newEntity.notes}
                onChange={(e) => 
                  editingEntity 
                    ? setEditingEntity({ ...editingEntity, notes: e.target.value })
                    : setNewEntity({ ...newEntity, notes: e.target.value })
                }
                className="w-full border border-gray-300 rounded-lg px-3 py-2"
                rows={3}
                placeholder="Additional notes about this entity"
              />
            </div>

            <div className="md:col-span-2">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={editingEntity ? editingEntity.exact_match_only : newEntity.exact_match_only}
                  onChange={(e) => 
                    editingEntity 
                      ? setEditingEntity({ ...editingEntity, exact_match_only: e.target.checked })
                      : setNewEntity({ ...newEntity, exact_match_only: e.target.checked })
                  }
                  className="rounded"
                />
                <span className="text-sm">Exact match only (no fuzzy matching)</span>
              </label>
            </div>
          </div>

          <div className="flex gap-2 mt-4">
            <button
              onClick={editingEntity ? () => updateEntity(editingEntity) : addEntity}
              disabled={editingEntity ? !editingEntity.name : !newEntity.name}
              className="bg-blue-500 text-white px-4 py-2 rounded-lg hover:bg-blue-600 disabled:opacity-50"
            >
              {editingEntity ? 'Update Entity' : 'Add Entity'}
            </button>
            <button
              onClick={() => {
                setShowAddForm(false);
                setEditingEntity(null);
                resetForm();
              }}
              className="bg-gray-500 text-white px-4 py-2 rounded-lg hover:bg-gray-600"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      <div className="space-y-4">
        {entities.map((entity) => (
          <div key={entity.id} className="bg-white border border-gray-200 rounded-lg p-4">
            <div className="flex items-start justify-between">
              <div className="flex items-start gap-3">
                <div className={`p-2 rounded-lg ${getStatusColor(entity.status, entity.total_alerts)}`}>
                  {getEntityIcon(entity.entity_type)}
                </div>
                
                <div className="flex-1">
                  <div className="flex items-center gap-2 mb-1">
                    <h4 className="font-medium text-lg">{entity.name}</h4>
                    <span className={`px-2 py-1 text-xs rounded-full ${
                      entity.status === 'active' 
                        ? 'bg-green-100 text-green-800' 
                        : 'bg-yellow-100 text-yellow-800'
                    }`}>
                      {entity.status}
                    </span>
                    {entity.total_alerts > 0 && (
                      <span className="bg-orange-100 text-orange-800 px-2 py-1 text-xs rounded-full flex items-center gap-1">
                        <AlertTriangle className="w-3 h-3" />
                        {entity.total_alerts} alerts
                      </span>
                    )}
                  </div>
                  
                  <div className="text-sm text-gray-600 space-y-1">
                    <div className="flex items-center gap-4">
                      <span className="capitalize">{entity.entity_type.replace('_', ' ')}</span>
                      {entity.nationality && (
                        <span className="flex items-center gap-1">
                          <MapPin className="w-3 h-3" />
                          {entity.nationality}
                        </span>
                      )}
                      {entity.birth_date && (
                        <span className="flex items-center gap-1">
                          <Calendar className="w-3 h-3" />
                          {entity.birth_date}
                        </span>
                      )}
                    </div>
                    
                    {entity.aliases && entity.aliases.length > 0 && (
                      <div className="text-xs">
                        <strong>Aliases:</strong> {entity.aliases.join(', ')}
                      </div>
                    )}
                    
                    <div className="flex items-center gap-4 text-xs">
                      <span>Score threshold: {entity.minimum_score}%</span>
                      <span>Added: {formatDate(entity.added_at)}</span>
                      <span>Last checked: {formatDate(entity.last_checked)}</span>
                      {entity.last_match_score && (
                        <span className="font-medium text-orange-600">
                          Last score: {entity.last_match_score}%
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              </div>

              <div className="flex gap-2">
                <button
                  onClick={() => toggleEntityStatus(entity)}
                  className={`p-2 rounded ${
                    entity.status === 'active'
                      ? 'bg-yellow-100 text-yellow-700 hover:bg-yellow-200'
                      : 'bg-green-100 text-green-700 hover:bg-green-200'
                  }`}
                  title={entity.status === 'active' ? 'Pause monitoring' : 'Resume monitoring'}
                >
                  {entity.status === 'active' ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
                </button>
                
                <button
                  onClick={() => setEditingEntity(entity)}
                  className="p-2 bg-blue-100 text-blue-700 rounded hover:bg-blue-200"
                  title="Edit entity"
                >
                  <Edit className="w-4 h-4" />
                </button>
                
                <button
                  onClick={() => removeEntity(entity.id)}
                  className="p-2 bg-red-100 text-red-700 rounded hover:bg-red-200"
                  title="Remove entity"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>

            {entity.notes && (
              <div className="mt-3 p-3 bg-gray-50 rounded text-sm">
                <strong>Notes:</strong> {entity.notes}
              </div>
            )}
          </div>
        ))}
      </div>

      {entities.length === 0 && !loading && (
        <div className="text-center py-12">
          <div className="text-gray-400 mb-4">
            <User className="w-16 h-16 mx-auto" />
          </div>
          <h4 className="text-lg font-medium text-gray-600 mb-2">No Entities Added</h4>
          <p className="text-gray-500 mb-4">Start by adding entities to monitor for sanctions and PEP updates.</p>
          <button
            onClick={() => setShowAddForm(true)}
            className="bg-blue-500 text-white px-6 py-2 rounded-lg hover:bg-blue-600"
          >
            Add First Entity
          </button>
        </div>
      )}
    </div>
  );
};

export default MonitoredEntities;