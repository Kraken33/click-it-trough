import { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Sparkles,
  X,
  XCircle,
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
  SeedProfile,
  SessionStats,
  WarmingStageConfig,
  WarmingStageId,
} from './types';
import { BRAND } from './config/brand';
import type { StarterNichePack } from './config/starterPacks';
import { parseBulkInput } from './utils/bulkInput';
import { getPlatformMeta, normalizePlatform } from './utils/platform';
import { formatDeviceDisplayName } from './utils/device';
import { ConfirmProvider, useConfirm } from './components/ui/ConfirmDialog';
import { ToastProvider, useToast } from './components/ui/ToastProvider';
import { Sidebar, type WorkspaceSection } from './components/layout/Sidebar';
import { TopBar } from './components/layout/TopBar';
import { PhoneMirrorPanel } from './components/mirror/PhoneMirrorPanel';
import { AddIphoneModal } from './components/onboarding/AddIphoneModal';
import { ConnectionDoctorModal } from './components/onboarding/ConnectionDoctorModal';
import { OnboardingWizard } from './components/onboarding/OnboardingWizard';
import { LiveWorkspaceTab, type ActivityLogEntry } from './components/workspace/LiveWorkspaceTab';
import { SeedingTab } from './components/workspace/SeedingTab';
import { StrategyAndSafetyTab } from './components/workspace/StrategyAndSafetyTab';
import { AnalyticsTab } from './components/workspace/AnalyticsTab';
import { AiSuggestionsModal } from './components/workspace/AiSuggestionsModal';
import { AccountManager } from './components/AccountManager';
import { FailureReportsPanel } from './components/FailureReportsPanel';
import { FleetOverview } from './components/FleetOverview';
import { SeedProfilesManager } from './components/SeedProfilesManager';

const INITIAL_STATS: SessionStats = {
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
};

