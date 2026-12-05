import React, { useState, useEffect } from 'react';
import { Briefcase, Plus, Calendar, Clock, CheckCircle, AlertTriangle } from 'lucide-react';

interface Mission {
  id: number;
  entity_id: number;
  title: string;
  description: string;
  status: string;
  start_date: string;
  end_date: string;
  created_at: string;
}

const ControlMissions: React.FC = () => {
  const [missions, setMissions] = useState<Mission[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchMissions();
  }, []);

  const fetchMissions = async () => {
    try {
      const response = await fetch('/api/v1/control-missions', {
        headers: {
          'Authorization': `Bearer ${localStorage.getItem('access_token')}`
        }
      });
      if (!response.ok) throw new Error('Failed to fetch missions');
      const data = await response.json();
      setMissions(data);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const getStatusColor = (status: string) => {
    switch(status) {
      case 'PLANNED': return 'bg-gray-100 text-gray-800 border-gray-200';
      case 'IN_PROGRESS': return 'bg-blue-100 text-blue-800 border-blue-200';
      case 'REPORTING': return 'bg-yellow-100 text-yellow-800 border-yellow-200';
      case 'COMPLETED': return 'bg-green-100 text-green-800 border-green-200';
      case 'CANCELLED': return 'bg-red-100 text-red-800 border-red-200';
      default: return 'bg-gray-100 text-gray-800';
    }
  };

  return (
    <div className="p-6">
      <div className="flex justify-between items-center mb-6">
        <div>
          <h2 className="text-2xl font-bold text-gray-900 flex items-center gap-2">
            <Briefcase className="h-6 w-6 text-blue-600" />
            Control Missions
          </h2>
          <p className="text-gray-600 mt-1">Manage ACAPS LBC/FT control missions and audits</p>
        </div>
        <button className="flex items-center gap-2 bg-blue-600 text-white px-4 py-2 rounded-lg hover:bg-blue-700 transition-colors">
          <Plus className="h-4 w-4" />
          New Mission
        </button>
      </div>

      {error && (
        <div className="mb-4 p-4 bg-red-50 text-red-700 border border-red-200 rounded-lg flex items-center gap-2">
          <AlertTriangle className="h-5 w-5" />
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex justify-center items-center h-64">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600"></div>
        </div>
      ) : missions.length === 0 ? (
        <div className="text-center py-12 bg-white rounded-lg border border-gray-200">
          <Briefcase className="mx-auto h-12 w-12 text-gray-400 mb-3" />
          <h3 className="text-lg font-medium text-gray-900">No missions found</h3>
          <p className="text-gray-500 mt-1">Get started by creating a new control mission.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {missions.map(mission => (
            <div key={mission.id} className="bg-white rounded-lg shadow-sm border border-gray-200 p-5 hover:shadow-md transition-shadow">
              <div className="flex justify-between items-start mb-3">
                <h3 className="font-semibold text-gray-900 text-lg truncate" title={mission.title}>
                  {mission.title}
                </h3>
                <span className={`text-xs px-2 py-1 rounded-full border ${getStatusColor(mission.status)}`}>
                  {mission.status}
                </span>
              </div>
              
              <p className="text-sm text-gray-600 mb-4 line-clamp-2 min-h-[40px]">
                {mission.description || 'No description provided.'}
              </p>
              
              <div className="space-y-2 text-sm text-gray-500">
                <div className="flex items-center gap-2">
                  <Calendar className="h-4 w-4" />
                  <span>
                    {mission.start_date ? new Date(mission.start_date).toLocaleDateString() : 'TBD'} - 
                    {mission.end_date ? new Date(mission.end_date).toLocaleDateString() : 'TBD'}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <Clock className="h-4 w-4" />
                  <span>Created {new Date(mission.created_at).toLocaleDateString()}</span>
                </div>
              </div>
              
              <div className="mt-5 pt-4 border-t border-gray-100 flex justify-end">
                <button className="text-blue-600 hover:text-blue-800 text-sm font-medium">
                  View Details &rarr;
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default ControlMissions;
