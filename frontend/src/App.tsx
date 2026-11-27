import { useEffect, useState, useRef } from 'react';
import {
  Play,
  Pause,
  Square,
  SkipForward,
  Smartphone,
  Heart,
  Bookmark,
  MessageCircle,
  ShieldAlert,
  Sliders,
  Calendar,
  Activity,
  Tag,
  Zap,
  CheckCircle2,
  XCircle,
  Clock,
  Sparkles,
  AlertTriangle,
  RefreshCw,
  Search,
  Shuffle,
  UserPlus,
  BarChart3,
  Download,
  History,
  TrendingUp,
  ChevronDown,
  ChevronUp,
  Trash2,
  FileText,
  Copy,
  Check,
  Key,
  Layers,
  Bug,
} from 'lucide-react';
import type {
  AccountProfile,
  AnalyticsSummary,
  AnalyticsTrends,
  DeviceRecord,
  DeviceStatus,
  NicheSuggestions,
  Platform,
  SavedSession,
  SessionStats,
} from './types';
import { FleetBar } from './components/FleetBar';
import { FleetOverview } from './components/FleetOverview';
import { AccountManager } from './components/AccountManager';
import { FailureReportsPanel } from './components/FailureReportsPanel';

function formatDuration(totalSeconds: number): string {
  if (!totalSeconds || totalSeconds <= 0) return '0s';
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  if (hours > 0) return `${hours}h ${minutes}m`;
  if (minutes > 0) return `${minutes}m ${seconds}s`;
  return `${seconds}s`;
}

function RangeField({
  label,
  sublabel,
  minVal,
  maxVal,
  step = 0.1,
  minLimit = 0,
  maxLimit = 100,
  unit = '',
  isPercent = false,
  badgeColor = 'pink',
  onChange,
}: {
  label: string;
  sublabel?: string;
  minVal: number;
  maxVal: number;
  step?: number;
  minLimit?: number;
  maxLimit?: number;
  unit?: string;
  isPercent?: boolean;
  badgeColor?: 'pink' | 'purple' | 'cyan' | 'amber' | 'emerald';
  onChange: (newMin: number, newMax: number) => void;
}) {
  const badgeClasses =
    badgeColor === 'purple'
      ? 'bg-purple-500/20 text-purple-300 border-purple-500/30'
      : badgeColor === 'cyan'
      ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/30'
      : badgeColor === 'amber'
      ? 'bg-amber-500/20 text-amber-300 border-amber-500/30'
      : badgeColor === 'emerald'
      ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30'
      : 'bg-pink-500/20 text-pink-300 border-pink-500/30';

  const accentColor =
    badgeColor === 'purple'
      ? 'accent-purple-500'
      : badgeColor === 'cyan'
      ? 'accent-cyan-500'
      : badgeColor === 'amber'
      ? 'accent-amber-500'
      : badgeColor === 'emerald'
      ? 'accent-emerald-500'
      : 'accent-pink-500';

  const safeMin = Number(minVal ?? minLimit);
  const safeMax = Number(maxVal ?? maxLimit);

  return (
    <div className="p-3 bg-gray-900/60 border border-gray-800 rounded-xl flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <div>
          <span className="text-xs font-semibold text-gray-200">{label}</span>
          {sublabel && <p className="text-[11px] text-gray-400 mt-0.5">{sublabel}</p>}
        </div>
        <span className={`text-[11px] font-mono font-medium px-2 py-0.5 rounded border ${badgeClasses}`}>
          {isPercent
            ? `${Math.round(safeMin * 100)}% – ${Math.round(safeMax * 100)}%`
            : `${safeMin}${unit} – ${safeMax}${unit}`}
        </span>
      </div>
      <div className="grid grid-cols-2 gap-3 pt-1">
        <div className="flex flex-col gap-1">
          <div className="flex justify-between text-[11px] text-gray-400">
            <span>Min</span>
            <input
              type="number"
              step={step}
              min={minLimit}
              max={safeMax}
              value={isPercent ? Math.round(safeMin * 100) : safeMin}
              onChange={(e) => {
                const val = Number(e.target.value);
                const n = isPercent ? val / 100 : val;
                onChange(Math.min(n, safeMax), safeMax);
              }}
              className="w-14 bg-gray-950 border border-gray-700 text-right text-gray-200 px-1.5 py-0.5 rounded text-xs outline-none focus:border-pink-500"
            />
          </div>
          <input
            type="range"
            step={step}
            min={minLimit}
            max={maxLimit}
            value={safeMin}
            onChange={(e) => {
              const val = Number(e.target.value);
              onChange(Math.min(val, safeMax), safeMax);
            }}
            className={`${accentColor} w-full cursor-pointer`}
          />
        </div>
        <div className="flex flex-col gap-1">
          <div className="flex justify-between text-[11px] text-gray-400">
            <span>Max</span>
            <input
              type="number"
              step={step}
              min={safeMin}
              max={maxLimit}
              value={isPercent ? Math.round(safeMax * 100) : safeMax}
              onChange={(e) => {
                const val = Number(e.target.value);
                const n = isPercent ? val / 100 : val;
                onChange(safeMin, Math.max(n, safeMin));
              }}
              className="w-14 bg-gray-950 border border-gray-700 text-right text-gray-200 px-1.5 py-0.5 rounded text-xs outline-none focus:border-pink-500"
            />
          </div>
          <input
            type="range"
            step={step}
            min={minLimit}
            max={maxLimit}
            value={safeMax}
            onChange={(e) => {
              const val = Number(e.target.value);
              onChange(safeMin, Math.max(val, safeMin));
            }}
            className={`${accentColor} w-full cursor-pointer`}
          />
        </div>
      </div>
    </div>
  );
}