function DashboardShell() {
  const { toast } = useToast();
  const confirmDialog = useConfirm();

  // Navigation & modals
  const [activeSection, setActiveSection] = useState<WorkspaceSection>('live');
  const [doctorOpen, setDoctorOpen] = useState(false);
  const [onboardingOpen, setOnboardingOpen] = useState(false);
  const [addIphoneOpen, setAddIphoneOpen] = useState(false);
  const [addIphoneTargetId, setAddIphoneTargetId] = useState<string | undefined>(undefined);
  const [setupBannerDismissed, setSetupBannerDismissed] = useState<boolean>(
    () => localStorage.getItem('wf_setup_banner_dismissed') === '1'
  );

  // Device, account & telemetry state
  const [device, setDevice] = useState<DeviceStatus | null>(null);
  const [devices, setDevices] = useState<DeviceRecord[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>('');
  const [selectedAccountId, setSelectedAccountId] = useState<string>('');
  const [stats, setStats] = useState<SessionStats>(INITIAL_STATS);
  const [screenB64, setScreenB64] = useState<string | null>(null);
  const [deviceScreens, setDeviceScreens] = useState<Record<string, string>>({});
  const [autoMirror, setAutoMirror] = useState<boolean>(true);
  const [isFetchingScreen, setIsFetchingScreen] = useState<boolean>(false);
  const [selectedDuration, setSelectedDuration] = useState<number>(15);
  const [activityLogs, setActivityLogs] = useState<ActivityLogEntry[]>([]);

  // Config & dirty-tracking
  const [config, setConfig] = useState<any>(null);
  const [savedConfigSnapshot, setSavedConfigSnapshot] = useState<string>('');
  const [isSavingConfig, setIsSavingConfig] = useState(false);

  // Seed profiles
  const [seedProfiles, setSeedProfiles] = useState<SeedProfile[]>([]);
  const [activeSeedProfile, setActiveSeedProfile] = useState<SeedProfile | null>(null);
  const [activeSeedSource, setActiveSeedSource] = useState<'profile' | 'custom' | 'global'>('global');
  const [managingProfileId, setManagingProfileId] = useState<string>('');
  const [isUpdatingSeedProfile, setIsUpdatingSeedProfile] = useState<boolean>(false);

  // Analytics & failures
  const [unresolvedFailuresCount, setUnresolvedFailuresCount] = useState<number>(0);
  const [failureRefreshNonce, setFailureRefreshNonce] = useState<number>(0);
  const [analyticsSummary, setAnalyticsSummary] = useState<AnalyticsSummary | null>(null);
  const [analyticsTrends, setAnalyticsTrends] = useState<AnalyticsTrends | null>(null);
  const [sessionsList, setSessionsList] = useState<SavedSession[]>([]);
  const [expandedSessionId, setExpandedSessionId] = useState<string | null>(null);
  const [sessionDetails, setSessionDetails] = useState<Record<string, SavedSession>>({});
  const [isLoadingAnalytics, setIsLoadingAnalytics] = useState<boolean>(false);
  const [isLoadingSessionDetail, setIsLoadingSessionDetail] = useState<boolean>(false);
  const [analyticsScope, setAnalyticsScope] = useState<'account' | 'device' | 'fleet'>('account');
  const [analyticsPlatform, setAnalyticsPlatform] = useState<'all' | Platform>('all');

  // Action busy flags & tool results
  const [isDiscovering, setIsDiscovering] = useState(false);
  const [wdaLaunching, setWdaLaunching] = useState<Record<string, boolean>>({});
  const [switchingAccountId, setSwitchingAccountId] = useState<string | null>(null);
  const [switchFeedback, setSwitchFeedback] = useState<{ ok: boolean; msg: string } | null>(null);
  const [isSearching, setIsSearching] = useState(false);
  const [activeSearchTerm, setActiveSearchTerm] = useState<string | null>(null);
  const [isTestingTags, setIsTestingTags] = useState(false);
  const [tagTestResult, setTagTestResult] = useState<any | null>(null);
  const [isTestingComment, setIsTestingComment] = useState(false);
  const [isClosingApp, setIsClosingApp] = useState(false);
  const [isTestingSwipe, setIsTestingSwipe] = useState(false);
  const [isRecoveringFeed, setIsRecoveringFeed] = useState(false);

  // AI Niche Expansion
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

  const selectedDevice = devices.find((d) => d.device_id === selectedDeviceId) || devices[0] || null;
  const selectedAccount =
    selectedDevice?.accounts.find((a) => a.account_id === selectedAccountId) ||
    selectedDevice?.accounts[0] ||
    null;
  const activePlatform: Platform = normalizePlatform(selectedAccount?.platform);
  const activePlatformMeta = getPlatformMeta(activePlatform);
  const activeWarmingStage = selectedAccount?.warming_stage || analyticsSummary?.warming_stage || null;
  const isConnected = Boolean(selectedDevice?.wda_alive ?? device?.connected);
  const isConfigDirty = Boolean(config && savedConfigSnapshot && JSON.stringify(config) !== savedConfigSnapshot);

  const selectedDeviceIdRef = useRef<string>('');
  selectedDeviceIdRef.current = selectedDeviceId || selectedDevice?.device_id || '';
  const selectedAccountIdRef = useRef<string>('');
  selectedAccountIdRef.current = selectedAccountId;
  const wsRef = useRef<WebSocket | null>(null);
  const autoDiscoveredRef = useRef(false);

  useEffect(() => {
    document.title = `${BRAND.name} — ${BRAND.tagline}`;
  }, []);

  const deviceActionUrl = (actionPath: string, overrideDeviceId?: string, includeAccount = false) => {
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
    if (!currentDev.accounts.find((a) => a.account_id === curAcctId)) {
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
        if (!autoDiscoveredRef.current && list.length === 1 && list[0].device_id === 'default') {
          autoDiscoveredRef.current = true;
          handleDiscoverDevices();
        }
      }
    } catch {
      // Ignore transient poll errors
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
    } finally {
      setIsDiscovering(false);
    }
  };

  const handleConnectWifi = async (
    address: string,
    name?: string
  ): Promise<{ ok: boolean; error?: string }> => {
    try {
      const res = await fetch('/api/devices/connect-wifi', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ address, name }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        return { ok: false, error: data.detail || 'Could not reach iPhone over Wi-Fi.' };
      }
      if (Array.isArray(data.devices)) {
        applyDevicesList(data.devices);
      } else {
        await fetchDevices();
      }
      if (data.device?.device_id) {
        handleSelectDevice(data.device.device_id);
      }
      toast({
        tone: 'success',
        title: 'Connected over Wi-Fi',
        description: data.device ? formatDeviceDisplayName(data.device) : address,
      });
      return { ok: true };
    } catch (e: any) {
      return { ok: false, error: e?.message || 'Network error while connecting over Wi-Fi.' };
    }
  };

  const fetchFailureSummary = async () => {
    try {
      const res = await fetch('/api/failures/summary');
      if (res.ok) {
        const data = await res.json();
        setUnresolvedFailuresCount(Number(data.unresolved || 0));
      }
    } catch {
      // Ignore
    }
  };

  const fetchSeedProfiles = async () => {
    try {
      const res = await fetch('/api/seed-profiles');
      if (res.ok) {
        const data = await res.json();
        setSeedProfiles(data.profiles || []);
      }
    } catch {
      // Ignore
    }
  };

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
    } catch {
      // Ignore
    }
  };

  const fetchConfig = async () => {
    try {
      const curAid = selectedAccountIdRef.current;
      const url = curAid ? `/api/accounts/${encodeURIComponent(curAid)}/config` : '/api/config';
      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        const nextCfg = curAid ? data.config : data;
        setConfig(nextCfg);
        setSavedConfigSnapshot(JSON.stringify(nextCfg));
        if (curAid) {
          setActiveSeedProfile(data.seed_profile || null);
          setActiveSeedSource(data.seed_source || 'global');
        } else {
          setActiveSeedProfile(null);
          setActiveSeedSource('global');
        }
      }
    } catch {
      // Ignore
    }
  };

  const refreshAllSeedState = async () => {
    await Promise.all([fetchSeedProfiles(), fetchDevices(), fetchConfig()]);
  };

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
    } catch {
      // Ignore
    } finally {
      setIsFetchingScreen(false);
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
      if (sumRes.ok) setAnalyticsSummary(await sumRes.json());
      if (trRes.ok) setAnalyticsTrends(await trRes.json());
      if (sessRes.ok) {
        const sessData = await sessRes.json();
        setSessionsList(sessData.sessions || []);
      }
    } finally {
      setIsLoadingAnalytics(false);
    }
  };

  // Initial load & polling
  useEffect(() => {
    fetchDevices();
    fetchStatus();
    fetchConfig();
    fetchFailureSummary();
    fetchSeedProfiles();
    const interval = setInterval(() => {
      fetchDevices();
      fetchStatus();
      fetchFailureSummary();
    }, 4000);
    return () => clearInterval(interval);
  }, []);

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

  useEffect(() => {
    if (activeSection === 'analytics') {
      fetchAnalyticsData();
    }
  }, [activeSection, analyticsScope, analyticsPlatform, selectedDeviceId, selectedAccountId]);

  // Auto-mirror
  useEffect(() => {
    fetchScreen();
    const timer = setInterval(() => {
      if (autoMirror) fetchScreen();
    }, 2500);
    return () => clearInterval(timer);
  }, [autoMirror, selectedDeviceId]);

  useEffect(() => {
    if (stats.videos_watched > 0 || stats.state === 'RUNNING') {
      fetchScreen();
    }
  }, [stats.videos_watched, stats.state]);

  // WebSocket stream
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
              prev.map((d) =>
                d.device_id === did ? { ...d, session: { ...d.session, ...payload.data } } : d
              )
            );
            if (did === selectedDeviceIdRef.current) {
              setStats((prev) => {
                if (payload.data.current_action && payload.data.current_action !== prev.current_action) {
                  const actionText = String(payload.data.current_action);
                  setActivityLogs((logs) => [
                    {
                      time: new Date().toLocaleTimeString(),
                      msg: actionText,
                      type: actionText.includes('Like')
                        ? 'like'
                        : actionText.includes('Ad')
                        ? 'ad'
                        : actionText.includes('Niche') || actionText.includes('Search')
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
            setStats((prev) => ({ ...prev, ...payload.data }));
          } else if (payload.type === 'screen' && payload.image) {
            setScreenB64(payload.image);
          } else if (payload.type === 'failure_report' && payload.data) {
            const f = payload.data;
            setFailureRefreshNonce((n) => n + 1);
            fetchFailureSummary();
            setActivityLogs((logs) => [
              {
                time: new Date().toLocaleTimeString(),
                msg: `Diagnostic [${f.category || 'error'}]: ${f.summary || 'Captured report'}`,
                type: 'failure',
              },
              ...logs.slice(0, 50),
            ]);
          }
        } catch {
          // Ignore malformed WS payload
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

  // Session actions
  const handleStart = async (overrideDeviceId?: string, overrideAccountId?: string) => {
    const did = overrideDeviceId || selectedDeviceIdRef.current;
    const aid = overrideAccountId || selectedAccountIdRef.current;
    const acctPart = aid ? `&account_id=${encodeURIComponent(aid)}` : '';
    const res = await fetch(
      `${deviceActionUrl('start', did)}?duration_minutes=${selectedDuration}${acctPart}`,
      { method: 'POST' }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Could not start warming session' }));
      toast({ tone: 'error', title: 'Unable to start session', description: err.detail });
    } else {
      toast({ tone: 'success', title: 'Warming session started', description: `${selectedDuration} minute run` });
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

  const handleSkip = async () => {
    await fetch(deviceActionUrl('skip'), { method: 'POST' });
  };

  const handleLaunchWda = async (deviceId: string) => {
    setWdaLaunching((prev) => ({ ...prev, [deviceId]: true }));
    try {
      const res = await fetch(`/api/devices/${encodeURIComponent(deviceId)}/launch-wda`, {
        method: 'POST',
      });
      if (res.ok) {
        toast({ tone: 'info', title: 'Starting Phone Bridge', description: 'Waiting for iPhone connection...' });
      }
      await fetchDevices();
    } finally {
      setTimeout(() => {
        setWdaLaunching((prev) => ({ ...prev, [deviceId]: false }));
      }, 2500);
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
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        setSwitchFeedback({ ok: true, msg: data.message || 'Account switched on iPhone.' });
        toast({ tone: 'success', title: 'Account switched', description: data.message });
        handleSelectAccount(accountId);
        await fetchDevices();
      } else {
        const msg = data.detail || data.message || 'Could not switch account on iPhone.';
        setSwitchFeedback({ ok: false, msg });
        toast({ tone: 'error', title: 'Account switch failed', description: msg });
      }
    } finally {
      setSwitchingAccountId(null);
    }
  };

  const handleAddAccount = async (
    handle: string,
    displayName: string,
    platform: Platform,
    cloneFromId?: string,
    seedProfileId?: string
  ) => {
    const did = selectedDeviceIdRef.current || 'default';
    const res = await fetch(`/api/devices/${encodeURIComponent(did)}/accounts`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        handle,
        display_name: displayName,
        platform,
        clone_from_account_id: cloneFromId,
        seed_profile_id: seedProfileId || undefined,
      }),
    });
    if (res.ok) {
      const data = await res.json();
      await fetchDevices();
      if (data.account?.account_id) {
        handleSelectAccount(data.account.account_id);
      }
      toast({ tone: 'success', title: `Added @${handle.replace(/^@/, '')}` });
    } else {
      const err = await res.json().catch(() => ({ detail: 'Failed to add account' }));
      toast({ tone: 'error', title: 'Could not add account', description: err.detail });
    }
  };

  const handleToggleAccountEnabled = async (acct: AccountProfile) => {
    await fetch(`/api/accounts/${encodeURIComponent(acct.account_id)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled: !acct.enabled }),
    });
    await fetchDevices();
  };

  const handleDeleteAccount = async (accountId: string) => {
    await fetch(`/api/accounts/${encodeURIComponent(accountId)}`, { method: 'DELETE' });
    await fetchDevices();
    toast({ tone: 'info', title: 'Account removed' });
  };

  const handleRunAllAccountsSequentially = async (deviceId: string) => {
    const res = await fetch(
      `/api/devices/${encodeURIComponent(deviceId)}/start-all-accounts?duration_minutes=${selectedDuration}`,
      { method: 'POST' }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Could not start sequential batch' }));
      toast({ tone: 'error', title: 'Batch failed', description: err.detail });
    } else {
      toast({ tone: 'success', title: 'Sequential batch started' });
    }
    await fetchDevices();
  };

  // Config saving
  const handleSaveConfig = async (overrideCfg?: any) => {
    const targetCfg = overrideCfg ?? config;
    if (!targetCfg) return;
    setIsSavingConfig(true);
    try {
      const curAid = selectedAccountIdRef.current;
      const url = curAid ? `/api/accounts/${encodeURIComponent(curAid)}/config` : '/api/config';
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(targetCfg),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Failed to save settings' }));
        toast({ tone: 'error', title: 'Save failed', description: err.detail });
        return;
      }
      const data = await res.json();
      const saved = curAid ? data.config : data.config || targetCfg;
      setConfig(saved);
      setSavedConfigSnapshot(JSON.stringify(saved));
      await fetchDevices();
      toast({
        tone: 'success',
        title: 'Settings saved',
        description: selectedAccount ? `Applied to @${selectedAccount.handle}` : 'Applied to workspace defaults',
      });
    } finally {
      setIsSavingConfig(false);
    }
  };

  const handleDiscardConfig = () => {
    if (!savedConfigSnapshot) return;
    try {
      setConfig(JSON.parse(savedConfigSnapshot));
      toast({ tone: 'info', title: 'Unsaved changes discarded' });
    } catch {
      fetchConfig();
    }
  };

  const handleSaveStagesAsDefault = async (
    stages: Record<WarmingStageId, WarmingStageConfig>,
    applyToAll: boolean
  ) => {
    const res = await fetch('/api/config/warming-stages', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ stages, apply_to_all_accounts: applyToAll }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to save workspace stage defaults' }));
      toast({ tone: 'error', title: 'Save default failed', description: err.detail });
      return;
    }
    const data = await res.json();
    await Promise.all([fetchConfig(), fetchDevices()]);
    toast({
      tone: 'success',
      title: 'Workspace stage defaults updated',
      description: applyToAll
        ? `Saved to default_config.yaml and applied across accounts (${data.accounts_updated || 0} reset to inherit).`
        : 'Saved to default_config.yaml for future accounts.',
    });
  };

  const handleResetStagesToDefaults = async () => {
    const curAid = selectedAccountIdRef.current;
    if (!curAid) return;
    const res = await fetch(`/api/accounts/${encodeURIComponent(curAid)}/warming-stages/reset`, {
      method: 'POST',
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to reset warming stages' }));
      toast({ tone: 'error', title: 'Reset failed', description: err.detail });
      return;
    }
    const data = await res.json();
    if (data.config) {
      setConfig(data.config);
      setSavedConfigSnapshot(JSON.stringify(data.config));
    }
    await fetchDevices();
    toast({
      tone: 'info',
      title: 'Warming stages reset',
      description: selectedAccount
        ? `@${selectedAccount.handle} now inherits workspace stage defaults.`
        : 'Now inheriting workspace stage defaults.',
    });
  };

  // Seed profile & starter pack actions
  const updateLinkedProfileSeeds = async (nextTerms: string[]) => {
    if (!activeSeedProfile) return;
    setIsUpdatingSeedProfile(true);
    try {
      const res = await fetch(`/api/seed-profiles/${encodeURIComponent(activeSeedProfile.profile_id)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ seed_terms: nextTerms }),
      });
      if (res.ok) {
        await refreshAllSeedState();
      }
    } finally {
      setIsUpdatingSeedProfile(false);
    }
  };

  const handleAssignSeedProfile = async (
    profileId: string,
    mode?: 'link' | 'detach_keep' | 'use_global' | 'custom'
  ) => {
    const curAid = selectedAccountIdRef.current;
    if (!curAid) return;
    setIsUpdatingSeedProfile(true);
    try {
      const res = await fetch(`/api/accounts/${encodeURIComponent(curAid)}/seed-profile`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ seed_profile_id: profileId, mode: mode || (profileId ? 'link' : 'use_global') }),
      });
      if (res.ok) {
        await refreshAllSeedState();
        toast({ tone: 'success', title: 'Niche Pack updated' });
      }
    } finally {
      setIsUpdatingSeedProfile(false);
    }
  };

  const handleSaveCurrentSeedsAsProfile = async (name: string) => {
    const curAid = selectedAccountIdRef.current;
    const seedTerms = config?.niche?.seed_terms || [];
    setIsUpdatingSeedProfile(true);
    try {
      const res = await fetch('/api/seed-profiles', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, seed_terms: seedTerms }),
      });
      if (res.ok) {
        const data = await res.json();
        if (curAid && data.profile?.profile_id) {
          await handleAssignSeedProfile(data.profile.profile_id, 'link');
        } else {
          await refreshAllSeedState();
        }
        toast({ tone: 'success', title: `Saved Niche Pack "${name}"` });
      }
    } finally {
      setIsUpdatingSeedProfile(false);
    }
  };

  const handleInstallStarterPack = async (pack: StarterNichePack) => {
    const existing = seedProfiles.find((p) => p.name.toLowerCase() === pack.name.toLowerCase());
    let targetProfileId = existing?.profile_id || '';
    if (!targetProfileId) {
      const res = await fetch('/api/seed-profiles', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: pack.name,
          description: pack.description,
          seed_terms: pack.seed_terms,
        }),
      });
      if (res.ok) {
        const data = await res.json();
        targetProfileId = data.profile?.profile_id || '';
      }
    }
    if (targetProfileId && selectedAccountIdRef.current) {
      await handleAssignSeedProfile(targetProfileId, 'link');
      toast({ tone: 'success', title: `Applied "${pack.name}"`, description: `${pack.seed_terms.length} search seeds linked` });
    } else {
      await refreshAllSeedState();
      toast({ tone: 'success', title: `Installed "${pack.name}"` });
    }
  };

  const handleAddSeedTerms = (rawInput: string) => {
    if (!rawInput.trim() || !config) return;
    const toAdd = parseBulkInput(rawInput, false);
    if (toAdd.length === 0) return;
    const current: string[] = config.niche?.seed_terms || [];
    const existingLower = new Set(current.map((t) => t.toLowerCase()));
    const fresh = toAdd.filter((t) => !existingLower.has(t.toLowerCase()));
    if (fresh.length === 0) return;
    const nextTerms = [...current, ...fresh];
    if (activeSeedProfile) {
      updateLinkedProfileSeeds(nextTerms);
    } else {
      const updated = { ...config, niche: { ...config.niche, seed_terms: nextTerms } };
      setConfig(updated);
      handleSaveConfig(updated);
    }
  };

  const handleRemoveSeedTerm = (term: string) => {
    if (!config) return;
    const nextTerms = (config.niche?.seed_terms || []).filter((t: string) => t !== term);
    if (activeSeedProfile) {
      updateLinkedProfileSeeds(nextTerms);
    } else {
      const updated = { ...config, niche: { ...config.niche, seed_terms: nextTerms } };
      setConfig(updated);
      handleSaveConfig(updated);
    }
  };

  const handleClearAllSeedTerms = async () => {
    if (!config) return;
    const ok = await confirmDialog({
      title: 'Clear all search seed terms?',
      description: activeSeedProfile
        ? `This removes every seed term from shared pack "${activeSeedProfile.name}" (${activeSeedProfile.account_count} linked account(s)).`
        : 'This clears all search seed terms for the active account.',
      confirmLabel: 'Clear Seeds',
      tone: 'danger',
    });
    if (!ok) return;
    if (activeSeedProfile) {
      updateLinkedProfileSeeds([]);
    } else {
      const updated = { ...config, niche: { ...config.niche, seed_terms: [] } };
      setConfig(updated);
      handleSaveConfig(updated);
    }
  };

  const handleAddKeywords = (rawInput: string) => {
    if (!rawInput.trim() || !config) return;
    const toAdd = parseBulkInput(rawInput, true);
    const current: string[] = config.niche?.target_keywords || [];
    const existing = new Set(current.map((k) => k.toLowerCase()));
    const fresh = toAdd.filter((k) => !existing.has(k.toLowerCase()));
    if (fresh.length === 0) return;
    const updated = { ...config, niche: { ...config.niche, target_keywords: [...current, ...fresh] } };
    setConfig(updated);
    handleSaveConfig(updated);
  };

  const handleRemoveKeyword = (kw: string) => {
    if (!config) return;
    const updated = {
      ...config,
      niche: { ...config.niche, target_keywords: (config.niche?.target_keywords || []).filter((k: string) => k !== kw) },
    };
    setConfig(updated);
    handleSaveConfig(updated);
  };

  const handleClearAllKeywords = () => {
    if (!config) return;
    const updated = { ...config, niche: { ...config.niche, target_keywords: [] } };
    setConfig(updated);
    handleSaveConfig(updated);
  };

  // Device tool actions
  const handleTriggerSearch = async (term?: string) => {
    setIsSearching(true);
    setActiveSearchTerm(term || 'Niche');
    try {
      const q = term ? `&term=${encodeURIComponent(term)}` : '';
      const base = deviceActionUrl('trigger-search', undefined, true);
      const url = base.includes('?') ? `${base}${q}` : `${base}${term ? `?term=${encodeURIComponent(term)}` : ''}`;
      const res = await fetch(url, { method: 'POST' });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Failed to trigger search' }));
        toast({ tone: 'error', title: 'Search seeding failed', description: err.detail });
        setIsSearching(false);
        setActiveSearchTerm(null);
      } else {
        toast({ tone: 'info', title: `Seeding "${term || 'next niche term'}"` });
      }
    } catch {
      setIsSearching(false);
      setActiveSearchTerm(null);
    }
  };

  const handleTestTags = async () => {
    setIsTestingTags(true);
    try {
      const res = await fetch(deviceActionUrl('test-tags', undefined, true), { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        setTagTestResult(data);
        if (data.image) setScreenB64(data.image.replace(/^data:image\/\w+;base64,/, ''));
      } else {
        const err = await res.json().catch(() => ({ detail: 'Phone unreachable' }));
        toast({ tone: 'error', title: 'OCR tag scan failed', description: err.detail });
      }
    } finally {
      setIsTestingTags(false);
    }
  };

  const handleTestSwipe = async () => {
    setIsTestingSwipe(true);
    try {
      const res = await fetch(deviceActionUrl('test-swipe', undefined, true), { method: 'POST' });
      if (res.ok) {
        toast({ tone: 'success', title: 'Swipe gesture sent to iPhone' });
        setTimeout(() => fetchScreen(), 600);
      } else {
        toast({ tone: 'error', title: 'Swipe test failed', description: 'Check Phone Bridge connection.' });
      }
    } finally {
      setIsTestingSwipe(false);
    }
  };

  const handleTestLike = async () => {
    const res = await fetch(deviceActionUrl('test-like', undefined, true), { method: 'POST' });
    if (res.ok) {
      toast({ tone: 'success', title: 'Like tap sent to iPhone' });
    } else {
      toast({ tone: 'error', title: 'Like test failed' });
    }
  };

  const handleTestComment = async () => {
    setIsTestingComment(true);
    try {
      const res = await fetch(deviceActionUrl('test-comment', undefined, true), { method: 'POST' });
      if (res.ok) {
        toast({ tone: 'success', title: 'Comments sheet tested' });
      } else {
        toast({ tone: 'error', title: 'Comments test failed' });
      }
    } finally {
      setIsTestingComment(false);
    }
  };

  const handleCloseApp = async () => {
    setIsClosingApp(true);
    try {
      await fetch(deviceActionUrl('close-app', undefined, true), { method: 'POST' });
      toast({ tone: 'info', title: `Closed ${activePlatformMeta.label}` });
      setTimeout(() => fetchScreen(), 600);
    } finally {
      setIsClosingApp(false);
    }
  };

  const handleRecoverFeed = async () => {
    setIsRecoveringFeed(true);
    try {
      const res = await fetch(deviceActionUrl('recover-feed', undefined, true), { method: 'POST' });
      if (res.ok) {
        toast({ tone: 'success', title: `Recovered ${activePlatformMeta.feedLabel} feed` });
        setTimeout(() => fetchScreen(), 600);
      }
    } finally {
      setIsRecoveringFeed(false);
    }
  };

  const handleRemoteTouch = async (payload: {
    action: 'tap' | 'swipe';
    x?: number;
    y?: number;
    from_x?: number;
    from_y?: number;
    to_x?: number;
    to_y?: number;
  }) => {
    const res = await fetch(deviceActionUrl('touch'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Touch failed' }));
      toast({ tone: 'warning', title: 'Remote touch blocked', description: err.detail });
      return;
    }
    const data = await res.json();
    if (data.image) {
      setScreenB64(data.image);
      if (selectedDeviceIdRef.current) {
        setDeviceScreens((prev) => ({ ...prev, [selectedDeviceIdRef.current]: data.image }));
      }
    }
  };

  // Analytics session management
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
      } finally {
        setIsLoadingSessionDetail(false);
      }
    }
  };

  const handleDeleteSession = async (sessionId: string) => {
    const ok = await confirmDialog({
      title: 'Delete session record?',
      description: 'This permanently removes the session and its interaction log.',
      confirmLabel: 'Delete Session',
      tone: 'danger',
    });
    if (!ok) return;
    await fetch(`/api/sessions/${sessionId}`, { method: 'DELETE' });
    fetchAnalyticsData();
    if (expandedSessionId === sessionId) setExpandedSessionId(null);
    toast({ tone: 'info', title: 'Session deleted' });
  };

  const handleClearAllSessions = async () => {
    const ok = await confirmDialog({
      title: 'Clear all session history?',
      description: 'Every saved session and interaction log will be permanently deleted.',
      confirmLabel: 'Clear History',
      tone: 'danger',
    });
    if (!ok) return;
    await fetch('/api/sessions', { method: 'DELETE' });
    fetchAnalyticsData();
    setExpandedSessionId(null);
    setSessionDetails({});
    toast({ tone: 'info', title: 'Session history cleared' });
  };

  // AI Niche Discovery
  const handleCopyLlmPrompt = async () => {
    setIsExportingPrompt(true);
    setAiError(null);
    try {
      const acctParam = selectedAccountId ? `&account_id=${encodeURIComponent(selectedAccountId)}` : '';
      const res = await fetch(`/api/niche/curated-ocr-prompt?scope=${aiScope}${acctParam}`);
      if (!res.ok) throw new Error('Failed to fetch OCR prompt');
      const data = await res.json();
      await navigator.clipboard.writeText(data.prompt);
      setCopiedPrompt(true);
      setTimeout(() => setCopiedPrompt(false), 2500);
      toast({ tone: 'success', title: 'Prompt copied to clipboard' });
    } catch (err: any) {
      setAiError(err.message || 'Failed to copy prompt');
    } finally {
      setIsExportingPrompt(false);
    }
  };

  const handleDownloadLlmPromptJson = async () => {
    setIsExportingPrompt(true);
    setAiError(null);
    try {
      const acctParam = selectedAccountId ? `&account_id=${encodeURIComponent(selectedAccountId)}` : '';
      const res = await fetch(`/api/niche/curated-ocr-prompt?scope=${aiScope}${acctParam}`);
      if (!res.ok) throw new Error('Failed to export prompt');
      const data = await res.json();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `niche_prompt_${aiScope}_${Date.now()}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err: any) {
      setAiError(err.message || 'Export failed');
    } finally {
      setIsExportingPrompt(false);
    }
  };

  const handleGenerateWithAi = async () => {
    setIsGeneratingAi(true);
    setAiError(null);
    setApplySuccessMsg(null);
    try {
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
      if (!res.ok) throw new Error(data.detail || 'Generation failed');
      const suggestions: NicheSuggestions = data.suggestions || { search_seeds: [], target_keywords: [] };
      setAiSuggestions(suggestions);
      const seedsMap: Record<string, boolean> = {};
      suggestions.search_seeds.forEach((s) => (seedsMap[s.term] = true));
      setSelectedSeeds(seedsMap);
      const kwsMap: Record<string, boolean> = {};
      suggestions.target_keywords.forEach((k) => (kwsMap[k.keyword] = true));
      setSelectedKeywords(kwsMap);
      setAiSuggestionsModalOpen(true);
    } catch (err: any) {
      setAiError(err.message || 'AI generation failed');
    } finally {
      setIsGeneratingAi(false);
    }
  };

  const handleApplySelectedAiTags = async () => {
    if (!aiSuggestions) return;
    setIsApplyingTags(true);
    try {
      const search_seeds = aiSuggestions.search_seeds.filter((s) => selectedSeeds[s.term]).map((s) => s.term);
      const target_keywords = aiSuggestions.target_keywords.filter((k) => selectedKeywords[k.keyword]).map((k) => k.keyword);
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
        const nextCfg = { ...config, niche: data.config };
        setConfig(nextCfg);
        setSavedConfigSnapshot(JSON.stringify(nextCfg));
      }
      if (data.updated_seed_profile_id) {
        fetchSeedProfiles();
        fetchDevices();
      }
      setApplySuccessMsg(
        `Added ${data.added_seeds?.length || 0} search seeds & ${data.added_keywords?.length || 0} keywords.`
      );
      setTimeout(() => {
        setAiSuggestionsModalOpen(false);
        setApplySuccessMsg(null);
      }, 1400);
    } catch (err: any) {
      setAiError(err.message || 'Failed to apply tags');
    } finally {
      setIsApplyingTags(false);
    }
  };

  const showDeviceLayout = activeSection !== 'fleet' && activeSection !== 'niche_library';
  const unconfiguredDevices = devices.filter((d) => d.device_id !== 'default' && !d.wda_alive);

  const openAddIphone = (deviceId?: string) => {
    setAddIphoneTargetId(deviceId);
    setAddIphoneOpen(true);
  };

  return (
    <div className="min-h-screen bg-[#090a0f] text-slate-100 flex font-sans">
      {/* Left Navigation Sidebar */}
      <Sidebar
        activeSection={activeSection}
        devices={devices}
        selectedDeviceId={selectedDevice?.device_id || selectedDeviceId}
        selectedAccountId={selectedAccount?.account_id || selectedAccountId}
        seedProfilesCount={seedProfiles.length}
        unresolvedFailuresCount={unresolvedFailuresCount}
        isDiscovering={isDiscovering}
        onSelectSection={setActiveSection}
        onSelectDevice={handleSelectDevice}
        onSelectAccount={(did, aid) => {
          if (did !== selectedDeviceId) handleSelectDevice(did);
          handleSelectAccount(aid);
        }}
        onDiscoverDevices={handleDiscoverDevices}
        onOpenDoctor={() => setDoctorOpen(true)}
        onOpenOnboarding={() => setOnboardingOpen(true)}
        onOpenAddIphone={openAddIphone}
      />

      {/* Main Content Area */}
      <div className="flex-1 min-w-0 flex flex-col">
        <TopBar
          device={selectedDevice}
          account={selectedAccount}
          stats={stats}
          warmingStage={activeWarmingStage}
          isConnected={isConnected}
          selectedDuration={selectedDuration}
          isSearching={isSearching}
          busyFlags={{
            testingTags: isTestingTags,
            testingSwipe: isTestingSwipe,
            testingComment: isTestingComment,
            closingApp: isClosingApp,
            recoveringFeed: isRecoveringFeed,
          }}
          onDurationChange={setSelectedDuration}
          onStart={() => handleStart()}
          onPause={() => handlePause()}
          onResume={() => handleResume()}
          onStop={() => handleStop()}
          onOpenDoctor={() => setDoctorOpen(true)}
          onTestTags={handleTestTags}
          onTestSwipe={handleTestSwipe}
          onTestLike={handleTestLike}
          onTestComment={handleTestComment}
          onRecoverFeed={handleRecoverFeed}
          onCloseApp={handleCloseApp}
        />

        {/* Non-blocking Setup Prompt Banner when Any Detected iPhone Needs Setup */}
        {unconfiguredDevices.length > 0 && (
          <div className="bg-amber-500/10 border-b border-amber-500/25 px-5 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2 text-amber-200">
              <Sparkles className="w-4 h-4 text-amber-400 flex-shrink-0" />
              <span>
                <strong>{formatDeviceDisplayName(unconfiguredDevices[0])} needs setup.</strong> Install &amp; start Phone Bridge automatically in 1 click.
              </span>
            </div>
            <button
              type="button"
              onClick={() => openAddIphone(unconfiguredDevices[0].device_id)}
              className="px-3.5 py-1 rounded-lg bg-amber-500 hover:bg-amber-400 text-black font-semibold transition cursor-pointer"
            >
              Set Up iPhone
            </button>
          </div>
        )}

        {/* Non-blocking Setup Prompt Banner when No Phone Bridge is Online */}
        {!isConnected && unconfiguredDevices.length === 0 && !setupBannerDismissed && (
          <div className="bg-indigo-500/10 border-b border-indigo-500/25 px-5 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2 text-indigo-200">
              <Sparkles className="w-4 h-4 text-indigo-400 flex-shrink-0" />
              <span>
                <strong>Phone Bridge is offline.</strong> Follow the 2-minute setup checklist to connect your iPhone over USB.
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setOnboardingOpen(true)}
                className="px-3 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-semibold transition cursor-pointer"
              >
                Open Setup Guide
              </button>
              <button
                type="button"
                aria-label="Dismiss setup banner"
                onClick={() => {
                  setSetupBannerDismissed(true);
                  localStorage.setItem('wf_setup_banner_dismissed', '1');
                }}
                className="p-1 rounded-lg text-slate-400 hover:text-white cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}

        {/* Security Challenge Banner */}
        {stats.state === 'CAPTCHA_HALTED' && (
          <div className="bg-amber-500/12 border-b border-amber-500/35 px-5 py-3 flex flex-wrap items-center justify-between gap-3 text-amber-200 text-xs">
            <div className="flex items-center gap-2.5">
              <AlertTriangle className="w-4 h-4 text-amber-400 flex-shrink-0" />
              <span>
                <strong>Verification Check Detected:</strong> Warming is safely paused. Solve it on your iPhone or tap directly on the Live Screen mirror, then resume.
              </span>
            </div>
            <button
              type="button"
              onClick={() => handleResume()}
              className="px-3.5 py-1.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-black font-semibold transition cursor-pointer"
            >
              I Solved It — Resume
            </button>
          </div>
        )}

        {/* Main View Router */}
        <main className="flex-1 p-5 max-w-[1440px] w-full mx-auto">
          {activeSection === 'fleet' ? (
            <FleetOverview
              devices={devices}
              screens={deviceScreens}
              selectedDuration={selectedDuration}
              wdaLaunching={wdaLaunching}
              onOpenDevice={(did) => {
                handleSelectDevice(did);
                setActiveSection('live');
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
          ) : activeSection === 'niche_library' ? (
            <SeedProfilesManager
              profiles={seedProfiles}
              devices={devices}
              initialSelectedProfileId={managingProfileId}
              onRefreshAll={refreshAllSeedState}
              onJumpToAccount={(did, aid) => {
                handleSelectDevice(did);
                handleSelectAccount(aid);
                setActiveSection('seeding');
              }}
            />
          ) : (
            <div className="space-y-5">
              {/* OCR Tag Scan Result Banner */}
              {tagTestResult && (
                <div
                  className={`p-4 rounded-2xl border flex flex-col gap-2 ${
                    tagTestResult.is_niche
                      ? 'bg-indigo-500/10 border-indigo-500/35 text-indigo-100'
                      : 'bg-[#10121b] border-white/10 text-slate-300'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-xs font-semibold">
                      {tagTestResult.is_niche ? (
                        <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                      ) : (
                        <XCircle className="w-4 h-4 text-amber-400" />
                      )}
                      <span>
                        {tagTestResult.is_niche
                          ? `Niche match found: ${tagTestResult.matched_keywords.join(', ')}`
                          : 'No target keywords detected on the current screen.'}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => setTagTestResult(null)}
                      className="text-xs text-slate-400 hover:text-white cursor-pointer"
                    >
                      Dismiss
                    </button>
                  </div>
                  {(tagTestResult.caption || tagTestResult.full_text) && (
                    <div className="p-2.5 rounded-xl bg-black/40 border border-white/6 text-[11px] font-mono text-slate-300 max-h-20 overflow-y-auto">
                      {tagTestResult.caption || tagTestResult.full_text}
                    </div>
                  )}
                </div>
              )}

              {/* Split Workspace: Phone Mirror (Left) + Active Section (Right) */}
              {showDeviceLayout && (
                <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
                  {/* Left: Interactive Phone Mirror */}
                  <div className="xl:col-span-4 xl:sticky xl:top-20">
                    <PhoneMirrorPanel
                      screenB64={screenB64}
                      stats={stats}
                      feedLabel={activePlatformMeta.feedLabel}
                      fypOcrEnabled={Boolean(config?.warming?.fyp_ocr_enabled)}
                      autoMirror={autoMirror}
                      isFetchingScreen={isFetchingScreen}
                      isSearching={isSearching}
                      activeSearchTerm={activeSearchTerm}
                      onToggleAutoMirror={() => setAutoMirror((v) => !v)}
                      onRefreshScreen={() => fetchScreen()}
                      onSkip={handleSkip}
                      onTriggerSearch={() => handleTriggerSearch()}
                      onRemoteTouch={handleRemoteTouch}
                    />
                  </div>

                  {/* Right: Active Workspace View */}
                  <div className="xl:col-span-8 min-w-0 space-y-5">
                    {activeSection === 'live' && (
                      <>
                        {selectedDevice && (
                          <AccountManager
                            device={selectedDevice}
                            selectedAccountId={selectedAccount?.account_id || selectedAccountId}
                            seedProfiles={seedProfiles}
                            switchingAccountId={switchingAccountId}
                            switchFeedback={switchFeedback}
                            onSelectAccount={handleSelectAccount}
                            onSwitchNow={(aid) => handleSwitchAccountOnDevice(selectedDevice.device_id, aid)}
                            onAddAccount={handleAddAccount}
                            onToggleAccountEnabled={handleToggleAccountEnabled}
                            onDeleteAccount={handleDeleteAccount}
                            onRunAllSequentially={() =>
                              handleRunAllAccountsSequentially(selectedDevice.device_id)
                            }
                          />
                        )}
                        <LiveWorkspaceTab
                          stats={stats}
                          account={selectedAccount}
                          config={config}
                          platformMeta={activePlatformMeta}
                          warmingStage={activeWarmingStage}
                          activityLogs={activityLogs}
                        />
                      </>
                    )}

                    {activeSection === 'seeding' && (
                      <SeedingTab
                        config={config}
                        stats={stats}
                        account={selectedAccount}
                        platformMeta={activePlatformMeta}
                        warmingStage={activeWarmingStage}
                        seedProfiles={seedProfiles}
                        activeSeedProfile={activeSeedProfile}
                        activeSeedSource={activeSeedSource}
                        isUpdatingSeedProfile={isUpdatingSeedProfile}
                        isSearching={isSearching}
                        activeSearchTerm={activeSearchTerm}
                        aiState={{
                          scope: aiScope,
                          apiKey: aiOpenAiKey,
                          model: aiModel,
                          isGenerating: isGeneratingAi,
                          isExporting: isExportingPrompt,
                          copiedPrompt,
                          error: aiError,
                        }}
                        onUpdateConfigAndSave={(updated) => {
                          setConfig(updated);
                          handleSaveConfig(updated);
                        }}
                        onOpenStageConfig={() => {
                          setActiveSection('strategy');
                          setTimeout(() => {
                            document
                              .getElementById('warming-stages-section')
                              ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                          }, 60);
                        }}
                        onAssignSeedProfile={handleAssignSeedProfile}
                        onSaveSeedsAsProfile={handleSaveCurrentSeedsAsProfile}
                        onOpenNicheLibrary={(pid) => {
                          setManagingProfileId(pid || '');
                          setActiveSection('niche_library');
                        }}
                        onInstallStarterPack={handleInstallStarterPack}
                        onAddSeedTerms={handleAddSeedTerms}
                        onRemoveSeedTerm={handleRemoveSeedTerm}
                        onClearAllSeedTerms={handleClearAllSeedTerms}
                        onTriggerSearch={handleTriggerSearch}
                        onStop={() => handleStop()}
                        onAddKeywords={handleAddKeywords}
                        onRemoveKeyword={handleRemoveKeyword}
                        onClearAllKeywords={handleClearAllKeywords}
                        onAiScopeChange={setAiScope}
                        onAiKeyChange={(k) => {
                          setAiOpenAiKey(k);
                          localStorage.setItem('click_it_openai_key', k.trim());
                        }}
                        onAiModelChange={setAiModel}
                        onCopyLlmPrompt={handleCopyLlmPrompt}
                        onDownloadLlmPromptJson={handleDownloadLlmPromptJson}
                        onGenerateWithAi={handleGenerateWithAi}
                        onClearAiError={() => setAiError(null)}
                      />
                    )}

                    {activeSection === 'strategy' && (
                      <StrategyAndSafetyTab
                        config={config}
                        isDirty={isConfigDirty}
                        isSaving={isSavingConfig}
                        account={selectedAccount}
                        device={selectedDevice}
                        platformMeta={activePlatformMeta}
                        warmingStage={activeWarmingStage}
                        onChangeConfig={setConfig}
                        onSaveConfig={() => handleSaveConfig()}
                        onDiscardChanges={handleDiscardConfig}
                        onSaveStagesAsDefault={handleSaveStagesAsDefault}
                        onResetStagesToDefaults={handleResetStagesToDefaults}
                      />
                    )}

                    {activeSection === 'analytics' && (
                      <AnalyticsTab
                        summary={analyticsSummary}
                        trends={analyticsTrends}
                        sessions={sessionsList}
                        expandedSessionId={expandedSessionId}
                        sessionDetails={sessionDetails}
                        scope={analyticsScope}
                        platformFilter={analyticsPlatform}
                        isLoading={isLoadingAnalytics}
                        isLoadingDetail={isLoadingSessionDetail}
                        scopeQuery={getScopeQuery()}
                        onChangeScope={setAnalyticsScope}
                        onChangePlatform={setAnalyticsPlatform}
                        onRefresh={fetchAnalyticsData}
                        onToggleExpandSession={handleToggleExpandSession}
                        onDeleteSession={handleDeleteSession}
                        onClearAllSessions={handleClearAllSessions}
                      />
                    )}

                    {activeSection === 'diagnostics' && (
                      <FailureReportsPanel
                        selectedDeviceId={selectedDeviceId}
                        selectedAccountId={selectedAccountId}
                        refreshNonce={failureRefreshNonce}
                        onSummaryChange={(s) => setUnresolvedFailuresCount(Number(s.unresolved || 0))}
                      />
                    )}
                  </div>
                </div>
              )}
            </div>
          )}
        </main>
      </div>

      {/* Native <dialog> Modals */}
      <ConnectionDoctorModal
        open={doctorOpen}
        devices={devices}
        wdaLaunching={wdaLaunching}
        onClose={() => setDoctorOpen(false)}
        onDiscoverDevices={handleDiscoverDevices}
        onLaunchWda={handleLaunchWda}
        onConnectWifi={handleConnectWifi}
      />

      <OnboardingWizard
        open={onboardingOpen}
        devices={devices}
        wdaLaunching={wdaLaunching}
        onClose={() => setOnboardingOpen(false)}
        onDiscoverDevices={handleDiscoverDevices}
        onLaunchWda={handleLaunchWda}
        onConnectWifi={handleConnectWifi}
        onInstallStarterPack={handleInstallStarterPack}
        onTestSwipe={handleTestSwipe}
        onStartWarming={() => handleStart()}
      />

      <AddIphoneModal
        open={addIphoneOpen}
        initialDeviceId={addIphoneTargetId}
        devices={devices}
        onClose={() => setAddIphoneOpen(false)}
        onDiscoverDevices={handleDiscoverDevices}
        onLaunchWda={handleLaunchWda}
        onSelectDeviceAndOpen={(did) => {
          handleSelectDevice(did);
          setActiveSection('live');
        }}
        onAddFirstAccount={async (did, handle, platform) => {
          const res = await fetch(`/api/devices/${encodeURIComponent(did)}/accounts`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ handle, platform }),
          });
          if (res.ok) {
            const data = await res.json();
            await fetchDevices();
            if (data.account?.account_id) handleSelectAccount(data.account.account_id);
            toast({ tone: 'success', title: `Added @${handle.replace(/^@/, '')}` });
          }
        }}
      />

      <AiSuggestionsModal
        open={aiSuggestionsModalOpen}
        suggestions={aiSuggestions}
        selectedSeeds={selectedSeeds}
        selectedKeywords={selectedKeywords}
        isApplying={isApplyingTags}
        applySuccessMsg={applySuccessMsg}
        onToggleSeed={(term, checked) => setSelectedSeeds((prev) => ({ ...prev, [term]: checked }))}
        onToggleAllSeeds={() => {
          if (!aiSuggestions) return;
          const all = aiSuggestions.search_seeds.every((s) => selectedSeeds[s.term]);
          const next = { ...selectedSeeds };
          aiSuggestions.search_seeds.forEach((s) => (next[s.term] = !all));
          setSelectedSeeds(next);
        }}
        onToggleKeyword={(kw, checked) => setSelectedKeywords((prev) => ({ ...prev, [kw]: checked }))}
        onToggleAllKeywords={() => {
          if (!aiSuggestions) return;
          const all = aiSuggestions.target_keywords.every((k) => selectedKeywords[k.keyword]);
          const next = { ...selectedKeywords };
          aiSuggestions.target_keywords.forEach((k) => (next[k.keyword] = !all));
          setSelectedKeywords(next);
        }}
        onApply={handleApplySelectedAiTags}
        onClose={() => setAiSuggestionsModalOpen(false)}
      />
    </div>
  );
}

export default function App() {
  return (
    <ToastProvider>
      <ConfirmProvider>
        <DashboardShell />
      </ConfirmProvider>
    </ToastProvider>
  );
}
