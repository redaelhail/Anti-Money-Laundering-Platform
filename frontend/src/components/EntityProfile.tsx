import React, { useState, useEffect } from 'react';
import { 
  Building2, 
  Shield, 
  Users, 
  Mail, 
  Phone, 
  Calendar,
  TrendingUp,
  AlertTriangle,
  CheckCircle,
  Clock,
  MapPin,
  FileText,
  Plus,
  Trash2,
  X
} from 'lucide-react';

interface EntityProfileProps {
  entityId: number;
  onEntityUpdated?: () => void;
}

interface SupervisedEntity {
  id: number;
  denomination: string;
  commercial_name?: string;
  category: string;
  registration_number?: string;
  tax_id?: string;
  headquarters_address?: string;
  city?: string;
  status: string;
  authorized_capital?: number;
  paid_capital?: number;
  activities_authorized?: string[];
  license_number?: string;
  pep_exposure?: boolean;
  foreign_clients_ratio?: number;
  cash_transactions_volume?: number;
  created_at: string;
  updated_at: string;
  notes?: string;
  directors: EntityDirector[];
  lbc_contacts: EntityLBCContact[];
}

interface EntityDirector {
  id: number;
  full_name: string;
  position_title: string;
  national_id?: string;
  nationality?: string;
  is_effective_director: boolean;
  is_pep?: boolean;
  sanctions_screening_status?: string;
  appointment_date: string;
  is_active: boolean;
  tenure_years: number;
  risk_flags?: string[];
}

interface EntityLBCContact {
  id: number;
  full_name: string;
  position_title: string;
  email: string;
  phone: string;
  is_primary_contact: boolean;
  is_compliance_officer: boolean;
  certification_status: string;
  training_status: string;
}


