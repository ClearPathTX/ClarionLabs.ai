import React, { useState, useEffect, useRef } from 'react';
import { Bell, Check, CheckCheck, X, TrendingUp, AlertTriangle, Info } from 'lucide-react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import notificationApi, { type Notification, type NotificationStats } from '../services/notificationApi';

const NotificationBell: React.FC = () => {
  const [isOpen, setIsOpen] = useState(false);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [stats, setStats] = useState<NotificationStats | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [dropdownPosition, setDropdownPosition] = useState({ top: 0, left: 0 });
  const navigate = useNavigate();

  const buttonRef = useRef<HTMLButtonElement>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);

  // Fetch notifications
  const fetchNotifications = async () => {
    try {
      setIsLoading(true);
      const [notifs, notifStats] = await Promise.all([
        notificationApi.getNotifications(20),
        notificationApi.getNotificationStats()
      ]);
      setNotifications(notifs);
      setStats(notifStats);
    } catch (error) {
      console.error('Failed to fetch notifications:', error);
    } finally {
      setIsLoading(false);
    }
  };

  // Poll for new notifications every 30 seconds
  useEffect(() => {
    fetchNotifications();
    const interval = setInterval(fetchNotifications, 30000);
    return () => clearInterval(interval);
  }, []);

  // Calculate dropdown position
  useEffect(() => {
    if (isOpen && buttonRef.current) {
      const rect = buttonRef.current.getBoundingClientRect();
      setDropdownPosition({
        top: rect.bottom + 8,
        left: rect.right - 400 // Dropdown width is 400px, align to right edge of button
      });
    }
  }, [isOpen]);

  // Close dropdown when clicking outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(event.target as Node) &&
        buttonRef.current &&
        !buttonRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false);
      }
    };

    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside);
      return () => document.removeEventListener('mousedown', handleClickOutside);
    }
  }, [isOpen]);

  const handleMarkAsRead = async (notificationId: number) => {
    try {
      await notificationApi.markNotificationRead(notificationId);
      setNotifications(prev =>
        prev.map(n =>
          n.id === notificationId ? { ...n, is_read: true, read_at: new Date().toISOString() } : n
        )
      );
      if (stats) {
        setStats({ ...stats, unread: stats.unread - 1 });
      }
    } catch (error) {
      console.error('Failed to mark notification as read:', error);
    }
  };

  const handleMarkAllAsRead = async () => {
    try {
      await notificationApi.markAllNotificationsRead();
      setNotifications(prev =>
        prev.map(n => ({ ...n, is_read: true, read_at: new Date().toISOString() }))
      );
      if (stats) {
        setStats({ ...stats, unread: 0 });
      }
    } catch (error) {
      console.error('Failed to mark all as read:', error);
    }
  };

  // Click on the notification body — if extra_data carries a deep_link
  // (Phase 4.7 unmapped-campaign notification), navigate there and mark
  // the notification read.
  const handleNotificationClick = async (notification: Notification) => {
    const deepLink = (notification.extra_data as { deep_link?: string } | null | undefined)?.deep_link;
    if (!deepLink) return;
    try {
      if (!notification.is_read) {
        await handleMarkAsRead(notification.id);
      }
    } finally {
      setIsOpen(false);
      navigate(deepLink);
    }
  };

  const handleDeleteNotification = async (notificationId: number) => {
    try {
      await notificationApi.deleteNotification(notificationId);
      setNotifications(prev => prev.filter(n => n.id !== notificationId));
      if (stats) {
        const notification = notifications.find(n => n.id === notificationId);
        setStats({
          ...stats,
          total: stats.total - 1,
          unread: notification && !notification.is_read ? stats.unread - 1 : stats.unread
        });
      }
    } catch (error) {
      console.error('Failed to delete notification:', error);
    }
  };

  const getSeverityIcon = (severity: string) => {
    switch (severity) {
      case 'critical':
      case 'warning':
        return <AlertTriangle className="w-5 h-5 text-yellow-400" />;
      case 'info':
      default:
        return <Info className="w-5 h-5 text-blue-400" />;
    }
  };

  const getSeverityColor = (severity: string) => {
    switch (severity) {
      case 'critical':
        return 'border-l-4 border-red-500 bg-red-500/10';
      case 'warning':
        return 'border-l-4 border-yellow-500 bg-yellow-500/10';
      case 'info':
      default:
        return 'border-l-4 border-blue-500 bg-blue-500/10';
    }
  };

  const formatTimeAgo = (dateString: string) => {
    const date = new Date(dateString);
    const now = new Date();
    const seconds = Math.floor((now.getTime() - date.getTime()) / 1000);

    if (seconds < 60) return 'Just now';
    if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
    if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
    if (seconds < 604800) return `${Math.floor(seconds / 86400)}d ago`;
    return date.toLocaleDateString();
  };

  const unreadCount = stats?.unread || 0;

  const dropdown = isOpen ? createPortal(
    <div
      ref={dropdownRef}
      className="fixed z-[9999] w-[400px] max-h-[600px] overflow-hidden rounded-lg shadow-2xl"
      style={{ top: `${dropdownPosition.top}px`, left: `${dropdownPosition.left}px` }}
    >
      <div className="bg-navy-800/95 backdrop-blur-xl border border-navy-500/30">
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-navy-500/30">
          <div className="flex items-center gap-2">
            <Bell className="w-5 h-5 text-primary-400" />
            <h3 className="text-lg font-semibold text-white">Notifications</h3>
            {unreadCount > 0 && (
              <span className="px-2 py-0.5 text-xs font-bold text-white bg-primary-500 rounded-full">
                {unreadCount}
              </span>
            )}
          </div>
          {notifications.length > 0 && unreadCount > 0 && (
            <button
              onClick={handleMarkAllAsRead}
              className="flex items-center gap-1 text-sm text-gray-400 hover:text-primary-400 transition-colors"
            >
              <CheckCheck className="w-4 h-4" />
              Mark all read
            </button>
          )}
        </div>

        {/* Notifications List */}
        <div className="overflow-y-auto max-h-[500px] custom-scrollbar">
          {isLoading ? (
            <div className="flex items-center justify-center p-8">
              <div className="w-8 h-8 border-4 border-primary-500/30 border-t-primary-500 rounded-full animate-spin" />
            </div>
          ) : notifications.length === 0 ? (
            <div className="flex flex-col items-center justify-center p-8 text-center">
              <Bell className="w-12 h-12 text-gray-600 mb-3" />
              <p className="text-gray-400 font-medium">No notifications</p>
              <p className="text-sm text-gray-500 mt-1">You're all caught up!</p>
            </div>
          ) : (
            <div className="divide-y divide-navy-500/30">
              {notifications.map(notification => {
                const hasDeepLink = Boolean(
                  (notification.extra_data as { deep_link?: string } | null | undefined)?.deep_link
                );
                return (
                <div
                  key={notification.id}
                  onClick={hasDeepLink ? () => handleNotificationClick(notification) : undefined}
                  className={`p-4 transition-all hover:bg-navy-700/50 ${
                    !notification.is_read ? 'bg-navy-700/30' : ''
                  } ${hasDeepLink ? 'cursor-pointer' : ''}`}
                >
                  <div className="flex items-start gap-3">
                    <div className="flex-shrink-0 mt-1">
                      {getSeverityIcon(notification.severity)}
                    </div>

                    <div className="flex-1 min-w-0">
                      <div className="flex items-start justify-between gap-2">
                        <h4 className={`text-sm font-semibold ${
                          notification.is_read ? 'text-gray-300' : 'text-white'
                        }`}>
                          {notification.title}
                        </h4>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDeleteNotification(notification.id);
                          }}
                          className="flex-shrink-0 text-gray-500 hover:text-red-400 transition-colors"
                        >
                          <X className="w-4 h-4" />
                        </button>
                      </div>

                      <p className={`text-sm mt-1 ${
                        notification.is_read ? 'text-gray-500' : 'text-gray-400'
                      }`}>
                        {notification.message}
                      </p>

                      {notification.extra_data && (
                        <div className={`mt-2 p-2 rounded ${getSeverityColor(notification.severity)}`}>
                          <div className="flex items-center gap-2 text-xs">
                            <TrendingUp className="w-3 h-3" />
                            <span className="text-white font-medium">
                              {notification.extra_data.alert_type?.replace('_', ' ').toUpperCase()}
                            </span>
                            <span className="text-gray-300">
                              {notification.extra_data.current_value?.toFixed(2)}
                            </span>
                            <span className="text-gray-400">
                              {notification.extra_data.comparison} {notification.extra_data.threshold}
                            </span>
                          </div>
                        </div>
                      )}

                      <div className="flex items-center justify-between mt-2">
                        <span className="text-xs text-gray-500">
                          {formatTimeAgo(notification.created_at)}
                        </span>
                        {!notification.is_read && (
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              handleMarkAsRead(notification.id);
                            }}
                            className="flex items-center gap-1 text-xs text-primary-400 hover:text-primary-300 transition-colors"
                          >
                            <Check className="w-3 h-3" />
                            Mark read
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>,
    document.body
  ) : null;

  return (
    <>
      <button
        ref={buttonRef}
        onClick={() => setIsOpen(!isOpen)}
        className="relative p-2 text-gray-300 hover:text-white hover:bg-navy-700/50 rounded-lg transition-all"
      >
        <Bell className="w-6 h-6" />
        {unreadCount > 0 && (
          <span className="absolute -top-1 -right-1 flex items-center justify-center w-5 h-5 text-xs font-bold text-white bg-red-500 rounded-full animate-pulse">
            {unreadCount > 9 ? '9+' : unreadCount}
          </span>
        )}
      </button>
      {dropdown}
    </>
  );
};

export default NotificationBell;
