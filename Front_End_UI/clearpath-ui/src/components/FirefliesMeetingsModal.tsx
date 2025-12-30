/**
 * Fireflies Meetings Modal
 * Browse and auto-import tasks from Fireflies.ai meeting transcripts
 */
import React, { useState, useEffect } from 'react';
import { X, Calendar, Users, Download, Loader2, CheckCircle2, AlertCircle } from 'lucide-react';
import { tasksApi } from '../services/tasksApi';

interface Meeting {
  id: string;
  title: string;
  date: string;
  duration: number;
  participants: string[];
  action_items_count: number;
}

interface FirefliesMeetingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  onImportComplete: () => void;
}

export const FirefliesMeetingsModal: React.FC<FirefliesMeetingsModalProps> = ({
  isOpen,
  onClose,
  onImportComplete,
}) => {
  const [meetings, setMeetings] = useState<Meeting[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [importing, setImporting] = useState<string | null>(null); // Meeting ID being imported
  const [importSuccess, setImportSuccess] = useState<string | null>(null);

  // Load meetings on open
  useEffect(() => {
    if (isOpen) {
      loadMeetings();
    }
  }, [isOpen]);

  const loadMeetings = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await tasksApi.getRecentMeetings(30);
      setMeetings(response.meetings);
    } catch (err: any) {
      console.error('Error loading meetings:', err);
      setError(err.response?.data?.detail || 'Failed to load meetings from Fireflies');
    } finally {
      setLoading(false);
    }
  };

  const handleImportMeeting = async (meeting: Meeting) => {
    setImporting(meeting.id);
    setError(null);

    try {
      // Get suggested assignments and import automatically
      const response = await tasksApi.getSuggestedAssignments(meeting.id);

      // Build assignments from suggestions
      const suggestedAssignments: Record<string, number> = {};
      response.action_items_with_suggestions.forEach((item) => {
        if (item.suggested_assignee) {
          suggestedAssignments[item.index.toString()] = item.suggested_assignee.id;
        }
      });

      // Import with suggested assignments
      await tasksApi.importTasksFromTranscript(meeting.id, suggestedAssignments);

      setImportSuccess(meeting.id);
      setTimeout(() => {
        onImportComplete();
      }, 1000);
    } catch (err: any) {
      console.error('Error importing tasks:', err);
      setError(err.response?.data?.detail || 'Failed to import tasks from meeting');
    } finally {
      setImporting(null);
    }
  };

  const handleClose = () => {
    setImportSuccess(null);
    setError(null);
    onClose();
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
        onClick={handleClose}
      />

      {/* Modal */}
      <div className="relative bg-navy-800 border border-navy-600 rounded-2xl shadow-2xl max-w-3xl w-full mx-4 max-h-[80vh] overflow-hidden flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between p-6 border-b border-navy-600">
          <div>
            <h2 className="text-2xl font-bold text-white">Fireflies Meetings</h2>
            <p className="text-sm text-gray-400 mt-1">
              Import action items from your meeting transcripts - tasks will be automatically assigned
            </p>
          </div>
          <button
            onClick={handleClose}
            className="p-2 rounded-lg hover:bg-navy-700 text-gray-400 hover:text-white transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto p-6">
          {error && (
            <div className="mb-4 p-4 bg-red-500/10 border border-red-500/30 rounded-lg flex items-center gap-3">
              <AlertCircle className="w-5 h-5 text-red-400" />
              <p className="text-red-400">{error}</p>
            </div>
          )}

          {loading && (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="w-8 h-8 text-cyan-400 animate-spin" />
              <span className="ml-3 text-gray-400">Loading meetings...</span>
            </div>
          )}

          {!loading && (
            <div className="space-y-3">
              {meetings.length === 0 ? (
                <div className="text-center py-12">
                  <Calendar className="w-16 h-16 text-gray-600 mx-auto mb-4" />
                  <p className="text-gray-400">No recent meetings found</p>
                  <p className="text-sm text-gray-500 mt-2">
                    Meetings from Fireflies.ai will appear here
                  </p>
                </div>
              ) : (
                meetings.map((meeting) => {
                  const isImporting = importing === meeting.id;
                  const isImported = importSuccess === meeting.id;

                  return (
                    <div
                      key={meeting.id}
                      className={`p-4 rounded-xl border transition-all ${
                        isImported
                          ? 'bg-green-500/10 border-green-500/30'
                          : 'bg-navy-700/50 border-navy-600 hover:border-cyan-500/30'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-4">
                        <div className="flex-1">
                          <h3 className="text-white font-medium">{meeting.title}</h3>
                          <div className="flex items-center gap-4 mt-2 text-sm text-gray-400">
                            <span className="flex items-center gap-1">
                              <Calendar className="w-4 h-4" />
                              {new Date(meeting.date).toLocaleDateString()}
                            </span>
                            <span className="flex items-center gap-1">
                              <Users className="w-4 h-4" />
                              {meeting.participants?.length || 0} participants
                            </span>
                            {meeting.action_items_count > 0 && (
                              <span className="px-2 py-0.5 bg-cyan-500/20 text-cyan-400 rounded text-xs">
                                {meeting.action_items_count} action items
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="flex-shrink-0">
                          {isImported ? (
                            <div className="flex items-center gap-2 text-green-400">
                              <CheckCircle2 className="w-5 h-5" />
                              <span className="text-sm">Imported</span>
                            </div>
                          ) : (
                            <button
                              onClick={() => handleImportMeeting(meeting)}
                              disabled={isImporting || meeting.action_items_count === 0}
                              className="px-4 py-2 bg-cyan-500 text-white rounded-lg hover:bg-cyan-400 disabled:opacity-50 disabled:cursor-not-allowed transition-colors flex items-center gap-2"
                            >
                              {isImporting ? (
                                <>
                                  <Loader2 className="w-4 h-4 animate-spin" />
                                  Importing...
                                </>
                              ) : (
                                <>
                                  <Download className="w-4 h-4" />
                                  Import
                                </>
                              )}
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="p-4 border-t border-navy-600 bg-navy-800/50 text-center">
          <p className="text-sm text-gray-400">
            Tasks will be automatically assigned based on names mentioned in action items
          </p>
        </div>
      </div>
    </div>
  );
};

export default FirefliesMeetingsModal;