const EntityProfile: React.FC<EntityProfileProps> = ({ entityId, onEntityUpdated }) => {
  const [entity, setEntity] = useState<SupervisedEntity | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [savingPerson, setSavingPerson] = useState(false);
  const [activeTab, setActiveTab] = useState('overview');

  const [showAddDirector, setShowAddDirector] = useState(false);
  const [directorForm, setDirectorForm] = useState({
    full_name: '',
    position_title: '',
    national_id: '',
    nationality: 'Morocco',
    appointment_date: new Date().toISOString().split('T')[0],
    is_effective_director: true,
    is_pep: false,
    sanctions_screening_status: 'pending',
  });

  const [showAddContact, setShowAddContact] = useState(false);
  const [contactForm, setContactForm] = useState({
    full_name: '',
    position_title: 'Responsable Conformité LBC/FT',
    email: '',
    phone: '',
    is_primary_contact: true,
    is_compliance_officer: true,
  });

  const handleAddDirector = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!directorForm.full_name.trim() || !directorForm.position_title.trim()) return;
    setSavingPerson(true);
    setActionError(null);
    try {
      const token = localStorage.getItem('access_token');
      const res = await fetch(`/api/v1/entities/${entityId}/directors`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          full_name: directorForm.full_name.trim(),
          position_title: directorForm.position_title.trim(),
          national_id: directorForm.national_id.trim() || null,
          nationality: directorForm.nationality.trim() || null,
          appointment_date: directorForm.appointment_date
            ? new Date(directorForm.appointment_date).toISOString()
            : new Date().toISOString(),
          is_effective_director: directorForm.is_effective_director,
          is_pep: directorForm.is_pep,
          sanctions_screening_status: directorForm.sanctions_screening_status,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body?.detail || `Failed to map director (HTTP ${res.status})`);
      }
      setShowAddDirector(false);
      setDirectorForm({
        full_name: '',
        position_title: '',
        national_id: '',
        nationality: 'Morocco',
        appointment_date: new Date().toISOString().split('T')[0],
        is_effective_director: true,
        is_pep: false,
        sanctions_screening_status: 'pending',
      });
      await fetchEntityDetails();
      onEntityUpdated?.();
    } catch (err: any) {
      setActionError(err.message || 'Failed to add director');
    } finally {
      setSavingPerson(false);
    }
  };

  const handleRemoveDirector = async (directorId: number) => {
    setActionError(null);
    try {
      const token = localStorage.getItem('access_token');
      const res = await fetch(`/api/v1/entities/${entityId}/directors/${directorId}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body?.detail || `Failed to remove director (HTTP ${res.status})`);
      }
      await fetchEntityDetails();
      onEntityUpdated?.();
    } catch (err: any) {
      setActionError(err.message || 'Failed to remove director');
    }
  };

  const handleAddContact = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!contactForm.full_name.trim() || !contactForm.email.trim() || !contactForm.phone.trim()) return;
    setSavingPerson(true);
    setActionError(null);
    try {
      const token = localStorage.getItem('access_token');
      const res = await fetch(`/api/v1/entities/${entityId}/lbc-contacts`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          full_name: contactForm.full_name.trim(),
          position_title: contactForm.position_title.trim() || 'LBC/FT Contact',
          email: contactForm.email.trim(),
          phone: contactForm.phone.trim(),
          is_primary_contact: contactForm.is_primary_contact,
          is_compliance_officer: contactForm.is_compliance_officer,
          appointment_date: new Date().toISOString(),
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body?.detail || `Failed to map LBC contact (HTTP ${res.status})`);
      }
      setShowAddContact(false);
      setContactForm({
        full_name: '',
        position_title: 'Responsable Conformité LBC/FT',
        email: '',
        phone: '',
        is_primary_contact: true,
        is_compliance_officer: true,
      });
      await fetchEntityDetails();
      onEntityUpdated?.();
    } catch (err: any) {
      setActionError(err.message || 'Failed to add LBC contact');
    } finally {
      setSavingPerson(false);
    }
  };

  const handleRemoveContact = async (contactId: number) => {
    setActionError(null);
    try {
      const token = localStorage.getItem('access_token');
      const res = await fetch(`/api/v1/entities/${entityId}/lbc-contacts/${contactId}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body?.detail || `Failed to remove LBC contact (HTTP ${res.status})`);
      }
      await fetchEntityDetails();
      onEntityUpdated?.();
    } catch (err: any) {
      setActionError(err.message || 'Failed to remove LBC contact');
    }
  };

  useEffect(() => {
    fetchEntityDetails();
  }, [entityId]);

  const fetchEntityDetails = async () => {
    try {
      setLoading(true);
      setError(null);

      const token = localStorage.getItem('access_token');
      if (!token) {
        throw new Error('No authentication token found');
      }
      
      const response = await fetch(`/api/v1/entities/${entityId}`, {
        headers: {
          'Authorization': `Bearer ${token}`
        }
      });

      if (!response.ok) {
        throw new Error(`Failed to fetch entity details (${response.status})`);
      }

      const data = await response.json();
      setEntity(data);
    } catch (err) {
      console.error('Error in fetchEntityDetails:', err);
      setError(err instanceof Error ? err.message : 'An error occurred');
    } finally {
      setLoading(false);
    }
  };

  const formatCurrency = (amount: number | undefined) => {
    if (!amount) return 'N/A';
    return new Intl.NumberFormat('fr-MA', {
      style: 'currency',
      currency: 'MAD',
      minimumFractionDigits: 0,
      maximumFractionDigits: 0,
    }).format(amount);
  };

  const formatDate = (dateString: string) => {
    return new Date(dateString).toLocaleDateString('fr-FR', {
      year: 'numeric',
      month: 'long',
      day: 'numeric'
    });
  };


  const getStatusColor = (status: string) => {
    switch (status?.toLowerCase()) {
      case 'active': return 'text-green-600 bg-green-50';
      case 'inactive': return 'text-gray-600 bg-gray-50';
      case 'suspended': return 'text-red-600 bg-red-50';
      case 'under_investigation': return 'text-orange-600 bg-orange-50';
      default: return 'text-gray-600 bg-gray-50';
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center p-8">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-600"></div>
        <span className="ml-2 text-gray-600">Chargement du profil de l'entité...</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="bg-red-50 border border-red-200 rounded-md p-4">
        <div className="flex items-center">
          <AlertTriangle className="h-5 w-5 text-red-400 mr-2" />
          <span className="text-red-800">{error}</span>
        </div>
      </div>
    );
  }

  if (!entity) {
    return (
      <div className="text-center p-8">
        <Building2 className="h-12 w-12 text-gray-400 mx-auto mb-4" />
        <h3 className="text-lg font-medium text-gray-900 mb-2">Entité non trouvée</h3>
        <p className="text-gray-500">L'entité demandée n'a pas pu être trouvée.</p>
        <button
          onClick={fetchEntityDetails}
          className="mt-4 bg-blue-600 text-white px-4 py-2 rounded-md hover:bg-blue-700"
        >
          Réessayer
        </button>
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6">
      {/* Header */}
      <div className="bg-white rounded-lg shadow-sm border p-6">
        <div className="flex items-start justify-between">
          <div className="flex items-start space-x-4">
            <div className="bg-blue-100 p-3 rounded-lg">
              <Building2 className="h-8 w-8 text-blue-600" />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-gray-900">{entity.denomination}</h1>
              {entity.commercial_name && (
                <p className="text-gray-600 mt-1">Nom commercial: {entity.commercial_name}</p>
              )}
              <div className="flex items-center space-x-4 mt-2">
                <span className={`px-3 py-1 rounded-full text-sm font-medium ${getStatusColor(entity.status)}`}>
                  {entity.status}
                </span>
                <span className="text-sm text-gray-500">
                  {entity.category.replace('_', ' ').toUpperCase()}
                </span>
              </div>
            </div>
          </div>
          <div className="text-right text-sm text-gray-500">
            <p>Créé le {formatDate(entity.created_at)}</p>
            <p>Mis à jour le {formatDate(entity.updated_at)}</p>
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div className="bg-white rounded-lg shadow-sm border">
        <div className="border-b border-gray-200">
          <nav className="-mb-px flex space-x-8 px-6">
            {[
              { id: 'overview', label: 'Vue d\'ensemble', icon: Building2 },
              { id: 'directors', label: 'Dirigeants', icon: Users },
              { id: 'contacts', label: 'Contacts LBC/FT', icon: Mail }
            ].map((tab) => (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`flex items-center py-4 px-1 border-b-2 font-medium text-sm ${
                  activeTab === tab.id
                    ? 'border-blue-500 text-blue-600'
                    : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
                }`}
              >
                <tab.icon className="h-4 w-4 mr-2" />
                {tab.label}
              </button>
            ))}
          </nav>
        </div>

        <div className="p-6">
          {/* Overview Tab */}
          {activeTab === 'overview' && (
            <div className="space-y-6">
              {/* Basic Information */}
              <div>
                <h3 className="text-lg font-medium text-gray-900 mb-4 flex items-center">
                  <FileText className="h-5 w-5 mr-2" />
                  Informations générales
                </h3>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                  <div className="bg-gray-50 p-4 rounded-lg">
                    <div className="text-sm font-medium text-gray-500">N° d'immatriculation</div>
                    <div className="mt-1 text-sm text-gray-900">{entity.registration_number || 'N/A'}</div>
                  </div>
                  <div className="bg-gray-50 p-4 rounded-lg">
                    <div className="text-sm font-medium text-gray-500">Identifiant fiscal</div>
                    <div className="mt-1 text-sm text-gray-900">{entity.tax_id || 'N/A'}</div>
                  </div>
                  <div className="bg-gray-50 p-4 rounded-lg">
                    <div className="text-sm font-medium text-gray-500">N° de licence</div>
                    <div className="mt-1 text-sm text-gray-900">{entity.license_number || 'N/A'}</div>
                  </div>
                  <div className="bg-gray-50 p-4 rounded-lg">
                    <div className="text-sm font-medium text-gray-500">Siège social</div>
                    <div className="mt-1 text-sm text-gray-900">
                      <div className="flex items-start">
                        <MapPin className="h-4 w-4 text-gray-400 mr-1 mt-0.5" />
                        <div>
                          {entity.headquarters_address && <div>{entity.headquarters_address}</div>}
                          {entity.city && <div>{entity.city}</div>}
                        </div>
                      </div>
                    </div>
                  </div>
                  <div className="bg-gray-50 p-4 rounded-lg">
                    <div className="text-sm font-medium text-gray-500">Capital autorisé</div>
                    <div className="mt-1 text-sm text-gray-900">{formatCurrency(entity.authorized_capital)}</div>
                  </div>
                  <div className="bg-gray-50 p-4 rounded-lg">
                    <div className="text-sm font-medium text-gray-500">Capital libéré</div>
                    <div className="mt-1 text-sm text-gray-900">{formatCurrency(entity.paid_capital)}</div>
                  </div>
                </div>
              </div>

              {/* Activities */}
              {entity.activities_authorized && entity.activities_authorized.length > 0 && (
                <div>
                  <h3 className="text-lg font-medium text-gray-900 mb-4">Activités autorisées</h3>
                  <div className="flex flex-wrap gap-2">
                    {entity.activities_authorized.map((activity, index) => (
                      <span
                        key={index}
                        className="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-blue-100 text-blue-800"
                      >
                        {activity}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {/* Financial Metrics */}
              <div>
                <h3 className="text-lg font-medium text-gray-900 mb-4 flex items-center">
                  <TrendingUp className="h-5 w-5 mr-2" />
                  Indicateurs financiers clés
                </h3>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
                  <div className="bg-gray-50 p-4 rounded-lg">
                    <div className="text-sm font-medium text-gray-500">Capital Autorisé</div>
                    <div className="mt-1 text-lg font-semibold text-gray-900">
                      {formatCurrency(entity.authorized_capital)}
                    </div>
                  </div>
                  <div className="bg-gray-50 p-4 rounded-lg">
                    <div className="text-sm font-medium text-gray-500">Capital Libéré</div>
                    <div className="mt-1 text-lg font-semibold text-gray-900">
                      {formatCurrency(entity.paid_capital)}
                    </div>
                  </div>
                </div>
              </div>

              {/* Risk Indicators */}
              <div>
                <h3 className="text-lg font-medium text-gray-900 mb-4 flex items-center">
                  <AlertTriangle className="h-5 w-5 mr-2" />
                  Indicateurs de risque
                </h3>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="bg-yellow-50 border border-yellow-200 p-4 rounded-lg">
                    <div className="text-sm font-medium text-yellow-800">Exposition aux PPE</div>
                    <div className="mt-1 text-sm text-yellow-700">
                      {entity.pep_exposure ? 'Oui' : 'Non'}
                    </div>
                  </div>
                  <div className="bg-yellow-50 border border-yellow-200 p-4 rounded-lg">
                    <div className="text-sm font-medium text-yellow-800">Clients étrangers</div>
                    <div className="mt-1 text-sm text-yellow-700">
                      {entity.foreign_clients_ratio ? `${(entity.foreign_clients_ratio * 100).toFixed(1)}%` : 'N/A'}
                    </div>
                  </div>
                  <div className="bg-yellow-50 border border-yellow-200 p-4 rounded-lg">
                    <div className="text-sm font-medium text-yellow-800">Volume transactions liquides</div>
                    <div className="mt-1 text-sm text-yellow-700">
                      {formatCurrency(entity.cash_transactions_volume)}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}


          {/* Directors Tab */}
          {activeTab === 'directors' && (
            <div className="space-y-4">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-lg font-medium text-gray-900 flex items-center">
                  <Users className="h-5 w-5 mr-2" />
                  Dirigeants ({entity.directors.length})
                </h3>
                <button
                  onClick={() => {
                    setShowAddDirector((prev) => !prev);
                    setActionError(null);
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-sky-600 text-white text-sm font-medium rounded-lg hover:bg-sky-700"
                >
                  {showAddDirector ? <X className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
                  {showAddDirector ? 'Cancel' : 'Map Person / Director'}
                </button>
              </div>

              {actionError && (
                <div className="bg-red-50 border border-red-200 text-red-700 px-3 py-2 rounded-lg text-sm">
                  {actionError}
                </div>
              )}

              {showAddDirector && (
                <form
                  onSubmit={handleAddDirector}
                  className="bg-slate-50 border border-slate-200 rounded-lg p-4 space-y-3"
                >
                  <div className="text-sm font-semibold text-slate-800">
                    Link a Director / Key Person to {entity.denomination}
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Full Name *
                      </label>
                      <input
                        type="text"
                        required
                        value={directorForm.full_name}
                        onChange={(e) =>
                          setDirectorForm({ ...directorForm, full_name: e.target.value })
                        }
                        placeholder="e.g., Karim Benjelloun"
                        className="w-full px-3 py-1.5 text-sm border border-slate-300 rounded-lg bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Position / Role *
                      </label>
                      <input
                        type="text"
                        required
                        value={directorForm.position_title}
                        onChange={(e) =>
                          setDirectorForm({ ...directorForm, position_title: e.target.value })
                        }
                        placeholder="e.g., Directeur Général, Administrateur"
                        className="w-full px-3 py-1.5 text-sm border border-slate-300 rounded-lg bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        National ID / CIN (links shared directors)
                      </label>
                      <input
                        type="text"
                        value={directorForm.national_id}
                        onChange={(e) =>
                          setDirectorForm({ ...directorForm, national_id: e.target.value })
                        }
                        placeholder="e.g., BE123456"
                        className="w-full px-3 py-1.5 text-sm border border-slate-300 rounded-lg bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Nationality
                      </label>
                      <input
                        type="text"
                        value={directorForm.nationality}
                        onChange={(e) =>
                          setDirectorForm({ ...directorForm, nationality: e.target.value })
                        }
                        placeholder="e.g., Morocco"
                        className="w-full px-3 py-1.5 text-sm border border-slate-300 rounded-lg bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Appointment Date
                      </label>
                      <input
                        type="date"
                        value={directorForm.appointment_date}
                        onChange={(e) =>
                          setDirectorForm({ ...directorForm, appointment_date: e.target.value })
                        }
                        className="w-full px-3 py-1.5 text-sm border border-slate-300 rounded-lg bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Sanctions Screening Status
                      </label>
                      <select
                        value={directorForm.sanctions_screening_status}
                        onChange={(e) =>
                          setDirectorForm({
                            ...directorForm,
                            sanctions_screening_status: e.target.value,
                          })
                        }
                        className="w-full px-3 py-1.5 text-sm border border-slate-300 rounded-lg bg-white"
                      >
                        <option value="pending">Pending</option>
                        <option value="clear">Clear</option>
                        <option value="flagged">Flagged</option>
                      </select>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-4 pt-1">
                    <label className="inline-flex items-center gap-2 text-xs text-slate-700">
                      <input
                        type="checkbox"
                        checked={directorForm.is_effective_director}
                        onChange={(e) =>
                          setDirectorForm({
                            ...directorForm,
                            is_effective_director: e.target.checked,
                          })
                        }
                        className="rounded"
                      />
                      Dirigeant effectif (Effective Director)
                    </label>
                    <label className="inline-flex items-center gap-2 text-xs text-slate-700">
                      <input
                        type="checkbox"
                        checked={directorForm.is_pep}
                        onChange={(e) =>
                          setDirectorForm({ ...directorForm, is_pep: e.target.checked })
                        }
                        className="rounded"
                      />
                      Politically Exposed Person (PEP)
                    </label>
                  </div>
                  <div className="flex justify-end gap-2 pt-2">
                    <button
                      type="button"
                      onClick={() => setShowAddDirector(false)}
                      className="px-3 py-1.5 text-sm text-slate-600 border border-slate-300 rounded-lg hover:bg-slate-100"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={savingPerson}
                      className="px-4 py-1.5 text-sm bg-sky-600 text-white rounded-lg hover:bg-sky-700 disabled:opacity-50 font-medium"
                    >
                      {savingPerson ? 'Saving...' : 'Save Director'}
                    </button>
                  </div>
                </form>
              )}

              {entity.directors.length > 0 ? (
                <div className="space-y-4">
                  {entity.directors.map((director) => (
                    <div key={director.id} className="border border-gray-200 rounded-lg p-4">
                      <div className="flex items-start justify-between">
                        <div className="flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <h4 className="text-lg font-medium text-gray-900">{director.full_name}</h4>
                            {director.is_effective_director && (
                              <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-blue-100 text-blue-800">
                                Dirigeant effectif
                              </span>
                            )}
                            {director.is_pep && (
                              <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-semibold bg-red-100 text-red-800">
                                PEP
                              </span>
                            )}
                            {director.sanctions_screening_status === 'flagged' && (
                              <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-semibold bg-red-600 text-white">
                                Sanctions Flagged
                              </span>
                            )}
                            {!director.is_active && (
                              <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-gray-100 text-gray-800">
                                Inactif
                              </span>
                            )}
                          </div>
                          <p className="text-gray-600 mt-1">{director.position_title}</p>
                          <div className="flex flex-wrap items-center gap-4 mt-2 text-sm text-gray-500">
                            {director.national_id && <span>CIN: {director.national_id}</span>}
                            {director.nationality && <span>{director.nationality}</span>}
                            <span className="flex items-center">
                              <Calendar className="h-4 w-4 mr-1" />
                              Nommé le {formatDate(director.appointment_date)}
                            </span>
                            <span className="flex items-center">
                              <Clock className="h-4 w-4 mr-1" />
                              {director.tenure_years} années d'ancienneté
                            </span>
                          </div>
                        </div>
                        <button
                          onClick={() => handleRemoveDirector(director.id)}
                          className="p-1.5 text-slate-400 hover:text-red-600 hover:bg-red-50 rounded"
                          title="Remove director"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center p-8 bg-gray-50 rounded-lg">
                  <Users className="h-12 w-12 text-gray-400 mx-auto mb-4" />
                  <p className="text-gray-600">Aucun dirigeant enregistré</p>
                </div>
              )}
            </div>
          )}

          {/* Contacts Tab */}
          {activeTab === 'contacts' && (
            <div className="space-y-4">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-lg font-medium text-gray-900 flex items-center">
                  <Mail className="h-5 w-5 mr-2" />
                  Contacts LBC/FT ({entity.lbc_contacts.length})
                </h3>
                <button
                  onClick={() => {
                    setShowAddContact((prev) => !prev);
                    setActionError(null);
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-emerald-600 text-white text-sm font-medium rounded-lg hover:bg-emerald-700"
                >
                  {showAddContact ? <X className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
                  {showAddContact ? 'Cancel' : 'Add LBC/FT Contact'}
                </button>
              </div>

              {actionError && (
                <div className="bg-red-50 border border-red-200 text-red-700 px-3 py-2 rounded-lg text-sm">
                  {actionError}
                </div>
              )}

              {showAddContact && (
                <form
                  onSubmit={handleAddContact}
                  className="bg-slate-50 border border-slate-200 rounded-lg p-4 space-y-3"
                >
                  <div className="text-sm font-semibold text-slate-800">
                    Link an LBC/FT Contact to {entity.denomination}
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Full Name *
                      </label>
                      <input
                        type="text"
                        required
                        value={contactForm.full_name}
                        onChange={(e) =>
                          setContactForm({ ...contactForm, full_name: e.target.value })
                        }
                        placeholder="e.g., Salma Berrada"
                        className="w-full px-3 py-1.5 text-sm border border-slate-300 rounded-lg bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Position / Title *
                      </label>
                      <input
                        type="text"
                        required
                        value={contactForm.position_title}
                        onChange={(e) =>
                          setContactForm({ ...contactForm, position_title: e.target.value })
                        }
                        className="w-full px-3 py-1.5 text-sm border border-slate-300 rounded-lg bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Email *
                      </label>
                      <input
                        type="email"
                        required
                        value={contactForm.email}
                        onChange={(e) =>
                          setContactForm({ ...contactForm, email: e.target.value })
                        }
                        placeholder="compliance@company.ma"
                        className="w-full px-3 py-1.5 text-sm border border-slate-300 rounded-lg bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Phone *
                      </label>
                      <input
                        type="text"
                        required
                        value={contactForm.phone}
                        onChange={(e) =>
                          setContactForm({ ...contactForm, phone: e.target.value })
                        }
                        placeholder="+212 5 22 00 00 00"
                        className="w-full px-3 py-1.5 text-sm border border-slate-300 rounded-lg bg-white"
                      />
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-4 pt-1">
                    <label className="inline-flex items-center gap-2 text-xs text-slate-700">
                      <input
                        type="checkbox"
                        checked={contactForm.is_primary_contact}
                        onChange={(e) =>
                          setContactForm({ ...contactForm, is_primary_contact: e.target.checked })
                        }
                        className="rounded"
                      />
                      Primary LBC/FT Contact
                    </label>
                    <label className="inline-flex items-center gap-2 text-xs text-slate-700">
                      <input
                        type="checkbox"
                        checked={contactForm.is_compliance_officer}
                        onChange={(e) =>
                          setContactForm({
                            ...contactForm,
                            is_compliance_officer: e.target.checked,
                          })
                        }
                        className="rounded"
                      />
                      Compliance Officer
                    </label>
                  </div>
                  <div className="flex justify-end gap-2 pt-2">
                    <button
                      type="button"
                      onClick={() => setShowAddContact(false)}
                      className="px-3 py-1.5 text-sm text-slate-600 border border-slate-300 rounded-lg hover:bg-slate-100"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={savingPerson}
                      className="px-4 py-1.5 text-sm bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 disabled:opacity-50 font-medium"
                    >
                      {savingPerson ? 'Saving...' : 'Save Contact'}
                    </button>
                  </div>
                </form>
              )}

              {entity.lbc_contacts.length > 0 ? (
                <div className="space-y-4">
                  {entity.lbc_contacts.map((contact) => (
                    <div key={contact.id} className="border border-gray-200 rounded-lg p-4">
                      <div className="flex items-start justify-between">
                        <div className="flex-1">
                          <div className="flex items-center space-x-3">
                            <h4 className="text-lg font-medium text-gray-900">{contact.full_name}</h4>
                            {contact.is_primary_contact && (
                              <span className="inline-flex items-center px-2 py-1 rounded text-xs font-medium bg-green-100 text-green-800">
                                Contact principal
                              </span>
                            )}
                            {contact.is_compliance_officer && (
                              <span className="inline-flex items-center px-2 py-1 rounded text-xs font-medium bg-blue-100 text-blue-800">
                                Responsable conformité
                              </span>
                            )}
                          </div>
                          <p className="text-gray-600 mt-1">{contact.position_title}</p>
                          <div className="flex items-center space-x-4 mt-2 text-sm text-gray-500">
                            <span className="flex items-center">
                              <Mail className="h-4 w-4 mr-1" />
                              {contact.email}
                            </span>
                            <span className="flex items-center">
                              <Phone className="h-4 w-4 mr-1" />
                              {contact.phone}
                            </span>
                          </div>
                          <div className="flex items-center space-x-4 mt-2">
                            <span className={`px-2 py-1 rounded text-xs font-medium ${
                              contact.certification_status === 'valid'
                                ? 'bg-green-100 text-green-800'
                                : contact.certification_status === 'expired'
                                ? 'bg-red-100 text-red-800'
                                : 'bg-gray-100 text-gray-800'
                            }`}>
                              Certification: {contact.certification_status}
                            </span>
                            <span className={`px-2 py-1 rounded text-xs font-medium ${
                              contact.training_status === 'current'
                                ? 'bg-green-100 text-green-800'
                                : contact.training_status === 'overdue'
                                ? 'bg-red-100 text-red-800'
                                : 'bg-yellow-100 text-yellow-800'
                            }`}>
                              Formation: {contact.training_status}
                            </span>
                          </div>
                        </div>
                        <button
                          onClick={() => handleRemoveContact(contact.id)}
                          className="p-1.5 text-slate-400 hover:text-red-600 hover:bg-red-50 rounded"
                          title="Remove contact"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center p-8 bg-gray-50 rounded-lg">
                  <Mail className="h-12 w-12 text-gray-400 mx-auto mb-4" />
                  <p className="text-gray-600">Aucun contact LBC/FT enregistré</p>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Notes Section */}
      {entity.notes && (
        <div className="bg-white rounded-lg shadow-sm border p-6">
          <h3 className="text-lg font-medium text-gray-900 mb-4">Notes</h3>
          <div className="bg-gray-50 p-4 rounded-lg">
            <p className="text-gray-700 whitespace-pre-wrap">{entity.notes}</p>
          </div>
        </div>
      )}
    </div>
  );
};

export default EntityProfile;