export default function App() {
  const [device, setDevice] = useState<DeviceStatus | null>(null);
  const [stats, setStats] = useState<SessionStats>({
    session_id: '',
    start_time: '',
    duration_seconds: 0,
    videos_watched: 0,
    likes_count: 0,
    favorites_count: 0,
    comments_viewed: 0,
    follows_count: 0,
    session_follow_target: 0,
    ads_skipped: 0,
    lives_skipped: 0,
    niche_matched_count: 0,
    search_videos_watched: 0,
    fyp_videos_watched: 0,
    search_blocks_completed: 0,
    warming_stage: '',
    current_source: 'FYP',
    active_seed_term: '',
    current_action: 'System Ready',
    current_dwell_remaining: 0,
    current_caption: '',
    current_matched_keywords: [],
    state: 'IDLE',
  });
  const [screenB64, setScreenB64] = useState<string | null>(null);
  const [autoMirror, setAutoMirror] = useState<boolean>(true);
  const [isFetchingScreen, setIsFetchingScreen] = useState<boolean>(false);
  const [config, setConfig] = useState<any>(null);
  const [showLegacyOcr, setShowLegacyOcr] = useState<boolean>(false);
  const [selectedDuration, setSelectedDuration] = useState<number>(15);
  const [activeTab, setActiveTab] = useState<'activity' | 'niche' | 'behavior' | 'schedule' | 'analytics' | 'failures'>('activity');
  const [unresolvedFailuresCount, setUnresolvedFailuresCount] = useState<number>(0);
  const [failureRefreshNonce, setFailureRefreshNonce] = useState<number>(0);
  const [analyticsSummary, setAnalyticsSummary] = useState<AnalyticsSummary | null>(null);
  const [analyticsTrends, setAnalyticsTrends] = useState<AnalyticsTrends | null>(null);
  const [sessionsList, setSessionsList] = useState<SavedSession[]>([]);
  const [expandedSessionId, setExpandedSessionId] = useState<string | null>(null);
  const [sessionDetails, setSessionDetails] = useState<Record<string, SavedSession>>({});
  const [isLoadingAnalytics, setIsLoadingAnalytics] = useState<boolean>(false);
  const [isLoadingSessionDetail, setIsLoadingSessionDetail] = useState<boolean>(false);
  const [activityLogs, setActivityLogs] = useState<Array<{ time: string; msg: string; type: string }>>([]);
  const [newKeyword, setNewKeyword] = useState('');
  const [newSeedTerm, setNewSeedTerm] = useState('');
  const [isSavingConfig, setIsSavingConfig] = useState(false);
  const [saveStatus, setSaveStatus] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
  const [isSearching, setIsSearching] = useState(false);
  const [activeSearchTerm, setActiveSearchTerm] = useState<string | null>(null);
  const [isTestingTags, setIsTestingTags] = useState(false);
  const [tagTestResult, setTagTestResult] = useState<any | null>(null);
  const [isTestingComment, setIsTestingComment] = useState(false);
  const [isClosingApp, setIsClosingApp] = useState(false);
  const [isTestingSwipe, setIsTestingSwipe] = useState(false);
  const [isRecoveringFeed, setIsRecoveringFeed] = useState(false);

  // AI Niche Expansion States
  const [aiScope, setAiScope] = useState<'last_1' | 'last_5' | 'last_10' | 'all'>('last_5');
  const [aiOpenAiKey, setAiOpenAiKey] = useState<string>(() => localStorage.getItem('click_it_openai_key') || '');
  const [aiModel, setAiModel] = useState<string>('gpt-4o-mini');
  const [isGeneratingAi, setIsGeneratingAi] = useState(false);
  const [isExportingPrompt, setIsExportingPrompt] = useState(false);
  const [copiedPrompt, setCopiedPrompt] = useState(false);
  const [aiError, setAiError] = useState<string | null>(null);
  const [aiSuggestionsModalOpen, setAiSuggestionsModalOpen] = useState(false);
  const [aiSuggestions, setAiSuggestions] = useState<NicheSuggestions | null>(null);
  const [selectedSeeds, setSelectedSeeds] = useState<Record<string, boolean>>({});
  const [selectedKeywords, setSelectedKeywords] = useState<Record<string, boolean>>({});
  const [isApplyingTags, setIsApplyingTags] = useState(false);
  const [applySuccessMsg, setApplySuccessMsg] = useState<string | null>(null);
  const [showAiKeyInput, setShowAiKeyInput] = useState(false);

  // Fleet & Multi-Account States
  const [devices, setDevices] = useState<DeviceRecord[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>('');
  const [selectedAccountId, setSelectedAccountId] = useState<string>('');
  const [viewMode, setViewMode] = useState<'device' | 'fleet'>('device');
  const [analyticsScope, setAnalyticsScope] = useState<'account' | 'device' | 'fleet'>('account');
  const [analyticsPlatform, setAnalyticsPlatform] = useState<'all' | Platform>('all');
  const [deviceScreens, setDeviceScreens] = useState<Record<string, string>>({});
  const [isDiscovering, setIsDiscovering] = useState(false);
  const [isFleetBusy, setIsFleetBusy] = useState(false);
  const [wdaLaunching, setWdaLaunching] = useState<Record<string, boolean>>({});
  const [switchingAccountId, setSwitchingAccountId] = useState<string | null>(null);
  const [switchFeedback, setSwitchFeedback] = useState<{ ok: boolean; msg: string } | null>(null);

  const selectedDevice = devices.find((d) => d.device_id === selectedDeviceId) || devices[0] || null;
  const selectedAccount =
    selectedDevice?.accounts.find((a) => a.account_id === selectedAccountId) || selectedDevice?.accounts[0] || null;
  const activePlatform: Platform = selectedAccount?.platform === 'instagram' ? 'instagram' : 'tiktok';
  const platformName = activePlatform === 'instagram' ? 'Instagram' : 'TikTok';
  const feedName = activePlatform === 'instagram' ? 'Reels' : 'FYP';
  const activeWarmingStage = selectedAccount?.warming_stage || analyticsSummary?.warming_stage || null;
  const selectedDeviceIdRef = useRef<string>('');
  if (selectedDeviceId) {
    selectedDeviceIdRef.current = selectedDeviceId;
  } else if (selectedDevice?.device_id) {
    selectedDeviceIdRef.current = selectedDevice.device_id;
  }
  const selectedAccountIdRef = useRef<string>('');
  selectedAccountIdRef.current = selectedAccountId;

  const wsRef = useRef<WebSocket | null>(null);
  const autoDiscoveredRef = useRef(false);

  const handleSelectAccount = (aid: string) => {
    selectedAccountIdRef.current = aid;
    setSelectedAccountId(aid);
  };

  const handleSelectDevice = (did: string) => {
    selectedDeviceIdRef.current = did;
    setSelectedDeviceId(did);
    const targetDev = devices.find((d) => d.device_id === did);
    if (targetDev) {
      const nextAcct =
        targetDev.accounts.find((a) => a.account_id === targetDev.active_account_id) ||
        targetDev.accounts[0];
      const nextAid = nextAcct ? nextAcct.account_id : '';
      selectedAccountIdRef.current = nextAid;
      setSelectedAccountId(nextAid);
    }
  };

  const deviceActionUrl = (actionPath: string, overrideDeviceId?: string, includeAccount: boolean = false) => {
    const did = overrideDeviceId || selectedDeviceIdRef.current;
    const base =
      did && did !== ''
        ? `/api/devices/${encodeURIComponent(did)}/actions/${actionPath}`
        : `/api/actions/${actionPath}`;
    const curAid = selectedAccountIdRef.current;
    if (includeAccount && curAid) {
      return `${base}?account_id=${encodeURIComponent(curAid)}`;
    }
    return base;
  };

  const getScopeQuery = () => {
    const params = new URLSearchParams();
    if (analyticsScope === 'account' && selectedAccountId) {
      params.set('account_id', selectedAccountId);
    } else if (analyticsScope === 'device' && selectedDeviceId) {
      params.set('device_id', selectedDeviceId);
    }
    if (analyticsPlatform !== 'all') {
      params.set('platform', analyticsPlatform);
    }
    return params.toString();
  };

  const applyDevicesList = (rawList: DeviceRecord[]) => {
    const hasReal = rawList.some((d) => d.device_id !== 'default');
    const list = hasReal
      ? rawList.filter(
          (d) =>
            d.device_id !== 'default' ||
            d.session?.state === 'RUNNING' ||
            d.session?.state === 'PAUSED' ||
            Boolean(d.batch?.active)
        )
      : rawList;
    setDevices(list);
    if (list.length === 0) return;

    const currentDev =
      list.find((d) => d.device_id === selectedDeviceIdRef.current) ||
      list.find((d) => d.wda_alive) ||
      list[0];
    if (currentDev.device_id !== selectedDeviceIdRef.current) {
      selectedDeviceIdRef.current = currentDev.device_id;
      setSelectedDeviceId(currentDev.device_id);
    }
    if (currentDev.session) {
      setStats((prev) => ({ ...prev, ...currentDev.session }));
    }
    const curAcctId = selectedAccountIdRef.current;
    const validAcct = currentDev.accounts.find((a) => a.account_id === curAcctId);
    if (!validAcct) {
      const fallbackAcct =
        currentDev.accounts.find((a) => a.account_id === currentDev.active_account_id) ||
        currentDev.accounts[0];
      if (fallbackAcct) {
        selectedAccountIdRef.current = fallbackAcct.account_id;
        setSelectedAccountId(fallbackAcct.account_id);
      }
    }
  };

  const fetchDevices = async () => {
    try {
      const res = await fetch('/api/devices');
      if (res.ok) {
        const data = await res.json();
        const list: DeviceRecord[] = data.devices || [];
        applyDevicesList(list);
        // On first load, if only placeholder 'default' exists, auto-scan USB iPhones once
        if (
          !autoDiscoveredRef.current &&
          list.length === 1 &&
          list[0].device_id === 'default'
        ) {
          autoDiscoveredRef.current = true;
          handleDiscoverDevices();
        }
      }
    } catch (e) {
      console.debug('Devices fetch error', e);
    }
  };

  const handleDiscoverDevices = async () => {
    try {
      setIsDiscovering(true);
      const res = await fetch('/api/devices/discover', { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        applyDevicesList(data.devices || []);
      }
    } catch (e) {
      console.error('Device discovery error:', e);
    } finally {
      setIsDiscovering(false);
    }
  };

  const fetchFailureSummary = async () => {
    try {
      const res = await fetch('/api/failures/summary');
      if (res.ok) {
        const data = await res.json();
        setUnresolvedFailuresCount(Number(data.unresolved || 0));
      }
    } catch (e) {
      console.debug('Failure summary fetch error', e);
    }
  };

  // Fetch initial fleet, status and config
  useEffect(() => {
    fetchDevices();
    fetchStatus();
    fetchConfig();
    fetchFailureSummary();
    const interval = setInterval(() => {
      fetchDevices();
      fetchStatus();
      fetchFailureSummary();
    }, 4000);
    return () => clearInterval(interval);
  }, []);

  // Re-fetch config & screen when switching device or account
  useEffect(() => {
    if (selectedDeviceId) {
      fetchStatus();
      setScreenB64(deviceScreens[selectedDeviceId] || null);
      fetchScreen(selectedDeviceId);
    }
  }, [selectedDeviceId]);

  useEffect(() => {
    fetchConfig();
    setSwitchFeedback(null);
  }, [selectedAccountId]);

  // WebSocket for real-time screen stream and telemetry
  useEffect(() => {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws`;

    function connectWs() {
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data);
          if (payload.type === 'fleet_snapshot' && payload.devices) {
            const snap = payload.devices as Record<string, any>;
            setDevices((prev) =>
              prev.map((d) =>
                snap[d.device_id]
                  ? {
                      ...d,
                      session: snap[d.device_id].stats || d.session,
                      batch: snap[d.device_id].batch || d.batch,
                      scheduler: snap[d.device_id].scheduler || d.scheduler,
                    }
                  : d
              )
            );
            const activeSnap = snap[selectedDeviceIdRef.current];
            if (activeSnap?.stats) {
              setStats((prev) => ({ ...prev, ...activeSnap.stats }));
            }
          } else if (payload.type === 'device_stats' && payload.data) {
            const did = payload.device_id;
            setDevices((prev) =>
              prev.map((d) => (d.device_id === did ? { ...d, session: { ...d.session, ...payload.data } } : d))
            );
            if (did === selectedDeviceIdRef.current) {
              setStats((prev) => {
                if (payload.data.current_action && payload.data.current_action !== prev.current_action) {
                  setActivityLogs((logs) => [
                    {
                      time: new Date().toLocaleTimeString(),
                      msg: payload.data.current_action,
                      type: payload.data.current_action.includes('Like')
                        ? 'like'
                        : payload.data.current_action.includes('Ad')
                        ? 'ad'
                        : payload.data.current_action.includes('Niche')
                        ? 'niche'
                        : 'info',
                    },
                    ...logs.slice(0, 50),
                  ]);
                }
                return { ...prev, ...payload.data };
              });
            }
          } else if (payload.type === 'stats' && selectedDeviceIdRef.current === 'default') {
            setStats((prev) => {
              if (payload.data.current_action && payload.data.current_action !== prev.current_action) {
                setActivityLogs((logs) => [
                  {
                    time: new Date().toLocaleTimeString(),
                    msg: payload.data.current_action,
                    type: payload.data.current_action.includes('Like')
                      ? 'like'
                      : payload.data.current_action.includes('Ad')
                      ? 'ad'
                      : payload.data.current_action.includes('Niche')
                      ? 'niche'
                      : 'info',
                  },
                  ...logs.slice(0, 50),
                ]);
              }
              return { ...prev, ...payload.data };
            });
          } else if (payload.type === 'screen' && payload.image) {
            setScreenB64(payload.image);
          } else if (payload.type === 'failure_report' && payload.data) {
            const f = payload.data;
            setFailureRefreshNonce((n) => n + 1);
            fetchFailureSummary();
            setActivityLogs((logs) => [
              {
                time: new Date().toLocaleTimeString(),
                msg: `🚨 Failure [${f.category || 'error'}]: ${f.summary || 'Captured failure report'}`,
                type: 'failure',
              },
              ...logs.slice(0, 50),
            ]);
          }
        } catch (e) {
          console.error('WS Parse Error', e);
        }
      };

      ws.onclose = () => {
        setTimeout(connectWs, 2000);
      };
    }

    connectWs();
    return () => {
      wsRef.current?.close();
    };
  }, []);

  const fetchScreen = async (overrideDeviceId?: string) => {
    const did = overrideDeviceId || selectedDeviceIdRef.current;
    try {
      setIsFetchingScreen(true);
      const res = await fetch(deviceActionUrl('capture-screen', did), { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        if (data.image) {
          setDeviceScreens((prev) => ({ ...prev, [did]: data.image }));
          if (did === selectedDeviceIdRef.current) {
            setScreenB64(data.image);
          }
        }
      }
    } catch (e) {
      console.debug('Screen fetch error', e);
    } finally {
      setIsFetchingScreen(false);
    }
  };

  // Auto-mirror effect: periodic capture when active or on mount
  useEffect(() => {
    fetchScreen();
    const timer = setInterval(() => {
      if (autoMirror) {
        fetchScreen();
      }
    }, 2500);
    return () => clearInterval(timer);
  }, [autoMirror, selectedDeviceId]);

  // Refresh screen immediately when video changes or action starts
  useEffect(() => {
    if (stats.videos_watched > 0 || stats.state === 'RUNNING') {
      fetchScreen();
    }
  }, [stats.videos_watched, stats.state]);

  const fetchStatus = async () => {
    try {
      const did = selectedDeviceIdRef.current;
      const url = did ? `/api/status?device_id=${encodeURIComponent(did)}` : '/api/status';
      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        setDevice(data.device);
        if (data.session) {
          setStats((prev) => ({ ...prev, ...data.session }));
        }
      }
    } catch (e) {
      console.debug('Status fetch error', e);
    }
  };

  const fetchConfig = async () => {
    try {
      const curAid = selectedAccountIdRef.current;
      const url = curAid
        ? `/api/accounts/${encodeURIComponent(curAid)}/config`
        : '/api/config';
      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        setConfig(curAid ? data.config : data);
      }
    } catch (e) {
      console.debug('Config fetch error', e);
    }
  };

  const fetchAnalyticsData = async () => {
    setIsLoadingAnalytics(true);
    try {
      const qs = getScopeQuery();
      const suffix = qs ? `?${qs}` : '';
      const sessSuffix = qs ? `?limit=50&${qs}` : '?limit=50';
      const [sumRes, trRes, sessRes] = await Promise.all([
        fetch(`/api/analytics/summary${suffix}`),
        fetch(`/api/analytics/trends${suffix}`),
        fetch(`/api/sessions${sessSuffix}`),
      ]);
      if (sumRes.ok) {
        const sumData = await sumRes.json();
        setAnalyticsSummary(sumData);
      }
      if (trRes.ok) {
        const trData = await trRes.json();
        setAnalyticsTrends(trData);
      }
      if (sessRes.ok) {
        const sessData = await sessRes.json();
        setSessionsList(sessData.sessions || []);
      }
    } catch (e) {
      console.error('Failed to fetch analytics:', e);
    } finally {
      setIsLoadingAnalytics(false);
    }
  };

  useEffect(() => {
    if (activeTab === 'analytics') {
      fetchAnalyticsData();
    }
  }, [activeTab, analyticsScope, analyticsPlatform, selectedDeviceId, selectedAccountId]);

  const handleToggleExpandSession = async (sessionId: string) => {
    if (expandedSessionId === sessionId) {
      setExpandedSessionId(null);
      return;
    }
    setExpandedSessionId(sessionId);
    if (!sessionDetails[sessionId]) {
      setIsLoadingSessionDetail(true);
      try {
        const res = await fetch(`/api/sessions/${sessionId}`);
        if (res.ok) {
          const data = await res.json();
          setSessionDetails((prev) => ({ ...prev, [sessionId]: data }));
        }
      } catch (e) {
        console.error('Failed to load session details:', e);
      } finally {
        setIsLoadingSessionDetail(false);
      }
    }
  };

  const handleDeleteSession = async (sessionId: string, e: React.MouseEvent) => {
    e.stopPropagation();
    if (!confirm(`Delete session record ${sessionId}?`)) return;
    try {
      await fetch(`/api/sessions/${sessionId}`, { method: 'DELETE' });
      fetchAnalyticsData();
      if (expandedSessionId === sessionId) {
        setExpandedSessionId(null);
      }
    } catch (err) {
      console.error('Error deleting session:', err);
    }
  };

  const handleClearAllSessions = async () => {
    if (!confirm('Are you sure you want to delete ALL historical sessions and video interaction logs? This cannot be undone.')) return;
    try {
      await fetch('/api/sessions', { method: 'DELETE' });
      fetchAnalyticsData();
      setExpandedSessionId(null);
      setSessionDetails({});
    } catch (err) {
      console.error('Error clearing sessions:', err);
    }
  };

  const handleStart = async (overrideDeviceId?: string, overrideAccountId?: string) => {
    const did = overrideDeviceId || selectedDeviceIdRef.current;
    const aid = overrideAccountId || selectedAccountIdRef.current;
    const acctPart = aid ? `&account_id=${encodeURIComponent(aid)}` : '';
    const res = await fetch(`${deviceActionUrl('start', did)}?duration_minutes=${selectedDuration}${acctPart}`, {
      method: 'POST',
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to start session' }));
      alert(err.detail || 'Failed to start session');
    }
    fetchStatus();
    fetchDevices();
  };

  const handlePause = async (overrideDeviceId?: string) => {
    await fetch(deviceActionUrl('pause', overrideDeviceId), { method: 'POST' });
    fetchStatus();
    fetchDevices();
  };

  const handleResume = async (overrideDeviceId?: string) => {
    await fetch(deviceActionUrl('resume', overrideDeviceId), { method: 'POST' });
    fetchStatus();
    fetchDevices();
  };

  const handleStop = async (overrideDeviceId?: string) => {
    setIsSearching(false);
    setActiveSearchTerm(null);
    await fetch(deviceActionUrl('stop', overrideDeviceId), { method: 'POST' });
    fetchStatus();
    fetchDevices();
  };

  const handleStartAllDevices = async () => {
    setIsFleetBusy(true);
    try {
      await fetch(`/api/fleet/start-all?duration_minutes=${selectedDuration}`, { method: 'POST' });
      await fetchDevices();
    } finally {
      setIsFleetBusy(false);
    }
  };

  const handleStopAllDevices = async () => {
    setIsFleetBusy(true);
    try {
      await fetch('/api/fleet/stop-all', { method: 'POST' });
      await fetchDevices();
    } finally {
      setIsFleetBusy(false);
    }
  };

  const handleSwitchAccountOnDevice = async (deviceId: string, accountId: string) => {
    setSwitchingAccountId(accountId);
    setSwitchFeedback(null);
    try {
      const res = await fetch(`/api/devices/${encodeURIComponent(deviceId)}/switch-account`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ account_id: accountId }),
      });
      const data = await res.json().catch(() => ({ switched: false, message: 'Switch request failed' }));
      setSwitchFeedback({
        ok: Boolean(data.switched),
        msg: data.message || (data.switched ? 'Account switched' : 'Switch failed'),
      });
      if (data.switched) {
        if (deviceId === selectedDeviceIdRef.current) {
          handleSelectAccount(accountId);
        }
        await fetchDevices();
        fetchScreen(deviceId);
      }
    } catch (e: any) {
      setSwitchFeedback({ ok: false, msg: e.message || 'Switch error' });
    } finally {
      setSwitchingAccountId(null);
    }
  };

  const handleAddAccount = async (
    handle: string,
    displayName: string,
    platform: Platform,
    cloneFromId?: string
  ) => {
    if (!selectedDevice) return;
    const res = await fetch(`/api/devices/${encodeURIComponent(selectedDevice.device_id)}/accounts`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        handle,
        display_name: displayName,
        platform,
        clone_from_account_id: cloneFromId,
      }),
    });
    if (res.ok) {
      const data = await res.json();
      await fetchDevices();
      if (data.account?.account_id) {
        handleSelectAccount(data.account.account_id);
      }
    }
  };

  const handleToggleAccountEnabled = async (account: AccountProfile) => {
    await fetch(`/api/accounts/${encodeURIComponent(account.account_id)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled: !account.enabled }),
    });
    fetchDevices();
  };

  const handleDeleteAccount = async (accountId: string) => {
    await fetch(`/api/accounts/${encodeURIComponent(accountId)}`, { method: 'DELETE' });
    await fetchDevices();
  };

  const handleRunAllAccountsSequentially = async (overrideDeviceId?: string) => {
    const did = overrideDeviceId || selectedDeviceIdRef.current;
    if (!did) return;
    const res = await fetch(
      `/api/devices/${encodeURIComponent(did)}/start-all-accounts?duration_minutes=${selectedDuration}`,
      { method: 'POST' }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Could not start sequential batch' }));
      alert(err.detail || 'Could not start sequential batch');
    }
    fetchDevices();
  };

  const handleLaunchWda = async (deviceId: string) => {
    setWdaLaunching((prev) => ({ ...prev, [deviceId]: true }));
    try {
      await fetch(`/api/devices/${encodeURIComponent(deviceId)}/launch-wda`, { method: 'POST' });
      setTimeout(() => fetchDevices(), 2000);
    } finally {
      setTimeout(() => {
        setWdaLaunching((prev) => ({ ...prev, [deviceId]: false }));
      }, 4000);
    }
  };

  const handleTestTags = async () => {
    try {
      setIsTestingTags(true);
      const res = await fetch(deviceActionUrl('test-tags', undefined, true), { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        setTagTestResult(data);
        if (data.image) {
          setScreenB64(data.image);
        }
        setActivityLogs((logs) => [
          {
            time: new Date().toLocaleTimeString(),
            msg: data.is_niche
              ? `🎯 Test on Tags: Match [${data.matched_keywords.join(', ')}] (Score: ${data.score})`
              : `⚠️ Test on Tags: No match detected on screen`,
            type: data.is_niche ? 'niche' : 'info',
          },
          ...logs.slice(0, 50),
        ]);
      } else {
        const err = await res.json().catch(() => ({ detail: 'Device unreachable' }));
        alert(`Test on Tags failed: ${err.detail || 'Device unreachable'}`);
      }
    } catch (e: any) {
      console.error('Test on tags error', e);
      alert(`Test on Tags error: ${e.message}`);
    } finally {
      setIsTestingTags(false);
    }
  };

  const handleSkip = async () => {
    await fetch(deviceActionUrl('skip'), { method: 'POST' });
  };

  const handleTestSwipe = async () => {
    if (isTestingSwipe) return;
    try {
      setIsTestingSwipe(true);
      setActivityLogs((logs) => [
        {
          time: new Date().toLocaleTimeString(),
          msg: "👆 Testing swipe gesture (verifying video change via likes)...",
          type: "info",
        },
        ...logs.slice(0, 50),
      ]);
      const res = await fetch(deviceActionUrl('test-swipe', undefined, true), { method: 'POST' });
      const data = await res.json().catch(() => ({ status: 'error' }));
      if (res.ok && data.status === 'ok') {
        setActivityLogs((logs) => [
          {
            time: new Date().toLocaleTimeString(),
            msg: `✅ Swipe verified successful! [${data.details || 'Video changed'}]`,
            type: "info",
          },
          ...logs.slice(0, 50),
        ]);
        fetchScreen();
      } else {
        setActivityLogs((logs) => [
          {
            time: new Date().toLocaleTimeString(),
            msg: `⚠️ Swipe verification: ${data.details || 'Video did not change'}`,
            type: "ad",
          },
          ...logs.slice(0, 50),
        ]);
      }
    } catch (e: any) {
      console.error('Test swipe error', e);
      setActivityLogs((logs) => [
        {
          time: new Date().toLocaleTimeString(),
          msg: `❌ Error running swipe test: ${e.message}`,
          type: "ad",
        },
        ...logs.slice(0, 50),
      ]);
    } finally {
      setIsTestingSwipe(false);
    }
  };

  const handleTestLike = async () => {
    await fetch(deviceActionUrl('test-like', undefined, true), { method: 'POST' });
  };

  const handleTestComment = async () => {
    if (isTestingComment) return;
    try {
      setIsTestingComment(true);
      setActivityLogs((logs) => [
        {
          time: new Date().toLocaleTimeString(),
          msg: "💬 Testing comment drawer (OCR verified)...",
          type: "info",
        },
        ...logs.slice(0, 50),
      ]);
      const res = await fetch(deviceActionUrl('test-comment', undefined, true), { method: 'POST' });
      const data = await res.json().catch(() => ({ status: 'error', message: 'Invalid response' }));
      if (res.ok && data.status === 'ok') {
        setActivityLogs((logs) => [
          {
            time: new Date().toLocaleTimeString(),
            msg: `✅ Comments verified open & closed via OCR`,
            type: "info",
          },
          ...logs.slice(0, 50),
        ]);
        fetchScreen();
      } else {
        setActivityLogs((logs) => [
          {
            time: new Date().toLocaleTimeString(),
            msg: `⚠️ Comment test failed: ${data.message || data.detail || 'Could not verify'}. Opened: ${data.opened}, Closed: ${data.closed}`,
            type: "ad",
          },
          ...logs.slice(0, 50),
        ]);
      }
    } catch (e: any) {
      console.error('Test comment error', e);
      setActivityLogs((logs) => [
        {
          time: new Date().toLocaleTimeString(),
          msg: `❌ Error running comment test: ${e.message}`,
          type: "ad",
        },
        ...logs.slice(0, 50),
      ]);
    } finally {
      setIsTestingComment(false);
    }
  };

  const handleCloseApp = async () => {
    if (isClosingApp) return;
    try {
      setIsClosingApp(true);
      setActivityLogs((logs) => [
        {
          time: new Date().toLocaleTimeString(),
          msg: `📱 Closing ${platformName} & returning to iOS home screen (OCR verified)...`,
          type: "info",
        },
        ...logs.slice(0, 50),
      ]);
      const res = await fetch(deviceActionUrl('close-app', undefined, true), { method: 'POST' });
      if (res.ok) {
        setActivityLogs((logs) => [
          {
            time: new Date().toLocaleTimeString(),
            msg: `✅ ${platformName} closed and Home screen verified via OCR`,
            type: "info",
          },
          ...logs.slice(0, 50),
        ]);
        fetchScreen();
      }
    } catch (e: any) {
      console.error('Close app error', e);
    } finally {
      setIsClosingApp(false);
    }
  };

  const handleRecoverFeed = async () => {
    if (isRecoveringFeed) return;
    try {
      setIsRecoveringFeed(true);
      setActivityLogs((logs) => [
        {
          time: new Date().toLocaleTimeString(),
          msg: "🔍 Detecting screen state and recovering to video feed...",
          type: "info",
        },
        ...logs.slice(0, 50),
      ]);
      const res = await fetch(deviceActionUrl('recover-feed', undefined, true), { method: 'POST' });
      const data = await res.json().catch(() => ({ status: 'error' }));
      if (res.ok && data.status === 'ok') {
        setActivityLogs((logs) => [
          {
            time: new Date().toLocaleTimeString(),
            msg: `✅ Returned to video feed (from ${data.state || 'overlay'})`,
            type: "info",
          },
          ...logs.slice(0, 50),
        ]);
        fetchScreen();
      } else {
        setActivityLogs((logs) => [
          {
            time: new Date().toLocaleTimeString(),
            msg: `⚠️ Feed recovery: ${data.state || 'Could not verify feed'}`,
            type: "ad",
          },
          ...logs.slice(0, 50),
        ]);
      }
    } catch (e: any) {
      console.error('Recover feed error', e);
    } finally {
      setIsRecoveringFeed(false);
    }
  };

  const handleTriggerSearch = async (term?: string) => {
    setIsSearching(true);
    setActiveSearchTerm(term || 'Niche Seeds');
    try {
      const baseSearchUrl = deviceActionUrl('trigger-search', undefined, true);
      const url = term
        ? `${baseSearchUrl}${baseSearchUrl.includes('?') ? '&' : '?'}term=${encodeURIComponent(term)}`
        : baseSearchUrl;
      await fetch(url, { method: 'POST' });
    } catch (e) {
      console.error('Trigger search error', e);
    } finally {
      setTimeout(() => {
        setIsSearching(false);
        setActiveSearchTerm(null);
      }, 4000);
    }
  };

  const handleSaveConfig = async (newConfigToSave?: any) => {
    const cfg = newConfigToSave || config;
    if (!cfg) return;
    setIsSavingConfig(true);
    setSaveStatus('saving');
    try {
      const url = selectedAccountId
        ? `/api/accounts/${encodeURIComponent(selectedAccountId)}/config`
        : '/api/config';
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(cfg),
      });
      if (res.ok) {
        const data = await res.json();
        if (data.config) {
          setConfig(data.config);
        }
        setSaveStatus('saved');
        fetchDevices();
        setTimeout(() => setSaveStatus('idle'), 2500);
      } else {
        setSaveStatus('error');
      }
    } catch (e) {
      console.error('Failed to save config:', e);
      setSaveStatus('error');
    } finally {
      setIsSavingConfig(false);
    }
  };

  const parseBulkInput = (input: string, isKeyword: boolean = false): string[] => {
    if (!input || !input.trim()) return [];
    const raw = input.trim();
    let items: string[] = [];

    if (raw.includes('#')) {
      items = raw
        .split(/[\s,;\n]+/)
        .map((s) => s.replace(/^#+/, '').trim())
        .filter((s) => s.length > 0);
      if (items.length === 1 && items[0].includes('#')) {
        items = raw
          .split('#')
          .map((s) => s.trim())
          .filter((s) => s.length > 0);
      }
    } else if (/[,;\n]/.test(raw)) {
      items = raw
        .split(/[,;\n]+/)
        .map((s) => s.trim())
        .filter((s) => s.length > 0);
    } else {
      items = [raw];
    }

    const cleaned: string[] = [];
    for (const item of items) {
      const val = isKeyword ? item.toLowerCase().trim() : item.trim();
      if (val && !cleaned.includes(val)) {
        cleaned.push(val);
      }
    }
    return cleaned;
  };

  const addKeyword = () => {
    if (!newKeyword.trim() || !config) return;
    const toAdd = parseBulkInput(newKeyword, true);
    if (toAdd.length === 0) return;

    const current = config.niche?.target_keywords || [];
    const newKeywords = toAdd.filter((kw) => !current.includes(kw));

    if (newKeywords.length > 0) {
      const updated = {
        ...config,
        niche: { ...config.niche, target_keywords: [...current, ...newKeywords] },
      };
      setConfig(updated);
      handleSaveConfig(updated);
    }
    setNewKeyword('');
  };

  const removeKeyword = (kw: string) => {
    if (!config) return;
    const updated = {
      ...config,
      niche: {
        ...config.niche,
        target_keywords: (config.niche?.target_keywords || []).filter((k: string) => k !== kw),
      },
    };
    setConfig(updated);
    handleSaveConfig(updated);
  };

  const clearAllKeywords = () => {
    if (!config) return;
    const updated = {
      ...config,
      niche: { ...config.niche, target_keywords: [] },
    };
    setConfig(updated);
    handleSaveConfig(updated);
  };

  const addSeedTerm = () => {
    if (!newSeedTerm.trim() || !config) return;
    const toAdd = parseBulkInput(newSeedTerm, false);
    if (toAdd.length === 0) return;

    const current = config.niche?.seed_terms || [];
    const newTerms = toAdd.filter((term) => !current.includes(term));

    if (newTerms.length > 0) {
      const updated = {
        ...config,
        niche: { ...config.niche, seed_terms: [...current, ...newTerms] },
      };
      setConfig(updated);
      handleSaveConfig(updated);
    }
    setNewSeedTerm('');
  };

  const removeSeedTerm = (term: string) => {
    if (!config) return;
    const updated = {
      ...config,
      niche: {
        ...config.niche,
        seed_terms: (config.niche?.seed_terms || []).filter((t: string) => t !== term),
      },
    };
    setConfig(updated);
    handleSaveConfig(updated);
  };

  const clearAllSeedTerms = () => {
    if (!config) return;
    const updated = {
      ...config,
      niche: { ...config.niche, seed_terms: [] },
    };
    setConfig(updated);
    handleSaveConfig(updated);
  };

  const handleCopyLlmPrompt = async () => {
    try {
      setIsExportingPrompt(true);
      setAiError(null);
      const acctParam = selectedAccountId ? `&account_id=${encodeURIComponent(selectedAccountId)}` : '';
      const res = await fetch(`/api/niche/curated-ocr-prompt?scope=${aiScope}${acctParam}`);
      if (!res.ok) throw new Error('Failed to fetch curated OCR prompt');
      const data = await res.json();
      await navigator.clipboard.writeText(data.prompt);
      setCopiedPrompt(true);
      setTimeout(() => setCopiedPrompt(false), 3000);
    } catch (err: any) {
      console.error('Error copying LLM prompt:', err);
      setAiError(err.message || 'Failed to copy prompt');
    } finally {
      setIsExportingPrompt(false);
    }
  };

  const handleDownloadLlmPromptJson = async () => {
    try {
      setIsExportingPrompt(true);
      setAiError(null);
      const acctParam = selectedAccountId ? `&account_id=${encodeURIComponent(selectedAccountId)}` : '';
      const res = await fetch(`/api/niche/curated-ocr-prompt?scope=${aiScope}${acctParam}`);
      if (!res.ok) throw new Error('Failed to fetch curated OCR prompt');
      const data = await res.json();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `niche_ocr_prompt_${aiScope}_${Date.now()}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err: any) {
      console.error('Error downloading prompt JSON:', err);
      setAiError(err.message || 'Failed to export prompt');
    } finally {
      setIsExportingPrompt(false);
    }
  };

  const handleGenerateWithAi = async () => {
    try {
      setIsGeneratingAi(true);
      setAiError(null);
      setApplySuccessMsg(null);
      const res = await fetch('/api/niche/generate-tags', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scope: aiScope,
          device_id: selectedDeviceId || undefined,
          account_id: selectedAccountId || undefined,
          api_key: aiOpenAiKey.trim() || undefined,
          model: aiModel,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || 'Failed to generate niche tags');
      }
      const suggestions: NicheSuggestions = data.suggestions || { search_seeds: [], target_keywords: [] };
      setAiSuggestions(suggestions);

      const seedsMap: Record<string, boolean> = {};
      suggestions.search_seeds.forEach((s) => {
        seedsMap[s.term] = true;
      });
      setSelectedSeeds(seedsMap);

      const kwsMap: Record<string, boolean> = {};
      suggestions.target_keywords.forEach((k) => {
        kwsMap[k.keyword] = true;
      });
      setSelectedKeywords(kwsMap);

      setAiSuggestionsModalOpen(true);
    } catch (err: any) {
      console.error('Error generating niche tags:', err);
      setAiError(err.message || 'Generation error');
    } finally {
      setIsGeneratingAi(false);
    }
  };

  const handleApplySelectedAiTags = async () => {
    if (!aiSuggestions) return;
    try {
      setIsApplyingTags(true);
      const search_seeds = aiSuggestions.search_seeds
        .filter((s) => selectedSeeds[s.term])
        .map((s) => s.term);
      const target_keywords = aiSuggestions.target_keywords
        .filter((k) => selectedKeywords[k.keyword])
        .map((k) => k.keyword);

      const res = await fetch('/api/niche/apply-tags', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          search_seeds,
          target_keywords,
          account_id: selectedAccountId || undefined,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to apply tags');

      if (config) {
        setConfig({
          ...config,
          niche: data.config,
        });
      }
      setApplySuccessMsg(
        `Successfully added ${data.added_seeds?.length || 0} search seeds & ${data.added_keywords?.length || 0} target keywords!`
      );
      setTimeout(() => {
        setAiSuggestionsModalOpen(false);
        setApplySuccessMsg(null);
      }, 1800);
    } catch (err: any) {
      console.error('Error applying tags:', err);
      setAiError(err.message || 'Failed to apply tags');
    } finally {
      setIsApplyingTags(false);
    }
  };

  const formatSeconds = (sec: number) => {
    const mins = Math.floor(sec / 60);
    const secs = sec % 60;
    return `${mins}m ${secs < 10 ? '0' : ''}${secs}s`;
  };

  const matchRate =
    stats.videos_watched > 0
      ? Math.round((stats.niche_matched_count / stats.videos_watched) * 100)
      : 0;

  return (
    <div className="min-h-screen bg-[#090a0f] text-gray-100 flex flex-col font-sans">
      {/* Top Navigation Bar */}
      <header className="border-b border-gray-800 bg-[#0e1017] px-6 py-4 flex items-center justify-between">
        <div className="flex items-center space-x-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-[#fe2c55] to-[#25f4ee] flex items-center justify-center p-0.5 shadow-lg shadow-pink-500/20">
            <div className="w-full h-full bg-[#0e1017] rounded-[10px] flex items-center justify-center">
              <Zap className="w-5 h-5 text-white" />
            </div>
          </div>
          <div>
            <h1 className="text-lg font-bold tracking-tight text-white flex items-center gap-2">
              Social iOS Automation
              <span
                className={`text-xs px-2 py-0.5 rounded-full border font-semibold ${
                  activePlatform === 'instagram'
                    ? 'bg-gradient-to-r from-fuchsia-500/20 to-amber-500/20 text-fuchsia-300 border-fuchsia-500/30'
                    : 'bg-pink-500/10 text-pink-400 border-pink-500/20'
                }`}
              >
                {platformName} · {feedName}
              </span>
              <span className="text-xs px-2 py-0.5 rounded-full bg-gray-800 text-gray-300 border border-gray-700">WDA Core</span>
            </h1>
            <p className="text-xs text-gray-400">Biometric Emulation &amp; Multi-Platform Account Warming Suite</p>
          </div>
        </div>

        {/* Device Connectivity Status */}
        <div className="flex items-center space-x-4">
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-gray-900 border border-gray-800 text-xs">
            <Smartphone className="w-4 h-4 text-gray-400" />
            <span className="text-gray-300">
              {selectedDevice?.name || 'iPhone'}: {(selectedDevice?.wda_alive ?? device?.connected) ? (
                <span className="text-emerald-400 font-semibold inline-flex items-center gap-1">
                  <CheckCircle2 className="w-3.5 h-3.5" /> WDA Online
                </span>
              ) : (
                <span className="text-amber-400 font-semibold inline-flex items-center gap-1">
                  <XCircle className="w-3.5 h-3.5" /> WDA Offline
                </span>
              )}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handleTestTags}
              disabled={isTestingTags}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-purple-600/20 hover:bg-purple-600/30 text-purple-300 transition border border-purple-500/30 flex items-center gap-1.5 shadow-sm shadow-purple-500/10"
              title="Capture current screen and test against niche tags using Apple Vision OCR"
            >
              {isTestingTags ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin text-purple-400" />
                  Testing...
                </>
              ) : (
                <>
                  <Sparkles className="w-3.5 h-3.5 text-purple-400" />
                  Test on Tags
                </>
              )}
            </button>
            <button
              onClick={handleTestSwipe}
              disabled={isTestingSwipe}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium bg-gray-800 hover:bg-gray-700 text-gray-200 transition border border-gray-700 flex items-center gap-1.5 ${isTestingSwipe ? 'opacity-70 cursor-not-allowed' : ''}`}
              title="Test biometric swipe gesture with likes verification on iPhone"
            >
              {isTestingSwipe ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin text-gray-400" />
                  Swiping...
                </>
              ) : (
                'Test Swipe 👆'
              )}
            </button>
            <button
              onClick={handleTestLike}
              className="px-3 py-1.5 rounded-lg text-xs font-medium bg-gray-800 hover:bg-gray-700 text-pink-400 transition border border-gray-700"
              title="Test double tap like on iPhone"
            >
              Test Like ❤️
            </button>
            <button
              onClick={handleTestComment}
              disabled={isTestingComment}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium bg-gray-800 hover:bg-gray-700 text-sky-400 transition border border-gray-700 flex items-center gap-1.5 ${isTestingComment ? 'opacity-70 cursor-not-allowed' : ''}`}
              title="Test opening and closing comment drawer on iPhone"
            >
              {isTestingComment ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin text-sky-400" />
                  Testing...
                </>
              ) : (
                'Test Comments 💬'
              )}
            </button>
            <button
              onClick={handleCloseApp}
              disabled={isClosingApp}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium bg-gray-800 hover:bg-gray-700 text-amber-400 transition border border-gray-700 flex items-center gap-1.5 ${isClosingApp ? 'opacity-70 cursor-not-allowed' : ''}`}
              title={`Close ${platformName} and return to iOS home screen`}
            >
              {isClosingApp ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin text-amber-400" />
                  Closing...
                </>
              ) : (
                'Close App 📱'
              )}
            </button>
            <button
              onClick={handleRecoverFeed}
              disabled={isRecoveringFeed}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium bg-gray-800 hover:bg-gray-700 text-teal-400 transition border border-gray-700 flex items-center gap-1.5 ${isRecoveringFeed ? 'opacity-70 cursor-not-allowed' : ''}`}
              title={`Detect page state (comments, share, profile, etc.) and return to ${platformName} ${feedName} feed`}
            >
              {isRecoveringFeed ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin text-teal-400" />
                  Recovering...
                </>
              ) : (
                'Recover Feed 🔄'
              )}
            </button>
            {(stats.state === 'RUNNING' || stats.state === 'PAUSED' || isSearching) && (
              <button
                onClick={() => handleStop()}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-rose-600 hover:bg-rose-500 text-white shadow-md shadow-rose-600/30 flex items-center gap-1.5 transition animate-pulse"
                title="Stop current session or search action"
              >
                <Square className="w-3.5 h-3.5 fill-current" />
                Stop
              </button>
            )}
          </div>
        </div>
      </header>

      <FleetBar
        devices={devices}
        selectedDeviceId={selectedDevice?.device_id || selectedDeviceId}
        viewMode={viewMode}
        isDiscovering={isDiscovering}
        isFleetBusy={isFleetBusy}
        onSelectViewMode={setViewMode}
        onSelectDevice={handleSelectDevice}
        onDiscoverDevices={handleDiscoverDevices}
        onStartAllDevices={handleStartAllDevices}
        onStopAllDevices={handleStopAllDevices}
      />

      {/* Captcha Alert Banner */}
      {stats.state === 'CAPTCHA_HALTED' && (
        <div className="bg-amber-500/10 border-b border-amber-500/30 px-6 py-3 flex items-center justify-between text-amber-300 text-sm animate-pulse">
          <div className="flex items-center gap-3">
            <AlertTriangle className="w-5 h-5 text-amber-400 flex-shrink-0" />
            <span>
              <strong>Security Challenge Detected:</strong> {platformName} requested an interactive verification or action check. Automation is safely paused. Please complete it on your iPhone.
            </span>
          </div>
          <button
            onClick={() => handleResume()}
            className="px-4 py-1.5 rounded-lg bg-amber-500 text-black font-semibold text-xs hover:bg-amber-400 transition shadow"
          >
            I Solved It, Resume Session
          </button>
        </div>
      )}

      {viewMode === 'fleet' ? (
        <FleetOverview
          devices={devices}
          screens={deviceScreens}
          selectedDuration={selectedDuration}
          wdaLaunching={wdaLaunching}
          onOpenDevice={(did) => {
            handleSelectDevice(did);
            setViewMode('device');
          }}
          onStartDevice={(did, aid) => handleStart(did, aid)}
          onPauseDevice={(did) => handlePause(did)}
          onResumeDevice={(did) => handleResume(did)}
          onStopDevice={(did) => handleStop(did)}
          onStartAllAccounts={(did) => handleRunAllAccountsSequentially(did)}
          onCaptureScreen={(did) => fetchScreen(did)}
          onLaunchWda={handleLaunchWda}
          onSwitchAccount={handleSwitchAccountOnDevice}
          onDiscoverDevices={handleDiscoverDevices}
        />
      ) : (
        <div className="flex-1 flex flex-col gap-5 p-6 max-w-7xl mx-auto w-full">
          {selectedDevice && (
            <AccountManager
              device={selectedDevice}
              selectedAccountId={selectedAccountId}
              switchingAccountId={switchingAccountId}
              switchFeedback={switchFeedback}
              onSelectAccount={handleSelectAccount}
              onSwitchNow={(aid) => handleSwitchAccountOnDevice(selectedDevice.device_id, aid)}
              onAddAccount={handleAddAccount}
              onToggleAccountEnabled={handleToggleAccountEnabled}
              onDeleteAccount={handleDeleteAccount}
              onRunAllSequentially={() => handleRunAllAccountsSequentially(selectedDevice.device_id)}
            />
          )}

          {/* Main Grid Workspace */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 w-full">
        {/* Left Column: iPhone Screen Mirror & Session Controls (5 cols) */}
        <div className="lg:col-span-5 flex flex-col items-center">
          {/* Mirror Header Controls */}
          <div className="w-[340px] flex items-center justify-between mb-2 px-1">
            <span className="text-xs font-medium text-gray-400 flex items-center gap-1.5">
              <span className={`w-2 h-2 rounded-full ${screenB64 ? 'bg-emerald-400 animate-pulse' : 'bg-gray-600'}`} />
              Display Mirror
            </span>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setAutoMirror(!autoMirror)}
                className={`text-[11px] px-2.5 py-0.5 rounded-full font-medium border transition ${
                  autoMirror
                    ? 'bg-pink-500/20 text-pink-400 border-pink-500/30'
                    : 'bg-gray-800 text-gray-400 border-gray-700'
                }`}
              >
                {autoMirror ? 'Auto (2s) ON' : 'Auto OFF'}
              </button>
              <button
                onClick={() => fetchScreen()}
                title="Refresh Screen"
                className="p-1 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-400 hover:text-white transition"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isFetchingScreen ? 'animate-spin text-pink-400' : ''}`} />
              </button>
            </div>
          </div>

          {/* iPhone Mockup Frame */}
          <div className="relative w-[340px] h-[690px] bg-black rounded-[48px] p-3 shadow-2xl border-4 border-gray-700 ring-1 ring-gray-600/30 flex flex-col items-center">
            {/* Dynamic Island / Speaker */}
            <div className="w-24 h-6 bg-black rounded-full absolute top-5 z-20 flex items-center justify-center">
              <div className="w-3 h-3 rounded-full bg-gray-900 ml-auto mr-2" />
            </div>

            {/* Screen Inner Display */}
            <div className="w-full h-full bg-[#12131a] rounded-[38px] overflow-hidden relative flex flex-col justify-between">
              {screenB64 ? (
                <img
                  src={`data:image/jpeg;base64,${screenB64}`}
                  alt="Live iPhone Screen"
                  className="w-full h-full object-cover"
                />
              ) : (
                <div
                  onClick={() => fetchScreen()}
                  className="flex-1 flex flex-col items-center justify-center p-6 text-center text-gray-500 cursor-pointer hover:bg-white/[0.02] transition"
                >
                  <Smartphone className="w-16 h-16 stroke-1 text-gray-600 mb-3" />
                  <p className="text-sm font-medium text-gray-400">Live Mirror Standby</p>
                  <p className="text-xs text-gray-500 mt-1">
                    Click to load screen snapshot
                  </p>
                </div>
              )}

              {/* Live Overlay: Status & Action Pills */}
              <div className="absolute top-10 left-3 right-3 flex items-center justify-between pointer-events-none z-10 gap-1.5">
                <div className="flex items-center gap-1.5">
                  <span
                    className={`px-2.5 py-1 rounded-full text-[11px] font-semibold backdrop-blur-md shadow ${
                      stats.state === 'RUNNING'
                        ? 'bg-emerald-500/80 text-white'
                        : stats.state === 'PAUSED'
                        ? 'bg-amber-500/80 text-white'
                        : stats.state === 'CAPTCHA_HALTED'
                        ? 'bg-red-500/80 text-white'
                        : 'bg-gray-800/80 text-gray-300'
                    }`}
                  >
                    {stats.state}
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-semibold backdrop-blur-md border ${
                      stats.current_source === 'SEARCH'
                        ? 'bg-cyan-500/25 text-cyan-200 border-cyan-400/40'
                        : config?.warming?.fyp_ocr_enabled
                        ? 'bg-purple-500/25 text-purple-200 border-purple-400/40'
                        : 'bg-gray-900/75 text-gray-300 border-gray-700'
                    }`}
                  >
                    {stats.current_source === 'SEARCH'
                      ? `🔍 ${stats.active_seed_term || 'SEARCH'}`
                      : config?.warming?.fyp_ocr_enabled
                      ? 'FYP · OCR'
                      : 'FYP · ZERO-OCR'}
                  </span>
                </div>

                {stats.current_dwell_remaining > 0 && (
                  <span className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-black/70 backdrop-blur-md text-pink-400 border border-pink-500/30 flex items-center gap-1">
                    <Clock className="w-3 h-3" /> {stats.current_dwell_remaining.toFixed(1)}s
                  </span>
                )}
              </div>

              {/* Bottom Caption Overlay */}
              {stats.current_caption && (
                <div className="absolute bottom-4 left-3 right-3 bg-black/85 backdrop-blur-md p-3 rounded-2xl border border-gray-800 text-xs text-gray-200 z-10 pointer-events-none">
                  <p className="line-clamp-2 leading-relaxed text-gray-300">{stats.current_caption}</p>
                  {stats.current_matched_keywords.length > 0 && (
                    <div className="flex flex-wrap gap-1 mt-2">
                      {stats.current_matched_keywords.map((kw, i) => (
                        <span key={i} className="px-1.5 py-0.5 rounded bg-pink-500/20 text-pink-400 text-[10px] font-medium border border-pink-500/30">
                          #{kw}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* Session Controller Panel */}
          <div className="w-[340px] mt-4 bg-[#12131a] border border-gray-800 p-4 rounded-2xl flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <span className="text-xs text-gray-400 font-medium">Session Duration:</span>
              <select
                value={selectedDuration}
                onChange={(e) => setSelectedDuration(Number(e.target.value))}
                disabled={stats.state === 'RUNNING'}
                className="bg-gray-900 border border-gray-700 text-gray-200 text-xs rounded-lg px-2.5 py-1 focus:ring-1 focus:ring-pink-500 outline-none"
              >
                <option value={10}>10 Minutes</option>
                <option value={15}>15 Minutes</option>
                <option value={20}>20 Minutes</option>
                <option value={30}>30 Minutes</option>
                <option value={45}>45 Minutes</option>
              </select>
            </div>

            {/* Action Buttons */}
            <div className="grid grid-cols-2 gap-2">
              {stats.state === 'RUNNING' ? (
                <button
                  onClick={() => handlePause()}
                  className="flex items-center justify-center gap-2 py-2 px-3 rounded-xl bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 border border-amber-500/30 text-xs font-semibold transition"
                >
                  <Pause className="w-4 h-4" /> Pause
                </button>
              ) : stats.state === 'PAUSED' ? (
                <button
                  onClick={() => handleResume()}
                  className="flex items-center justify-center gap-2 py-2 px-3 rounded-xl bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-300 border border-emerald-500/30 text-xs font-semibold transition"
                >
                  <Play className="w-4 h-4" /> Resume
                </button>
              ) : (
                <button
                  onClick={() => handleStart()}
                  className="flex items-center justify-center gap-2 py-2 px-3 rounded-xl bg-gradient-to-r from-pink-600 to-rose-600 hover:from-pink-500 hover:to-rose-500 text-white shadow-lg shadow-pink-500/20 text-xs font-semibold transition"
                >
                  <Play className="w-4 h-4 fill-current" /> Start Warming
                </button>
              )}

              <button
                onClick={() => handleStop()}
                disabled={stats.state !== 'RUNNING' && stats.state !== 'PAUSED' && !isSearching}
                className={`flex items-center justify-center gap-2 py-2 px-3 rounded-xl border text-xs font-semibold transition ${
                  stats.state === 'RUNNING' || stats.state === 'PAUSED' || isSearching
                    ? 'bg-rose-500/20 hover:bg-rose-500/30 text-rose-300 border-rose-500/40 shadow-sm shadow-rose-500/10 cursor-pointer'
                    : 'bg-gray-800 text-gray-500 border-gray-700 opacity-40 cursor-not-allowed'
                }`}
              >
                <Square className="w-3.5 h-3.5 fill-current" /> Stop
              </button>
            </div>

            <button
              onClick={handleSkip}
              disabled={stats.state !== 'RUNNING'}
              className="w-full flex items-center justify-center gap-2 py-2 rounded-xl bg-gray-900 hover:bg-gray-800 text-gray-300 border border-gray-800 text-xs font-medium transition disabled:opacity-40"
            >
              <SkipForward className="w-3.5 h-3.5" /> Skip Current Video Now
            </button>

            <button
              onClick={() => fetchScreen()}
              className="w-full flex items-center justify-center gap-2 py-2 rounded-xl bg-gray-900 hover:bg-gray-800 text-gray-400 border border-gray-800 text-xs font-medium transition"
            >
              <Smartphone className="w-3.5 h-3.5 text-pink-400" /> Capture Screen Snapshot
            </button>

            <button
              onClick={handleTestTags}
              disabled={isTestingTags}
              className="w-full flex items-center justify-center gap-2 py-2 rounded-xl bg-purple-950/40 hover:bg-purple-900/50 text-purple-300 border border-purple-500/30 text-xs font-medium transition disabled:opacity-50 shadow-sm shadow-purple-500/10"
            >
              {isTestingTags ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin text-purple-400" /> Analyzing Tags via OCR...
                </>
              ) : (
                <>
                  <Sparkles className="w-3.5 h-3.5 text-purple-400" /> Test Screen on Tags
                </>
              )}
            </button>

            <button
              onClick={() => handleTriggerSearch()}
              disabled={isSearching}
              className="w-full flex items-center justify-center gap-2 py-2 rounded-xl bg-gray-900 hover:bg-gray-800 text-cyan-300 border border-cyan-500/30 text-xs font-medium transition disabled:opacity-50"
            >
              {isSearching ? (
                <>
                  <RefreshCw className="w-3.5 h-3.5 animate-spin text-cyan-400" />
                  Seeding ({activeSearchTerm || 'Niche'})...
                </>
              ) : (
                <>
                  <Search className="w-3.5 h-3.5 text-cyan-400" /> Trigger Niche Search
                </>
              )}
            </button>
          </div>
        </div>

        {/* Right Column: Telemetry, Tabs & Configuration (7 cols) */}
        <div className="lg:col-span-7 flex flex-col gap-6">
          {/* Key Metrics Grid */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
            <div className="bg-[#12131a] border border-gray-800/80 p-4 rounded-2xl flex flex-col">
              <span className="text-xs text-gray-400 font-medium">Videos Watched</span>
              <span className="text-2xl font-bold text-white mt-1">{stats.videos_watched}</span>
              <span className="text-[11px] text-gray-500 mt-1">{formatSeconds(stats.duration_seconds)} active</span>
            </div>

            <div className="bg-[#12131a] border border-gray-800/80 p-4 rounded-2xl flex flex-col">
              <span className="text-xs text-pink-400 font-medium flex items-center gap-1.5">
                <Heart className="w-3.5 h-3.5 fill-pink-500 text-pink-500" /> Likes Given
              </span>
              <span className="text-2xl font-bold text-white mt-1">{stats.likes_count}</span>
              <span className="text-[11px] text-gray-500 mt-1">
                {stats.videos_watched > 0 ? `${Math.round((stats.likes_count / stats.videos_watched) * 100)}% like rate` : '0%'}
              </span>
            </div>

            <div className="bg-[#12131a] border border-gray-800/80 p-4 rounded-2xl flex flex-col">
              <span className="text-xs text-amber-400 font-medium flex items-center gap-1.5">
                <Bookmark className="w-3.5 h-3.5 fill-amber-500 text-amber-500" /> Bookmarked
              </span>
              <span className="text-2xl font-bold text-white mt-1">{stats.favorites_count}</span>
              <span className="text-[11px] text-gray-500 mt-1">Organically saved</span>
            </div>

            <div className="bg-[#12131a] border border-gray-800/80 p-4 rounded-2xl flex flex-col">
              <span className="text-xs text-cyan-400 font-medium flex items-center gap-1.5">
                {config?.warming?.fyp_ocr_enabled ? (
                  <>
                    <Sparkles className="w-3.5 h-3.5 text-cyan-400" /> Niche Match Rate
                  </>
                ) : (
                  <>
                    <Search className="w-3.5 h-3.5 text-cyan-400" /> Search vs FYP
                  </>
                )}
              </span>
              {config?.warming?.fyp_ocr_enabled ? (
                <>
                  <span className="text-2xl font-bold text-white mt-1">{matchRate}%</span>
                  <span className="text-[11px] text-gray-500 mt-1">{stats.niche_matched_count} niche videos</span>
                </>
              ) : (
                <>
                  <span className="text-2xl font-bold text-white mt-1">
                    {stats.videos_watched > 0
                      ? `${Math.round(((stats.search_videos_watched ?? 0) / stats.videos_watched) * 100)}%`
                      : activeWarmingStage
                      ? `${activeWarmingStage.search_ratio_percent}%`
                      : '80%'}
                  </span>
                  <span className="text-[11px] text-gray-500 mt-1">
                    {stats.search_videos_watched ?? 0} search · {stats.fyp_videos_watched ?? 0} FYP
                  </span>
                </>
              )}
            </div>

            <div className="bg-[#12131a] border border-gray-800/80 p-4 rounded-2xl flex flex-col">
              <span className="text-xs text-purple-400 font-medium flex items-center gap-1.5">
                <MessageCircle className="w-3.5 h-3.5 text-purple-400" /> Comments Read
              </span>
              <span className="text-2xl font-bold text-white mt-1">{stats.comments_viewed}</span>
              <span className="text-[11px] text-gray-500 mt-1">Drawer inspections</span>
            </div>

            <div className="bg-[#12131a] border border-gray-800/80 p-4 rounded-2xl flex flex-col">
              <span className="text-xs text-emerald-400 font-medium flex items-center gap-1.5">
                <UserPlus className="w-3.5 h-3.5 text-emerald-400" /> Profiles Followed
              </span>
              <span className="text-2xl font-bold text-white mt-1">{stats.follows_count}</span>
              <span className="text-[11px] text-gray-500 mt-1">
                Target: {stats.session_follow_target || (config?.follow?.follows_per_session_max ?? 3)} / session
              </span>
            </div>

            <div className="bg-[#12131a] border border-gray-800/80 p-4 rounded-2xl flex flex-col">
              <span className="text-xs text-rose-400 font-medium flex items-center gap-1.5">
                <ShieldAlert className="w-3.5 h-3.5 text-rose-400" /> Ads Skipped
              </span>
              <span className="text-2xl font-bold text-white mt-1">{stats.ads_skipped}</span>
              <span className="text-[11px] text-gray-500 mt-1">Filtered promotions</span>
            </div>

            <div className="bg-[#12131a] border border-gray-800/80 p-4 rounded-2xl flex flex-col">
              <span className="text-xs text-blue-400 font-medium flex items-center gap-1.5">
                <Zap className="w-3.5 h-3.5 text-blue-400" /> Lives Skipped
              </span>
              <span className="text-2xl font-bold text-white mt-1">{stats.lives_skipped}</span>
              <span className="text-[11px] text-gray-500 mt-1">Fast-passed streams</span>
            </div>
          </div>

          {/* Configuration & Tabs Card */}
          <div className="flex-1 bg-[#12131a] border border-gray-800 rounded-2xl flex flex-col overflow-hidden">
            {/* Tab Selector */}
            <div className="flex border-b border-gray-800 bg-gray-900/40 px-4 pt-3 gap-2">
              <button
                onClick={() => setActiveTab('activity')}
                className={`flex items-center gap-2 px-3 py-2 text-xs font-semibold rounded-t-xl transition ${
                  activeTab === 'activity'
                    ? 'bg-[#12131a] text-pink-400 border-t border-x border-gray-800'
                    : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                <Activity className="w-3.5 h-3.5" /> Activity Stream
              </button>

              <button
                onClick={() => setActiveTab('niche')}
                className={`flex items-center gap-2 px-3 py-2 text-xs font-semibold rounded-t-xl transition ${
                  activeTab === 'niche'
                    ? 'bg-[#12131a] text-pink-400 border-t border-x border-gray-800'
                    : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                <Search className="w-3.5 h-3.5" /> Search Seeding
              </button>

              <button
                onClick={() => setActiveTab('behavior')}
                className={`flex items-center gap-2 px-3 py-2 text-xs font-semibold rounded-t-xl transition ${
                  activeTab === 'behavior'
                    ? 'bg-[#12131a] text-pink-400 border-t border-x border-gray-800'
                    : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                <Sliders className="w-3.5 h-3.5" /> Dwell & Probabilities
              </button>

              <button
                onClick={() => setActiveTab('schedule')}
                className={`flex items-center gap-2 px-3 py-2 text-xs font-semibold rounded-t-xl transition ${
                  activeTab === 'schedule'
                    ? 'bg-[#12131a] text-pink-400 border-t border-x border-gray-800'
                    : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                <Calendar className="w-3.5 h-3.5" /> Daily Routine
              </button>

              <button
                onClick={() => setActiveTab('analytics')}
                className={`flex items-center gap-2 px-3 py-2 text-xs font-semibold rounded-t-xl transition ${
                  activeTab === 'analytics'
                    ? 'bg-[#12131a] text-cyan-400 border-t border-x border-gray-800 shadow-sm shadow-cyan-500/10'
                    : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                <BarChart3 className="w-3.5 h-3.5 text-cyan-400" /> Analytics & History
              </button>

              <button
                onClick={() => setActiveTab('failures')}
                className={`flex items-center gap-2 px-3 py-2 text-xs font-semibold rounded-t-xl transition ${
                  activeTab === 'failures'
                    ? 'bg-[#12131a] text-red-400 border-t border-x border-gray-800 shadow-sm shadow-red-500/10'
                    : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                <Bug className="w-3.5 h-3.5 text-red-400" /> Failures
                {unresolvedFailuresCount > 0 && (
                  <span className="px-1.5 py-0.2 rounded-full bg-red-500/20 text-red-300 border border-red-500/40 text-[10px] font-mono">
                    {unresolvedFailuresCount}
                  </span>
                )}
              </button>
            </div>

            {/* Tab Contents */}
            <div className="flex-1 p-5 overflow-y-auto">
              {/* Universal Tag Test Result Card (Visible across all tabs) */}
              {tagTestResult && (
                <div className={`mb-4 p-4 rounded-xl border flex flex-col gap-2.5 transition ${
                  tagTestResult.is_niche
                    ? 'bg-purple-950/40 border-purple-500/50 text-purple-200 shadow-lg shadow-purple-500/10'
                    : 'bg-gray-900 border-gray-700 text-gray-300'
                }`}>
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      {tagTestResult.is_niche ? (
                        <CheckCircle2 className="w-5 h-5 text-emerald-400 flex-shrink-0" />
                      ) : (
                        <XCircle className="w-5 h-5 text-amber-400 flex-shrink-0" />
                      )}
                      <span className="text-xs sm:text-sm font-bold">
                        {tagTestResult.is_niche
                          ? `🎯 Niche Match Detected: ${tagTestResult.matched_keywords.join(', ')}`
                          : '⚠️ No Target Tags Detected on Current Screen'}
                      </span>
                      {tagTestResult.is_niche && (
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-purple-500/25 text-purple-300 border border-purple-500/30 font-medium">
                          Score: {tagTestResult.score} / 1.0 ({tagTestResult.matched_in || 'text'})
                        </span>
                      )}
                    </div>
                    <button
                      onClick={() => setTagTestResult(null)}
                      className="text-gray-400 hover:text-white text-xs px-2 py-1 rounded bg-gray-800 hover:bg-gray-700 transition"
                    >
                      Dismiss ✕
                    </button>
                  </div>

                  {tagTestResult.is_niche ? (
                    <div className="text-xs text-gray-300 flex flex-wrap gap-x-5 gap-y-1.5 pt-1">
                      <span>⚡ <strong>Dwell Multiplier:</strong> {config?.dwell_time?.niche_match_multiplier_min ? `${config.dwell_time.niche_match_multiplier_min}x – ${config.dwell_time.niche_match_multiplier_max}x` : '1.8x – 2.8x'}</span>
                      <span>❤️ <strong>Like Chance:</strong> {Math.round((config?.probabilities?.like_niche_min ?? 0.35) * 100)}% – {Math.round((config?.probabilities?.like_niche_max ?? 0.55) * 100)}%</span>
                      <span>⭐ <strong>Favorite:</strong> {Math.round((config?.probabilities?.favorite_niche_min ?? 0.12) * 100)}% – {Math.round((config?.probabilities?.favorite_niche_max ?? 0.22) * 100)}%</span>
                      <span>📢 <strong>Sponsored/Ad:</strong> {tagTestResult.is_ad ? 'Yes (skipped)' : 'No (organic)'}</span>
                    </div>
                  ) : (
                    <div className="text-xs text-gray-400">
                      The on-screen text did not match any of your {(config?.niche?.target_keywords || []).length} keywords.
                    </div>
                  )}

                  {(tagTestResult.caption || tagTestResult.full_text) && (
                    <div className="mt-1 p-2.5 rounded-lg bg-black/50 border border-white/5 text-[11px] font-mono text-gray-300 max-h-24 overflow-y-auto">
                      <span className="text-gray-500 block text-[9px] uppercase tracking-wider mb-1">OCR Detected Text on Screen:</span>
                      {tagTestResult.caption || tagTestResult.full_text}
                    </div>
                  )}
                </div>
              )}

              {/* Activity Log Tab */}
              {activeTab === 'activity' && (
                <div className="flex flex-col h-full">
                  <div className="flex items-center justify-between mb-3">
                    <span className="text-xs font-semibold text-gray-300">Live Emulation Events</span>
                    <span className="text-[11px] text-gray-500">Latest 50 actions</span>
                  </div>
                  <div className="space-y-2 font-mono text-xs max-h-[360px] overflow-y-auto pr-1">
                    {activityLogs.length === 0 ? (
                      <p className="text-gray-500 text-xs italic py-8 text-center">No actions recorded yet. Start a session to see real-time events.</p>
                    ) : (
                      activityLogs.map((log, i) => (
                        <div
                          key={i}
                          className={`p-2 rounded-lg border flex items-center justify-between ${
                            log.type === 'failure'
                              ? 'bg-red-500/15 border-red-500/35 text-red-300 font-medium'
                              : log.type === 'like'
                              ? 'bg-pink-500/10 border-pink-500/20 text-pink-300'
                              : log.type === 'ad'
                              ? 'bg-emerald-500/10 border-emerald-500/20 text-emerald-300'
                              : log.type === 'niche'
                              ? 'bg-purple-500/15 border-purple-500/30 text-purple-300 font-medium'
                              : 'bg-gray-900 border-gray-800 text-gray-300'
                          }`}
                        >
                          <span>{log.msg}</span>
                          <span className="text-[10px] text-gray-500 ml-2">{log.time}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}

              {/* Search Seeding & Warming Stage Tab */}
              {activeTab === 'niche' && config && (
                <div className="space-y-5">
                  {/* Card 1: Warming Stage Progression Card */}
                  <div className="p-4 rounded-xl bg-gradient-to-br from-cyan-950/40 via-gray-900/90 to-gray-950 border border-cyan-500/30 space-y-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <Layers className="w-4 h-4 text-cyan-400" />
                          <span className="text-xs font-bold text-white">
                            Search-First Warming Stage
                          </span>
                          <span
                            className={`text-[10px] px-2 py-0.5 rounded-full font-semibold border ${
                              activeWarmingStage?.stage_id === 'stage_1_seed'
                                ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                                : activeWarmingStage?.stage_id === 'stage_2_blend'
                                ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/40'
                                : 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                            }`}
                          >
                            {activeWarmingStage?.label || 'Stage 1: Cold Seed'}
                          </span>
                          {activeWarmingStage?.is_override && (
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-purple-500/20 text-purple-300 border border-purple-500/30">
                              Manual Override
                            </span>
                          )}
                        </div>
                        <p className="text-[11px] text-gray-400 mt-1">
                          Spends deep organic sessions inside Search while swiping {feedName} without slow per-video OCR.
                        </p>
                      </div>

                      <div className="text-right">
                        <span className="text-xs font-bold text-cyan-300">
                          {activeWarmingStage?.search_ratio_percent ?? 80}% Search / {activeWarmingStage?.fyp_ratio_percent ?? 20}% {feedName}
                        </span>
                        <div className="text-[10px] text-gray-400 mt-0.5">
                          {activeWarmingStage?.completed_sessions ?? 0} completed session(s)
                          {activeWarmingStage?.next_stage_sessions_required != null &&
                            !activeWarmingStage.is_override &&
                            ` • ${activeWarmingStage.sessions_until_next_stage} until next stage`}
                        </div>
                      </div>
                    </div>

                    {/* Visual Search / FYP Split Bar */}
                    <div className="w-full h-2.5 bg-gray-800 rounded-full overflow-hidden flex">
                      <div
                        className="h-full bg-gradient-to-r from-cyan-500 to-blue-500 transition-all"
                        style={{ width: `${activeWarmingStage?.search_ratio_percent ?? 80}%` }}
                        title="Search Seeding Share"
                      />
                      <div
                        className="h-full bg-gray-700/80 transition-all"
                        style={{ width: `${activeWarmingStage?.fyp_ratio_percent ?? 20}%` }}
                        title="Zero-OCR FYP Share"
                      />
                    </div>

                    {/* Active Stage Parameters Summary */}
                    <div className="grid grid-cols-3 gap-2 text-[11px]">
                      <div className="p-2 rounded-lg bg-black/40 border border-gray-800">
                        <span className="text-gray-500 block text-[10px]">Search Blocks / Session</span>
                        <span className="text-gray-200 font-semibold">
                          {activeWarmingStage?.search_blocks_min ?? 2} – {activeWarmingStage?.search_blocks_max ?? 4} blocks
                        </span>
                      </div>
                      <div className="p-2 rounded-lg bg-black/40 border border-gray-800">
                        <span className="text-gray-500 block text-[10px]">Videos / Seed Term</span>
                        <span className="text-gray-200 font-semibold">
                          {activeWarmingStage?.videos_per_term_min ?? 8} – {activeWarmingStage?.videos_per_term_max ?? 14} videos
                        </span>
                      </div>
                      <div className="p-2 rounded-lg bg-black/40 border border-gray-800">
                        <span className="text-gray-500 block text-[10px]">Search Dwell Range</span>
                        <span className="text-gray-200 font-semibold">
                          {activeWarmingStage?.search_dwell_min_sec ?? 10}s – {activeWarmingStage?.search_dwell_max_sec ?? 22}s
                        </span>
                      </div>
                    </div>

                    {/* Stage Selector (Auto / Manual Override) */}
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-cyan-500/15">
                      <span className="text-[11px] text-gray-400 font-medium">
                        Stage Mode {selectedAccount ? `(@${selectedAccount.handle})` : ''}:
                      </span>
                      <div className="flex flex-wrap gap-1.5">
                        {[
                          { id: 'auto', label: 'Auto Progress' },
                          { id: 'stage_1_seed', label: 'Stage 1 (80/20)' },
                          { id: 'stage_2_blend', label: 'Stage 2 (55/45)' },
                          { id: 'stage_3_maintain', label: 'Stage 3 (30/70)' },
                        ].map((opt) => {
                          const currentOverride = config.warming?.stage_override || 'auto';
                          const isSelected = currentOverride === opt.id;
                          return (
                            <button
                              key={opt.id}
                              type="button"
                              onClick={() => {
                                const updated = {
                                  ...config,
                                  warming: { ...config.warming, mode: 'search_first', stage_override: opt.id },
                                };
                                setConfig(updated);
                                handleSaveConfig(updated);
                              }}
                              className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border transition cursor-pointer ${
                                isSelected
                                  ? 'bg-cyan-500/25 text-cyan-200 border-cyan-400/50'
                                  : 'bg-gray-900 text-gray-400 border-gray-700 hover:text-gray-200'
                              }`}
                            >
                              {opt.label}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  </div>

                  {/* Card 2: Primary Search Seed Terms & Guard Controls */}
                  <div>
                    <div className="flex items-center justify-between mb-1.5">
                      <label className="text-xs font-semibold text-gray-200">
                        Search Seed Terms (Primary Recommendation Driver)
                      </label>
                      {(config.niche?.seed_terms || []).length > 0 && (
                        <button
                          type="button"
                          onClick={clearAllSeedTerms}
                          className="text-[11px] text-gray-500 hover:text-red-400 transition"
                        >
                          Clear all ({(config.niche?.seed_terms || []).length})
                        </button>
                      )}
                    </div>
                    <div className="flex gap-2 mb-2">
                      <input
                        type="text"
                        placeholder="Single or bulk: #kukirin #ausom #lonnyo or kukirin, ausom, lonnyo"
                        value={newSeedTerm}
                        onChange={(e) => setNewSeedTerm(e.target.value)}
                        onKeyDown={(e) => e.key === 'Enter' && addSeedTerm()}
                        className="flex-1 bg-gray-900 border border-gray-700 text-gray-200 text-xs rounded-lg px-3 py-2 outline-none focus:border-cyan-500"
                      />
                      <button
                        onClick={addSeedTerm}
                        className="px-3 py-2 bg-cyan-600 hover:bg-cyan-500 text-white rounded-lg text-xs font-medium transition whitespace-nowrap"
                      >
                        {(() => {
                          const count = parseBulkInput(newSeedTerm, false).length;
                          return count > 1 ? `Add (${count}) Terms` : 'Add Term';
                        })()}
                      </button>
                    </div>
                    <div className="flex flex-wrap gap-1.5 mb-3 max-h-40 overflow-y-auto">
                      {(config.niche?.seed_terms || []).map((term: string) => (
                        <span
                          key={term}
                          className="px-2.5 py-1 rounded-lg bg-gray-900 text-cyan-300 border border-cyan-500/20 text-xs flex items-center gap-2"
                        >
                          <span>🔍 {term}</span>
                          <button
                            type="button"
                            title={`Search '${term}' on ${platformName} now`}
                            onClick={() => handleTriggerSearch(term)}
                            disabled={isSearching}
                            className="px-1.5 py-0.5 rounded bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-300 hover:text-white text-[10px] font-semibold flex items-center gap-1 transition"
                          >
                            <Play className="w-2.5 h-2.5 fill-current" /> Search
                          </button>
                          <button
                            onClick={() => removeSeedTerm(term)}
                            className="text-gray-500 hover:text-red-400"
                          >
                            ×
                          </button>
                        </span>
                      ))}
                    </div>

                    {/* Search-First & Periodic FYP Guard Controls */}
                    <div className="p-3 rounded-xl bg-gray-900/80 border border-gray-800 flex flex-col gap-2.5">
                      <div className="flex items-center justify-between">
                        <label className="flex items-center gap-2 cursor-pointer select-none">
                          <input
                            type="checkbox"
                            checked={config.niche?.seed_search_enabled ?? true}
                            onChange={(e) => {
                              const updated = {
                                ...config,
                                niche: { ...config.niche, seed_search_enabled: e.target.checked },
                              };
                              setConfig(updated);
                              handleSaveConfig(updated);
                            }}
                            className="accent-cyan-500 rounded cursor-pointer"
                          />
                          <span className="text-xs text-gray-200 font-medium">Enable Search Seeding Blocks during sessions</span>
                        </label>
                      </div>

                      <div className="flex items-center justify-between text-[11px] text-gray-400 pt-1.5 border-t border-gray-800/60">
                        <span>FYP Periodic Guard Interval (CAPTCHA / popup check):</span>
                        <div className="flex items-center gap-1.5">
                          <input
                            type="number"
                            min={2}
                            max={config.warming?.fyp_guard_every_max_videos ?? 8}
                            value={config.warming?.fyp_guard_every_min_videos ?? 5}
                            onChange={(e) => {
                              const updated = {
                                ...config,
                                warming: {
                                  ...config.warming,
                                  fyp_guard_every_min_videos: Number(e.target.value),
                                },
                              };
                              setConfig(updated);
                              handleSaveConfig(updated);
                            }}
                            className="w-11 bg-gray-800 border border-gray-700 text-gray-200 text-xs rounded px-1 py-0.5 text-center outline-none focus:border-cyan-500"
                          />
                          <span>–</span>
                          <input
                            type="number"
                            min={config.warming?.fyp_guard_every_min_videos ?? 5}
                            max={20}
                            value={config.warming?.fyp_guard_every_max_videos ?? 8}
                            onChange={(e) => {
                              const updated = {
                                ...config,
                                warming: {
                                  ...config.warming,
                                  fyp_guard_every_max_videos: Number(e.target.value),
                                },
                              };
                              setConfig(updated);
                              handleSaveConfig(updated);
                            }}
                            className="w-11 bg-gray-800 border border-gray-700 text-gray-200 text-xs rounded px-1 py-0.5 text-center outline-none focus:border-cyan-500"
                          />
                          <span>videos</span>
                        </div>
                      </div>

                      <div className="flex items-center justify-between text-[11px] text-gray-400 pt-1.5 border-t border-gray-800/60">
                        <span>Manual Search Test Depth (Videos / Dwell):</span>
                        <div className="flex items-center gap-1.5">
                          <input
                            type="number"
                            min={1}
                            max={config.niche?.seed_videos_max || 20}
                            value={config.niche?.seed_videos_min ?? 6}
                            onChange={(e) => {
                              const updated = {
                                ...config,
                                niche: {
                                  ...config.niche,
                                  seed_videos_min: Number(e.target.value),
                                  seed_videos_per_term: Number(e.target.value),
                                },
                              };
                              setConfig(updated);
                              handleSaveConfig(updated);
                            }}
                            className="w-11 bg-gray-800 border border-gray-700 text-gray-200 text-xs rounded px-1 py-0.5 text-center outline-none focus:border-cyan-500"
                          />
                          <span>–</span>
                          <input
                            type="number"
                            min={config.niche?.seed_videos_min || 1}
                            max={25}
                            value={config.niche?.seed_videos_max ?? 12}
                            onChange={(e) => {
                              const updated = {
                                ...config,
                                niche: {
                                  ...config.niche,
                                  seed_videos_max: Number(e.target.value),
                                },
                              };
                              setConfig(updated);
                              handleSaveConfig(updated);
                            }}
                            className="w-11 bg-gray-800 border border-gray-700 text-gray-200 text-xs rounded px-1 py-0.5 text-center outline-none focus:border-cyan-500"
                          />
                          <span className="ml-1">vid @</span>
                          <input
                            type="number"
                            step={0.5}
                            min={3}
                            max={config.niche?.seed_video_dwell_max_sec || 30}
                            value={config.niche?.seed_video_dwell_min_sec ?? 9.0}
                            onChange={(e) => {
                              const updated = {
                                ...config,
                                niche: {
                                  ...config.niche,
                                  seed_video_dwell_min_sec: Number(e.target.value),
                                },
                              };
                              setConfig(updated);
                              handleSaveConfig(updated);
                            }}
                            className="w-11 bg-gray-800 border border-gray-700 text-gray-200 text-xs rounded px-1 py-0.5 text-center outline-none focus:border-cyan-500"
                          />
                          <span>–</span>
                          <input
                            type="number"
                            step={0.5}
                            min={config.niche?.seed_video_dwell_min_sec || 5}
                            max={45}
                            value={config.niche?.seed_video_dwell_max_sec ?? 18.0}
                            onChange={(e) => {
                              const updated = {
                                ...config,
                                niche: {
                                  ...config.niche,
                                  seed_video_dwell_max_sec: Number(e.target.value),
                                },
                              };
                              setConfig(updated);
                              handleSaveConfig(updated);
                            }}
                            className="w-11 bg-gray-800 border border-gray-700 text-gray-200 text-xs rounded px-1 py-0.5 text-center outline-none focus:border-cyan-500"
                          />
                          <span>s</span>
                        </div>
                      </div>

                      <div className="flex gap-2 pt-1">
                        <button
                          type="button"
                          onClick={() => handleTriggerSearch()}
                          disabled={isSearching || (config.niche?.seed_terms || []).length === 0}
                          className="flex-1 py-2 bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 text-white rounded-lg text-xs font-semibold transition disabled:opacity-50 flex items-center justify-center gap-1.5 shadow-md shadow-cyan-500/10 cursor-pointer"
                        >
                          {isSearching ? (
                            <>
                              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                              Seeding ({activeSearchTerm || 'Niche'})...
                            </>
                          ) : (
                            <>
                              <Search className="w-3.5 h-3.5" />
                              Trigger Search Seeding Now
                            </>
                          )}
                        </button>

                        <button
                          type="button"
                          onClick={() => handleStop()}
                          disabled={!isSearching && stats.state !== 'RUNNING' && stats.state !== 'PAUSED'}
                          className={`px-3.5 py-2 rounded-lg text-xs font-semibold transition flex items-center justify-center gap-1.5 border ${
                            isSearching || stats.state === 'RUNNING' || stats.state === 'PAUSED'
                              ? 'bg-rose-500/20 hover:bg-rose-500/30 text-rose-300 border-rose-500/40 shadow-sm shadow-rose-500/10 cursor-pointer'
                              : 'bg-gray-800 text-gray-500 border-gray-700 opacity-40 cursor-not-allowed'
                          }`}
                          title="Stop active search seeding or session"
                        >
                          <Square className="w-3.5 h-3.5 fill-current" /> Stop
                        </button>
                      </div>
                    </div>
                  </div>

                  {/* Card 3: Collapsible Advanced / Legacy FYP OCR Section */}
                  <div className="rounded-xl border border-gray-800 bg-gray-900/50 overflow-hidden">
                    <button
                      type="button"
                      onClick={() => setShowLegacyOcr((prev) => !prev)}
                      className="w-full p-3.5 flex items-center justify-between text-left hover:bg-gray-900/80 transition cursor-pointer"
                    >
                      <div className="flex items-center gap-2 flex-wrap">
                        <Sliders className="w-4 h-4 text-gray-400" />
                        <span className="text-xs font-semibold text-gray-200">
                          Advanced / Legacy FYP OCR & Tag Expansion
                        </span>
                        <span
                          className={`text-[10px] px-2 py-0.5 rounded-full font-semibold border ${
                            config.warming?.fyp_ocr_enabled
                              ? 'bg-pink-500/15 text-pink-300 border-pink-500/30'
                              : 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                          }`}
                        >
                          {config.warming?.fyp_ocr_enabled
                            ? 'FYP OCR: ON'
                            : 'Zero-OCR FYP Active'}
                        </span>
                      </div>
                      {showLegacyOcr ? (
                        <ChevronUp className="w-4 h-4 text-gray-400" />
                      ) : (
                        <ChevronDown className="w-4 h-4 text-gray-400" />
                      )}
                    </button>

                    {showLegacyOcr && (
                      <div className="p-4 pt-2 border-t border-gray-800 space-y-5">
                        {/* Per-Video FYP OCR Toggle */}
                        <div className="p-3 rounded-xl bg-gray-900/80 border border-gray-800 flex items-center justify-between">
                          <div className="flex flex-col pr-4">
                            <span className="text-xs text-gray-200 font-semibold flex items-center gap-1.5">
                              Enable Per-Video FYP OCR Scanning
                              <span className="text-[10px] px-1.5 py-0.5 rounded bg-gray-800 text-gray-400 font-mono">
                                Optional / Slower
                              </span>
                            </span>
                            <span className="text-[11px] text-gray-400 mt-0.5">
                              Leave OFF for fast Zero-OCR FYP browsing (OCR still runs automatically for Search setup, Account Switching & periodic guards).
                            </span>
                          </div>
                          <label className="relative inline-flex items-center cursor-pointer flex-shrink-0">
                            <input
                              type="checkbox"
                              checked={!!config.warming?.fyp_ocr_enabled}
                              onChange={(e) => {
                                const updated = {
                                  ...config,
                                  warming: { ...config.warming, fyp_ocr_enabled: e.target.checked },
                                };
                                setConfig(updated);
                                handleSaveConfig(updated);
                              }}
                              className="sr-only peer"
                            />
                            <div className="w-9 h-5 bg-gray-700 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-pink-600"></div>
                          </label>
                        </div>

                        {/* Legacy Target Niche Keywords */}
                        <div>
                          <div className="flex items-center justify-between mb-1.5">
                            <label className="text-xs font-semibold text-gray-300">
                              Legacy FYP OCR Target Keywords
                            </label>
                            <div className="flex items-center gap-2">
                              <button
                                type="button"
                                onClick={handleTestTags}
                                disabled={isTestingTags}
                                className="px-2.5 py-1 bg-purple-600/25 hover:bg-purple-600/35 text-purple-300 border border-purple-500/40 rounded-lg text-xs font-semibold transition flex items-center gap-1.5 shadow-sm shadow-purple-500/10 cursor-pointer"
                                title="Capture current screen and test against niche tags using Apple Vision OCR"
                              >
                                {isTestingTags ? (
                                  <>
                                    <RefreshCw className="w-3 h-3 animate-spin text-purple-400" />
                                    Testing Screen...
                                  </>
                                ) : (
                                  <>
                                    <Sparkles className="w-3 h-3 text-purple-400" />
                                    Test on Tags
                                  </>
                                )}
                              </button>
                              {(config.niche?.target_keywords || []).length > 0 && (
                                <button
                                  type="button"
                                  onClick={clearAllKeywords}
                                  className="text-[11px] text-gray-500 hover:text-red-400 transition"
                                >
                                  Clear all ({(config.niche?.target_keywords || []).length})
                                </button>
                              )}
                            </div>
                          </div>
                          <div className="flex gap-2 mb-2">
                            <input
                              type="text"
                              placeholder="Single or bulk: #kukirin #ausom #lonnyo or kukirin, ausom, lonnyo"
                              value={newKeyword}
                              onChange={(e) => setNewKeyword(e.target.value)}
                              onKeyDown={(e) => e.key === 'Enter' && addKeyword()}
                              className="flex-1 bg-gray-900 border border-gray-700 text-gray-200 text-xs rounded-lg px-3 py-2 outline-none focus:border-pink-500"
                            />
                            <button
                              onClick={addKeyword}
                              className="px-3 py-2 bg-pink-600 hover:bg-pink-500 text-white rounded-lg text-xs font-medium transition whitespace-nowrap"
                            >
                              {(() => {
                                const count = parseBulkInput(newKeyword, true).length;
                                return count > 1 ? `Add (${count}) Tags` : 'Add Tag';
                              })()}
                            </button>
                          </div>
                          <div className="flex flex-wrap gap-1.5 max-h-36 overflow-y-auto">
                            {(config.niche?.target_keywords || []).map((kw: string) => (
                              <span
                                key={kw}
                                className="px-2.5 py-1 rounded-lg bg-gray-800 text-pink-400 border border-gray-700 text-xs flex items-center gap-1.5"
                              >
                                #{kw}
                                <button
                                  onClick={() => removeKeyword(kw)}
                                  className="text-gray-500 hover:text-red-400"
                                >
                                  ×
                                </button>
                              </span>
                            ))}
                          </div>

                          {/* Tag Test Result Card */}
                          {tagTestResult && (
                            <div className={`mt-3 p-3.5 rounded-xl border flex flex-col gap-2 transition ${
                              tagTestResult.is_niche
                                ? 'bg-purple-950/30 border-purple-500/40 text-purple-200 shadow-md shadow-purple-500/10'
                                : 'bg-gray-900 border-gray-700 text-gray-300'
                            }`}>
                              <div className="flex items-center justify-between">
                                <div className="flex items-center gap-2">
                                  {tagTestResult.is_niche ? (
                                    <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0" />
                                  ) : (
                                    <XCircle className="w-4 h-4 text-amber-400 flex-shrink-0" />
                                  )}
                                  <span className="text-xs font-bold">
                                    {tagTestResult.is_niche
                                      ? `Niche Match Detected: ${tagTestResult.matched_keywords.join(', ')}`
                                      : 'No Target Tags Detected on Screen'}
                                  </span>
                                  {tagTestResult.is_niche && (
                                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-purple-500/20 text-purple-300 border border-purple-500/30 font-medium">
                                      Score: {tagTestResult.score} / 1.0 ({tagTestResult.matched_in || 'text'})
                                    </span>
                                  )}
                                </div>
                                <button
                                  onClick={() => setTagTestResult(null)}
                                  className="text-gray-400 hover:text-white text-xs px-1"
                                >
                                  ✕
                                </button>
                              </div>

                              {(tagTestResult.caption || tagTestResult.full_text) && (
                                <div className="mt-1 p-2 rounded-lg bg-black/40 border border-white/5 text-[10px] font-mono text-gray-300 max-h-20 overflow-y-auto">
                                  <span className="text-gray-500 block text-[9px] uppercase tracking-wider mb-0.5">OCR Detected Text:</span>
                                  {tagTestResult.caption || tagTestResult.full_text}
                                </div>
                              )}
                            </div>
                          )}
                        </div>

                        {/* AI Niche Expansion & Tag Discovery Card */}
                        <div className="p-4 rounded-xl bg-gradient-to-br from-purple-950/40 via-gray-900 to-gray-950 border border-purple-500/30 flex flex-col gap-3 shadow-lg shadow-purple-950/20">
                          <div className="flex items-start justify-between">
                            <div>
                              <div className="flex items-center gap-2">
                                <Sparkles className="w-4 h-4 text-purple-400" />
                                <span className="text-xs font-bold text-gray-100">
                                  AI Niche Targeting Expansion
                                </span>
                                <span className="text-[10px] px-2 py-0.5 rounded-full bg-purple-500/20 text-purple-300 font-mono font-medium border border-purple-500/30">
                                  Lifecycle Discovery
                                </span>
                              </div>
                              <p className="text-[11px] text-gray-400 mt-1 max-w-xl">
                                Mines historical video captions & hashtags to suggest fresh search seed terms and target tags.
                              </p>
                            </div>

                            <button
                              type="button"
                              onClick={() => setShowAiKeyInput(!showAiKeyInput)}
                              className="px-2 py-1 rounded-lg bg-gray-800/80 hover:bg-gray-800 text-gray-400 hover:text-gray-200 border border-gray-700 text-[11px] flex items-center gap-1.5 transition cursor-pointer"
                              title="Configure OpenAI API Key & Model"
                            >
                              <Key className="w-3 h-3 text-purple-400" />
                              {aiOpenAiKey ? 'Key Configured' : 'Set API Key'}
                            </button>
                          </div>

                          {showAiKeyInput && (
                            <div className="p-3 rounded-lg bg-black/40 border border-gray-800 flex flex-col gap-2">
                              <div className="flex items-center justify-between text-xs text-gray-300 font-medium">
                                <span>OpenAI Configuration</span>
                                <span className="text-[10px] text-gray-500">Stored in browser localStorage</span>
                              </div>
                              <div className="flex gap-2">
                                <input
                                  type="password"
                                  placeholder="sk-proj-..."
                                  value={aiOpenAiKey}
                                  onChange={(e) => {
                                    setAiOpenAiKey(e.target.value);
                                    localStorage.setItem('click_it_openai_key', e.target.value.trim());
                                  }}
                                  className="flex-1 bg-gray-900 border border-gray-700 text-gray-200 text-xs rounded-lg px-3 py-1.5 outline-none focus:border-purple-500"
                                />
                                <select
                                  value={aiModel}
                                  onChange={(e) => setAiModel(e.target.value)}
                                  className="bg-gray-900 border border-gray-700 text-gray-200 text-xs rounded-lg px-2.5 py-1.5 outline-none focus:border-purple-500 cursor-pointer"
                                >
                                  <option value="gpt-4o-mini">gpt-4o-mini (Fast & Cheap)</option>
                                  <option value="gpt-4o">gpt-4o (Max Reasoning)</option>
                                </select>
                              </div>
                            </div>
                          )}

                          <div className="flex flex-wrap items-center justify-between gap-2.5 pt-1 border-t border-purple-500/10">
                            <div className="flex items-center gap-2">
                              <span className="text-[11px] text-gray-400 font-medium">Session History Scope:</span>
                              <select
                                value={aiScope}
                                onChange={(e: any) => setAiScope(e.target.value)}
                                className="bg-gray-900 border border-gray-700 text-gray-200 text-xs rounded-lg px-2.5 py-1.5 outline-none focus:border-purple-500 cursor-pointer"
                              >
                                <option value="last_1">Last Session Only</option>
                                <option value="last_5">Last 5 Sessions (Recommended)</option>
                                <option value="last_10">Last 10 Sessions</option>
                                <option value="all">All Sessions (Full History)</option>
                              </select>
                            </div>

                            <div className="flex items-center gap-2">
                              <button
                                type="button"
                                onClick={handleCopyLlmPrompt}
                                disabled={isExportingPrompt}
                                className="px-3 py-1.5 bg-gray-800 hover:bg-gray-700 text-gray-200 border border-gray-700 rounded-lg text-xs font-medium transition flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                                title="Copy formatted prompt to clipboard for ChatGPT or Claude web"
                              >
                                {copiedPrompt ? (
                                  <>
                                    <Check className="w-3.5 h-3.5 text-emerald-400" />
                                    <span className="text-emerald-400">Prompt Copied!</span>
                                  </>
                                ) : (
                                  <>
                                    <Copy className="w-3.5 h-3.5 text-gray-400" />
                                    <span>Copy LLM Prompt</span>
                                  </>
                                )}
                              </button>

                              <button
                                type="button"
                                onClick={handleDownloadLlmPromptJson}
                                disabled={isExportingPrompt}
                                className="px-2.5 py-1.5 bg-gray-800 hover:bg-gray-700 text-gray-300 border border-gray-700 rounded-lg text-xs transition flex items-center gap-1 cursor-pointer disabled:opacity-50"
                                title="Download curated OCR captions dataset as JSON"
                              >
                                <Download className="w-3.5 h-3.5" />
                              </button>

                              <button
                                type="button"
                                onClick={handleGenerateWithAi}
                                disabled={isGeneratingAi}
                                className="px-3.5 py-1.5 bg-gradient-to-r from-purple-600 to-pink-600 hover:from-purple-500 hover:to-pink-500 text-white rounded-lg text-xs font-semibold transition flex items-center gap-1.5 shadow-md shadow-purple-500/20 cursor-pointer disabled:opacity-50"
                              >
                                {isGeneratingAi ? (
                                  <>
                                    <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                                    Analyzing with AI...
                                  </>
                                ) : (
                                  <>
                                    <Sparkles className="w-3.5 h-3.5 text-purple-200" />
                                    Generate Tags with AI
                                  </>
                                )}
                              </button>
                            </div>
                          </div>

                          {aiError && (
                            <div className="p-2.5 rounded-lg bg-rose-950/40 border border-rose-500/40 text-rose-300 text-xs flex items-center justify-between">
                              <span>{aiError}</span>
                              <button onClick={() => setAiError(null)} className="text-rose-400 hover:text-white px-1">✕</button>
                            </div>
                          )}
                        </div>
                      </div>
                    )}
                  </div>

                  <button
                    onClick={() => handleSaveConfig()}
                    disabled={isSavingConfig}
                    className="w-full py-2.5 bg-gradient-to-r from-pink-600 to-rose-600 text-white rounded-xl text-xs font-semibold hover:opacity-90 transition disabled:opacity-50 flex items-center justify-center gap-2"
                  >
                    {saveStatus === 'saving' ? (
                      <>
                        <RefreshCw className="w-3.5 h-3.5 animate-spin" /> Saving to disk...
                      </>
                    ) : saveStatus === 'saved' ? (
                      <>
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-300" /> Saved!
                      </>
                    ) : (
                      'Apply & Save Seeding Settings'
                    )}
                  </button>
                  <p className="text-[11px] text-gray-500 text-center">
                    Settings save {selectedAccount ? `to @${selectedAccount.handle} overrides` : 'to config/default_config.yaml'}.
                  </p>
                </div>
              )}

              {/* Behavior & Probabilities Tab */}
              {activeTab === 'behavior' && config && (
                <div className="space-y-5 text-xs">
                  {/* Header info */}
                  <div className="p-3 rounded-xl bg-gray-900/80 border border-gray-800 flex items-center justify-between">
                    <div>
                      <span className="text-xs text-gray-200 font-semibold flex items-center gap-1.5">
                        <Shuffle className="w-3.5 h-3.5 text-pink-400" /> Human Attention & Action Randomization
                      </span>
                      <p className="text-[11px] text-gray-400 mt-0.5">
                        All values are configured as random ranges [Min, Max] sampled continuously to evade bot pattern detection.
                      </p>
                    </div>
                  </div>

                  {/* 1. Dwell Times */}
                  <div>
                    <h4 className="text-xs font-bold text-gray-300 uppercase tracking-wider mb-2.5 flex items-center gap-1.5">
                      <Clock className="w-3.5 h-3.5 text-pink-400" /> Dwell Times & Attention Curve
                    </h4>
                    <div className="space-y-3">
                      <RangeField
                        label="FYP Normal Video Dwell Range"
                        sublabel="Natural log-normal curve bounding video attention span"
                        minVal={config.dwell_time?.min_seconds ?? 3.5}
                        maxVal={config.dwell_time?.max_seconds ?? 35.0}
                        step={0.5}
                        minLimit={1}
                        maxLimit={60}
                        unit="s"
                        badgeColor="pink"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            dwell_time: {
                              ...config.dwell_time,
                              min_seconds: min,
                              max_seconds: max,
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <div className="p-3 bg-gray-900/60 border border-gray-800 rounded-xl flex items-center justify-between">
                        <div>
                          <span className="text-xs font-semibold text-gray-200">Log-Normal Mean Dwell</span>
                          <p className="text-[11px] text-gray-400 mt-0.5">Peak distribution center within the min-max bounds</p>
                        </div>
                        <div className="flex items-center gap-3">
                          <input
                            type="range"
                            min={config.dwell_time?.min_seconds ?? 4}
                            max={config.dwell_time?.max_seconds ?? 30}
                            step={0.5}
                            value={config.dwell_time?.mean_seconds ?? 11.0}
                            onChange={(e) => {
                              setConfig({
                                ...config,
                                dwell_time: { ...config.dwell_time, mean_seconds: Number(e.target.value) },
                              });
                            }}
                            className="accent-pink-500 w-28 cursor-pointer"
                          />
                          <span className="text-xs font-mono font-medium text-pink-300 w-12 text-right">
                            {config.dwell_time?.mean_seconds ?? 11.0}s
                          </span>
                        </div>
                      </div>

                      <RangeField
                        label="Niche Match Dwell Multiplier"
                        sublabel="Multiplier range applied when target tags are detected on screen"
                        minVal={config.dwell_time?.niche_match_multiplier_min ?? 1.8}
                        maxVal={config.dwell_time?.niche_match_multiplier_max ?? 2.8}
                        step={0.1}
                        minLimit={1.0}
                        maxLimit={4.0}
                        unit="x"
                        badgeColor="purple"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            dwell_time: {
                              ...config.dwell_time,
                              niche_match_multiplier_min: min,
                              niche_match_multiplier_max: max,
                              niche_match_multiplier: Number(((min + max) / 2).toFixed(2)),
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Ad & Sponsored Fast-Skip Dwell"
                        sublabel="Time before swiftly skipping detected commercial posts"
                        minVal={config.dwell_time?.ad_skip_min_seconds ?? 0.8}
                        maxVal={config.dwell_time?.ad_skip_max_seconds ?? 1.8}
                        step={0.1}
                        minLimit={0.3}
                        maxLimit={4.0}
                        unit="s"
                        badgeColor="emerald"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            dwell_time: {
                              ...config.dwell_time,
                              ad_skip_min_seconds: min,
                              ad_skip_max_seconds: max,
                              ad_skip_seconds: Number(((min + max) / 2).toFixed(2)),
                            },
                          };
                          setConfig(updated);
                        }}
                      />
                    </div>
                  </div>

                  {/* 2. Interaction Probabilities */}
                  <div className="border-t border-gray-800 pt-4">
                    <h4 className="text-xs font-bold text-gray-300 uppercase tracking-wider mb-2.5 flex items-center gap-1.5">
                      <Heart className="w-3.5 h-3.5 text-rose-400" /> Like & Favorite Rates
                    </h4>
                    <div className="space-y-3">
                      <RangeField
                        label="Base Like Probability"
                        sublabel="Organic like rate for standard non-niche FYP videos"
                        minVal={config.probabilities?.like_base_min ?? 0.05}
                        maxVal={config.probabilities?.like_base_max ?? 0.15}
                        step={0.01}
                        minLimit={0}
                        maxLimit={0.5}
                        isPercent={true}
                        badgeColor="pink"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            probabilities: {
                              ...config.probabilities,
                              like_base_min: min,
                              like_base_max: max,
                              like_base: Number(((min + max) / 2).toFixed(2)),
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Niche Like Probability"
                        sublabel="High organic like rate when niche tags or topics match"
                        minVal={config.probabilities?.like_niche_min ?? 0.35}
                        maxVal={config.probabilities?.like_niche_max ?? 0.55}
                        step={0.01}
                        minLimit={0.1}
                        maxLimit={0.9}
                        isPercent={true}
                        badgeColor="pink"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            probabilities: {
                              ...config.probabilities,
                              like_niche_min: min,
                              like_niche_max: max,
                              like_niche: Number(((min + max) / 2).toFixed(2)),
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Double-Tap vs Heart Icon Ratio"
                        sublabel="Percentage of likes executed via screen double-tap vs side heart icon"
                        minVal={config.probabilities?.double_tap_ratio_min ?? 0.70}
                        maxVal={config.probabilities?.double_tap_ratio_max ?? 0.85}
                        step={0.01}
                        minLimit={0.2}
                        maxLimit={1.0}
                        isPercent={true}
                        badgeColor="pink"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            probabilities: {
                              ...config.probabilities,
                              double_tap_ratio_min: min,
                              double_tap_ratio_max: max,
                              double_tap_ratio: Number(((min + max) / 2).toFixed(2)),
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Base Favorite / Bookmark Chance"
                        sublabel="Occasional bookmarking of non-niche viral content"
                        minVal={config.probabilities?.favorite_base_min ?? 0.01}
                        maxVal={config.probabilities?.favorite_base_max ?? 0.04}
                        step={0.005}
                        minLimit={0}
                        maxLimit={0.2}
                        isPercent={true}
                        badgeColor="amber"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            probabilities: {
                              ...config.probabilities,
                              favorite_base_min: min,
                              favorite_base_max: max,
                              favorite_base: Number(((min + max) / 2).toFixed(3)),
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Niche Favorite / Bookmark Chance"
                        sublabel="Intentional bookmarking rate for matched niche videos"
                        minVal={config.probabilities?.favorite_niche_min ?? 0.12}
                        maxVal={config.probabilities?.favorite_niche_max ?? 0.22}
                        step={0.01}
                        minLimit={0.02}
                        maxLimit={0.6}
                        isPercent={true}
                        badgeColor="amber"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            probabilities: {
                              ...config.probabilities,
                              favorite_niche_min: min,
                              favorite_niche_max: max,
                              favorite_niche: Number(((min + max) / 2).toFixed(2)),
                            },
                          };
                          setConfig(updated);
                        }}
                      />
                    </div>
                  </div>

                  {/* 3. Comments Drawer & Inspection */}
                  <div className="border-t border-gray-800 pt-4">
                    <h4 className="text-xs font-bold text-gray-300 uppercase tracking-wider mb-2.5 flex items-center gap-1.5">
                      <MessageCircle className="w-3.5 h-3.5 text-purple-400" /> Comment Drawer Inspection
                    </h4>
                    <div className="space-y-3">
                      <RangeField
                        label="Base Comment Drawer Open Chance"
                        sublabel="Rate of opening comment sheet on random videos"
                        minVal={config.probabilities?.comment_drawer_base_min ?? 0.01}
                        maxVal={config.probabilities?.comment_drawer_base_max ?? 0.03}
                        step={0.005}
                        minLimit={0}
                        maxLimit={0.15}
                        isPercent={true}
                        badgeColor="purple"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            probabilities: {
                              ...config.probabilities,
                              comment_drawer_base_min: min,
                              comment_drawer_base_max: max,
                              comment_drawer_view_base: Number(((min + max) / 2).toFixed(3)),
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Niche Comment Drawer Open Chance"
                        sublabel="Rate of opening comment sheet on matched niche videos"
                        minVal={config.probabilities?.comment_drawer_niche_min ?? 0.06}
                        maxVal={config.probabilities?.comment_drawer_niche_max ?? 0.15}
                        step={0.01}
                        minLimit={0.02}
                        maxLimit={0.4}
                        isPercent={true}
                        badgeColor="purple"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            probabilities: {
                              ...config.probabilities,
                              comment_drawer_niche_min: min,
                              comment_drawer_niche_max: max,
                              comment_drawer_view_niche: Number(((min + max) / 2).toFixed(2)),
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Comments Read Duration Range"
                        sublabel="Time spent reading comments before closing the drawer"
                        minVal={config.probabilities?.comment_read_min_seconds ?? 3.0}
                        maxVal={config.probabilities?.comment_read_max_seconds ?? 6.5}
                        step={0.5}
                        minLimit={1.0}
                        maxLimit={15.0}
                        unit="s"
                        badgeColor="purple"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            probabilities: {
                              ...config.probabilities,
                              comment_read_min_seconds: min,
                              comment_read_max_seconds: max,
                            },
                          };
                          setConfig(updated);
                        }}
                      />
                    </div>
                  </div>

                  {/* 4. Creator Profile Subscriptions (Auto-Follow) */}
                  <div className="border-t border-gray-800 pt-4">
                    <div className="flex items-center justify-between mb-2.5">
                      <h4 className="text-xs font-bold text-gray-300 uppercase tracking-wider flex items-center gap-1.5">
                        <UserPlus className="w-3.5 h-3.5 text-emerald-400" /> Creator Profile Subscriptions (Auto-Follow)
                      </h4>
                      <label className="flex items-center gap-2 cursor-pointer">
                        <span className="text-[11px] text-gray-400">Enabled</span>
                        <input
                          type="checkbox"
                          checked={config.follow?.enabled ?? true}
                          onChange={(e) => {
                            const updated = {
                              ...config,
                              follow: {
                                ...config.follow,
                                enabled: e.target.checked,
                              },
                            };
                            setConfig(updated);
                          }}
                          className="rounded border-gray-700 bg-gray-900 text-emerald-500 focus:ring-emerald-500/30"
                        />
                      </label>
                    </div>

                    <div className="space-y-3">
                      <div className="p-3 bg-gray-900/60 border border-gray-800 rounded-xl flex items-center justify-between">
                        <div>
                          <span className="text-xs font-semibold text-gray-200">Min Matched Tags Condition</span>
                          <p className="text-[11px] text-gray-400 mt-0.5">
                            Minimum niche tags required on video to consider following creator
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <input
                            type="number"
                            min={1}
                            max={10}
                            value={config.follow?.min_matched_tags ?? 2}
                            onChange={(e) => {
                              const val = Math.max(1, parseInt(e.target.value) || 2);
                              const updated = {
                                ...config,
                                follow: {
                                  ...config.follow,
                                  min_matched_tags: val,
                                },
                              };
                              setConfig(updated);
                            }}
                            className="w-16 px-2.5 py-1 text-center bg-gray-950 border border-gray-800 rounded-lg text-emerald-400 font-mono text-xs"
                          />
                          <span className="text-xs text-gray-400">tags</span>
                        </div>
                      </div>

                      <RangeField
                        label="Subscriptions per Session Range"
                        sublabel="Target follow quota randomly sampled at the start of each session"
                        minVal={config.follow?.follows_per_session_min ?? 1}
                        maxVal={config.follow?.follows_per_session_max ?? 3}
                        step={1}
                        minLimit={0}
                        maxLimit={15}
                        unit=" follows"
                        badgeColor="emerald"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            follow: {
                              ...config.follow,
                              follows_per_session_min: min,
                              follows_per_session_max: max,
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Organic Follow Probability"
                        sublabel="Probability to initiate follow sequence when matched tags threshold is met"
                        minVal={config.follow?.follow_probability_min ?? 0.50}
                        maxVal={config.follow?.follow_probability_max ?? 0.70}
                        step={0.05}
                        minLimit={0.1}
                        maxLimit={1.0}
                        isPercent={true}
                        badgeColor="emerald"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            follow: {
                              ...config.follow,
                              follow_probability_min: min,
                              follow_probability_max: max,
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Creator Videos Watched Before Following"
                        sublabel="Number of videos watched on creator profile before tapping follow"
                        minVal={config.follow?.profile_videos_min ?? 1}
                        maxVal={config.follow?.profile_videos_max ?? 3}
                        step={1}
                        minLimit={1}
                        maxLimit={6}
                        unit=" videos"
                        badgeColor="emerald"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            follow: {
                              ...config.follow,
                              profile_videos_min: min,
                              profile_videos_max: max,
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Profile Video Dwell Duration"
                        sublabel="Attention span per video watched inside the creator profile"
                        minVal={config.follow?.profile_video_dwell_min_sec ?? 5.0}
                        maxVal={config.follow?.profile_video_dwell_max_sec ?? 10.0}
                        step={0.5}
                        minLimit={2.0}
                        maxLimit={25.0}
                        unit="s"
                        badgeColor="emerald"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            follow: {
                              ...config.follow,
                              profile_video_dwell_min_sec: min,
                              profile_video_dwell_max_sec: max,
                            },
                          };
                          setConfig(updated);
                        }}
                      />
                    </div>
                  </div>

                  {/* 5. Natural Pauses & Biometric Gestures */}
                  <div className="border-t border-gray-800 pt-4">
                    <h4 className="text-xs font-bold text-gray-300 uppercase tracking-wider mb-2.5 flex items-center gap-1.5">
                      <Zap className="w-3.5 h-3.5 text-cyan-400" /> Natural Pauses & Biometrics
                    </h4>
                    <div className="space-y-3">
                      <RangeField
                        label="Post-Action Pause Duration"
                        sublabel="Natural pause after liking, bookmarking, or closing drawer"
                        minVal={config.probabilities?.post_action_pause_min_sec ?? 0.6}
                        maxVal={config.probabilities?.post_action_pause_max_sec ?? 1.4}
                        step={0.1}
                        minLimit={0.2}
                        maxLimit={3.0}
                        unit="s"
                        badgeColor="cyan"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            probabilities: {
                              ...config.probabilities,
                              post_action_pause_min_sec: min,
                              post_action_pause_max_sec: max,
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Post-Swipe Stabilization Pause"
                        sublabel="Eye adjustment and video rendering pause immediately after swipe"
                        minVal={config.probabilities?.post_swipe_pause_min_sec ?? 0.8}
                        maxVal={config.probabilities?.post_swipe_pause_max_sec ?? 1.8}
                        step={0.1}
                        minLimit={0.3}
                        maxLimit={4.0}
                        unit="s"
                        badgeColor="cyan"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            probabilities: {
                              ...config.probabilities,
                              post_swipe_pause_min_sec: min,
                              post_swipe_pause_max_sec: max,
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Rewatch Swipe-Back Chance"
                        sublabel="Occasional downward swipe to rewatch previous video"
                        minVal={config.probabilities?.rewatch_swipe_back_min ?? 0.02}
                        maxVal={config.probabilities?.rewatch_swipe_back_max ?? 0.06}
                        step={0.005}
                        minLimit={0}
                        maxLimit={0.15}
                        isPercent={true}
                        badgeColor="cyan"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            probabilities: {
                              ...config.probabilities,
                              rewatch_swipe_back_min: min,
                              rewatch_swipe_back_max: max,
                              rewatch_swipe_back: Number(((min + max) / 2).toFixed(3)),
                            },
                          };
                          setConfig(updated);
                        }}
                      />

                      <RangeField
                        label="Micro-Flick Gesture Chance"
                        sublabel="Subtle biometric touch twitch mimicking hand grip adjustment"
                        minVal={config.probabilities?.micro_flick_min ?? 0.01}
                        maxVal={config.probabilities?.micro_flick_max ?? 0.05}
                        step={0.005}
                        minLimit={0}
                        maxLimit={0.15}
                        isPercent={true}
                        badgeColor="cyan"
                        onChange={(min, max) => {
                          const updated = {
                            ...config,
                            probabilities: {
                              ...config.probabilities,
                              micro_flick_min: min,
                              micro_flick_max: max,
                              micro_flick: Number(((min + max) / 2).toFixed(3)),
                            },
                          };
                          setConfig(updated);
                        }}
                      />
                    </div>
                  </div>

                  <button
                    onClick={() => handleSaveConfig()}
                    disabled={isSavingConfig}
                    className="w-full py-2.5 bg-gradient-to-r from-pink-600 to-rose-600 text-white rounded-xl text-xs font-semibold hover:opacity-90 transition mt-3 disabled:opacity-50 flex items-center justify-center gap-2 cursor-pointer shadow-lg shadow-pink-500/20"
                  >
                    {saveStatus === 'saving' ? (
                      <>
                        <RefreshCw className="w-3.5 h-3.5 animate-spin" /> Saving to disk...
                      </>
                    ) : saveStatus === 'saved' ? (
                      <>
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-300" /> Saved to default_config.yaml!
                      </>
                    ) : (
                      'Apply & Save Randomized Ranges'
                    )}
                  </button>
                  <p className="text-[11px] text-gray-500 text-center">
                    All randomized ranges will be stored in config/default_config.yaml and take effect immediately.
                  </p>
                </div>
              )}

              {/* Schedule Tab */}
              {activeTab === 'schedule' && (
                <div className="space-y-4 text-xs">
                  <div className="p-3 bg-gray-900 border border-gray-800 rounded-xl">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-gray-200">
                        Smart Per-Device Multi-Account Routine ({selectedDevice?.name || 'iPhone'})
                      </span>
                      <span className={`px-2 py-0.5 rounded-full font-medium text-[10px] ${
                        selectedDevice?.scheduler?.enabled
                          ? 'bg-emerald-500/20 text-emerald-400'
                          : 'bg-gray-800 text-gray-400'
                      }`}>
                        {selectedDevice?.scheduler?.enabled
                          ? `Active (${selectedDevice.scheduler.upcoming.length} Planned Slots)`
                          : 'Scheduler Disabled'}
                      </span>
                    </div>
                    <p className="text-gray-400 mt-1 leading-relaxed text-[11px]">
                      Sessions across accounts on the same iPhone are automatically spaced with 10–15 minute cooldown gaps so they never collide.
                    </p>
                  </div>

                  <div className="space-y-2">
                    {(selectedDevice?.scheduler?.upcoming || []).length > 0 ? (
                      selectedDevice!.scheduler!.upcoming.map((slot, idx) => (
                        <div
                          key={`${slot.account_id}-${slot.window}-${idx}`}
                          className="p-3 bg-gray-900/60 border border-gray-800 rounded-xl flex items-center justify-between gap-3"
                        >
                          <div className="flex items-center gap-3">
                            <span
                              className={`px-1.5 py-0.5 rounded text-[9px] font-bold border ${
                                slot.platform === 'instagram'
                                  ? 'bg-fuchsia-500/20 text-fuchsia-300 border-fuchsia-500/30'
                                  : 'bg-pink-500/15 text-pink-300 border-pink-500/30'
                              }`}
                            >
                              {slot.platform === 'instagram' ? 'IG' : 'TT'}
                            </span>
                            <span className="px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/25 font-mono text-[11px]">
                              @{slot.account_handle}
                            </span>
                            <div>
                              <span className="font-semibold text-gray-200 capitalize block">
                                {slot.window} Window
                              </span>
                              <span className="text-[11px] text-gray-500">
                                Starts {slot.start_time} • {slot.duration_minutes} mins
                              </span>
                            </div>
                          </div>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                              slot.executed
                                ? 'bg-emerald-500/15 text-emerald-300'
                                : 'bg-gray-800 text-gray-300'
                            }`}
                          >
                            {slot.executed ? 'Executed' : 'Scheduled'}
                          </span>
                        </div>
                      ))
                    ) : (
                      <p className="text-gray-500 text-center py-6">
                        No scheduled slots for enabled accounts on this device.
                      </p>
                    )}
                  </div>
                </div>
              )}

              {/* Analytics & Session History Tab */}
              {activeTab === 'analytics' && (
                <div className="space-y-6 text-xs">
                  {/* Top Header Card */}
                  <div className="p-4 rounded-2xl bg-gradient-to-r from-cyan-950/40 via-blue-950/30 to-gray-900 border border-cyan-500/30 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-lg shadow-cyan-500/5">
                    <div>
                      <h3 className="text-sm font-bold text-white flex items-center gap-2">
                        <BarChart3 className="w-4 h-4 text-cyan-400" /> Algorithm Analytics &amp; Session History
                      </h3>
                      <p className="text-[11px] text-gray-400 mt-1 max-w-xl leading-relaxed">
                        Persistent session records, itemized video interaction logs, and the 4-Factor Account Warming Health Score.
                      </p>
                      <div className="flex flex-wrap items-center gap-2 mt-2.5">
                        <div className="flex items-center gap-1.5">
                          {(['account', 'device', 'fleet'] as const).map((scope) => (
                            <button
                              key={scope}
                              onClick={() => setAnalyticsScope(scope)}
                              className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border transition ${
                                analyticsScope === scope
                                  ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/40'
                                  : 'bg-gray-900/70 text-gray-400 border-gray-800 hover:text-gray-200'
                              }`}
                            >
                              {scope === 'account'
                                ? 'Current Account'
                                : scope === 'device'
                                ? 'Current Device'
                                : 'All Fleet'}
                            </button>
                          ))}
                        </div>
                        <div className="h-4 w-px bg-gray-800" />
                        <div className="flex items-center gap-1">
                          {(['all', 'tiktok', 'instagram'] as const).map((pf) => (
                            <button
                              key={pf}
                              onClick={() => setAnalyticsPlatform(pf)}
                              className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border transition ${
                                analyticsPlatform === pf
                                  ? pf === 'instagram'
                                    ? 'bg-fuchsia-500/20 text-fuchsia-300 border-fuchsia-500/40'
                                    : 'bg-pink-500/20 text-pink-300 border-pink-500/40'
                                  : 'bg-gray-900/70 text-gray-400 border-gray-800 hover:text-gray-200'
                              }`}
                            >
                              {pf === 'all' ? 'All Platforms' : pf === 'instagram' ? 'Instagram' : 'TikTok'}
                            </button>
                          ))}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 flex-wrap">
                      <button
                        onClick={fetchAnalyticsData}
                        disabled={isLoadingAnalytics}
                        className="px-2.5 py-1.5 rounded-xl bg-gray-900 hover:bg-gray-800 text-gray-300 border border-gray-700 text-xs font-medium transition flex items-center gap-1.5"
                      >
                        <RefreshCw className={`w-3.5 h-3.5 ${isLoadingAnalytics ? 'animate-spin text-cyan-400' : ''}`} /> Refresh
                      </button>

                      <button
                        onClick={() => {
                          const qs = getScopeQuery();
                          window.open(`/api/sessions/export/download?format=csv${qs ? `&${qs}` : ''}`, '_blank');
                        }}
                        className="px-2.5 py-1.5 rounded-xl bg-cyan-950/40 hover:bg-cyan-900/50 text-cyan-300 border border-cyan-500/40 text-xs font-medium transition flex items-center gap-1.5"
                      >
                        <Download className="w-3.5 h-3.5" /> Export CSV
                      </button>

                      <button
                        onClick={() => {
                          const qs = getScopeQuery();
                          window.open(`/api/sessions/export/download?format=json${qs ? `&${qs}` : ''}`, '_blank');
                        }}
                        className="px-2.5 py-1.5 rounded-xl bg-gray-900 hover:bg-gray-800 text-gray-300 border border-gray-700 text-xs font-medium transition flex items-center gap-1.5"
                      >
                        <FileText className="w-3.5 h-3.5 text-purple-400" /> Export JSON
                      </button>

                      {sessionsList.length > 0 && (
                        <button
                          onClick={handleClearAllSessions}
                          className="px-2.5 py-1.5 rounded-xl bg-rose-950/30 hover:bg-rose-900/40 text-rose-300 border border-rose-500/30 text-xs font-medium transition flex items-center gap-1.5"
                        >
                          <Trash2 className="w-3.5 h-3.5" /> Clear History
                        </button>
                      )}
                    </div>
                  </div>

                  {/* 4-Factor Account Warming Health Score Hero Banner */}
                  {analyticsSummary && (
                    <div className="p-5 rounded-2xl bg-[#151722] border border-gray-800/90 flex flex-col md:flex-row gap-6 items-stretch">
                      {/* Left: Overall Health Score Gauge */}
                      <div className="md:w-1/3 flex flex-col justify-center items-center text-center p-4 rounded-xl bg-black/40 border border-gray-800/70">
                        <span className="text-[11px] text-gray-400 font-semibold uppercase tracking-wider">
                          Account Warming Health Score
                        </span>

                        <div className="my-3 relative flex items-center justify-center">
                          <div
                            className={`w-28 h-28 rounded-full border-4 flex flex-col items-center justify-center shadow-lg transition ${
                              analyticsSummary.warming_health_score.score >= 80
                                ? 'border-emerald-500 text-emerald-400 bg-emerald-500/10 shadow-emerald-500/20'
                                : analyticsSummary.warming_health_score.score >= 65
                                ? 'border-cyan-500 text-cyan-400 bg-cyan-500/10 shadow-cyan-500/20'
                                : analyticsSummary.warming_health_score.score >= 50
                                ? 'border-amber-500 text-amber-400 bg-amber-500/10 shadow-amber-500/20'
                                : 'border-rose-500 text-rose-400 bg-rose-500/10 shadow-rose-500/20'
                            }`}
                          >
                            <span className="text-3xl font-extrabold tracking-tight">
                              {analyticsSummary.warming_health_score.score}
                            </span>
                            <span className="text-[10px] text-gray-400 font-medium">/ 100</span>
                          </div>
                        </div>

                        <span
                          className={`px-3 py-1 rounded-full text-xs font-bold border ${
                            analyticsSummary.warming_health_score.score >= 80
                              ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                              : analyticsSummary.warming_health_score.score >= 65
                              ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/40'
                              : analyticsSummary.warming_health_score.score >= 50
                              ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                              : 'bg-rose-500/20 text-rose-300 border-rose-500/40'
                          }`}
                        >
                          {analyticsSummary.warming_health_score.rating}
                        </span>

                        <p className="text-[10px] text-gray-500 mt-2.5 max-w-[200px] leading-tight">
                          Weighted composite index assessing Search seeding conditioning, engagement balance & human dwell depth.
                        </p>
                      </div>

                      {/* Right: 4-Factor Breakdown */}
                      <div className="md:w-2/3 grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                        {/* Factor 1: Search Seeding & Conditioning (or Legacy Niche Alignment) */}
                        <div className="p-3.5 rounded-xl bg-gray-900/50 border border-gray-800 flex flex-col justify-between">
                          <div>
                            <div className="flex items-center justify-between mb-1.5">
                              <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
                                {analyticsSummary.warming_health_score.factors.niche_alignment.mode === 'legacy_ocr' ? (
                                  <>
                                    <Tag className="w-3.5 h-3.5 text-cyan-400" /> Niche Alignment
                                  </>
                                ) : (
                                  <>
                                    <Search className="w-3.5 h-3.5 text-cyan-400" /> Search Seeding & Conditioning
                                  </>
                                )}
                              </span>
                              <span className="text-[10px] text-cyan-400 font-mono font-bold">
                                40% Weight • {analyticsSummary.warming_health_score.factors.niche_alignment.score} pts
                              </span>
                            </div>
                            <div className="w-full h-1.5 bg-gray-800 rounded-full overflow-hidden my-2">
                              <div
                                className="h-full bg-gradient-to-r from-cyan-500 to-blue-500 rounded-full"
                                style={{ width: `${Math.min(100, analyticsSummary.warming_health_score.factors.niche_alignment.score)}%` }}
                              />
                            </div>
                          </div>
                          <span className="text-[11px] text-gray-400 leading-tight">
                            {analyticsSummary.warming_health_score.factors.niche_alignment.details}
                          </span>
                        </div>

                        {/* Factor 2: Engagement Balance */}
                        <div className="p-3.5 rounded-xl bg-gray-900/50 border border-gray-800 flex flex-col justify-between">
                          <div>
                            <div className="flex items-center justify-between mb-1.5">
                              <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
                                <Heart className="w-3.5 h-3.5 text-pink-400" /> Engagement Balance
                              </span>
                              <span className="text-[10px] text-pink-400 font-mono font-bold">
                                25% Weight • {analyticsSummary.warming_health_score.factors.engagement_balance.score} pts
                              </span>
                            </div>
                            <div className="w-full h-1.5 bg-gray-800 rounded-full overflow-hidden my-2">
                              <div
                                className="h-full bg-gradient-to-r from-pink-500 to-rose-500 rounded-full"
                                style={{ width: `${Math.min(100, analyticsSummary.warming_health_score.factors.engagement_balance.score)}%` }}
                              />
                            </div>
                          </div>
                          <span className="text-[11px] text-gray-400 leading-tight">
                            {analyticsSummary.warming_health_score.factors.engagement_balance.details}
                          </span>
                        </div>

                        {/* Factor 3: Dwell Depth */}
                        <div className="p-3.5 rounded-xl bg-gray-900/50 border border-gray-800 flex flex-col justify-between">
                          <div>
                            <div className="flex items-center justify-between mb-1.5">
                              <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
                                <Clock className="w-3.5 h-3.5 text-purple-400" /> Dwell Depth
                              </span>
                              <span className="text-[10px] text-purple-400 font-mono font-bold">
                                20% Weight • {analyticsSummary.warming_health_score.factors.dwell_differentiation.score} pts
                              </span>
                            </div>
                            <div className="w-full h-1.5 bg-gray-800 rounded-full overflow-hidden my-2">
                              <div
                                className="h-full bg-gradient-to-r from-purple-500 to-indigo-500 rounded-full"
                                style={{ width: `${Math.min(100, analyticsSummary.warming_health_score.factors.dwell_differentiation.score)}%` }}
                              />
                            </div>
                          </div>
                          <span className="text-[11px] text-gray-400 leading-tight">
                            {analyticsSummary.warming_health_score.factors.dwell_differentiation.details}
                          </span>
                        </div>

                        {/* Factor 4: Session Stability */}
                        <div className="p-3.5 rounded-xl bg-gray-900/50 border border-gray-800 flex flex-col justify-between">
                          <div>
                            <div className="flex items-center justify-between mb-1.5">
                              <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
                                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> Stability & Safety
                              </span>
                              <span className="text-[10px] text-emerald-400 font-mono font-bold">
                                15% Weight • {analyticsSummary.warming_health_score.factors.session_stability.score} pts
                              </span>
                            </div>
                            <div className="w-full h-1.5 bg-gray-800 rounded-full overflow-hidden my-2">
                              <div
                                className="h-full bg-gradient-to-r from-emerald-500 to-teal-500 rounded-full"
                                style={{ width: `${Math.min(100, analyticsSummary.warming_health_score.factors.session_stability.score)}%` }}
                              />
                            </div>
                          </div>
                          <span className="text-[11px] text-gray-400 leading-tight">
                            {analyticsSummary.warming_health_score.factors.session_stability.details}
                          </span>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Lifetime KPI Metrics Grid */}
                  {analyticsSummary && (
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                      <div className="p-3.5 rounded-xl bg-gray-900/40 border border-gray-800 flex flex-col">
                        <span className="text-[11px] text-gray-400 font-medium">Lifetime Watch Time</span>
                        <span className="text-xl font-bold text-white mt-1">
                          {formatDuration(analyticsSummary.lifetime.total_duration_seconds)}
                        </span>
                        <span className="text-[10px] text-gray-500 mt-1">
                          {analyticsSummary.lifetime.total_sessions} completed sessions
                        </span>
                      </div>

                      {(analyticsSummary.lifetime.total_search_videos ?? 0) > 0 ? (
                        <div className="p-3.5 rounded-xl bg-gray-900/40 border border-gray-800 flex flex-col">
                          <span className="text-[11px] text-gray-400 font-medium">Search-Seeded Ratio</span>
                          <span className="text-xl font-bold text-cyan-400 mt-1">
                            {analyticsSummary.lifetime.search_ratio_percent ?? 0}%
                          </span>
                          <span className="text-[10px] text-gray-500 mt-1">
                            {analyticsSummary.lifetime.total_search_videos} Search • {analyticsSummary.lifetime.total_fyp_videos ?? 0} FYP
                          </span>
                        </div>
                      ) : (
                        <div className="p-3.5 rounded-xl bg-gray-900/40 border border-gray-800 flex flex-col">
                          <span className="text-[11px] text-gray-400 font-medium">Niche Match Rate</span>
                          <span className="text-xl font-bold text-cyan-400 mt-1">
                            {analyticsSummary.lifetime.niche_match_rate_percent}%
                          </span>
                          <span className="text-[10px] text-gray-500 mt-1">
                            {analyticsSummary.lifetime.total_niche_matched} / {analyticsSummary.lifetime.total_videos_watched} videos
                          </span>
                        </div>
                      )}

                      <div className="p-3.5 rounded-xl bg-gray-900/40 border border-gray-800 flex flex-col">
                        <span className="text-[11px] text-gray-400 font-medium">Engagements Total</span>
                        <span className="text-xl font-bold text-pink-400 mt-1">
                          {analyticsSummary.lifetime.total_likes + analyticsSummary.lifetime.total_favorites + analyticsSummary.lifetime.total_follows}
                        </span>
                        <span className="text-[10px] text-gray-500 mt-1">
                          {analyticsSummary.lifetime.total_likes} ❤️ • {analyticsSummary.lifetime.total_favorites} ⭐ • {analyticsSummary.lifetime.total_follows} 👤
                        </span>
                      </div>

                      {(analyticsSummary.lifetime.avg_search_dwell_seconds ?? 0) > 0 ? (
                        <div className="p-3.5 rounded-xl bg-gray-900/40 border border-gray-800 flex flex-col">
                          <span className="text-[11px] text-gray-400 font-medium">Avg Search Dwell</span>
                          <span className="text-xl font-bold text-purple-400 mt-1">
                            {analyticsSummary.lifetime.avg_search_dwell_seconds}s
                          </span>
                          <span className="text-[10px] text-gray-500 mt-1">
                            vs {analyticsSummary.lifetime.avg_fyp_dwell_seconds ?? 0}s FYP
                          </span>
                        </div>
                      ) : (
                        <div className="p-3.5 rounded-xl bg-gray-900/40 border border-gray-800 flex flex-col">
                          <span className="text-[11px] text-gray-400 font-medium">Average Dwell Time</span>
                          <span className="text-xl font-bold text-purple-400 mt-1">
                            {analyticsSummary.lifetime.avg_niche_dwell_seconds}s
                          </span>
                          <span className="text-[10px] text-gray-500 mt-1">
                            vs {analyticsSummary.lifetime.avg_generic_dwell_seconds}s generic FYP
                          </span>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Trends & Seed Term Coverage Grid */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {/* Recent Sessions Progression */}
                    <div className="p-4 rounded-xl bg-gray-900/40 border border-gray-800 flex flex-col">
                      <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5 mb-3">
                        <TrendingUp className="w-3.5 h-3.5 text-cyan-400" /> Search Seeding & Session Share Progression
                      </span>

                      {analyticsTrends && analyticsTrends.session_progression.length > 0 ? (
                        <div className="space-y-2.5">
                          {analyticsTrends.session_progression.slice(-6).map((s, idx) => {
                            const hasSearch = (s.search_videos_watched ?? 0) > 0;
                            const pct = hasSearch && s.videos_watched > 0
                              ? Math.round(((s.search_videos_watched ?? 0) / s.videos_watched) * 100)
                              : Math.round((s.niche_match_rate || 0) * 100);
                            return (
                              <div key={idx} className="flex items-center gap-3">
                                <span className="text-[10px] text-gray-400 font-mono w-24 truncate">
                                  {s.session_id.replace('sess_', '')}
                                </span>
                                <div className="flex-1 h-3 bg-gray-800 rounded-full overflow-hidden flex">
                                  <div
                                    className="h-full bg-gradient-to-r from-cyan-500 to-blue-500 rounded-full"
                                    style={{ width: `${Math.min(100, pct)}%` }}
                                  />
                                </div>
                                <span className="text-[11px] font-mono text-cyan-300 w-16 text-right">
                                  {pct}% {hasSearch ? 'Srch' : ''}
                                </span>
                              </div>
                            );
                          })}
                        </div>
                      ) : (
                        <p className="text-[11px] text-gray-500 py-3 text-center">
                          Progression curve will appear after your first sessions.
                        </p>
                      )}
                    </div>

                    {/* Top Search Seed Terms & Discovered Keywords */}
                    <div className="p-4 rounded-xl bg-gray-900/40 border border-gray-800 flex flex-col gap-3">
                      <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
                        <Search className="w-3.5 h-3.5 text-cyan-400" /> Top Search Seed Terms
                      </span>

                      {(analyticsTrends?.top_seed_terms?.length || analyticsSummary?.top_seed_terms?.length) ? (
                        <div className="flex flex-wrap gap-2">
                          {(analyticsTrends?.top_seed_terms || analyticsSummary?.top_seed_terms || []).map((st, idx) => (
                            <span
                              key={idx}
                              className="px-2.5 py-1 rounded-lg bg-cyan-500/10 border border-cyan-500/25 text-cyan-200 text-[11px] font-medium flex items-center gap-1.5"
                              title={`${st.likes_count} likes • ${st.favorites_count} saves`}
                            >
                              <span>🔍 {st.seed_term}</span>
                              <span className="px-1.5 py-0.2 bg-cyan-500/20 rounded text-[9px] font-mono text-cyan-100">
                                {st.videos_watched}v · {st.avg_dwell_seconds}s
                              </span>
                            </span>
                          ))}
                        </div>
                      ) : analyticsTrends && analyticsTrends.top_keywords.length > 0 ? (
                        <div className="flex flex-wrap gap-2">
                          {analyticsTrends.top_keywords.map((kw, idx) => (
                            <span
                              key={idx}
                              className="px-2.5 py-1 rounded-lg bg-pink-500/10 border border-pink-500/20 text-pink-300 text-[11px] font-medium flex items-center gap-1.5"
                            >
                              <span>#{kw.keyword}</span>
                              <span className="px-1.5 py-0.2 bg-pink-500/20 rounded-md text-[9px] font-mono text-pink-200">
                                {kw.count}
                              </span>
                            </span>
                          ))}
                        </div>
                      ) : (
                        <p className="text-[11px] text-gray-500 py-3 text-center">
                          Search seed term stats will populate after your first Search-First sessions.
                        </p>
                      )}
                    </div>
                  </div>

                  {/* Detailed Sessions History & Video Inspector */}
                  <div className="p-4 rounded-xl bg-gray-900/40 border border-gray-800 flex flex-col">
                    <div className="flex items-center justify-between mb-3">
                      <span className="text-xs font-semibold text-gray-200 flex items-center gap-1.5">
                        <History className="w-3.5 h-3.5 text-cyan-400" /> Session History & Video Inspector
                      </span>
                      <span className="text-[11px] text-gray-400">
                        {sessionsList.length} recorded {sessionsList.length === 1 ? 'session' : 'sessions'}
                      </span>
                    </div>

                    {sessionsList.length === 0 ? (
                      <div className="text-center py-8 text-gray-500">
                        <p className="text-xs">No saved sessions yet.</p>
                        <p className="text-[11px] text-gray-600 mt-1">
                          Start a session from the Activity tab to automatically log videos and interactions.
                        </p>
                      </div>
                    ) : (
                      <div className="space-y-2.5">
                        {sessionsList.map((sess) => {
                          const isExpanded = expandedSessionId === sess.session_id;
                          const detail = sessionDetails[sess.session_id];

                          return (
                            <div
                              key={sess.session_id}
                              className="rounded-xl border border-gray-800 bg-[#101118] overflow-hidden transition"
                            >
                              {/* Session Header Row */}
                              <div
                                onClick={() => handleToggleExpandSession(sess.session_id)}
                                className="p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 cursor-pointer hover:bg-gray-900/60 transition select-none"
                              >
                                <div className="flex items-center gap-3">
                                  {isExpanded ? (
                                    <ChevronUp className="w-4 h-4 text-cyan-400 flex-shrink-0" />
                                  ) : (
                                    <ChevronDown className="w-4 h-4 text-gray-500 flex-shrink-0" />
                                  )}
                                  <div>
                                    <div className="flex items-center gap-2">
                                      <span
                                        className={`px-1.5 py-0.5 rounded text-[9px] font-bold border ${
                                          sess.platform === 'instagram'
                                            ? 'bg-fuchsia-500/20 text-fuchsia-300 border-fuchsia-500/30'
                                            : 'bg-pink-500/15 text-pink-300 border-pink-500/30'
                                        }`}
                                      >
                                        {sess.platform === 'instagram' ? 'IG' : 'TT'}
                                      </span>
                                      <span className="font-mono font-bold text-gray-200 text-xs">
                                        {sess.session_id}
                                      </span>
                                      <span
                                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                                          sess.state === 'COMPLETED'
                                            ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/20'
                                            : sess.state === 'RUNNING'
                                            ? 'bg-cyan-500/10 text-cyan-300 border-cyan-500/20 animate-pulse'
                                            : sess.state === 'CAPTCHA_HALTED'
                                            ? 'bg-amber-500/10 text-amber-300 border-amber-500/20'
                                            : 'bg-gray-800 text-gray-400 border-gray-700'
                                        }`}
                                      >
                                        {sess.state}
                                      </span>
                                    </div>
                                    <span className="text-[10px] text-gray-500 block mt-0.5">
                                      {sess.start_time ? new Date(sess.start_time).toLocaleString() : ''}
                                      {sess.exit_reason ? ` • ${sess.exit_reason}` : ''}
                                    </span>
                                  </div>
                                </div>

                                <div className="flex items-center gap-4 flex-wrap text-[11px]">
                                  <div className="flex items-center gap-3 text-gray-300">
                                    <span className="text-gray-400">
                                      ⏱️ {formatDuration(sess.duration_seconds)}
                                    </span>
                                    <span>
                                      📱 <strong className="text-white">{sess.videos_watched}</strong> vids
                                    </span>
                                    {(sess.search_videos_watched ?? 0) > 0 ? (
                                      <span className="text-cyan-300">
                                        🔍 {sess.search_videos_watched} search · {sess.fyp_videos_watched ?? 0} FYP
                                      </span>
                                    ) : (
                                      <span className="text-cyan-300">
                                        🎯 {Math.round((sess.niche_match_rate || 0) * 100)}% niche
                                      </span>
                                    )}
                                    {sess.warming_stage && (
                                      <span className="px-1.5 py-0.5 rounded bg-gray-800 text-gray-300 border border-gray-700 text-[9px] font-mono">
                                        {sess.warming_stage.replace('stage_', 'S').replace('_seed', '').replace('_blend', '').replace('_maintain', '')}
                                      </span>
                                    )}
                                    <span>
                                      ❤️ {sess.likes_count} • ⭐ {sess.favorites_count} • 👤 {sess.follows_count}
                                    </span>
                                  </div>

                                  <button
                                    onClick={(e) => handleDeleteSession(sess.session_id, e)}
                                    title="Delete session"
                                    className="p-1.5 rounded-lg hover:bg-rose-950/40 text-gray-500 hover:text-rose-400 transition"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                  </button>
                                </div>
                              </div>

                              {/* Expanded Itemized Video Inspection List */}
                              {isExpanded && (
                                <div className="p-4 border-t border-gray-800/80 bg-black/40">
                                  {isLoadingSessionDetail && !detail ? (
                                    <div className="flex items-center justify-center py-4 text-gray-400 gap-2">
                                      <RefreshCw className="w-3.5 h-3.5 animate-spin text-cyan-400" />
                                      Loading video interaction details...
                                    </div>
                                  ) : detail && detail.videos && detail.videos.length > 0 ? (
                                    <div className="overflow-x-auto">
                                      <table className="w-full text-[11px] text-left">
                                        <thead>
                                          <tr className="border-b border-gray-800 text-gray-500">
                                            <th className="py-2 px-2.5 font-medium">#</th>
                                            <th className="py-2 px-2.5 font-medium">Time</th>
                                            <th className="py-2 px-2.5 font-medium">Context / Caption</th>
                                            <th className="py-2 px-2.5 font-medium">Matched Tags</th>
                                            <th className="py-2 px-2.5 font-medium">Dwell</th>
                                            <th className="py-2 px-2.5 font-medium">Actions Taken</th>
                                            <th className="py-2 px-2.5 font-medium">Type</th>
                                          </tr>
                                        </thead>
                                        <tbody className="divide-y divide-gray-800/40">
                                          {detail.videos.map((vid, vIdx) => (
                                            <tr key={vid.id || vIdx} className="hover:bg-gray-900/30 transition">
                                              <td className="py-2 px-2.5 font-mono text-gray-500">{vIdx + 1}</td>
                                              <td className="py-2 px-2.5 text-gray-400 font-mono whitespace-nowrap">
                                                {vid.timestamp ? new Date(vid.timestamp).toLocaleTimeString() : ''}
                                              </td>
                                              <td className="py-2 px-2.5 text-gray-300 max-w-xs truncate" title={vid.caption}>
                                                {vid.caption || <span className="text-gray-600 italic">No text extracted</span>}
                                              </td>
                                              <td className="py-2 px-2.5">
                                                {vid.matched_keywords && vid.matched_keywords.length > 0 ? (
                                                  <div className="flex flex-wrap gap-1">
                                                    {vid.matched_keywords.map((kw, kIdx) => (
                                                      <span
                                                        key={kIdx}
                                                        className="px-1.5 py-0.2 rounded bg-cyan-500/10 text-cyan-300 border border-cyan-500/20 text-[9px] font-mono"
                                                      >
                                                        #{kw}
                                                      </span>
                                                    ))}
                                                  </div>
                                                ) : (
                                                  <span className="text-gray-600 text-[10px]">—</span>
                                                )}
                                              </td>
                                              <td className="py-2 px-2.5 font-mono text-purple-300 whitespace-nowrap">
                                                {vid.dwell_time_seconds}s
                                              </td>
                                              <td className="py-2 px-2.5">
                                                <div className="flex items-center gap-1.5 flex-wrap">
                                                  {vid.action_liked && (
                                                    <span className="px-1.5 py-0.5 rounded bg-pink-500/20 text-pink-300 text-[9px] font-semibold flex items-center gap-0.5">
                                                      ❤️ Like
                                                    </span>
                                                  )}
                                                  {vid.action_favorited && (
                                                    <span className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[9px] font-semibold flex items-center gap-0.5">
                                                      ⭐ Fav
                                                    </span>
                                                  )}
                                                  {vid.action_comment_viewed && (
                                                    <span className="px-1.5 py-0.5 rounded bg-blue-500/20 text-blue-300 text-[9px] font-semibold flex items-center gap-0.5">
                                                      💬 Comments
                                                    </span>
                                                  )}
                                                  {vid.action_followed && (
                                                    <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[9px] font-semibold flex items-center gap-0.5">
                                                      👤 Followed
                                                    </span>
                                                  )}
                                                  {vid.action_skipped_early && (
                                                    <span className="px-1.5 py-0.5 rounded bg-gray-800 text-gray-400 text-[9px] font-semibold flex items-center gap-0.5">
                                                      ⏩ Skipped
                                                    </span>
                                                  )}
                                                  {!vid.action_liked && !vid.action_favorited && !vid.action_comment_viewed && !vid.action_followed && !vid.action_skipped_early && (
                                                    <span className="text-gray-600 text-[10px]">Watched</span>
                                                  )}
                                                </div>
                                              </td>
                                              <td className="py-2 px-2.5 whitespace-nowrap">
                                                {vid.is_ad ? (
                                                  <span className="px-1.5 py-0.5 rounded bg-rose-500/10 text-rose-400 text-[9px] font-bold">
                                                    SPONSORED
                                                  </span>
                                                ) : vid.source === 'search' ? (
                                                  <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 text-[9px] font-bold">
                                                    SEARCH{vid.seed_term ? `: ${vid.seed_term}` : ''}
                                                  </span>
                                                ) : vid.is_niche ? (
                                                  <span className="px-1.5 py-0.5 rounded bg-purple-500/15 text-purple-300 text-[9px] font-bold">
                                                    NICHE MATCH
                                                  </span>
                                                ) : (
                                                  <span className="px-1.5 py-0.5 rounded bg-gray-800 text-gray-400 text-[9px]">
                                                    FYP
                                                  </span>
                                                )}
                                              </td>
                                            </tr>
                                          ))}
                                        </tbody>
                                      </table>
                                    </div>
                                  ) : (
                                    <p className="text-[11px] text-gray-500 py-3 text-center">
                                      No video interactions recorded for this session.
                                    </p>
                                  )}
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Failure Screenshots & Diagnostic Reports Tab */}
              {activeTab === 'failures' && (
                <FailureReportsPanel
                  selectedDeviceId={selectedDeviceId}
                  selectedAccountId={selectedAccountId}
                  refreshNonce={failureRefreshNonce}
                  onSummaryChange={(s) => setUnresolvedFailuresCount(Number(s.unresolved || 0))}
                />
              )}
            </div>
          </div>
        </div>
        </div>
        </div>
      )}

      {/* AI Niche Suggestions Review Modal */}
      {aiSuggestionsModalOpen && aiSuggestions && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm animate-fadeIn">
          <div className="bg-[#12131a] border border-gray-800 rounded-2xl w-full max-w-2xl max-h-[85vh] flex flex-col shadow-2xl overflow-hidden">
            {/* Modal Header */}
            <div className="p-4 border-b border-gray-800 flex items-center justify-between bg-gray-900/40">
              <div className="flex items-center gap-2.5">
                <div className="p-2 rounded-xl bg-purple-500/10 border border-purple-500/20 text-purple-400">
                  <Sparkles className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-gray-100 flex items-center gap-2">
                    Review Discovered Niche Tags & Seeds
                  </h3>
                  <p className="text-[11px] text-gray-400">
                    Select candidate tags to add to your account targeting configuration.
                  </p>
                </div>
              </div>
              <button
                onClick={() => setAiSuggestionsModalOpen(false)}
                className="text-gray-400 hover:text-gray-200 text-sm p-1 rounded-lg hover:bg-gray-800 transition cursor-pointer"
              >
                ✕
              </button>
            </div>

            {/* Modal Scrollable Body */}
            <div className="p-5 overflow-y-auto space-y-5 flex-1">
              {/* Category 1: Search Seeds */}
              <div>
                <div className="flex items-center justify-between mb-2">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-cyan-300 flex items-center gap-1.5">
                      <Search className="w-3.5 h-3.5" /> Recommended Search Seeds ({aiSuggestions.search_seeds.length})
                    </span>
                    <span className="text-[10px] text-gray-500">Searched to steer FYP algorithm</span>
                  </div>
                  {aiSuggestions.search_seeds.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        const allSelected = aiSuggestions.search_seeds.every((s) => selectedSeeds[s.term]);
                        const updated = { ...selectedSeeds };
                        aiSuggestions.search_seeds.forEach((s) => {
                          updated[s.term] = !allSelected;
                        });
                        setSelectedSeeds(updated);
                      }}
                      className="text-[11px] text-cyan-400 hover:text-cyan-300 cursor-pointer"
                    >
                      {aiSuggestions.search_seeds.every((s) => selectedSeeds[s.term]) ? 'Deselect All' : 'Select All'}
                    </button>
                  )}
                </div>

                {aiSuggestions.search_seeds.length === 0 ? (
                  <p className="text-[11px] text-gray-500 italic p-3 rounded-lg bg-gray-900/50 border border-gray-800">
                    No new search seeds suggested (all identified terms already exist in active configuration).
                  </p>
                ) : (
                  <div className="grid grid-cols-1 gap-2">
                    {aiSuggestions.search_seeds.map((s) => (
                      <label
                        key={s.term}
                        className={`p-2.5 rounded-xl border flex items-start gap-3 cursor-pointer transition select-none ${
                          selectedSeeds[s.term]
                            ? 'bg-cyan-950/20 border-cyan-500/40 text-gray-200'
                            : 'bg-gray-900/40 border-gray-800 text-gray-400'
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={!!selectedSeeds[s.term]}
                          onChange={(e) =>
                            setSelectedSeeds((prev) => ({ ...prev, [s.term]: e.target.checked }))
                          }
                          className="accent-cyan-500 rounded mt-0.5"
                        />
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs font-bold text-cyan-300">
                              🔍 {s.term}
                            </span>
                          </div>
                          {s.reason && (
                            <p className="text-[11px] text-gray-400 mt-0.5">{s.reason}</p>
                          )}
                        </div>
                      </label>
                    ))}
                  </div>
                )}
              </div>

              {/* Category 2: Target Keywords */}
              <div className="pt-2 border-t border-gray-800/80">
                <div className="flex items-center justify-between mb-2">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-pink-400 flex items-center gap-1.5">
                      <Tag className="w-3.5 h-3.5" /> Recommended Target Keywords ({aiSuggestions.target_keywords.length})
                    </span>
                    <span className="text-[10px] text-gray-500">Evaluated on video captions via OCR</span>
                  </div>
                  {aiSuggestions.target_keywords.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        const allSelected = aiSuggestions.target_keywords.every((k) => selectedKeywords[k.keyword]);
                        const updated = { ...selectedKeywords };
                        aiSuggestions.target_keywords.forEach((k) => {
                          updated[k.keyword] = !allSelected;
                        });
                        setSelectedKeywords(updated);
                      }}
                      className="text-[11px] text-pink-400 hover:text-pink-300 cursor-pointer"
                    >
                      {aiSuggestions.target_keywords.every((k) => selectedKeywords[k.keyword]) ? 'Deselect All' : 'Select All'}
                    </button>
                  )}
                </div>

                {aiSuggestions.target_keywords.length === 0 ? (
                  <p className="text-[11px] text-gray-500 italic p-3 rounded-lg bg-gray-900/50 border border-gray-800">
                    No new target keywords suggested (all identified terms already exist in active configuration).
                  </p>
                ) : (
                  <div className="grid grid-cols-1 gap-2">
                    {aiSuggestions.target_keywords.map((k) => (
                      <label
                        key={k.keyword}
                        className={`p-2.5 rounded-xl border flex items-start gap-3 cursor-pointer transition select-none ${
                          selectedKeywords[k.keyword]
                            ? 'bg-pink-950/20 border-pink-500/40 text-gray-200'
                            : 'bg-gray-900/40 border-gray-800 text-gray-400'
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={!!selectedKeywords[k.keyword]}
                          onChange={(e) =>
                            setSelectedKeywords((prev) => ({ ...prev, [k.keyword]: e.target.checked }))
                          }
                          className="accent-pink-500 rounded mt-0.5"
                        />
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs font-bold text-pink-300">
                              #{k.keyword}
                            </span>
                          </div>
                          {k.reason && (
                            <p className="text-[11px] text-gray-400 mt-0.5">{k.reason}</p>
                          )}
                        </div>
                      </label>
                    ))}
                  </div>
                )}
              </div>

              {applySuccessMsg && (
                <div className="p-3 rounded-xl bg-emerald-950/50 border border-emerald-500/40 text-emerald-300 text-xs flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0" />
                  <span>{applySuccessMsg}</span>
                </div>
              )}
            </div>

            {/* Modal Footer */}
            <div className="p-4 border-t border-gray-800 flex items-center justify-between bg-gray-900/30">
              <span className="text-xs text-gray-400">
                Selected: <strong className="text-white">
                  {Object.values(selectedSeeds).filter(Boolean).length +
                    Object.values(selectedKeywords).filter(Boolean).length}
                </strong> tags
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setAiSuggestionsModalOpen(false)}
                  className="px-3 py-1.5 rounded-lg text-xs font-medium text-gray-400 hover:text-gray-200 hover:bg-gray-800 transition cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleApplySelectedAiTags}
                  disabled={
                    isApplyingTags ||
                    Object.values(selectedSeeds).filter(Boolean).length +
                      Object.values(selectedKeywords).filter(Boolean).length ===
                      0
                  }
                  className="px-4 py-2 bg-gradient-to-r from-purple-600 to-pink-600 hover:from-purple-500 hover:to-pink-500 text-white rounded-lg text-xs font-semibold transition flex items-center gap-1.5 shadow-md shadow-purple-500/20 disabled:opacity-50 cursor-pointer"
                >
                  {isApplyingTags ? (
                    <>
                      <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                      Applying to Config...
                    </>
                  ) : (
                    <>
                      <Check className="w-3.5 h-3.5" />
                      Apply Selected Tags to Config
                    </>
                  )}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
