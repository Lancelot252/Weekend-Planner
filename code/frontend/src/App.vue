<script setup>
import { computed, onMounted, ref } from 'vue';
import AmapMapView from './components/AmapMapView.vue';
import {
  ACCOUNT_DEFAULT_PARTY_SIZE,
  ACCOUNT_DEFAULT_PROMPTS,
  ACCOUNT_QUICK_PROMPTS,
  AUTH_API_ENABLED,
  AUTH_SESSION_KEY,
  CITY_SOURCE_KEY,
  DAY_MS,
  DEFAULT_ACCOUNT_PROMPT,
  DEFAULT_QUICK_PROMPTS,
  DEFAULT_USER_ID,
  DISTRICT_ALL_VALUE,
  DISTRICT_SOURCE_KEY,
  EMAIL_ACCOUNT_PATTERN,
  ONBOARDING_QUESTIONS,
  PLAN_TREE_FIRST_POLL_DELAY_MS,
  PLAN_TREE_POLL_INTERVAL_MS,
  PLANNING_DATE_WINDOW_DAYS,
  PRESET_ACCOUNT_PASSWORDS,
  RESERVED_MEMORY_API_ENABLED,
  SCENE_DEFAULT_PARTY_SIZE,
  TRIP_FEEDBACK_TAGS,
  WEATHER_SOURCE_KEY,
  fallbackCitySources,
  screenNames
} from './config/appDefaults.js';
import { API, isEndpointUnavailable } from './services/api.js';
import { mergeExecutionResult } from './utils/executionResultMerge.js';

function readStoredAuthRouteState() {
  const raw = window.sessionStorage.getItem(AUTH_SESSION_KEY);
  if (!raw) {
    return {
      isLoggedIn: false,
      requiresOnboarding: false
    };
  }
  try {
    const session = JSON.parse(raw);
    return {
      isLoggedIn: Boolean(session?.isLoggedIn && session?.user_id),
      requiresOnboarding: Boolean(session?.isLoggedIn && session?.requires_onboarding)
    };
  } catch {
    window.sessionStorage.removeItem(AUTH_SESSION_KEY);
    return {
      isLoggedIn: false,
      requiresOnboarding: false
    };
  }
}

function resolveAccessibleScreen(target, accessState = {
  isLoggedIn: authState.value.isLoggedIn,
  requiresOnboarding: authState.value.requires_onboarding
}) {
  const safeTarget = screenNames.has(target) ? target : 'home';
  if (accessState.requiresOnboarding && safeTarget !== 'onboarding') return 'onboarding';
  if (!accessState.isLoggedIn && safeTarget !== 'memory') return 'memory';
  return safeTarget;
}

const initialRouteAccessState = readStoredAuthRouteState();
const requestedScreen = new URLSearchParams(window.location.search).get('screen') || 'home';
const normalizedRequestedScreen = requestedScreen === 'risk' ? 'execution' : requestedScreen;
const screen = ref(resolveAccessibleScreen(normalizedRequestedScreen, initialRouteAccessState));
if (requestedScreen === 'risk' || screen.value !== requestedScreen) {
  window.history.replaceState(null, '', `?screen=${screen.value}`);
}
const timelineRevealCount = ref(5);
const isPlanning = ref(false);
const isExecuting = ref(false);
const apiError = ref('');
const authError = ref('');
const registerError = ref('');
const onboardingError = ref('');
const isAuthSubmitting = ref(false);
const planResponse = ref(null);
const clarificationAnswers = ref({});
const clarificationCustomInputs = ref({});
const clarificationQuestionIndex = ref(0);
const clarificationRound = ref(0);
const executionStatus = ref(null);
const executionResult = ref(null);
const selectedExecutionDetail = ref(null);
const executionDecisionSelections = ref({});
const selectedCandidateId = ref(null);
const fallbackCandidateIndex = ref(0);
const currentNodeIndex = ref(3);
const selectedAlternativeKey = ref('');
const expandedTimelineOptionIndex = ref(-1);
const manualTimelineMode = ref(false);
const confirmedStepKeys = ref(new Set());
const replacedDinnerTitle = ref('');
const activePanel = ref('');
const toastMessage = ref('');
const toastLeaving = ref(false);
const shareMessage = ref('');
const selectedActionIndexes = ref(new Set(Array.from({ length: 12 }, (_, index) => index)));
const selectedTransportModes = ref({});
const deferredExecutionTitles = ref(new Set());
const externalDecisionDialog = ref(null);
const pendingExternalConfirmMode = ref('');
const executionSortDesc = ref(false);
const generatingNodeIds = ref(new Set());
const backgroundTask = ref(null);
const debugEnabled = ref(false);
const debugEvents = ref([]);
const quickSettingsExpanded = ref(false);
const selectedPreferenceIndexes = ref({ food: [], activity: [] });
const treeNodesMap = ref({});
const planTreePollActive = ref(false);
const authState = ref({
  isLoggedIn: false,
  user_id: '',
  account: '',
  display_name: '',
  avatar_text: '',
  account_style_label: '',
  region: 'guangzhou',
  district: 'tianhe',
  city_name: '',
  district_name: '',
  joined_at: '',
  access_token: '',
  requires_onboarding: false
});
const loginForm = ref({
  account: '',
  password: ''
});
const registerForm = ref({
  display_name: '',
  account: '',
  password: ''
});
const presetAccounts = ref([]);
const styleState = ref({
  distance: 70,
  surprise: 45,
  queue: 25
});
const behaviorProfile = ref({
  code: 'QFNA',
  type_name: '稳行策划型',
  confidence: 50,
  summary: '稳行策划型：偏安静、重稳妥、重近场、低等待',
  matching_hint: '当前请求优先，画像仅用于同分方案微调',
  evidence: ['default cold start'],
  axes: [
    { key: 'social_energy', label: '社交能量', low_label: '安静独处', high_label: '社交同行', value: 35 },
    { key: 'novelty_seeking', label: '探索偏好', low_label: '熟悉稳妥', high_label: '探索新鲜', value: 45 },
    { key: 'mobility_flex', label: '移动弹性', low_label: '近场省力', high_label: '跨区移动', value: 35 },
    { key: 'friction_tolerance', label: '摩擦容忍', low_label: '低等待低复杂', high_label: '可排队可折腾', value: 25 }
  ]
});
const preferenceTags = ref({
  food: ['日料', '粤菜', '低脂', '少排队'],
  activity: ['亲子', '室内', '短距离', '新鲜感适中']
});
const memoryHistory = ref([
  '上次反馈：餐厅等位太久',
  '近 3 次选择短距离亲子活动',
  '孩子喜欢互动类场馆'
]);
const onboardingAnswers = ref({});
const onboardingQuestionIndex = ref(0);
const editingHistoryIndex = ref(-1);
const memoryHistoryIds = ref(['history-0', 'history-1', 'history-2']);
const memoryHistoryMetadata = ref([{}, {}, {}]);
const memoryProfileUserId = ref(DEFAULT_USER_ID);
const historyDraft = ref('');
const memoryTrips = ref([]);
const selectedMemoryTrip = ref(null);
const activeFeedbackMemorySection = ref('reviews');
const selectedFeedbackMemoryItem = ref(null);
const isLoadingMemoryTrips = ref(false);
const isSavingTripFeedback = ref(false);
const tripFeedbackDraft = ref({
  rating: 0,
  tags: [],
  comment: ''
});
const activeSetting = ref(null);
const customSettingValue = ref('');
const formState = ref({
  raw_text: '',
  target_date: dateKeyForOffset(0),
  start_time: '',
  duration_hours: 5,
  party_size: ACCOUNT_DEFAULT_PARTY_SIZE.family_demo,
  location: '',
  max_distance_km: '',
  budget_level: '',
  time_pressure: '',
  weather_source: window.localStorage.getItem(WEATHER_SOURCE_KEY) || 'demo'
});
const explicitFormFields = ref(new Set());
const citySources = ref(fallbackCitySources());
const selectedCitySourceId = ref(window.localStorage.getItem(CITY_SOURCE_KEY) || 'guangzhou');
const selectedDistrictId = ref(window.localStorage.getItem(DISTRICT_SOURCE_KEY) || 'tianhe');
const promptWasAutoPreset = ref(true);
const preferenceState = ref({
  indoor: 'indoor',
  dinner: 'light',
  memoryPaused: false,
  localOnly: true
});
const weatherState = ref({
  status: 'idle',
  forecast: null,
  error: '',
  lastKey: ''
});
let timelineRevealTimer;
let styleSyncTimer;
let planTreePollTimer;
let weatherRefreshTimer;

function startOfLocalDay(date = new Date()) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

function toDateKey(date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

function dateKeyForOffset(offset = 0) {
  return toDateKey(new Date(startOfLocalDay().getTime() + Number(offset || 0) * DAY_MS));
}

function parseDateKey(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value || ''))) return null;
  const [year, month, day] = String(value).split('-').map(Number);
  const date = new Date(year, month - 1, day);
  if (date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day) return null;
  return date;
}

function dateOffsetFromToday(value) {
  const date = parseDateKey(value);
  if (!date) return null;
  return Math.round((startOfLocalDay(date).getTime() - startOfLocalDay().getTime()) / DAY_MS);
}

function normalizeTargetDate(value = formState.value.target_date) {
  const offset = dateOffsetFromToday(value);
  if (offset === null || offset < 0 || offset > PLANNING_DATE_WINDOW_DAYS) return dateKeyForOffset(0);
  return toDateKey(startOfLocalDay(parseDateKey(value)));
}

function weekendDateKey() {
  const today = startOfLocalDay();
  const day = today.getDay();
  const daysUntilSaturday = (6 - day + 7) % 7;
  const offset = Math.min(daysUntilSaturday || 1, PLANNING_DATE_WINDOW_DAYS);
  return dateKeyForOffset(offset);
}

function dateDisplayLabel(value) {
  const normalized = normalizeTargetDate(value);
  const offset = dateOffsetFromToday(normalized);
  if (offset === 0) return '今天';
  if (offset === 1) return '明天';
  const date = parseDateKey(normalized);
  const weekday = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][date.getDay()];
  return `${date.getMonth() + 1}月${date.getDate()}日 ${weekday}`;
}

function dateSettingOptions() {
  return [
    { label: '今天', value: dateKeyForOffset(0) },
    { label: '明天', value: dateKeyForOffset(1) },
    { label: '本周末', value: weekendDateKey() }
  ];
}

const settingConfig = {
  target_date: {
    title: '选择计划日期',
    subtitle: '支持未来 14 天内提前规划，天气会同步刷新',
    inputType: 'date',
    placeholder: '选择未来 14 天内日期',
    custom: true,
    options: dateSettingOptions()
  },
  start_time: {
    title: '选择出发时间',
    subtitle: '会影响可安排的活动时长和晚餐时间',
    inputType: 'time',
    placeholder: '自定义时间，例如 15:30',
    custom: true,
    options: [
      { label: '不限定', value: '' },
      { label: '10:00', value: '10:00' },
      { label: '14:00', value: '14:00' },
      { label: '15:30', value: '15:30' },
      { label: '18:00', value: '18:00' }
    ]
  },
  party_size: {
    title: '选择同行人数',
    subtitle: '用于估算门票、餐厅座位和打车方案',
    inputType: 'number',
    placeholder: '自定义人数',
    custom: true,
    options: [
      { label: '不限定', value: '' },
      { label: '1人', value: 1 },
      { label: '2人', value: 2 },
      { label: '3人', value: 3 },
      { label: '4人', value: 4 }
    ]
  },
  city_source: {
    title: '选择广州演示区域',
    subtitle: '切换后会同步刷新账号地区、天气和规划数据来源',
    inputType: 'text',
    placeholder: '',
    custom: false,
    options: []
  },
  district_source: {
    title: '选择区',
    subtitle: '选择不限定区时，后端会在当前城市全范围内决策',
    inputType: 'text',
    placeholder: '',
    custom: false,
    options: []
  },
  location: {
    title: '选择活动区域',
    subtitle: '优先围绕该区域推荐短距离路线',
    inputType: 'text',
    placeholder: '自定义商圈或区域',
    custom: true,
    options: [
      { label: '不限定', value: '' },
      { label: '珠江新城', value: '珠江新城' },
      { label: '北京路', value: '北京路' },
      { label: '万博', value: '万博' },
      { label: '广州塔', value: '广州塔' },
      { label: '白云山', value: '白云山' }
    ]
  },
  max_distance_km: {
    title: '选择可接受距离',
    subtitle: '距离越短，路线越稳，但候选范围会变少',
    inputType: 'number',
    placeholder: '自定义公里数',
    custom: true,
    options: [
      { label: '不限定', value: '' },
      { label: '3km', value: 3 },
      { label: '5km', value: 5 },
      { label: '8km', value: 8 },
      { label: '12km', value: 12 }
    ]
  },
  budget_level: {
    title: '选择预算范围',
    subtitle: '预算会影响餐厅、活动门票和交通组合',
    inputType: 'text',
    placeholder: '',
    custom: false,
    options: [
      { label: '不限定', value: '' },
      { label: '轻预算', value: 'low' },
      { label: '中等预算', value: 'medium' },
      { label: '高预算', value: 'high' }
    ]
  },
  time_pressure: {
    title: '选择时间紧张度',
    subtitle: '用于控制节点间留白和转场节奏',
    inputType: 'text',
    placeholder: '',
    custom: false,
    options: [
      { label: '不限定', value: '' },
      { label: '适中', value: 'normal' },
      { label: '可以稍微紧一些', value: 'tight' },
      { label: '可以松弛一些', value: 'relaxed' }
    ]
  },
  weather_source: {
    title: '天气数据源',
    subtitle: '切换前端天气展示与规划决策使用的天气上下文来源',
    inputType: 'text',
    placeholder: '',
    custom: false,
    options: [
      { label: 'Demo 模式', value: 'demo' },
      { label: '高德 API', value: 'amap' }
    ]
  }
};

const budgetLabel = computed(() => ({
  low: '轻预算',
  medium: '中等预算',
  high: '高预算'
})[formState.value.budget_level] || '未设置');
const timePressureLabel = computed(() => ({
  normal: '适中',
  tight: '稍微紧一些',
  relaxed: '松弛一些'
})[formState.value.time_pressure] || '未设置');
const selectedDateLabel = computed(() => dateDisplayLabel(formState.value.target_date));
const quickSettingRows = computed(() => [
  { key: 'target_date', icon: 'calendar', label: '日期', display: selectedDateLabel.value },
  { key: 'start_time', icon: 'clock', label: '时间', display: formState.value.start_time || '未设置' },
  { key: 'party_size', icon: 'people', label: '人数', display: formState.value.party_size ? `${formState.value.party_size}人` : '未设置' },
  { key: 'city_source', icon: 'pin', label: '城市', display: selectedCitySource.value?.city_name || currentRegion.value },
  { key: 'district_source', icon: 'pin', label: '区', display: currentDistrictName.value },
  { key: 'location', icon: 'pin', label: '区域', display: formState.value.location || '未设置' },
  { key: 'max_distance_km', icon: 'target', label: '距离', display: formState.value.max_distance_km ? `${formState.value.max_distance_km}km` : '未设置' },
  { key: 'budget_level', icon: 'wallet', label: '预算', display: budgetLabel.value },
  { key: 'time_pressure', icon: 'hourglass', label: '紧张度', display: timePressureLabel.value },
  { key: 'weather_source', icon: 'weather', label: '天气源', display: formState.value.weather_source === 'amap' ? '高德 API' : 'Demo' }
]);
const collapsedQuickSettingKeys = ['target_date', 'start_time', 'party_size', 'district_source'];
const collapsedQuickSettingRows = computed(() => (
  quickSettingRows.value.filter((row) => collapsedQuickSettingKeys.includes(row.key))
));
const promptPlaceholder = computed(() => defaultPromptForAccount());
const accountQuickPrompts = computed(() => (
  ACCOUNT_QUICK_PROMPTS[authState.value.account] || DEFAULT_QUICK_PROMPTS
));
const currentUserId = computed(() => authState.value.user_id || DEFAULT_USER_ID);
const selectedCitySource = computed(() => (
  citySources.value.find((source) => source.source_id === selectedCitySourceId.value)
  || citySources.value[0]
  || fallbackCitySources()[0]
));
const cityDistricts = computed(() => selectedCitySource.value?.districts || []);
const selectedDistrictMeta = computed(() => (
  cityDistricts.value.find((item) => item.district === selectedDistrictId.value)
  || cityDistricts.value[0]
  || fallbackCitySources()[0].districts[0]
));
const currentRegion = computed(() => selectedCitySource.value?.region || authState.value.region || 'guangzhou');
const currentDistrict = computed(() => selectedDistrictMeta.value?.district || selectedDistrictId.value || 'tianhe');
const authRegionLabel = computed(() => (
  selectedDistrictMeta.value?.display_name
  || `${selectedCitySource.value?.city_name || '广州'}${selectedDistrictMeta.value?.district_name || ''}`
  || `${currentRegion.value}/${currentDistrict.value}`
));
const activeSettingConfig = computed(() => activeSetting.value ? settingConfigFor(activeSetting.value) : null);
const currentBehaviorStyle = computed(() => behaviorProfile.value.type_name || authState.value.account_style_label || '本地记忆');
const behaviorAxes = computed(() => Array.isArray(behaviorProfile.value.axes) ? behaviorProfile.value.axes : []);
const behaviorEvidence = computed(() => (
  Array.isArray(behaviorProfile.value.evidence) && behaviorProfile.value.evidence.length
    ? behaviorProfile.value.evidence
    : ['基于账号偏好、风格滑块和历史反馈综合计算']
));
const behaviorEvidenceDisplayItems = computed(() => {
  const internalPattern = /scene_bias|surprise=|偏好安静\/独处活动|^[a-z_]+=|^[a-z_]+:/iu;
  return behaviorEvidence.value
    .map(cleanUserVisibleText)
    .filter((item) => item && !internalPattern.test(item));
});
const currentAvatarText = computed(() => authState.value.avatar_text || '闲');
const currentDisplayName = computed(() => authState.value.display_name || authState.value.account || currentUserId.value);
const currentAccountLabel = computed(() => authState.value.account || currentUserId.value || '未设置邮箱');
const currentAccountStyle = computed(() => authState.value.account_style_label || '本地记忆');
const currentDistrictName = computed(() => (
  selectedDistrictId.value === DISTRICT_ALL_VALUE
    ? (selectedDistrictMeta.value?.display_name || `${selectedCitySource.value?.city_name || '广州'}全城`)
    :
  selectedDistrictMeta.value?.district_name
    ? `${selectedCitySource.value?.city_name || '广州'}${selectedDistrictMeta.value.district_name}`
    :
  authState.value.city_name && authState.value.district_name
    ? `${authState.value.city_name}${authState.value.district_name}`
    : authRegionLabel.value
));
const weatherSourceMode = computed(() => (formState.value.weather_source === 'amap' ? 'amap' : 'demo'));
const weatherProviderLabel = computed(() => (
  weatherSourceMode.value === 'amap' ? '高德 API' : 'Demo'
));
const weatherSourceDisplayLabel = computed(() => {
  const provider = String(weatherState.value.forecast?.weather_provider || '');
  if (provider.startsWith('amap')) return '高德 API';
  if (provider.startsWith('demo')) return 'Demo 模式';
  if (weatherSourceMode.value === 'amap') return '高德 API';
  return 'Demo 模式';
});
const weatherCurrent = computed(() => weatherState.value.forecast?.current || {});
const weatherRiskLabel = computed(() => ({
  low: '低风险',
  medium: '中风险',
  high: '高风险'
})[weatherState.value.forecast?.risk_level] || '待评估');
const weatherRiskClass = computed(() => `risk-${weatherState.value.forecast?.risk_level || 'pending'}`);
const weatherAdviceText = computed(() => {
  const advice = weatherState.value.forecast?.planning_advice;
  if (Array.isArray(advice) && advice.length) return advice.slice(0, 2).join('；');
  if (weatherState.value.status === 'error') return '天气接口暂不可用，计划仍会继续生成。';
  if (weatherState.value.status === 'loading') return '正在根据日期、区域和出发时间刷新天气建议。';
  return '天气建议会在选择日期、时间或区域后自动更新。';
});
const weatherConditionText = computed(() => weatherCurrent.value.condition || '待加载');
const weatherTemperatureText = computed(() => {
  const value = weatherCurrent.value.temperature_c;
  return value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value)) ? `${Number(value)}℃` : '温度待定';
});
const weatherPrecipitationText = computed(() => {
  const value = weatherCurrent.value.precipitation_probability;
  return value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value)) ? `${Math.round(Number(value) * 100)}%` : '待定';
});
const weatherWindText = computed(() => {
  const value = weatherCurrent.value.wind_level;
  return value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value)) ? `${Number(value)}级` : '待定';
});

const dailyForecast = computed(() => {
  const list = weatherState.value.forecast?.daily_forecast;
  return Array.isArray(list) ? list : [];
});

const clarificationQuestions = computed(() => (
  Array.isArray(planResponse.value?.questions) ? planResponse.value.questions : []
));
const isRuntimeClarification = computed(() => (
  planResponse.value?.status === 'need_clarification'
  && Boolean(planResponse.value?.plan_id)
  && Boolean(planResponse.value?.runtime_clarification)
));
const answeredClarificationCount = computed(() => (
  clarificationQuestions.value.filter((question) => isClarificationQuestionAnswered(question)).length
));
const remainingClarificationCount = computed(() => (
  Math.max(0, clarificationQuestions.value.length - answeredClarificationCount.value)
));
const activeClarificationIndex = computed(() => (
  Math.min(Math.max(0, clarificationQuestionIndex.value), Math.max(0, clarificationQuestions.value.length - 1))
));
const activeClarificationQuestion = computed(() => (
  clarificationQuestions.value[activeClarificationIndex.value] || null
));
const onboardingQuestions = computed(() => ONBOARDING_QUESTIONS);
const answeredOnboardingCount = computed(() => (
  onboardingQuestions.value.filter((question) => Boolean(onboardingAnswers.value[question.id])).length
));
const activeOnboardingIndex = computed(() => (
  Math.min(Math.max(0, onboardingQuestionIndex.value), Math.max(0, onboardingQuestions.value.length - 1))
));
const activeOnboardingQuestion = computed(() => (
  onboardingQuestions.value[activeOnboardingIndex.value] || null
));
const onboardingCompleted = computed(() => (
  onboardingQuestions.value.length > 0 && answeredOnboardingCount.value === onboardingQuestions.value.length
));
const isOnboardingRequired = computed(() => Boolean(authState.value.isLoggedIn && authState.value.requires_onboarding));

const navItems = computed(() => {
  if (!authState.value.isLoggedIn) {
    return [{ id: 'memory', label: '登录', icon: 'user' }];
  }
  if (isOnboardingRequired.value) {
    return [{ id: 'memory', label: '初始化', icon: 'user' }];
  }
  return [
    { id: 'home', label: '首页', icon: 'home' },
    { id: 'candidates', label: '探索', icon: 'compass' },
    { id: 'timeline', label: '行程', icon: 'calendar' },
    { id: 'execution', label: '执行', icon: 'checkbag' },
    { id: 'memory', label: '我的', icon: 'user' }
  ];
});

const activeNav = computed(() => {
  if (screen.value === 'onboarding') return 'memory';
  if (screen.value === 'detail' || screen.value === 'confirm') return 'timeline';
  if (screen.value === 'clarification') return 'candidates';
  return screen.value;
});

const fallbackCandidateCards = [
  {
    title: '亲子乐园 + 轻食晚餐 + 河边散步',
    summary: '动线短，孩子有休息区，晚餐清淡',
    score: 91,
    cost: '约 ¥672',
    nodes: '5 节点',
    risk: '风险低',
    bars: [
      ['人群匹配', 95],
      ['可执行性', 90],
      ['距离交通', 88]
    ],
    selected: true
  },
  {
    title: '科学馆 + 粤菜早晚餐',
    summary: '寓教于乐，馆内互动丰富，餐厅选择多',
    score: 86,
    cost: '约 ¥684',
    nodes: '5 节点',
    risk: '风险低',
    bars: [
      ['人群匹配', 88],
      ['可执行性', 84],
      ['距离交通', 82]
    ]
  },
  {
    title: '公园散步 + 亲子书店',
    summary: '自然放松，书店安静舒适，适合慢节奏',
    score: 82,
    cost: '约 ¥521',
    nodes: '4 节点',
    risk: '风险中',
    warning: '天气风险：傍晚可能降雨，建议备雨具或替换室内节点',
    bars: [
      ['人群匹配', 80],
      ['可执行性', 78],
      ['距离交通', 76]
    ]
  }
];

const fallbackTimelineNodes = [
  { time: ['14:00', '14:25'], icon: '🚗', title: '打车出发', tags: ['交通', '约 25 分钟'], desc: '预计路况顺畅，快速直达亲子乐园。', status: '待确认' },
  { time: ['14:30', '16:30'], icon: '🎠', title: '奇思妙想亲子乐园', tags: ['活动', '室内乐园'], desc: '互动项目丰富，适合亲子畅玩 2 小时。', status: '推荐', price: '¥256' },
  { time: ['16:40', '17:20'], icon: '📖', title: '儿童书店轻逛', tags: ['活动', '步行 8 分钟'], desc: '精选绘本与文创，好逛不赶路。' },
  { time: ['17:30', '18:40'], icon: '🍴', title: '晚餐节点待生成', tags: ['餐厅', '步行 5 分钟'], desc: '后端返回真实餐厅后会替换此占位。', status: '待确认', price: '¥360' },
  { time: ['18:40', '19:00'], icon: '🚗', title: '打车返回', tags: ['交通', '约 20 分钟'], desc: '预计路况顺畅，安全返回。', status: '待确认' }
];

const selectedCandidate = computed(() => {
  if (planResponse.value?.plan_id) {
    const mainIds = planResponse.value?.tree?.main_node_ids || [];
    const firstMainNode = mainIds.length ? treeNodesMap.value[mainIds[0]] : null;
    const rootTitle = treeNodesMap.value[planResponse.value?.tree?.root_node_id || 'n_root']?.title || planResponse.value.root_node?.title;
    return {
      candidate_id: selectedCandidateId.value || 'selected_path',
      title: rootTitle || '当前主链行程',
      summary: firstMainNode?.summary || planResponse.value.root_node?.summary || '主链节点会持续生成并追加到行程页。',
      timeline: planResponse.value.timeline || [],
      actions: planResponse.value.actions || [],
      share_message: planResponse.value.share_message || ''
    };
  }

  const candidates = planResponse.value?.candidates || [];
  const selectedLegacy = candidates.find((item) => item.candidate_id === selectedCandidateId.value) || candidates[0] || null;
  if (selectedLegacy) return selectedLegacy;

  if (planResponse.value?.plan_id) {
    const node = treeNodesMap.value[selectedCandidateId.value]
      || (planResponse.value.depth_1_children || []).find((item) => item.node_id === selectedCandidateId.value)
      || null;
    if (node) {
      return {
        candidate_id: node.node_id,
        title: node.title,
        summary: node.summary || node.direction_hint || '',
        timeline: planResponse.value.timeline || [],
        actions: planResponse.value.actions || [],
        share_message: planResponse.value.share_message || ''
      };
    }
  }

  return null;
});

function isNodeGenerating(nodeId) {
  return generatingNodeIds.value.has(nodeId);
}

function nodeStatusLabel(status) {
  if (status === 'ready') return '可选择';
  if (status === 'failed') return '失败';
  if (status === 'generating') return '生成中';
  return '排队中';
}

function normalizeBar(bar, index = 0) {
  const fallbackLabels = ['å¯æ‰§è¡Œ', 'äº¤é€š', 'è¡¥å…¨'];
  if (Array.isArray(bar)) {
    return {
      label: String(bar[0] || fallbackLabels[index] || 'æŒ‡æ ‡'),
      value: Math.max(0, Math.min(100, Number(bar[1]) || 0))
    };
  }
  if (bar && typeof bar === 'object') {
    return {
      label: String(bar.label || bar.name || fallbackLabels[index] || 'æŒ‡æ ‡'),
      value: Math.max(0, Math.min(100, Number(bar.value ?? bar.score ?? bar.percent) || 0))
    };
  }
  return {
    label: fallbackLabels[index] || 'æŒ‡æ ‡',
    value: Math.max(0, Math.min(100, Number(bar) || 0))
  };
}

function normalizeBars(bars) {
  const source = Array.isArray(bars) ? bars : [];
  return (source.length ? source : [70, 70, 50]).map((bar, index) => normalizeBar(bar, index));
}

function sceneTypeLabel(sceneType) {
  return ({
    family: '家庭',
    friends: '朋友',
    solo: '单人',
    couple: '双人'
  })[sceneType] || '计划';
}

function shortLocationLabel(location) {
  const text = String(location || '').trim();
  if (!text) return '';
  const knownAreas = ['天河', '珠江新城', '越秀', '北京路', '番禺', '万博', '海珠', '广州塔', '白云', '白云山'];
  return knownAreas.find((area) => text.includes(area)) || text;
}

const candidateTopMetrics = computed(() => {
  return quickSettingRows.value.map((row) => `${row.label} ${row.display}`);
});

function treeNode(nodeId, fallback = null) {
  return treeNodesMap.value[nodeId] || fallback || null;
}

function collectSubtreeNodes(rootNode) {
  const result = [];
  const queue = [rootNode].filter(Boolean);
  const seen = new Set();
  while (queue.length) {
    const node = queue.shift();
    if (!node?.node_id || seen.has(node.node_id)) continue;
    seen.add(node.node_id);
    result.push(node);
    for (const childId of node.children_ids || []) {
      const child = treeNode(childId);
      if (child) queue.push(child);
    }
  }
  return result;
}

function selectedPathForRoot(rootNode) {
  const path = [];
  const seen = new Set();
  let current = rootNode;
  while (current?.node_id && !seen.has(current.node_id)) {
    seen.add(current.node_id);
    path.push(current);
    const children = current.children_ids || [];
    if (!children.length) break;
    const selectedIndex = Number(current.selected_child_index ?? 0);
    const nextId = children[selectedIndex] || children[0];
    current = treeNode(nextId);
  }
  return path;
}

function treeMaxDepth() {
  return Number(planResponse.value?.tree?.max_depth ?? 3);
}

function isBackgroundBackfillFinished() {
  return ['done', 'failed', 'partial_failed'].includes(backgroundTask.value?.status);
}

function isBlockingBackfillFailure(task = backgroundTask.value) {
  return task?.status === 'failed' || taskNumber(task?.blocking_failed) > 0;
}

function hasVisibleRouteHydrationWork(task = backgroundTask.value) {
  const required = taskNumber(task?.route_hydration_required);
  if (!required) return false;
  const completed = taskNumber(task?.route_hydration_completed);
  const failed = taskNumber(task?.route_hydration_failed);
  return completed + failed < required;
}

const latestBackgroundError = computed(() => {
  const errors = backgroundTask.value?.errors;
  if (!Array.isArray(errors) || !errors.length) return '';
  const latest = errors[errors.length - 1];
  return latest?.message || String(latest || '');
});

function nodeNeedsMoreChildren(node) {
  if (!node) return false;
  if (isBackgroundBackfillFinished()) return false;
  const depth = Number(node.depth ?? 0);
  return depth < treeMaxDepth() && !(node.children_ids || []).length;
}

function selectedPathGenerationMeta(rootNode) {
  const path = selectedPathForRoot(rootNode);
  const unready = path.filter((item) => item.status && item.status !== 'ready');
  const leaf = path[path.length - 1] || null;
  const waitingForNextLevel = nodeNeedsMoreChildren(leaf);
  const generatingCount = unready.length + (waitingForNextLevel ? 1 : 0);
  const complete = path.length > 0 && generatingCount === 0;
  return {
    path,
    complete,
    generatingCount,
    waitingForNextLevel,
    leaf
  };
}

function mainChainGenerationMeta(mainIds) {
  const path = mainIds.map((nodeId) => treeNode(nodeId)).filter(Boolean);
  const unready = path.filter((item) => item.status && item.status !== 'ready');
  const targetDepth = treeMaxDepth();
  const mainChainReady = planResponse.value?.tree?.status === 'ready';
  const remainingMainCount = Math.max(0, targetDepth - path.length);
  const waitingForNextLevel = !mainChainReady && remainingMainCount > 0 && !isBackgroundBackfillFinished();
  const generatingCount = unready.length + (waitingForNextLevel ? remainingMainCount : 0);
  return {
    path,
    complete: path.length > 0 && mainChainReady && generatingCount === 0,
    generatingCount,
    waitingForNextLevel,
    leaf: path[path.length - 1] || null
  };
}

function nodeTimelineUnitCount(node) {
  return (node.transport_from_parent ? 1 : 0) + (node.step ? 1 : 0);
}

function nodeEstimatedCost(node) {
  return transportEstimatedCost(node.transport_from_parent) + Number(node.step?.estimated_cost || 0);
}

function candidateTreeMeta(node) {
  const rootNode = treeNode(node.node_id, node);
  const pathMeta = selectedPathGenerationMeta(rootNode);
  const path = pathMeta.path;
  const isComplete = pathMeta.complete;
  const timelineCount = path.reduce((total, item) => total + nodeTimelineUnitCount(item), 0);
  const totalCost = path.reduce((total, item) => total + nodeEstimatedCost(item), 0);
  const directChildren = (rootNode.children_ids || []).length;
  return {
    cost: isComplete && totalCost > 0 ? `¥${formatMoneyValue(totalCost)}` : '预算生成中',
    nodes: isComplete && timelineCount > 0
      ? `${timelineCount} 个节点`
      : (directChildren ? `${pathMeta.generatingCount || directChildren} 个节点生成中` : (rootNode.status === 'ready' ? '待生成子节点' : '生成中...')),
    complete: isComplete,
    generatingCount: pathMeta.generatingCount,
    status: isComplete ? 'ready' : (rootNode.status || 'generating')
  };
}

function candidateBadgeLabel(index) {
  return '主链';
}

const candidateCards = computed(() => {
  const candidates = planResponse.value?.candidates || [];
  const depthChildren = planResponse.value?.depth_1_children || [];
  if (planResponse.value?.plan_id) {
    const mainIds = planResponse.value?.tree?.main_node_ids || [];
    const firstNode = mainIds.length ? treeNodesMap.value[mainIds[0]] : null;
    const rootTitle = treeNodesMap.value[planResponse.value?.tree?.root_node_id || 'n_root']?.title || planResponse.value.root_node?.title;
    const generatedCount = mainIds.length;
    const isRunning = backgroundTask.value?.status === 'running';
    const isRetrying = backgroundTask.value?.status === 'retrying';
    const isFailed = isBlockingBackfillFailure();
    return [{
      id: selectedCandidateId.value || firstNode?.node_id || 'selected_path',
      title: rootTitle || '当前主链行程',
      summary: firstNode?.summary || planResponse.value.root_node?.summary || '主链节点会持续生成并追加到行程页。',
      score: isFailed ? 0 : (generatedCount ? 85 : 30),
      cost: timelineCostLabel.value || '预算生成中',
      nodes: isFailed ? '主链生成失败' : (generatedCount ? `${timelineNodes.value.length} 个节点` : '主链生成中'),
      risk: isFailed ? '生成失败' : (isRetrying ? '处理中' : (isRunning ? '生成中' : '当前主链')),
      status: isFailed ? 'failed' : ((isRunning || isRetrying) && !generatedCount ? 'generating' : 'ready'),
      bars: [
        ['行程稳妥', isFailed ? 0 : (generatedCount ? 85 : 40)],
        ['动线便利', isFailed ? 0 : (generatedCount ? 80 : 30)],
        ['节点完整', isFailed ? 0 : (currentTimelineComplete.value ? 100 : Math.max(30, generatedCount * 30))]
      ],
      selected: true,
      matchHint: behaviorProfile.value.matching_hint,
      complete: currentTimelineComplete.value,
      raw: firstNode || { candidate_id: 'selected_path', timeline: planResponse.value.timeline || [] }
    }];
  }
  if (!candidates.length && depthChildren.length) {
    return depthChildren.slice(0, 1).map((node) => {
      const currentStatus = treeNodesMap.value[node.node_id]?.status || node.status || 'ready';
      const hasChildren = (treeNodesMap.value[node.node_id]?.children_ids || node.children_ids || []).length;
      const treeMeta = candidateTreeMeta(node);
      const cardStatus = treeMeta.status || currentStatus;
      return {
        id: node.node_id,
        title: node.title,
        summary: node.summary || node.direction_hint || '',
        score: cardStatus === 'ready' ? (hasChildren ? 85 : 70) : 30,
        cost: treeMeta.cost,
        nodes: treeMeta.nodes,
        risk: nodeStatusLabel(cardStatus),
        status: cardStatus,
        bars: [
          ['行程稳妥', cardStatus === 'ready' ? 100 : (cardStatus === 'generating' ? 60 : 30)],
          ['动线便利', node.transport_from_parent ? 80 : 30],
          ['节点完整', cardStatus === 'ready' ? (hasChildren ? 100 : 50) : 20]
        ],
        selected: node.node_id === selectedCandidateId.value,
        matchHint: behaviorProfile.value.matching_hint,
        complete: treeMeta.complete,
        raw: node
      };
    });
  }
  if (!candidates.length) return [];

  return candidates.slice(0, 1).map((candidate) => {
    const breakdown = candidate.score_breakdown || {};
    return {
      id: candidate.candidate_id,
      title: candidate.title,
      summary: candidate.summary || 'Agent 已根据你的输入和记忆生成该方案。',
      score: Math.round(Number(candidate.score) || 0),
      cost: formatCost(sumCost(candidate.timeline)),
      nodes: `${candidate.timeline?.length || 0} 节点`,
      risk: formatRisk(maxRiskLevel(candidate.timeline)),
      bars: [
        ['人群匹配', scoreToPercent(breakdown.crowd_fit)],
        ['可执行性', scoreToPercent(breakdown.executability)],
        ['距离交通', scoreToPercent(breakdown.distance_transport)]
      ],
      selected: candidate.candidate_id === selectedCandidateId.value,
      status: 'ready',
      complete: true,
      matchHint: behaviorProfile.value.matching_hint,
      raw: candidate
    };
  });
});

function normalizeTimelineOption(option, index = 0) {
  const transport = option?.transport_from_parent || option?.transport || null;
  return {
    ...option,
    node_id: option?.node_id || option?.id || `local-option-${index}`,
    child_index: Number(option?.child_index ?? option?.index ?? index),
    parent_node_id: option?.parent_node_id || option?.parent_id || '',
    title: option?.title || option?.name || '备选方案',
    summary: cleanUserVisibleText(option?.summary || option?.detail || ''),
    external_resource_id: option?.external_resource_id || '',
    resource_source: option?.resource_source || '',
    confirmable: option?.confirmable !== false,
    confirmation_block_reason: option?.confirmation_block_reason || '',
    transport_from_parent: transport,
    switch_next_transport: option?.switch_next_transport || null,
    route_ready: option?.route_ready,
    route_warning: option?.route_warning || ''
  };
}

function realTimelineOptions(options = []) {
  return (Array.isArray(options) ? options : []).filter((option) => Number(option?.child_index) >= 0);
}

function nodeAlternativeCount(node) {
  return realTimelineOptions(node?.options).length;
}

function nodeHasGeneratingAlternatives(node) {
  return realTimelineOptions(node?.options).some(isOptionGenerating);
}

function nodeAlternativePending(node) {
  if (!node || nodeAlternativeCount(node)) return false;
  const task = backgroundTask.value || {};
  return taskNumber(task.alternatives_queued) > 0 || taskNumber(task.alternatives_running) > 0;
}

function optionKey(option) {
  return `${option?.node_id || 'local'}-${option?.child_index ?? 0}`;
}

function isOptionGenerating(option) {
  const mappedNode = option?.node_id ? treeNodesMap.value[option.node_id] : null;
  const nodeStatus = mappedNode?.status || option?.status || '';
  return Boolean(
    option?.node_id
      && (
        isNodeGenerating(option.node_id)
        || nodeStatus === 'pending'
        || nodeStatus === 'generating'
        || (option.parent_node_id && !mappedNode)
      )
  );
}

function isOptionRoutePreheating(option) {
  const mappedNode = option?.node_id ? treeNodesMap.value[option.node_id] : null;
  if (Number(option?.child_index) < 0) return false;
  if (!mappedNode && option?.parent_node_id) return true;
  if (!mappedNode) return false;
  if (mappedNode.node_kind === 'alternative') {
    return Boolean(mappedNode.route_ready === false || (optionNeedsNextRoute(option) && !optionSwitchNextTransport(option)));
  }
  return false;
}

function optionNeedsNextRoute(option) {
  const mappedNode = option?.node_id ? treeNodesMap.value[option.node_id] : null;
  const parentId = option?.parent_node_id || mappedNode?.parent_id || '';
  const mainIds = planResponse.value?.tree?.main_node_ids || [];
  const parentIndex = mainIds.indexOf(parentId);
  return parentIndex >= 0 && parentIndex < mainIds.length - 1;
}

function optionSwitchNextTransport(option) {
  const mappedNode = option?.node_id ? treeNodesMap.value[option.node_id] : null;
  return mappedNode?.switch_next_transport || option?.switch_next_transport || null;
}

function optionTransportLabel(option) {
  const transport = option?.transport_from_parent;
  if (!transport) return cleanUserVisibleText(option?.summary) || '可作为当前节点的同级备选';
  return transportTag(transport);
}

function optionSummaryText(option) {
  return cleanUserVisibleText(option?.summary || option?.reason || option?.detail || '') || optionTransportLabel(option);
}

function transportOptions(transport) {
  return Array.isArray(transport?.options) ? transport.options : [];
}

function recommendedTransportOption(transport) {
  const options = transportOptions(transport);
  if (!options.length) return null;
  return options.find((option) => option.mode === transport?.recommended_mode || option.is_recommended) || options[0];
}

function transportOptionByMode(transport, mode) {
  const options = transportOptions(transport);
  return options.find((option) => option.mode === mode) || recommendedTransportOption(transport);
}

function transportStepKey(node = selectedTimelineNode.value) {
  return node?.raw?.step_id || node?.raw?.node_id || node?.id || '';
}

function selectedTransportModeForNode(node = selectedTimelineNode.value) {
  const key = transportStepKey(node);
  const transport = node?.raw?.transport_from_parent;
  return selectedTransportModes.value[key] || transport?.recommended_mode || recommendedTransportOption(transport)?.mode || '';
}

function selectedTransportOptionForNode(node = selectedTimelineNode.value) {
  const transport = node?.raw?.transport_from_parent;
  return transportOptionByMode(transport, selectedTransportModeForNode(node));
}

function selectTransportMode(mode) {
  const key = transportStepKey();
  if (!key || !mode) return;
  selectedTransportModes.value = { ...selectedTransportModes.value, [key]: mode };
  showToast(mode === 'taxi' || mode === 'drive' ? '已选择车辆预约，执行时会返回司机和车牌' : `已选择${transportModeLabel(mode)}，执行时不会预约车辆`);
}

function transportEstimatedCost(transport) {
  const option = recommendedTransportOption(transport);
  return Number(option?.estimated_cost || 0);
}

function transportModeLabel(mode) {
  return { taxi: '打车', walk: '步行', metro: '地铁', bus: '公交', drive: '自驾' }[mode] || mode || '交通';
}

function mergeTimelineOptions(...groups) {
  const merged = [];
  const seen = new Set();
  groups.flat().filter(Boolean).forEach((item, index) => {
    const option = normalizeTimelineOption(item, index);
    const key = optionKey(option);
    const titleKey = option.title;
    const contentKey = `${option.title}::${option.summary}`;
    if (seen.has(key) || seen.has(titleKey) || seen.has(contentKey)) return;
    seen.add(key);
    seen.add(titleKey);
    seen.add(contentKey);
    merged.push(option);
  });
  return merged;
}

function sortTimelineOptionsByOriginalOrder(options = []) {
  return [...options].sort((left, right) => {
    const leftOrder = Number(left.child_index);
    const rightOrder = Number(right.child_index);
    const safeLeft = Number.isFinite(leftOrder) ? leftOrder : Number.MAX_SAFE_INTEGER;
    const safeRight = Number.isFinite(rightOrder) ? rightOrder : Number.MAX_SAFE_INTEGER;
    return safeLeft - safeRight;
  });
}

function timelineOptionsForNode(nodeId) {
  if (!nodeId) return [];
  const node = treeNodesMap.value[nodeId];
  if (!node?.parent_id) return [];
  const optionParent = node.node_kind === 'alternative'
    ? treeNodesMap.value[node.parent_id]
    : node;
  if (!optionParent || optionParent.node_kind === 'root') return [];
  const originalOption = normalizeTimelineOption({
    ...optionParent,
    parent_node_id: optionParent.node_id,
    child_index: -1,
    is_current: optionParent.node_id === nodeId
  }, -1);
  const childIds = optionParent.children_ids || [];
  if (!childIds.length) return [];
  return [
    originalOption,
    ...childIds
    .map((childId, index) => {
      const child = treeNodesMap.value[childId];
      if (child) {
        return normalizeTimelineOption({
          ...child,
          parent_node_id: optionParent.node_id,
          is_current: child.node_id === nodeId
        }, index);
      }
      return normalizeTimelineOption({
        node_id: childId,
        child_index: index,
        parent_node_id: optionParent.node_id,
        title: `备选方案 ${index + 1}`,
        summary: '节点正在生成中，完成后可切换到该方案。',
        status: 'generating'
      }, index);
    })
  ];
}

function enrichStepOptionsFromTree(step) {
  const generatedOptions = timelineOptionsForNode(step.node_id);
  const explicitOptions = Array.isArray(step.alternatives)
    ? step.alternatives.map((option, index) => normalizeTimelineOption({
        node_id: option.node_id || option.poi_id || option.restaurant_id || `step-alternative-${index}`,
        child_index: index,
        title: option.title,
        summary: option.reason || option.summary || option.detail || '',
        ...option
      }, index))
    : [];
  const legacyOptions = !generatedOptions.length && Array.isArray(step.options)
    ? step.options.map((option, index) => normalizeTimelineOption({ parent_node_id: step.node_id, ...option }, index))
    : [];
  const options = mergeTimelineOptions(generatedOptions, explicitOptions, legacyOptions);
  if (!options.length) return step;
  return {
    ...step,
    options
  };
}

function selectedRootNodeId() {
  const root = treeNodesMap.value[planResponse.value?.tree?.root_node_id || 'n_root'];
  if (selectedCandidateId.value && treeNodesMap.value[selectedCandidateId.value]) return selectedCandidateId.value;
  const mainIds = planResponse.value?.tree?.main_node_ids || [];
  return mainIds[0] || root?.children_ids?.[0] || selectedCandidateId.value || '';
}

function treeTimelineSteps() {
  if (Array.isArray(planResponse.value?.timeline) && planResponse.value.timeline.length) return [];
  if (!planResponse.value?.plan_id || !Object.keys(treeNodesMap.value).length) return [];
  const steps = [];
  const mainIds = planResponse.value?.tree?.main_node_ids || [];
  const fallbackId = selectedRootNodeId();
  const nodeIds = mainIds.length ? mainIds : [fallbackId].filter(Boolean);
  for (const baseNodeId of nodeIds) {
    const baseNode = treeNodesMap.value[baseNodeId];
    if (!baseNode) continue;
    const selectedIndex = baseNode.selected_child_index;
    const selectedChildId = Number.isInteger(selectedIndex) && selectedIndex >= 0
      ? baseNode.children_ids?.[selectedIndex]
      : '';
    const node = selectedChildId && treeNodesMap.value[selectedChildId]
      ? treeNodesMap.value[selectedChildId]
      : baseNode;
    const step = node.step || {};
    steps.push({
      step_id: step.step_id || `s_${node.node_id}`,
      node_id: node.node_id,
      time: step.time || '',
      type: step.type || 'activity',
      title: step.title || node.title,
      detail: step.detail || node.summary || node.direction_hint || '',
      poi_id: step.poi_id,
      restaurant_id: step.restaurant_id,
      transport_from_parent: step.transport_from_parent || node.transport_from_parent || null,
      estimated_cost: Number(step.estimated_cost ?? transportEstimatedCost(node.transport_from_parent)),
      evidence: step.evidence || node.differentiation || node.direction_hint || '',
      merchant_evaluation: step.merchant_evaluation || null,
      risks: step.risks || [],
      alternatives: step.alternatives || [],
      options: timelineOptionsForNode(baseNode.node_id),
      tree_node: node,
      base_node_id: baseNode.node_id
    });
  }
  return steps;
}

const executionResultsRaw = computed(() => executionResult.value?.results || executionStatus.value?.result?.results || []);
const unsupportedExecutionActions = computed(() => (
  executionResult.value?.unsupported_actions
  || executionStatus.value?.result?.unsupported_actions
  || []
));
const executionDecisionRequired = computed(() => (
  executionResult.value?.decision_required
  || executionStatus.value?.result?.decision_required
  || []
));

const executedStepIds = computed(() => new Set(
  executionResultsRaw.value
    .filter((result) => result.status === 'success' || result.status === 'manual_required')
    .map((result) => result.step_id)
    .filter(Boolean)
));
const failedStepIds = computed(() => new Set(
  executionResultsRaw.value
    .filter((result) => result.status === 'failed')
    .map((result) => result.step_id)
    .filter(Boolean)
));
const unsupportedStepIds = computed(() => new Set(
  unsupportedExecutionActions.value
    .map((result) => result.step_id)
    .filter(Boolean)
));

const timelineNodes = computed(() => {
  const treeSteps = treeTimelineSteps();
  const sourceSteps = treeSteps.length ? treeSteps : (selectedCandidate.value?.timeline || []);
  const steps = sourceSteps.map(enrichStepOptionsFromTree);
  if (!steps.length) {
    return [];
  }
  const nodes = [];
  let previousEnd = normalizeClockTime(planResponse.value?.parsed?.start_time || formState.value.start_time || '14:00');
  for (const step of steps) {
    const node = normalizeTimelineNode(step);
    if (!node.time?.filter(Boolean).length) {
      const start = previousEnd || normalizeClockTime(formState.value.start_time || '14:00');
      node.time = [start, shiftClockTime(start, defaultStepDuration(step.type))];
    }
    const transportNode = transportNodeForStep(step, node, previousEnd);
    if (transportNode) {
      nodes.push(transportNode);
      const transportEnd = transportNode.time?.[1] || '';
      if (transportEnd && node.time?.[0] && compareClockTimes(node.time[0], transportEnd) < 0) {
        node.time = [transportEnd, node.time[1] && compareClockTimes(node.time[1], transportEnd) > 0 ? node.time[1] : ''];
      }
    }
    nodes.push(node);
    previousEnd = node.time?.[1] || node.time?.[0] || transportNode?.time?.[1] || previousEnd;
  }
  return nodes;
});

const visibleTimelineNodes = computed(() => (
  manualTimelineMode.value
    ? timelineNodes.value.slice(0, Math.max(1, timelineRevealCount.value))
    : timelineNodes.value
));

const currentTimelineGeneration = computed(() => {
  const root = treeNode(selectedRootNodeId());
  const mainIds = planResponse.value?.tree?.main_node_ids || [];
  return mainIds.length ? mainChainGenerationMeta(mainIds) : selectedPathGenerationMeta(root);
});

const currentTimelineComplete = computed(() => (
  timelineNodes.value.length > 0
  && currentTimelineGeneration.value.complete
  && !hasVisibleRouteHydrationWork()
  && !isBlockingBackfillFailure()
));

const currentTimelineStatusText = computed(() => {
  if (!planResponse.value?.plan_id) return planningStatusText.value;
  if (isBlockingBackfillFailure()) {
    return `真实计划生成失败${latestBackgroundError.value ? `：${latestBackgroundError.value}` : ''}`;
  }
  if (backgroundTask.value?.status === 'retrying') {
    return '规划用时较长，正在继续补充候选资源';
  }
  if (!timelineNodes.value.length && backgroundTask.value?.phase === 'main_chain_seed_planning') {
    return '正在规划主线行程';
  }
  if (hasVisibleRouteHydrationWork()) {
    return '主链已生成，正在补全路线';
  }
  if (currentTimelineComplete.value) {
    return `当前时间线 ${timelineNodes.value.length} 个节点已全部生成`;
  }
  const count = currentTimelineGeneration.value.generatingCount || 1;
  return `当前时间线还有 ${count} 个节点生成中`;
});

const planningStatusText = computed(() => (
  manualTimelineMode.value
    ? `正在逐个查看 ${visibleTimelineNodes.value.length}/${timelineNodes.value.length} 个节点`
    : `已完成 ${timelineNodes.value.length} 个节点规划`
));
const backgroundTaskStatusText = computed(() => {
  const task = backgroundTask.value || {};
  const completed = taskNumber(task.completed);
  const failed = taskNumber(task.blocking_failed ?? task.failed);
  const routeWarnings = taskNumber(task.route_hydration_failed);
  const alternativeWarnings = taskNumber(task.alternative_failed);
  const alternativeRouteWarnings = taskNumber(task.alternative_route_failed);
  const running = taskNumber(task.running);
  const queued = taskNumber(task.queued);
  const total = Math.max(completed + failed + running + queued, completed + failed);
  if (task.status === 'retrying') {
    return `规划用时较长，正在继续补充候选资源（第 ${taskNumber(task.retry_count)} 轮）`;
  }
  if (task.status === 'running') {
    if (task.phase === 'main_chain_seed_planning') return '正在规划主线行程';
    if (task.phase === 'main_chain_retrying') return '规划用时较长，正在继续补充候选资源';
    if (task.phase === 'route_hydrating') return '路线正在后台补全';
    if (task.phase === 'alternatives_generating') return '备选方案正在后台生成';
    if (task.phase === 'alternative_route_hydrating') return '备选路线正在后台预热';
    return `后台正在生成节点 (${completed}/${total || completed + running})`;
  }
  if (isBlockingBackfillFailure(task)) {
    return `主链生成失败：${latestBackgroundError.value || `${failed} 个阻塞错误`}`;
  }
  if (task.status === 'partial_failed') {
    const warningCount = routeWarnings + alternativeWarnings + taskNumber(task.failed);
    return `后台补全部分降级，${warningCount || 1} 个非阻塞项已兜底`;
  }
  if (task.status === 'done') {
    if (alternativeRouteWarnings) {
      return `后台补全完成，${alternativeRouteWarnings} 个备选路线仍待重试`;
    }
    if (routeWarnings || alternativeWarnings) {
      return `后台补全完成，${routeWarnings + alternativeWarnings} 个非阻塞项已兜底`;
    }
    return `后台补全完成，共 ${completed} 个节点`;
  }
  return currentTimelineStatusText.value;
});
const generationMetricsText = computed(() => {
  const metrics = planResponse.value?.generation_metrics || [];
  const latest = [...metrics].reverse().find((metric) => Number.isFinite(Number(metric.elapsed_ms)));
  if (!latest) return '';
  const seconds = Math.max(0.1, Number(latest.elapsed_ms) / 1000).toFixed(1);
  return `最近生成耗时 ${formatMetricPhase(latest.phase)} ${seconds}s`;
});

const debugEventList = computed(() => [...debugEvents.value].reverse());

function debugPayloadExtra() {
  return debugEnabled.value ? { debug: true } : {};
}

function captureDebugTrace(payload) {
  const trace = Array.isArray(payload?.debug_trace) ? payload.debug_trace : [];
  if (!trace.length) return;
  const existingIds = new Set(debugEvents.value.map((event) => event.id));
  const next = [...debugEvents.value];
  for (const event of trace) {
    const id = event.id || `${event.command || 'agent'}-${event.at || Date.now()}-${next.length}`;
    if (existingIds.has(id)) continue;
    existingIds.add(id);
    next.push({ ...event, id });
  }
  debugEvents.value = next.slice(-30);
}

function formatDebugJson(value) {
  return JSON.stringify(value ?? null, null, 2);
}

function buildGenerationProgress(completed, queued, running, fallbackTotal = 0) {
  const done = taskNumber(completed);
  const pending = taskNumber(queued);
  const active = taskNumber(running);
  const total = Math.max(done + pending + active, taskNumber(fallbackTotal), done);
  if (!total) return null;
  return {
    completed: done,
    total,
    percent: Math.min(100, Math.round((done / total) * 100)),
    running: active,
    queued: pending,
  };
}

function treeAlternativeRouteHydrationMeta() {
  const nodes = Object.values(treeNodesMap.value || {});
  let total = 0;
  let completed = 0;
  for (const node of nodes) {
    if (node?.node_kind !== 'alternative') continue;
    const option = normalizeTimelineOption({
      node_id: node.node_id,
      parent_node_id: node.parent_id,
      child_index: node.child_index ?? 0,
      switch_next_transport: node.switch_next_transport,
      route_ready: node.route_ready
    });
    const requiresTrackedRoute = node.route_ready === false || optionNeedsNextRoute(option);
    if (!requiresTrackedRoute) continue;
    total += 1;
    if (node.route_ready !== false && (!optionNeedsNextRoute(option) || node.switch_next_transport)) {
      completed += 1;
    }
  }
  return { completed, total };
}

const mainChainGenerationProgress = computed(() => {
  const task = backgroundTask.value || {};
  const progress = buildGenerationProgress(
    task.main_completed,
    task.main_queued,
    task.main_running,
    task.max_depth || planResponse.value?.tree?.max_depth
  );
  if (!progress || (progress.completed >= progress.total && !progress.running && !progress.queued)) return null;
  return progress;
});

const routeHydrationProgress = computed(() => {
  const task = backgroundTask.value || {};
  const progress = buildGenerationProgress(
    task.route_hydration_completed,
    task.route_hydration_queued,
    task.route_hydration_running,
    task.route_hydration_required
  );
  if (!progress || (progress.completed >= progress.total && !progress.running && !progress.queued)) return null;
  return progress;
});

const alternativeRouteHydrationProgress = computed(() => {
  const task = backgroundTask.value || {};
  const treeProgress = treeAlternativeRouteHydrationMeta();
  if (task.status === 'done' && treeProgress.total && treeProgress.completed >= treeProgress.total) return null;
  const progress = buildGenerationProgress(
    Math.max(taskNumber(task.alternative_route_completed), treeProgress.completed),
    task.alternative_route_queued,
    task.alternative_route_running,
    Math.max(taskNumber(task.alternative_route_required), treeProgress.total)
  );
  if (!progress || (progress.completed >= progress.total && !progress.running && !progress.queued)) return null;
  return progress;
});

const timelineTitle = computed(() => {
  if (selectedCandidate.value?.title) return selectedCandidate.value.title;
  const rootId = planResponse.value?.tree?.root_node_id || 'n_root';
  const root = treeNodesMap.value[rootId] || planResponse.value?.root_node;
  if (root?.title) return root.title;
  const contentNodes = timelineNodes.value.filter((node) => !['transport', 'message'].includes(node.raw?.type));
  if (contentNodes.length) return contentNodes.slice(0, 2).map((node) => node.title).join(' + ');
  return '';
});
const alternativeGenerationProgress = computed(() => {
  const task = backgroundTask.value || {};
  const progress = buildGenerationProgress(
    task.alternatives_completed,
    task.alternatives_queued,
    task.alternatives_running
  );
  if (!progress || (!progress.queued && !progress.running)) return null;
  return progress;
});

const timelineRangeLabel = computed(() => {
  const first = timelineNodes.value.find((node) => node.time?.[0]);
  const last = [...timelineNodes.value].reverse().find((node) => node.time?.[1] || node.time?.[0]);
  const start = first?.time?.[0] || '';
  const end = last?.time?.[1] || last?.time?.[0] || '';
  return start && end ? `${start}-${end}` : '';
});

const timelineCostValue = computed(() => {
  const explicitCost = Number(
    selectedCandidate.value?.estimated_cost
    ?? selectedCandidate.value?.total_cost
    ?? planResponse.value?.estimated_cost
    ?? planResponse.value?.total_cost
    ?? 0
  );
  if (explicitCost > 0) return explicitCost;
  return timelineNodes.value.reduce((total, node) => {
    const raw = node.raw || {};
    return total + Number(raw.estimated_cost ?? transportEstimatedCost(raw.transport_from_parent));
  }, 0);
});

const timelineCostLabel = computed(() => formatCost(timelineCostValue.value));

const timelineRiskLabel = computed(() => {
  const risks = timelineNodes.value.flatMap((node) => node.raw?.risks || []);
  if (!risks.length) return '';
  return formatRisk(maxRiskLevel(timelineNodes.value.map((node) => node.raw || {})));
});

const timelineSummaryText = computed(() => (
  selectedCandidate.value?.summary
  || planResponse.value?.root_node?.summary
  || treeNodesMap.value[planResponse.value?.tree?.root_node_id || 'n_root']?.summary
  || ''
));

const timelineConfirmedText = computed(() => {
  const count = timelineNodes.value.length;
  return count ? `${count} 个节点已确认` : '';
});

const timelineArrivalText = computed(() => {
  const end = timelineRangeLabel.value.split('-')[1] || '';
  return end ? `预计 ${end} 到达` : '';
});

const actionRows = computed(() => {
  const actions = (selectedCandidate.value?.actions || []).filter((action) => !isHiddenExecutionAction(action.type));
  if (actions.length) {
    return dedupeActionRows(actions.map((action) => {
      const stepId = action.step_id || '';
      return [
        iconClassForAction(action.type),
        action.time || '',
        actionLabel(action),
        stepId,
        actionMetaForAction(action, stepId)
      ];
    }));
  }
  return dedupeActionRows(timelineNodes.value
    .filter((node) => node.raw?.type !== 'message')
    .map(actionRowFromTimelineNode)
    .filter(Boolean));
});
const executableActionRows = computed(() => actionRows.value.filter((row) => !isUnsupportedActionType(row[4]?.type)));
const unsupportedActionRows = computed(() => actionRows.value.filter((row) => isUnsupportedActionType(row[4]?.type)));

const executionRows = computed(() => {
  const results = executionResultsRaw.value;
  const normalized = results.map(normalizeExecutionResult);
  const unsupported = unsupportedExecutionActions.value.map(normalizeUnsupportedExecutionAction);
  return [...normalized, ...unsupported];
});

const pendingActionRows = computed(() => executableActionRows.value.filter((row) => !executedStepIds.value.has(row[3])));

const allActionsExecuted = computed(() => executableActionRows.value.length > 0 && pendingActionRows.value.length === 0);
const hasExecutionOutcome = computed(() => (
  Boolean(executionResult.value)
  || Boolean(executionStatus.value?.result)
  || unsupportedExecutionActions.value.length > 0
));

const sortedExecutionRows = computed(() => {
  const rows = [...executionRows.value];
  return executionSortDesc.value ? rows.reverse() : rows;
});
const selectedTimelineNode = computed(() => timelineNodes.value[currentNodeIndex.value] || timelineNodes.value[0] || {});
const selectedNodeAlternatives = computed(() => {
  const node = selectedTimelineNode.value;
  const options = Array.isArray(node.options) ? node.options : [];
  const raw = node.raw || {};
  const treeNode = raw.tree_node || treeNodesMap.value[raw.node_id] || {};
  const treeOptions = timelineOptionsForNode(raw.node_id || node.id);
  const currentOption = normalizeTimelineOption({
    node_id: raw.node_id || node.id,
    child_index: treeNode.node_kind === 'alternative' ? Number(treeNode.child_index ?? 0) : -1,
    parent_node_id: treeNode.parent_id || '',
    title: node.title,
    summary: treeNode.summary || treeNode.direction_hint || raw.summary || raw.detail || node.desc || '',
    transport_from_parent: raw.transport_from_parent || treeNode.transport_from_parent || null
  }, -1);
  if (options.length) {
    const mergedOptions = sortTimelineOptionsByOriginalOrder(mergeTimelineOptions(
      treeOptions,
      options.map((option, index) => normalizeTimelineOption(option, index)),
    ));
    return realTimelineOptions(mergedOptions).length
      ? sortTimelineOptionsByOriginalOrder(mergeTimelineOptions(mergedOptions, currentOption))
      : [];
  }
  const rawAlternatives = Array.isArray(node.raw?.alternatives) ? node.raw.alternatives : [];
  if (rawAlternatives.length) {
    const normalizedRawAlternatives = rawAlternatives.map((option, index) => normalizeTimelineOption({
      node_id: option.node_id || option.poi_id || option.restaurant_id || `raw-alternative-${index}`,
      child_index: index,
      title: option.title,
      summary: option.reason || option.summary || option.detail || '',
      ...option
    }, index));
    return sortTimelineOptionsByOriginalOrder(mergeTimelineOptions(currentOption, normalizedRawAlternatives));
  }
  return [];
});

function timelineOptionEntryLabel(node) {
  const options = Array.isArray(node?.options) ? node.options : [];
  if (!realTimelineOptions(options).length) return '点击选取备选方案';
  const rawNodeId = node?.raw?.node_id || node?.id || '';
  const current = options.find((option) => option.is_current || option.node_id === rawNodeId)
    || options.find((option) => Number(option.child_index) === Number(node?.raw?.tree_node?.child_index));
  return current?.title ? `已选：${current.title}` : '点击选取备选方案';
}

function timelineDisplayTags(node) {
  const tags = Array.isArray(node?.tags) ? node.tags : [];
  const next = [...tags];
  if (nodeWeatherHint(node)) next.push('已参考天气');
  return [...new Set(next.map(cleanUserVisibleText).filter(Boolean))];
}

function timelineNodeDisplayDesc(node) {
  const raw = node?.raw || {};
  if (raw.type === 'transport') {
    return transportCompactTag(raw.transport_from_parent, selectedTransportModeForNode(node)) || cleanUserVisibleText(node?.desc);
  }
  return cleanUserVisibleText(node?.desc);
}

const selectedDetailReasons = computed(() => {
  const node = selectedTimelineNode.value;
  const raw = node.raw || {};
  const treeNode = raw.tree_node || treeNodesMap.value[raw.node_id] || {};
  if (raw.type === 'transport') {
    const option = selectedTransportOptionForNode(node);
    const reason = transportOptionReason(option, raw.transport_from_parent);
    return reason ? [reason] : [];
  }
  const reasons = [];
  const add = (value) => {
    if (Array.isArray(value)) {
      value.forEach(add);
      return;
    }
    const text = cleanUserVisibleText(value);
    if (text && !reasons.includes(text)) reasons.push(text);
  };
  add(raw.fit_reasons);
  add(raw.recommend_reasons);
  add(raw.reasons);
  add(raw.quality_signals);
  add(raw.evidence);
  add(treeNode.differentiation);
  add(treeNode.direction_hint);
  const evaluation = raw.merchant_evaluation || {};
  const evaluationLabels = {
    taste_quality: '口味评价稳定',
    price_value: '价格与预算匹配',
    distance_convenience: '距离与交通便利',
    queue_reservation: '排队和预约风险较低',
    service_stability: '服务稳定性较好',
    environment_fit: '环境适合当前场景',
    dietary_match: '匹配饮食偏好',
    party_fit: '适合同伴人数'
  };
  Object.entries(evaluationLabels)
    .filter(([key]) => Number(evaluation[key] || 0) > 0)
    .sort(([left], [right]) => Number(evaluation[right] || 0) - Number(evaluation[left] || 0))
    .slice(0, 2)
    .forEach(([, label]) => add(label));
  add(raw.detail);
  return reasons.slice(0, 3);
});
const selectedTransportOptions = computed(() => {
  if (selectedTimelineNode.value.raw?.type !== 'transport') return [];
  const transport = selectedTimelineNode.value.raw?.transport_from_parent;
  const selectedMode = selectedTransportModeForNode(selectedTimelineNode.value);
  return transportOptions(transport).map((option) => ({
    ...option,
    label: transportModeLabel(option.mode),
    recommended: option.mode === transport?.recommended_mode || option.is_recommended,
    selected: option.mode === selectedMode,
    readableReason: transportOptionReason(option, transport)
  }));
});
const selectedRideReservationPreview = computed(() => {
  if (selectedTimelineNode.value.raw?.type !== 'transport') return null;
  const mode = selectedTransportModeForNode(selectedTimelineNode.value);
  if (mode !== 'taxi' && mode !== 'drive') return null;
  const option = selectedTransportOptionForNode(selectedTimelineNode.value);
  const transport = selectedTimelineNode.value.raw?.transport_from_parent || {};
  const fare = formatMoneyValue(option?.estimated_cost);
  const duration = Number(option?.duration_minutes);
  return {
    title: '车辆预约',
    route: [transport.origin_name || '当前位置', transport.destination_name || selectedTimelineNode.value.title || '目的地'].filter(Boolean).join(' → '),
    eta: Number.isFinite(duration) && duration > 0 ? `${duration} 分钟车程` : '车程待后端估算',
    fare: fare ? `约 ¥${fare}` : '费用待后端返回',
    note: '确认后将为你预约车辆，完成后显示司机、车牌、车型和预约上车时间。'
  };
});
const selectedMapData = computed(() => {
  const raw = selectedTimelineNode.value.raw || {};
  const transport = raw.transport_from_parent || null;
  if (raw.type === 'transport') {
    const mode = selectedTransportModeForNode(selectedTimelineNode.value);
    const option = transportOptionByMode(transport, mode);
    return {
      type: 'transport',
      title: raw.title || selectedTimelineNode.value.title || '',
      originLocation: transport?.origin_location || '',
      destinationLocation: transport?.destination_location || '',
      routePoints: option?.route_points || [],
      mode,
      modeLabel: transportModeLabel(mode),
      city: transport?.city || ''
    };
  }
  const fallbackDestination = transport?.destination_location || '';
  return {
    type: 'place',
    title: raw.map_label || raw.title || selectedTimelineNode.value.title || '',
    location: raw.location || fallbackDestination,
    routePoints: [],
    mode: '',
    modeLabel: '',
    city: transport?.city || ''
  };
});
const selectedRiskText = computed(() => {
  const node = selectedTimelineNode.value;
  const raw = node.raw || {};
  const explicit = node.warning || raw.warning || raw.risk_detail || raw.risks?.[0]?.detail || raw.risks?.[0]?.message || '';
  return cleanUserVisibleText(explicit);
});
const selectedCommentSummary = computed(() => {
  if (selectedTimelineNode.value.raw?.type === 'transport') {
    const option = selectedTransportOptionForNode(selectedTimelineNode.value);
    const reason = transportOptionReason(option, selectedTimelineNode.value.raw?.transport_from_parent);
    return cleanUserVisibleText(reason) || '当前交通方案已结合距离、耗时与天气影响，优先减少换乘和长距离步行。';
  }
  const raw = selectedTimelineNode.value.raw || {};
  const treeNode = raw.tree_node || treeNodesMap.value[raw.node_id] || {};
  const trend = raw.review_summary
    || raw.comment_summary
    || raw.review_trends?.last_30_days?.summary
    || raw.review_trends?.last_7_days?.summary
    || raw.evidence
    || (Array.isArray(raw.quality_signals) ? raw.quality_signals.find((item) => String(item).includes('评') || String(item).includes('趋势')) : '')
    || treeNode.summary
    || raw.detail
    || '当前节点暂无评论摘要字段，已展示节点摘要。';
  return cleanUserVisibleText(trend) || '当前节点暂无评论摘要字段，已展示节点摘要。';
});
const selectedNearbyRecommendations = computed(() => {
  const raw = selectedTimelineNode.value.raw || {};
  if (raw.type !== 'activity') return [];
  const items = Array.isArray(raw.nearby_recommendations) ? raw.nearby_recommendations : [];
  return items
    .map((item) => ({
      name: cleanUserVisibleText(item.name),
      category: cleanUserVisibleText(item.category),
      address: cleanUserVisibleText(item.address),
      distance: formatNearbyDistance(item.distance_m),
      key: item.poi_id || `${item.name}-${item.location || item.address || item.distance_m}`
    }))
    .filter((item) => item.name)
    .slice(0, 6);
});
const selectedActionCount = computed(() => (
  actionRows.value.filter((row, index) => selectedActionIndexes.value.has(index) && !isUnsupportedActionType(row[4]?.type) && !executedStepIds.value.has(row[3])).length
));
const toastText = computed(() => toastMessage.value);
const memoryTripCards = computed(() => memoryTrips.value.map(normalizeMemoryTrip).filter((trip) => trip.plan_id));
const latestMemoryTrip = computed(() => memoryTripCards.value[0] || null);
const memoryTripSummaryText = computed(() => {
  if (isLoadingMemoryTrips.value) return '正在同步历史行程';
  if (!memoryTripCards.value.length) return '暂无历史行程，完成并执行计划后会在这里归档';
  const latest = latestMemoryTrip.value;
  return `最近：${latest.updated_label} · ${latest.title}`;
});
const feedbackMemoryItems = computed(() => memoryHistory.value.map((text, index) => {
  const metadata = memoryHistoryMetadata.value[index] || {};
  const kind = metadata.kind || metadata.type || '';
  const memoryEffect = metadata.memory_effect || metadata.memoryEffect || '';
  const isActiveMemory = kind !== 'trip_feedback_raw'
    && (metadata.memory_effect === 'active' || metadata.memoryEffect === 'active' || !memoryEffect);
  const displayText = summarizeFeedbackMemoryText(text, kind);
  const title = buildFeedbackMemoryTitle(displayText, kind);
  return {
    id: memoryHistoryIds.value[index] || `history-${index}`,
    index,
    text: displayText,
    rawText: text,
    metadata,
    kind,
    memoryEffect,
    section: kind === 'trip_feedback_raw' ? 'reviews' : (isActiveMemory ? 'memories' : 'hidden'),
    canPromote: kind === 'trip_feedback_raw' && !metadata.linked_memory_id,
    title
  };
}).filter((item) => item.text && item.section !== 'hidden'));
const feedbackMemorySections = computed(() => [
  {
    id: 'reviews',
    label: '过往评价',
    count: feedbackMemoryItems.value.filter((item) => item.section === 'reviews').length
  },
  {
    id: 'memories',
    label: '已有记忆',
    count: feedbackMemoryItems.value.filter((item) => item.section === 'memories').length
  }
]);
const filteredFeedbackMemoryItems = computed(() => (
  feedbackMemoryItems.value.filter((item) => item.section === activeFeedbackMemorySection.value)
));
const memoryProfileText = computed(() => feedbackMemoryItems.value[0]?.text || '暂无历史反馈');
const homeMemorySummary = computed(() => {
  if (memoryProfileUserId.value && memoryProfileUserId.value !== currentUserId.value) {
    return `正在同步 ${currentDisplayName.value} 的账号记忆...`;
  }
  const history = feedbackMemoryItems.value
    .map((item) => item.text)
    .filter(Boolean)
    .slice(0, 2);
  if (history.length) return history.join('；');
  const preferenceSummary = [
    ...preferenceTags.value.activity.slice(0, 2),
    ...preferenceTags.value.food.slice(0, 1)
  ].filter(Boolean);
  return preferenceSummary.length
    ? `当前偏好：${preferenceSummary.join('、')}`
    : '暂无账号记忆，进入后可维护偏好';
});
const homeMemoryMeta = computed(() => (
  authState.value.isLoggedIn
    ? `基于 ${currentDisplayName.value} 的账号记忆`
    : '登录后同步账号记忆'
));
const progressRingStyle = computed(() => {
  const ratio = executionProgress.value.total ? executionProgress.value.completed / executionProgress.value.total : 0;
  const degree = Math.max(0, Math.min(1, ratio)) * 360;
  return { background: `conic-gradient(var(--brand-2) 0 ${degree}deg, #eee9df ${degree}deg 360deg)` };
});

const executionProgress = computed(() => {
  const summary = executionResult.value?.summary || executionStatus.value?.result?.summary || null;
  const rows = executionRows.value.filter((row) => row.state !== 'unsupported');
  const success = Number(summary?.success_count ?? rows.filter((row) => row.state === 'ok').length) || 0;
  const failed = Number(summary?.failed_count ?? rows.filter((row) => row.state === 'fail').length) || 0;
  const pending = Number(summary?.pending_count ?? (rows.filter((row) => row.state === 'pending').length + executionDecisionRequired.value.length)) || 0;
  const total = summary ? success + failed + pending : (rows.length || executableActionRows.value.length || 0);
  return {
    total,
    completed: success,
    success,
    failed,
    pending,
    title: total ? (failed || pending ? '部分完成' : '全部完成') : '待执行'
  };
});

const executionEmptyText = computed(() => {
  if (!planResponse.value?.plan_id) return '暂无可执行计划，请先生成并确认行程。';
  if (allActionsExecuted.value) return '';
  if (unsupportedExecutionActions.value.length && !executionProgress.value.total) return '当前计划暂无可自动执行动作，未接入部分已在下方标注。';
  if (executionStatus.value?.status === 'not_started' || !executionRows.value.length) {
    return actionRows.value.length
      ? '当前计划尚未执行，请在确认页点击“一键执行”后查看真实结果。'
      : '待执行动作待后端返回。';
  }
  return '';
});

function defaultPromptForAccount(account = authState.value.account) {
  return ACCOUNT_DEFAULT_PROMPTS[account] || DEFAULT_ACCOUNT_PROMPT;
}

function defaultPartySizeForAccount(account = authState.value.account, profile = null) {
  const scene = profile?.profile?.scene_bias || profile?.scene_bias || '';
  return SCENE_DEFAULT_PARTY_SIZE[scene] || ACCOUNT_DEFAULT_PARTY_SIZE[account] || 2;
}

function isAccountDefaultPrompt(text) {
  return Object.values(ACCOUNT_DEFAULT_PROMPTS).includes(String(text || ''));
}

function shouldReplaceAccountPrompt() {
  const current = formState.value.raw_text;
  return promptWasAutoPreset.value || !String(current || '').trim() || isAccountDefaultPrompt(current);
}

function applyAccountDefaultPrompt({ force = false } = {}) {
  if (!force && !shouldReplaceAccountPrompt()) return;
  formState.value.raw_text = '';
  promptWasAutoPreset.value = true;
}

function markPromptEdited() {
  promptWasAutoPreset.value = false;
  clearClarificationAnswers();
}

function applyQuickPrompt(prompt) {
  formState.value.raw_text = prompt;
  markPromptEdited();
}

function clearPlanInput() {
  formState.value.raw_text = '';
  markPromptEdited();
}

function citySourceOptions() {
  return citySources.value.map((item) => ({
    label: item.city_name || item.source_id,
    value: item.source_id
  }));
}

function districtSourceOptions() {
  return cityDistricts.value.map((item) => ({
    label: item.display_name || `${selectedCitySource.value?.city_name || '广州'}${item.district_name || item.district}`,
    value: item.district
  }));
}
function locationOptions() {
  const areas = selectedDistrictId.value === DISTRICT_ALL_VALUE
    ? cityDistricts.value.flatMap((item) => item.business_areas || [])
    : selectedDistrictMeta.value?.business_areas || [];
  const defaults = areas.length ? areas : [selectedDistrictMeta.value?.default_location].filter(Boolean);
  return [
    { label: '不限区域', value: '' },
    ...defaults.slice(0, 5).map((area) => ({ label: area, value: area }))
  ];
}

function settingConfigFor(key) {
  if (key === 'city_source') {
    return { ...settingConfig.city_source, options: citySourceOptions() };
  }
  if (key === 'district_source') {
    return { ...settingConfig.district_source, options: districtSourceOptions() };
  }
  if (key === 'location') {
    return { ...settingConfig.location, options: locationOptions() };
  }
  return settingConfig[key];
}

function settingValue(key) {
  if (key === 'city_source') return selectedCitySourceId.value;
  if (key === 'district_source') return selectedDistrictId.value;
  return formState.value[key] ?? '';
}

function syncAuthToSelectedSource() {
  authState.value = {
    ...authState.value,
    region: currentRegion.value,
    district: currentDistrict.value,
    city_name: selectedCitySource.value?.city_name || '广州',
    district_name: selectedDistrictMeta.value?.district_name || ''
  };
}

function applyCitySourceSelection(sourceId) {
  selectedCitySourceId.value = String(sourceId || selectedCitySource.value?.source_id || 'guangzhou');
  const districts = selectedCitySource.value?.districts || [];
  if (!districts.some((item) => item.district === selectedDistrictId.value)) {
    selectedDistrictId.value = selectedCitySource.value?.default_district || DISTRICT_ALL_VALUE;
  }
  window.localStorage.setItem(CITY_SOURCE_KEY, selectedCitySourceId.value);
  window.localStorage.setItem(DISTRICT_SOURCE_KEY, selectedDistrictId.value);
  formState.value.location = selectedDistrictMeta.value?.default_location || '';
  syncAuthToSelectedSource();
  persistAuthSession();
  resetPlanDerivedState();
  clearClarificationAnswers();
  planResponse.value = null;
  refreshWeatherForecast({ silent: true, force: true });
}

function applyDistrictSourceSelection(district) {
  selectedDistrictId.value = String(district || DISTRICT_ALL_VALUE);
  window.localStorage.setItem(DISTRICT_SOURCE_KEY, selectedDistrictId.value);
  formState.value.location = selectedDistrictId.value === DISTRICT_ALL_VALUE ? '' : (selectedDistrictMeta.value?.default_location || '');
  syncAuthToSelectedSource();
  persistAuthSession();
  resetPlanDerivedState();
  clearClarificationAnswers();
  planResponse.value = null;
  refreshWeatherForecast({ silent: true, force: true });
}

function openSettingPanel(key) {
  if (!settingConfig[key]) return;
  activeSetting.value = activeSetting.value === key ? null : key;
  customSettingValue.value = '';
}

function toggleQuickSettings() {
  quickSettingsExpanded.value = !quickSettingsExpanded.value;
  if (!quickSettingsExpanded.value) closeSettingPanel();
}

function expandQuickSettingsFromCollapsed() {
  if (!quickSettingsExpanded.value) {
    quickSettingsExpanded.value = true;
  }
}

function openCollapsedSetting(key) {
  openSettingPanel(key);
}

function closeSettingPanel() {
  activeSetting.value = null;
  customSettingValue.value = '';
}

function isWeatherAffectingSetting(key) {
  return ['target_date', 'start_time', 'location', 'weather_source', 'city_source', 'district_source'].includes(key);
}

function scheduleWeatherRefresh(key) {
  if (!isWeatherAffectingSetting(key)) return;
  window.clearTimeout(weatherRefreshTimer);
  weatherRefreshTimer = window.setTimeout(() => {
    refreshWeatherForecast({ silent: true });
  }, 120);
}

function selectSettingOption(value) {
  const key = activeSetting.value;
  if (!key) return;
  if (key === 'city_source') {
    closeSettingPanel();
    applyCitySourceSelection(value);
    return;
  }
  if (key === 'district_source') {
    closeSettingPanel();
    applyDistrictSourceSelection(value);
    return;
  }
  formState.value[key] = key === 'target_date' ? normalizeTargetDate(value) : value;
  explicitFormFields.value.add(key);
  clearClarificationAnswers();
  if (key === 'weather_source') {
    window.localStorage.setItem(WEATHER_SOURCE_KEY, formState.value.weather_source);
    closeSettingPanel();
    refreshWeatherForecast({ silent: true, force: true });
    return;
  }
  closeSettingPanel();
  scheduleWeatherRefresh(key);
}

function clearSettingOption() {
  const key = activeSetting.value;
  if (!key) return;
  formState.value[key] = key === 'target_date' ? dateKeyForOffset(0) : (key === 'weather_source' ? 'demo' : '');
  explicitFormFields.value.delete(key);
  clearClarificationAnswers();
  if (key === 'weather_source') {
    window.localStorage.setItem(WEATHER_SOURCE_KEY, formState.value.weather_source);
    closeSettingPanel();
    refreshWeatherForecast({ silent: true, force: true });
    return;
  }
  closeSettingPanel();
  scheduleWeatherRefresh(key);
}

function applyCustomSetting() {
  const key = activeSetting.value;
  const config = activeSettingConfig.value;
  const value = String(customSettingValue.value || '').trim();
  if (!key || !config || !value) return;

  if (config.inputType === 'date') {
    const offset = dateOffsetFromToday(value);
    if (offset === null || offset < 0 || offset > PLANNING_DATE_WINDOW_DAYS) {
      showUrgentToast(`请选择未来 ${PLANNING_DATE_WINDOW_DAYS} 天内的日期`);
      return;
    }
    formState.value[key] = normalizeTargetDate(value);
  } else if (config.inputType === 'number') {
    const numberValue = Number(value);
    if (!Number.isFinite(numberValue) || numberValue <= 0) return;
    formState.value[key] = key === 'party_size' ? Math.round(numberValue) : numberValue;
  } else {
    formState.value[key] = value;
  }
  explicitFormFields.value.add(key);
  clearClarificationAnswers();
  closeSettingPanel();
  scheduleWeatherRefresh(key);
}

function toggleWeatherSource() {
  const nextSource = formState.value.weather_source === 'amap' ? 'demo' : 'amap';
  formState.value.weather_source = nextSource;
  window.localStorage.setItem(WEATHER_SOURCE_KEY, nextSource);
  refreshWeatherForecast({ force: true });
}

function addOptionalFormValue(target, key, value, transform = (item) => item) {
  if (value === null || value === undefined || value === '') return;
  const next = transform(value);
  if (next === null || next === undefined || next === '' || Number.isNaN(next)) return;
  target[key] = next;
}

function amapCityCode(region = currentRegion.value, district = currentDistrict.value) {
  const key = `${region || ''}/${district || ''}`.toLowerCase();
  const codes = {
    'guangzhou/tianhe': '440106',
    'guangzhou/yuexiu': '440104',
    'guangzhou/panyu': '440113',
    'guangzhou/haizhu': '440105',
    'guangzhou/baiyun': '440111'
  };
  if (codes[key]) return codes[key];
  if (String(region || '').toLowerCase() === 'guangzhou') return '440100';
  return selectedDistrictMeta.value?.adcode || '440100';
}

function weatherRequestParams() {
  return {
    region: currentRegion.value,
    district: currentDistrict.value,
    time: formState.value.start_time || '14:00',
    date: normalizeTargetDate(),
    location: formState.value.location || '',
    source: weatherSourceMode.value,
    city: amapCityCode()
  };
}

function weatherRequestKey(params = weatherRequestParams()) {
  return [params.source, params.city, params.region, params.district, params.time, params.date, params.location].join('|');
}

function unavailableWeatherContext(reason = weatherState.value.error || 'weather_unavailable') {
  return {
    source: 'unavailable',
    provider: weatherSourceMode.value === 'amap' ? 'amap_weather_v1' : 'demo_weather_v1',
    requested_source: weatherSourceMode.value,
    requested_date: normalizeTargetDate(),
    date_label: selectedDateLabel.value,
    requested_time: formState.value.start_time || '',
    region: currentRegion.value,
    district: currentDistrict.value,
    location: formState.value.location || '',
    error: reason
  };
}

function compactWeatherContext(forecast = weatherState.value.forecast) {
  if (!forecast) return unavailableWeatherContext();
  const current = forecast.current || {};
  return {
    source: forecast.weather_provider || 'demo_weather_v1',
    provider: forecast.weather_provider || 'demo_weather_v1',
    requested_source: weatherSourceMode.value,
    region: forecast.region || currentRegion.value,
    district: forecast.district || currentDistrict.value,
    location: formState.value.location || '',
    requested_date: normalizeTargetDate(),
    date_label: selectedDateLabel.value,
    requested_time: forecast.requested_time || formState.value.start_time || '',
    forecast_time: forecast.forecast_time || '',
    current: {
      condition: current.condition || '',
      temperature_c: Number.isFinite(Number(current.temperature_c)) ? Number(current.temperature_c) : null,
      precipitation_probability: Number.isFinite(Number(current.precipitation_probability)) ? Number(current.precipitation_probability) : null,
      wind_level: Number.isFinite(Number(current.wind_level)) ? Number(current.wind_level) : null
    },
    risk_level: forecast.risk_level || '',
    planning_advice: Array.isArray(forecast.planning_advice) ? forecast.planning_advice.slice(0, 3) : [],
    activity_bias: forecast.activity_bias || {}
  };
}

function currentSystemTimeContext() {
  const now = new Date();
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
  const localDate = toDateKey(now);
  const localTime = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
  return {
    iso: now.toISOString(),
    local_date: localDate,
    local_time: localTime,
    timezone
  };
}

async function refreshWeatherForecast({ silent = false, force = false } = {}) {
  const params = weatherRequestParams();
  const key = weatherRequestKey(params);
  if (!force && weatherState.value.status === 'ready' && weatherState.value.lastKey === key) {
    return weatherState.value.forecast;
  }
  weatherState.value = {
    ...weatherState.value,
    status: silent ? (weatherState.value.status === 'idle' ? 'loading' : weatherState.value.status) : 'loading',
    error: ''
  };
  try {
    const forecast = await API.getWeatherForecast(params);
    weatherState.value = {
      status: 'ready',
      forecast,
      error: '',
      lastKey: key
    };
    return forecast;
  } catch (error) {
    weatherState.value = {
      status: 'error',
      forecast: null,
      error: error?.message || '天气接口暂不可用',
      lastKey: key
    };
    return null;
  }
}

function buildPlanFormData() {
  const data = {};
  data._explicit_fields = Array.from(explicitFormFields.value);
  data.target_date = normalizeTargetDate();
  data.date_label = selectedDateLabel.value;
  data.system_time_context = currentSystemTimeContext();
  data.weather_context = compactWeatherContext();
  addOptionalFormValue(data, 'location', formState.value.location);
  addOptionalFormValue(data, 'party_size', formState.value.party_size, (value) => {
    const next = Math.round(Number(value));
    return Number.isFinite(next) && next > 0 ? next : null;
  });
  addOptionalFormValue(data, 'start_time', formState.value.start_time);
  addOptionalFormValue(data, 'duration_hours', formState.value.duration_hours, (value) => {
    const next = Number(value);
    return Number.isFinite(next) && next > 0 ? next : null;
  });
  addOptionalFormValue(data, 'max_distance_km', formState.value.max_distance_km, (value) => {
    const next = Number(value);
    return Number.isFinite(next) && next > 0 ? next : null;
  });
  addOptionalFormValue(data, 'budget_level', formState.value.budget_level);
  if (formState.value.time_pressure && explicitFormFields.value.has('time_pressure')) {
    data.time_pressure = formState.value.time_pressure;
    data.special_requests = [
      ...(Array.isArray(data.special_requests) ? data.special_requests : []),
      `时间节奏：${timePressureLabel.value}`
    ];
  }
  applyClarificationAnswersToFormData(data);
  return data;
}

function customClarificationPatch(question, text) {
  const value = String(text || '').trim();
  if (!value) return {};
  const field = question?.field || '';
  if (field === 'activity_preferences' || field === 'diet_preferences' || field === 'special_requests') {
    return { [field]: [value] };
  }
  if (field === 'location') return { location: value };
  if (field === 'budget_level') return { special_requests: [`预算偏好：${value}`] };
  if (field === 'scene_type') return { special_requests: [`同行场景：${value}`] };
  return { special_requests: [value] };
}

function optionPatch(question, option) {
  if (option?.custom_input) {
    return customClarificationPatch(question, clarificationCustomInputs.value[question?.id]);
  }
  if (option?.patch && typeof option.patch === 'object' && !Array.isArray(option.patch)) {
    return option.patch;
  }
  return question?.field ? { [question.field]: option?.value } : {};
}

function selectClarificationOption(question, option) {
  if (!question?.id || !option) return;
  clarificationAnswers.value = {
    ...clarificationAnswers.value,
    [question.id]: {
      question_id: question.id,
      field: question.field || '',
      value: option.value,
      label: option.label,
      patch: optionPatch(question, option),
      custom_input: Boolean(option.custom_input),
      custom_text: option.custom_input ? (clarificationCustomInputs.value[question.id] || '') : ''
    }
  };
  if (option.custom_input) return;
  const currentIndex = clarificationQuestions.value.findIndex((item) => item.id === question.id);
  if (currentIndex >= 0 && currentIndex < clarificationQuestions.value.length - 1) {
    clarificationQuestionIndex.value = currentIndex + 1;
  }
}

function moveClarificationQuestion(delta) {
  const total = clarificationQuestions.value.length;
  if (!total) return;
  clarificationQuestionIndex.value = Math.min(
    Math.max(0, activeClarificationIndex.value + delta),
    total - 1
  );
}

function isClarificationOptionActive(question, option) {
  return clarificationAnswers.value[question?.id]?.value === option?.value;
}

function isClarificationCustomActive(question) {
  return Boolean(clarificationAnswers.value[question?.id]?.custom_input);
}

function isClarificationQuestionAnswered(question) {
  const answer = clarificationAnswers.value[question?.id];
  if (!answer) return false;
  if (!answer.custom_input) return true;
  return Boolean(String(answer.custom_text || clarificationCustomInputs.value[question.id] || '').trim());
}

function updateClarificationCustomInput(question, value) {
  if (!question?.id) return;
  clarificationCustomInputs.value = {
    ...clarificationCustomInputs.value,
    [question.id]: value
  };
  const answer = clarificationAnswers.value[question.id];
  if (!answer?.custom_input) return;
  clarificationAnswers.value = {
    ...clarificationAnswers.value,
    [question.id]: {
      ...answer,
      custom_text: value,
      patch: customClarificationPatch(question, value)
    }
  };
}

function clearClarificationAnswers() {
  clarificationAnswers.value = {};
  clarificationCustomInputs.value = {};
  clarificationQuestionIndex.value = 0;
  clarificationRound.value = 0;
}

function mergePlanPatchValue(target, key, value) {
  if (!key || value === null || value === undefined || value === '') return;
  if (Array.isArray(value)) {
    const current = Array.isArray(target[key]) ? target[key] : (target[key] ? [target[key]] : []);
    target[key] = Array.from(new Set([...current, ...value].filter((item) => item !== null && item !== undefined && item !== '')));
    return;
  }
  if (typeof value === 'object') {
    target[key] = { ...(typeof target[key] === 'object' && !Array.isArray(target[key]) ? target[key] : {}), ...value };
    return;
  }
  target[key] = value;
}

function applyClarificationAnswersToFormData(data) {
  const answers = Object.values(clarificationAnswers.value || {});
  if (!answers.length) return;
  const explicit = new Set(Array.isArray(data._explicit_fields) ? data._explicit_fields : []);
  for (const answer of answers) {
    const patch = answer?.patch && typeof answer.patch === 'object' ? answer.patch : {};
    for (const [key, value] of Object.entries(patch)) {
      mergePlanPatchValue(data, key, value);
      explicit.add(key);
    }
  }
  data._explicit_fields = Array.from(explicit);
  data._clarification_round = Math.min(2, answers.length ? clarificationRound.value + 1 : 0);
  data._clarification_answers = answers.map((answer) => ({
    question_id: answer.question_id,
    field: answer.field,
    value: answer.value,
    label: answer.label,
    custom_text: answer.custom_text || '',
    patch: answer.patch || {}
  }));
}

async function continueClarification() {
  if (isRuntimeClarification.value) {
    await resumeRuntimeClarification();
    return;
  }
  await generatePlan();
}

async function resumeRuntimeClarification() {
  const planId = planResponse.value?.plan_id;
  if (!planId) return;
  isPlanning.value = true;
  apiError.value = '';
  try {
    const answers = Object.values(clarificationAnswers.value || {});
    const result = await API.resumePlanClarification(planId, {
      user_id: currentUserId.value,
      region: currentRegion.value,
      district: currentDistrict.value,
      answers,
      form_data: buildPlanFormData(),
      ...debugPayloadExtra()
    });
    captureDebugTrace(result);
    planResponse.value = {
      ...planResponse.value,
      ...result,
      questions: [],
      runtime_clarification: null
    };
    clearClarificationAnswers();
    backgroundTask.value = result.background_task || null;
    if (result.tree?.nodes) {
      treeNodesMap.value = { ...treeNodesMap.value, ...result.tree.nodes };
      planResponse.value.tree = result.tree;
    }
    go('timeline');
    planTreePollActive.value = true;
    planTreePollTimer = window.setTimeout(pollPlanTree, PLAN_TREE_FIRST_POLL_DELAY_MS);
  } catch (error) {
    setApiError(error);
  } finally {
    isPlanning.value = false;
  }
}

function normalizeBehaviorProfile(profile = {}) {
  const fallbackAxes = behaviorProfile.value.axes || [];
  return {
    code: profile.code || 'QFNA',
    type_name: profile.type_name || profile.typeName || '稳行策划型',
    confidence: Math.max(0, Math.min(100, Number(profile.confidence ?? 50))),
    summary: profile.summary || '',
    matching_hint: profile.matching_hint || profile.matchingHint || '当前请求优先，画像仅用于同分方案微调',
    evidence: Array.isArray(profile.evidence) ? profile.evidence.filter(Boolean).slice(0, 4) : [],
    axes: (Array.isArray(profile.axes) && profile.axes.length ? profile.axes : fallbackAxes).map((axis, index) => ({
      key: axis.key || `axis_${index}`,
      label: axis.label || axis.key || '行为维度',
      low_label: axis.low_label || axis.lowLabel || '低',
      high_label: axis.high_label || axis.highLabel || '高',
      value: Math.max(0, Math.min(100, Number(axis.value ?? 50))),
      evidence: Array.isArray(axis.evidence) ? axis.evidence : []
    }))
  };
}

function accountBehaviorLabel(account = {}) {
  const label = account.behavior_profile?.type_name || account.account_style_label || '行为画像';
  const isLocalAccount = account.account && !String(account.account).endsWith('_demo');
  return isLocalAccount ? `${account.account} · ${label}` : label;
}

function createLoggedOutAuthState() {
  return {
    isLoggedIn: false,
    user_id: '',
    account: '',
    display_name: '',
    avatar_text: '',
    account_style_label: '',
    region: 'guangzhou',
    district: 'tianhe',
    city_name: '',
    district_name: '',
    joined_at: '',
    access_token: '',
    requires_onboarding: false
  };
}

function applyMemoryProfile(profile = {}) {
  memoryProfileUserId.value = profile.user_id || profile.user?.user_id || currentUserId.value;
  if (profile.user) {
    authState.value = {
      ...authState.value,
      ...normalizeAuthPayload({ user: profile.user, session: { access_token: authState.value.access_token } }, profile.user.account || profile.user.user_id)
    };
  }
  if (profile.preferences?.food || profile.preferences?.activity) {
    preferenceTags.value = {
      food: profile.preferences.food || preferenceTags.value.food,
      activity: profile.preferences.activity || preferenceTags.value.activity
    };
  }
  formState.value.party_size = defaultPartySizeForAccount(authState.value.account, profile);
  if (profile.style) {
    styleState.value = {
      distance: Number(profile.style.distance ?? styleState.value.distance),
      surprise: Number(profile.style.surprise ?? styleState.value.surprise),
      queue: Number(profile.style.queue ?? styleState.value.queue)
    };
  }
  if (profile.behavior_profile) {
    behaviorProfile.value = normalizeBehaviorProfile(profile.behavior_profile);
    authState.value.account_style_label = behaviorProfile.value.type_name;
  }
  if (Array.isArray(profile.history)) {
    const items = profile.history
      .map((item, index) => ({
        id: item.id || item.history_id || `history-${index}`,
        text: item.text || item.feedback || item.summary || item,
        metadata: item.metadata || {}
      }))
      .filter((item) => item.text);
    memoryHistory.value = items.map((item) => item.text);
    memoryHistoryIds.value = items.map((item) => item.id);
    memoryHistoryMetadata.value = items.map((item) => item.metadata || {});
  }
  if (profile.privacy) {
    preferenceState.value.memoryPaused = Boolean(profile.privacy.memory_paused ?? preferenceState.value.memoryPaused);
    preferenceState.value.localOnly = Boolean(profile.privacy.local_only ?? preferenceState.value.localOnly);
  }
}

function persistAuthSession() {
  const session = {
    isLoggedIn: authState.value.isLoggedIn,
    user_id: authState.value.user_id,
    account: authState.value.account,
    display_name: authState.value.display_name,
    avatar_text: authState.value.avatar_text,
    account_style_label: authState.value.account_style_label,
    region: authState.value.region,
    district: authState.value.district,
    city_name: authState.value.city_name,
    district_name: authState.value.district_name,
    joined_at: authState.value.joined_at,
    access_token: authState.value.access_token,
    requires_onboarding: authState.value.requires_onboarding,
    behavior_profile: behaviorProfile.value
  };
  window.sessionStorage.setItem(AUTH_SESSION_KEY, JSON.stringify(session));
}

function restoreAuthSession() {
  const raw = window.sessionStorage.getItem(AUTH_SESSION_KEY);
  if (!raw) return;
  try {
    const session = JSON.parse(raw);
    if (!session?.isLoggedIn) {
      authState.value = createLoggedOutAuthState();
      return;
    }
    if (!session?.user_id) return;
    authState.value = {
      isLoggedIn: true,
      user_id: session.user_id,
      account: session.account || '',
      display_name: session.display_name || session.user_id,
      avatar_text: session.avatar_text || '',
      account_style_label: session.account_style_label || '',
      region: session.region || 'guangzhou',
      district: session.district || 'tianhe',
      city_name: session.city_name || '',
      district_name: session.district_name || '',
      joined_at: session.joined_at || '',
      access_token: session.access_token || '',
      requires_onboarding: Boolean(session.requires_onboarding)
    };
    if (session.behavior_profile) behaviorProfile.value = normalizeBehaviorProfile(session.behavior_profile);
  } catch {
    window.sessionStorage.removeItem(AUTH_SESSION_KEY);
  }
}

function normalizeAuthPayload(payload, account) {
  const user = payload?.user || {};
  const session = payload?.session || {};
  const onboardingCompleted = user.onboarding_completed;
  return {
    isLoggedIn: true,
    user_id: user.user_id || account,
    account: user.account || account,
    display_name: user.display_name || user.name || account,
    avatar_text: user.avatar_text || '',
    account_style_label: user.account_style_label || '',
    region: user.region || 'guangzhou',
    district: user.district || 'tianhe',
    city_name: user.city_name || '',
    district_name: user.district_name || '',
    joined_at: user.joined_at || '',
    access_token: session.access_token || payload?.access_token || '',
    requires_onboarding: Boolean(payload?.requires_onboarding || onboardingCompleted === false)
  };
}

function applyAccountQuickDefaults() {
  formState.value.party_size = defaultPartySizeForAccount(authState.value.account);
  formState.value.target_date = dateKeyForOffset(0);
  formState.value.start_time = settingConfig.start_time.options[0]?.value ?? '';
  formState.value.location = settingConfig.location.options[0]?.value ?? '';
  formState.value.max_distance_km = settingConfig.max_distance_km.options[0]?.value ?? '';
  formState.value.budget_level = settingConfig.budget_level.options[0]?.value ?? '';
  formState.value.time_pressure = settingConfig.time_pressure.options[0]?.value ?? '';
}

function fallbackPresetAccounts() {
  return [
    { account: 'family_demo', display_name: '周末家庭号', avatar_text: '家', account_style_label: '亲子稳妥型', user_id: 'u_001', region: 'guangzhou', district: 'tianhe', city_name: '广州', district_name: '天河区' },
    { account: 'friends_demo', display_name: '朋友聚会号', avatar_text: '友', account_style_label: '朋友社交型', user_id: 'u_friends', region: 'guangzhou', district: 'yuexiu', city_name: '广州', district_name: '越秀区' },
    { account: 'solo_demo', display_name: '独处放松号', avatar_text: '静', account_style_label: '独处安静型', user_id: 'u_solo', region: 'guangzhou', district: 'haizhu', city_name: '广州', district_name: '海珠区' },
    { account: 'explorer_demo', display_name: '城市探索号', avatar_text: '探', account_style_label: '高探索长距离型', user_id: 'u_explorer', region: 'guangzhou', district: 'panyu', city_name: '广州', district_name: '番禺区' },
    { account: 'couple_demo', display_name: '约会纪念号', avatar_text: '约', account_style_label: '约会氛围型', user_id: 'u_couple', region: 'guangzhou', district: 'baiyun', city_name: '广州', district_name: '白云区' }
  ];
}

async function loadPresetAccounts() {
  try {
    if (!AUTH_API_ENABLED) {
      presetAccounts.value = fallbackPresetAccounts();
      return;
    }
    const response = await API.getAuthAccounts();
    presetAccounts.value = Array.isArray(response.accounts) && response.accounts.length
      ? response.accounts
      : fallbackPresetAccounts();
  } catch {
    presetAccounts.value = fallbackPresetAccounts();
  }
}

async function loadCitySources() {
  try {
    const response = await API.getDemoMockCitySources();
    const sources = Array.isArray(response.sources) && response.sources.length
      ? response.sources
      : fallbackCitySources();
    citySources.value = sources;
    if (!sources.some((source) => source.source_id === selectedCitySourceId.value)) {
      selectedCitySourceId.value = response.default_source || sources[0].source_id || 'guangzhou';
    }
    const districts = selectedCitySource.value?.districts || [];
    if (!districts.some((item) => item.district === selectedDistrictId.value)) {
      selectedDistrictId.value = selectedCitySource.value?.default_district || districts[0]?.district || 'tianhe';
    }
    syncAuthToSelectedSource();
  } catch {
    citySources.value = fallbackCitySources();
    syncAuthToSelectedSource();
  }
}

function selectPresetAccount(account) {
  loginForm.value.account = account.account || '';
  loginForm.value.password = PRESET_ACCOUNT_PASSWORDS[account.account] || '';
}

function resetOnboardingQuestionnaire() {
  onboardingAnswers.value = {};
  onboardingQuestionIndex.value = 0;
  onboardingError.value = '';
}

function selectOnboardingOption(questionId, option) {
  if (!questionId || !option?.value) return;
  onboardingAnswers.value = {
    ...onboardingAnswers.value,
    [questionId]: option.value
  };
}

function isOnboardingOptionActive(questionId, optionValue) {
  return onboardingAnswers.value[questionId] === optionValue;
}

function moveOnboardingQuestion(delta) {
  const total = onboardingQuestions.value.length;
  if (!total) return;
  onboardingQuestionIndex.value = Math.min(
    Math.max(0, activeOnboardingIndex.value + delta),
    total - 1
  );
}

async function loginAccount() {
  const account = loginForm.value.account.trim();
  const password = loginForm.value.password;
  authError.value = '';
  registerError.value = '';
  if (!account || !password) {
    authError.value = '请输入账号和密码。';
    return;
  }

  isAuthSubmitting.value = true;
  try {
    let nextAuth;
    if (AUTH_API_ENABLED) {
      const response = await API.login({
        account,
        password
      });
      nextAuth = normalizeAuthPayload(response, account);
      authState.value = nextAuth;
      if (response.memory_profile) applyMemoryProfile(response.memory_profile);
    } else {
      nextAuth = normalizeAuthPayload(null, account);
      authState.value = nextAuth;
    }
    applyAccountDefaultPrompt({ force: true });
    formState.value.party_size = defaultPartySizeForAccount(authState.value.account);
    loginForm.value.password = '';
    persistAuthSession();
    if (isOnboardingRequired.value) {
      resetOnboardingQuestionnaire();
      go('onboarding');
    } else {
      await loadReservedMemoryProfile();
    }
    refreshWeatherForecast({ silent: true, force: true });
  } catch (error) {
    authError.value = isEndpointUnavailable(error)
      ? '登录接口尚未接入，暂时无法使用后端登录。'
      : formatApiError(error);
  } finally {
    isAuthSubmitting.value = false;
  }
}

async function registerAccount() {
  const displayName = registerForm.value.display_name.trim();
  const account = registerForm.value.account.trim();
  const password = registerForm.value.password;
  authError.value = '';
  registerError.value = '';
  if (!displayName || !account || !password) {
    registerError.value = '请完整填写昵称、邮箱和密码。';
    return;
  }
  if (!EMAIL_ACCOUNT_PATTERN.test(account)) {
    registerError.value = '新账号请使用有效邮箱地址。';
    return;
  }

  isAuthSubmitting.value = true;
  try {
    if (!AUTH_API_ENABLED) {
      throw new Error('AUTH_REGISTER_UNAVAILABLE');
    }
    const response = await API.register({
      display_name: displayName,
      account,
      password,
      region: currentRegion.value,
      district: selectedDistrictId.value
    });
    authState.value = normalizeAuthPayload(response, account);
    if (response.memory_profile) applyMemoryProfile(response.memory_profile);
    loginForm.value.account = account;
    loginForm.value.password = '';
    registerForm.value = {
      display_name: '',
      account: '',
      password: ''
    };
    applyAccountDefaultPrompt({ force: true });
    formState.value.party_size = defaultPartySizeForAccount(authState.value.account);
    resetOnboardingQuestionnaire();
    persistAuthSession();
    go('onboarding');
  } catch (error) {
    registerError.value = isEndpointUnavailable(error) || error?.message === 'AUTH_REGISTER_UNAVAILABLE'
      ? '注册接口尚未接入，当前环境无法创建新账号。'
      : formatApiError(error);
  } finally {
    isAuthSubmitting.value = false;
  }
}

async function submitOnboardingQuestionnaire() {
  onboardingError.value = '';
  if (!authState.value.isLoggedIn || !currentUserId.value || currentUserId.value === DEFAULT_USER_ID) {
    onboardingError.value = '请先登录或创建账号后再完成初始化问卷。';
    return;
  }
  if (!onboardingCompleted.value) {
    onboardingError.value = '请先完成所有选择题。';
    return;
  }

  isAuthSubmitting.value = true;
  try {
    if (!AUTH_API_ENABLED) {
      throw new Error('MEMORY_ONBOARDING_UNAVAILABLE');
    }
    const response = await API.submitOnboarding(currentUserId.value, {
      region: authState.value.region || currentRegion.value,
      district: authState.value.district || selectedDistrictId.value,
      answers: onboardingAnswers.value
    });
    if (response.profile) applyMemoryProfile(response.profile);
    authState.value = {
      ...authState.value,
      requires_onboarding: false
    };
    persistAuthSession();
    await loadReservedMemoryProfile();
    go('memory');
  } catch (error) {
    onboardingError.value = isEndpointUnavailable(error) || error?.message === 'MEMORY_ONBOARDING_UNAVAILABLE'
      ? '问卷接口尚未接入，当前环境无法完成初始化。'
      : formatApiError(error);
  } finally {
    isAuthSubmitting.value = false;
  }
}

async function logoutAccount() {
  authError.value = '';
  registerError.value = '';
  onboardingError.value = '';
  isAuthSubmitting.value = true;
  try {
    if (AUTH_API_ENABLED) {
      await API.logout({ user_id: currentUserId.value }, authState.value.access_token);
    }
  } catch (error) {
    if (!isEndpointUnavailable(error)) {
      authError.value = formatApiError(error);
      isAuthSubmitting.value = false;
      return;
    }
  }

  authState.value = createLoggedOutAuthState();
  memoryProfileUserId.value = '';
  applyAccountDefaultPrompt({ force: true });
  formState.value.party_size = defaultPartySizeForAccount('');
  persistAuthSession();
  loginForm.value = { account: '', password: '' };
  registerForm.value = { display_name: '', account: '', password: '' };
  resetOnboardingQuestionnaire();
  closePanel();
  go('memory');
  isAuthSubmitting.value = false;
  refreshWeatherForecast({ silent: true, force: true });
  requestAnimationFrame(() => window.scrollTo({ top: 0, behavior: 'auto' }));
}

function handleReservedApiError(error, message = '保存失败，请稍后重试') {
  if (isEndpointUnavailable(error)) return false;
  apiError.value = formatApiError(error);
  showUrgentToast(message);
  return true;
}

function setApiError(error) {
  apiError.value = formatApiError(error);
  showUrgentToast('关键请求失败，需要检查后重试');
}

async function loadReservedMemoryProfile() {
  if (!RESERVED_MEMORY_API_ENABLED) return;
  if (!authState.value.isLoggedIn) return;
  try {
    const profile = await API.getMemoryProfile(currentUserId.value, memoryApiScope());
    applyMemoryProfile(profile);
    persistAuthSession();
    await loadMemoryTrips();
    refreshWeatherForecast({ silent: true, force: true });
  } catch (error) {
    handleReservedApiError(error, '记忆加载失败，请稍后重试');
  }
}

async function loadMemoryTrips() {
  if (!RESERVED_MEMORY_API_ENABLED || !authState.value.isLoggedIn) return;
  isLoadingMemoryTrips.value = true;
  try {
    const payload = await API.getMemoryTrips(currentUserId.value, {
      ...memoryApiScope(),
      limit: 20
    });
    memoryTrips.value = Array.isArray(payload?.trips) ? payload.trips : [];
  } catch (error) {
    handleReservedApiError(error, '历史行程加载失败，请稍后重试');
  } finally {
    isLoadingMemoryTrips.value = false;
  }
}

function memoryApiScope() {
  return {
    region: authState.value.region || currentRegion.value,
    district: 'all'
  };
}

async function syncReservedMemoryApi(action, payload) {
  if (!RESERVED_MEMORY_API_ENABLED) return null;
  const scopedPayload = {
    ...(payload || {}),
    ...memoryApiScope()
  };
  try {
    let profile = null;
    if (action === 'preferences') {
      const profile = await API.updateMemoryPreferences(currentUserId.value, scopedPayload);
      applyMemoryProfile(profile);
      persistAuthSession();
      refreshWeatherForecast({ silent: true, force: true });
      return profile;
    }
    if (action === 'style') profile = await API.updateMemoryStyle(currentUserId.value, scopedPayload);
    if (action === 'privacy') profile = await API.updateMemoryPrivacy(currentUserId.value, scopedPayload);
    if (action === 'historyUpdate') profile = await API.updateMemoryHistory(currentUserId.value, scopedPayload.history_id, scopedPayload);
    if (action === 'historyDelete') profile = await API.deleteMemoryHistory(currentUserId.value, scopedPayload.history_id);
    if (action === 'historyPromote') profile = await API.promoteMemoryHistory(currentUserId.value, scopedPayload.history_id, scopedPayload);
    if (action === 'historyClear') profile = await API.clearMemory(currentUserId.value, scopedPayload);
    if (profile) {
      applyMemoryProfile(profile);
      persistAuthSession();
      refreshWeatherForecast({ silent: true, force: true });
    }
    return profile;
  } catch (error) {
    handleReservedApiError(error);
    return null;
  }
}

function scheduleStyleSync() {
  window.clearTimeout(styleSyncTimer);
  styleSyncTimer = window.setTimeout(() => {
    void syncReservedMemoryApi('style', {
      style: { ...styleState.value }
    });
  }, 350);
}

function flushStyleSync() {
  window.clearTimeout(styleSyncTimer);
  return syncReservedMemoryApi('style', {
    style: { ...styleState.value }
  });
}

function toggleMemory(key) {
  preferenceState.value[key] = !preferenceState.value[key];
  showToast(key === 'memoryPaused' && preferenceState.value[key] ? '已暂停新的记忆记录' : '记忆控制已更新');
  void syncReservedMemoryApi('privacy', {
    memory_paused: preferenceState.value.memoryPaused,
    local_only: preferenceState.value.localOnly
  });
}

function showToast() {
}

function showUrgentToast(message) {
  toastMessage.value = message;
  toastLeaving.value = false;
  window.clearTimeout(showUrgentToast.timer);
  window.clearTimeout(showUrgentToast.clearTimer);
  showUrgentToast.timer = window.setTimeout(() => {
    if (toastMessage.value !== message) return;
    toastLeaving.value = true;
    showUrgentToast.clearTimer = window.setTimeout(() => {
      if (toastMessage.value === message) toastMessage.value = '';
      toastLeaving.value = false;
    }, 240);
  }, 2400);
}

function prepareAlternativeSelection(option = null) {
  const options = selectedNodeAlternatives.value;
  const currentKey = selectedAlternativeKey.value;
  const currentStillValid = options.some((item) => optionKey(item) === currentKey);
  selectedAlternativeKey.value = option
    ? optionKey(option)
    : (currentStillValid ? currentKey : (options[0] ? optionKey(options[0]) : ''));
}

function selectAlternative(option) {
  selectedAlternativeKey.value = optionKey(option);
}

async function chooseDetailAlternative(option) {
  prepareAlternativeSelection(option);
  selectAlternative(option);
  await confirmAlternativeSelection({ close: false });
}

function openTimelineAlternatives(index, option = null) {
  currentNodeIndex.value = index;
  prepareAlternativeSelection(option);
  expandedTimelineOptionIndex.value = index;
}

function toggleTimelineAlternatives(index, option = null) {
  if (expandedTimelineOptionIndex.value === index) {
    expandedTimelineOptionIndex.value = -1;
    return;
  }
  openTimelineAlternatives(index, option);
}

async function chooseTimelineAlternative(option, index) {
  currentNodeIndex.value = index;
  prepareAlternativeSelection(option);
  selectAlternative(option);
  const applied = await confirmAlternativeSelection({ close: false });
  if (applied) expandedTimelineOptionIndex.value = -1;
}

function openPanel(name) {
  activePanel.value = name;
  if (name === 'alternatives') prepareAlternativeSelection();
  if (name === 'preferences') selectedPreferenceIndexes.value = { food: [], activity: [] };
}

function normalizeMemoryTrip(trip = {}) {
  const feedback = trip.feedback_summary || {};
  return {
    ...trip,
    title: cleanUserVisibleText(trip.title || trip.plan_id || '历史行程'),
    summary: cleanUserVisibleText(trip.summary || trip.timeline_preview?.map((step) => step.title).filter(Boolean).join(' · ') || '暂无行程摘要'),
    status_label: trip.execution_status || trip.status || 'ready',
    rating: Number(feedback.rating || 0),
    tags: Array.isArray(feedback.tags) ? feedback.tags : [],
    comment: feedback.comment || '',
    updated_label: formatTripDate(trip.updated_at || trip.created_at)
  };
}

function memoryTripTimelineItems(trip = {}) {
  const timeline = Array.isArray(trip.timeline) && trip.timeline.length
    ? trip.timeline
    : (Array.isArray(trip.timeline_preview) ? trip.timeline_preview : []);
  return timeline.map((step, index) => {
    const transport = step.transport_from_parent || {};
    const time = Array.isArray(step.time) ? step.time.join('-') : (step.time || step.start_time || step.time_label || '');
    const location = step.location_name || step.place_name || step.address || step.map_label || transport.destination_name || '';
    const cost = step.estimated_cost || step.price || transport.estimated_cost;
    const meta = [
      step.type,
      location,
      cost ? `¥${formatMoneyValue(cost) || cost}` : ''
    ].filter(Boolean).map(cleanUserVisibleText);
    return {
      id: step.step_id || step.node_id || `trip-step-${index}`,
      time: cleanUserVisibleText(time) || `第 ${index + 1} 站`,
      title: cleanUserVisibleText(step.title || step.name || step.summary || step.detail || `行程节点 ${index + 1}`),
      detail: cleanUserVisibleText(step.detail || step.summary || transport.route_summary || ''),
      meta
    };
  });
}

function memoryTripExecutionRows(trip = {}) {
  const result = trip.execution_result || {};
  const rows = Array.isArray(result.results) ? result.results : [];
  return rows.map((row, index) => {
    const payload = row.result || {};
    return {
      id: row.step_id || `trip-exec-${index}`,
      status: cleanUserVisibleText(row.status || 'unknown'),
      title: cleanUserVisibleText(payload.title || payload.order_id || row.action || row.step_id || `执行结果 ${index + 1}`),
      detail: cleanUserVisibleText(payload.detail || row.error || payload.message || '')
    };
  });
}

function formatTripDate(value) {
  if (!value) return '时间待记录';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value).slice(0, 16);
  return date.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' });
}

async function openMemoryTrip(trip) {
  const normalized = normalizeMemoryTrip(trip);
  selectedMemoryTrip.value = normalized;
  tripFeedbackDraft.value = {
    rating: normalized.rating || 0,
    tags: [...(normalized.tags || [])],
    comment: normalized.comment || ''
  };
  openPanel('tripFeedback');
  if (!RESERVED_MEMORY_API_ENABLED || !normalized.plan_id) return;
  try {
    const detail = await API.getMemoryTripDetail(currentUserId.value, normalized.plan_id, memoryApiScope());
    if (detail?.trip) {
      selectedMemoryTrip.value = normalizeMemoryTrip(detail.trip);
    }
  } catch (error) {
    handleReservedApiError(error, '历史行程详情加载失败，请稍后重试');
  }
}

function setTripRating(rating) {
  tripFeedbackDraft.value.rating = rating;
}

function toggleTripFeedbackTag(tag) {
  const tags = new Set(tripFeedbackDraft.value.tags || []);
  if (tags.has(tag)) tags.delete(tag);
  else tags.add(tag);
  tripFeedbackDraft.value.tags = Array.from(tags);
}

async function submitTripFeedback() {
  if (!selectedMemoryTrip.value?.plan_id || !tripFeedbackDraft.value.rating) return;
  isSavingTripFeedback.value = true;
  try {
    const response = await API.feedback({
      event_type: 'feedback_update',
      user_id: currentUserId.value,
      plan_id: selectedMemoryTrip.value.plan_id,
      selected_candidate_id: selectedMemoryTrip.value.plan_id,
      rejected_candidate_ids: [],
      user_action: 'trip_reviewed',
      region: selectedMemoryTrip.value.region || authState.value.region || currentRegion.value,
      district: selectedMemoryTrip.value.district || currentDistrict.value,
      reward_detail: {
        source: 'trip_history',
        final_rating: tripFeedbackDraft.value.rating,
        tags: tripFeedbackDraft.value.tags || [],
        comment: tripFeedbackDraft.value.comment || ''
      }
    });
    await loadReservedMemoryProfile();
    closePanel();
    const memoryUpdate = response?.memory_update || {};
    showUrgentToast(
      memoryUpdate.skipped_due_to_memory_paused
        ? '暂停记忆：仅保存到该行程评价'
        : (memoryUpdate.memory_promoted ? '已生成记忆' : '已保存为过往评价')
    );
  } catch (error) {
    setApiError(error);
  } finally {
    isSavingTripFeedback.value = false;
  }
}

function closePanel() {
  activePanel.value = '';
  expandedTimelineOptionIndex.value = -1;
  editingHistoryIndex.value = -1;
  historyDraft.value = '';
  selectedMemoryTrip.value = null;
  selectedFeedbackMemoryItem.value = null;
  selectedPreferenceIndexes.value = { food: [], activity: [] };
  tripFeedbackDraft.value = { rating: 0, tags: [], comment: '' };
}

function updatePreferenceTag(group, index, value) {
  const next = value.trim();
  if (!next) return;
  preferenceTags.value[group][index] = next;
  showToast('偏好标签已更新');
  void syncReservedMemoryApi('preferences', {
    preferences: normalizedPreferenceTags()
  });
}

function togglePreferenceSelection(group, index) {
  const current = new Set(selectedPreferenceIndexes.value[group] || []);
  if (current.has(index)) current.delete(index);
  else current.add(index);
  selectedPreferenceIndexes.value = {
    ...selectedPreferenceIndexes.value,
    [group]: Array.from(current).sort((a, b) => a - b)
  };
}

function addPreferenceTag(group) {
  preferenceTags.value[group] = [...(preferenceTags.value[group] || []), ''];
  selectedPreferenceIndexes.value = {
    ...selectedPreferenceIndexes.value,
    [group]: []
  };
}

function deleteSelectedPreferenceTags(group) {
  const selected = new Set(selectedPreferenceIndexes.value[group] || []);
  if (!selected.size) {
    showToast('请先选择要删除的偏好');
    return;
  }
  preferenceTags.value[group] = (preferenceTags.value[group] || []).filter((_, index) => !selected.has(index));
  selectedPreferenceIndexes.value = {
    ...selectedPreferenceIndexes.value,
    [group]: []
  };
}

async function savePreferencesPanel() {
  const profile = await syncReservedMemoryApi('preferences', {
    preferences: normalizedPreferenceTags()
  });
  if (!profile && RESERVED_MEMORY_API_ENABLED) return;
  closePanel();
  showUrgentToast('偏好已保存');
}

function normalizedPreferenceTags() {
  return {
    food: (preferenceTags.value.food || []).map((tag) => String(tag || '').trim()).filter(Boolean),
    activity: (preferenceTags.value.activity || []).map((tag) => String(tag || '').trim()).filter(Boolean)
  };
}

function updateStyleFromPointer(key, event) {
  const rect = event.currentTarget.getBoundingClientRect();
  const ratio = (event.clientX - rect.left) / rect.width;
  const next = Math.max(0, Math.min(100, Math.round(ratio * 100)));
  styleState.value[key] = next;
}

function handleStylePointerDown(key, event) {
  event.currentTarget.setPointerCapture?.(event.pointerId);
  updateStyleFromPointer(key, event);
  scheduleStyleSync();
  showToast('计划风格已更新');
}

function handleStylePointerMove(key, event) {
  if (event.buttons !== 1) return;
  updateStyleFromPointer(key, event);
  scheduleStyleSync();
}

function handleStylePointerUp(key, event) {
  if (typeof event?.clientX === 'number') {
    updateStyleFromPointer(key, event);
  }
  event?.currentTarget?.releasePointerCapture?.(event.pointerId);
  void flushStyleSync();
}

function openHistoryEditor(index) {
  editingHistoryIndex.value = index;
  historyDraft.value = memoryHistory.value[index] || '';
  activePanel.value = 'history';
}

function openFeedbackMemoryCenter(section = 'reviews') {
  activeFeedbackMemorySection.value = section;
  activePanel.value = 'feedbackMemoryCenter';
}

function selectFeedbackMemorySection(section) {
  activeFeedbackMemorySection.value = section;
}

function openFeedbackMemoryItemMenu(item) {
  selectedFeedbackMemoryItem.value = item;
  editingHistoryIndex.value = item.index;
  historyDraft.value = item.text || '';
  activePanel.value = 'feedbackMemoryItem';
}

function backToFeedbackMemoryCenter() {
  activePanel.value = 'feedbackMemoryCenter';
}

function openMemoryTripsFromFeedback() {
  closePanel();
  go('memoryTrips');
}

function saveHistoryDraft() {
  const next = historyDraft.value.trim();
  if (editingHistoryIndex.value < 0 || !next) return;
  const historyId = memoryHistoryIds.value[editingHistoryIndex.value] || `history-${editingHistoryIndex.value}`;
  const history = [...memoryHistory.value];
  history[editingHistoryIndex.value] = next;
  memoryHistory.value = history;
  closePanel();
  showToast('历史反馈已更新');
  void syncReservedMemoryApi('historyUpdate', {
    region: currentRegion.value,
    district: currentDistrict.value,
    history_id: historyId,
    text: next
  });
}

function saveFeedbackMemoryItem() {
  const next = historyDraft.value.trim();
  if (!selectedFeedbackMemoryItem.value || !next) return;
  const index = selectedFeedbackMemoryItem.value.index;
  const historyId = selectedFeedbackMemoryItem.value.id;
  const history = [...memoryHistory.value];
  history[index] = next;
  memoryHistory.value = history;
  closePanel();
  showToast('反馈与记忆已更新');
  void syncReservedMemoryApi('historyUpdate', {
    history_id: historyId,
    text: next
  });
}

function deleteOneMemory() {
  const historyId = memoryHistoryIds.value[0] || 'history-0';
  memoryHistory.value = memoryHistory.value.slice(1);
  memoryHistoryIds.value = memoryHistoryIds.value.slice(1);
  closePanel();
  showToast('已删除一条记忆');
  void syncReservedMemoryApi('historyDelete', {
    region: currentRegion.value,
    district: currentDistrict.value,
    history_id: historyId
  });
}

function deleteFeedbackMemoryItem() {
  if (!selectedFeedbackMemoryItem.value) return;
  const index = selectedFeedbackMemoryItem.value.index;
  const historyId = selectedFeedbackMemoryItem.value.id;
  memoryHistory.value = memoryHistory.value.filter((_, itemIndex) => itemIndex !== index);
  memoryHistoryIds.value = memoryHistoryIds.value.filter((_, itemIndex) => itemIndex !== index);
  memoryHistoryMetadata.value = memoryHistoryMetadata.value.filter((_, itemIndex) => itemIndex !== index);
  closePanel();
  showToast('已删除反馈与记忆');
  void syncReservedMemoryApi('historyDelete', {
    history_id: historyId
  });
}

async function promoteFeedbackMemoryItem() {
  if (!selectedFeedbackMemoryItem.value?.canPromote) return;
  const historyId = selectedFeedbackMemoryItem.value.id;
  activeFeedbackMemorySection.value = 'memories';
  closePanel();
  showToast('正在转为记忆');
  const profile = await syncReservedMemoryApi('historyPromote', {
    history_id: historyId
  });
  if (profile) {
    activeFeedbackMemorySection.value = 'memories';
    activePanel.value = 'feedbackMemoryCenter';
    showToast('已生成记忆');
  }
}

function clearMemory() {
  memoryHistory.value = [];
  memoryHistoryIds.value = [];
  memoryHistoryMetadata.value = [];
  closePanel();
  showToast('已清空记忆');
  void syncReservedMemoryApi('historyClear', {
    region: currentRegion.value,
    district: currentDistrict.value,
    scope: 'history'
  });
}

function applyAlternative(title) {
  replacedDinnerTitle.value = title;
  closePanel();
  showToast(`已替换为 ${title}`);
}

async function confirmAlternativeSelection({ close = true } = {}) {
  const option = selectedNodeAlternatives.value.find((item) => optionKey(item) === selectedAlternativeKey.value)
    || selectedNodeAlternatives.value[0];
  if (!option) return false;
  const node = selectedTimelineNode.value;
  const resolvedParentNodeId = option.parent_node_id || treeNodesMap.value[option.node_id]?.parent_id || node.raw?.node_id;
  if (planResponse.value?.plan_id && resolvedParentNodeId && !String(option.node_id).startsWith('fallback-')) {
    const applied = await selectTimelineOption(node, option.child_index, {
      keepIndex: true,
      parentNodeId: resolvedParentNodeId
    });
    if (!applied) return false;
  } else {
    replacedDinnerTitle.value = option.title;
  }
  selectedAlternativeKey.value = optionKey(option);
  if (close) closePanel();
  return true;
}

function toggleAction(index) {
  const next = new Set(selectedActionIndexes.value);
  if (next.has(index)) next.delete(index);
  else next.add(index);
  selectedActionIndexes.value = next;
}

function deferFailedExecution(row) {
  const next = new Set(deferredExecutionTitles.value);
  next.add(row.title);
  deferredExecutionTitles.value = next;
  showToast('已标记为稍后处理');
}

function openExecutionDetail(row) {
  if (!row) return;
  selectedExecutionDetail.value = row;
  go('executionDetail');
}

function toggleExecutionSort() {
  executionSortDesc.value = !executionSortDesc.value;
  showToast(executionSortDesc.value ? '已按时间倒序排列' : '已按时间正序排列');
}

function defaultExecutionDecisionOption(decision) {
  const options = Array.isArray(decision?.options) ? decision.options : [];
  return options.find((option) => option.recommended)?.id || options[0]?.id || 'keep_retry';
}

function syncExecutionDecisionSelections(source = executionResult.value || executionStatus.value?.result || {}) {
  const decisions = Array.isArray(source?.decision_required) ? source.decision_required : [];
  const current = executionDecisionSelections.value || {};
  const next = {};
  for (const decision of decisions) {
    const stepId = decision?.step_id;
    if (!stepId) continue;
    const optionIds = new Set((decision.options || []).map((option) => option.id));
    next[stepId] = optionIds.has(current[stepId]) ? current[stepId] : defaultExecutionDecisionOption(decision);
  }
  executionDecisionSelections.value = next;
}

function chooseExecutionDecision(stepId, optionId) {
  executionDecisionSelections.value = {
    ...executionDecisionSelections.value,
    [stepId]: optionId
  };
}

function selectedExecutionDecisionPayload() {
  const payload = {};
  for (const decision of executionDecisionRequired.value) {
    const stepId = decision?.step_id;
    if (!stepId) continue;
    payload[stepId] = executionDecisionSelections.value[stepId] || defaultExecutionDecisionOption(decision);
  }
  return payload;
}

async function submitExecutionDecisions() {
  const candidate = selectedCandidate.value;
  if (!planResponse.value?.plan_id || !candidate || !executionDecisionRequired.value.length) return;
  isExecuting.value = true;
  apiError.value = '';
  try {
    const previous = executionResult.value || executionStatus.value?.result || null;
    const decisions = selectedExecutionDecisionPayload();
    const nextResult = await API.execute({
      user_id: currentUserId.value,
      plan_id: planResponse.value.plan_id,
      candidate_id: candidate.candidate_id || selectedCandidateId.value,
      confirmed_steps: Object.keys(decisions),
      selected_transport_modes: selectedTransportModes.value,
      execution_decisions: decisions,
      region: currentRegion.value,
      district: currentDistrict.value,
      ...debugPayloadExtra()
    });
    captureDebugTrace(nextResult);
    executionResult.value = mergeExecutionResult(previous, nextResult, decisions);
    executionStatus.value = {
      plan_id: planResponse.value.plan_id,
      status: executionResult.value.status,
      result: executionResult.value
    };
    syncExecutionDecisionSelections(executionResult.value);
    showToast(executionDecisionRequired.value.length ? '仍有执行项待选择' : '备选方案已继续执行');
  } catch (error) {
    setApiError(error);
  } finally {
    isExecuting.value = false;
  }
}

async function sendFeedback(action) {
  if (!planResponse.value?.plan_id) return;
  try {
    await API.feedback({
      event_type: 'feedback_update',
      user_id: currentUserId.value,
      plan_id: planResponse.value.plan_id,
      selected_candidate_id: selectedCandidateId.value,
      rejected_candidate_ids: [],
      user_action: action === 'accept' ? 'accepted_update' : 'kept_original',
      reward_detail: { source: 'risk_panel', accepted_update: action === 'accept' }
    });
  } catch (error) {
    setApiError(error);
  }
}

function openNodeDetail(index) {
  currentNodeIndex.value = index;
  selectedAlternativeKey.value = '';
  expandedTimelineOptionIndex.value = -1;
  go('detail');
}

async function confirmCurrentNode() {
  if (selectedAlternativeKey.value) {
    const applied = await confirmAlternativeSelection({ close: false });
    if (!applied) return;
  }
  if (!(await verifyExternalTimelineBeforeConfirm('single'))) return;
  finishConfirmCurrentNode();
}

function finishConfirmCurrentNode() {
  const node = selectedTimelineNode.value;
  const key = node.raw?.step_id || node.id || `fallback-${currentNodeIndex.value}`;
  confirmedStepKeys.value = new Set([...confirmedStepKeys.value, key]);
  showToast('该节点已确认');
  go('confirm');
}

async function confirmAllNodes() {
  if (!timelineNodes.value.length || !currentTimelineComplete.value) {
    showToast(isBlockingBackfillFailure() ? '真实计划生成失败，请重新生成' : '真实计划尚未生成完成');
    return;
  }
  if (!(await verifyExternalTimelineBeforeConfirm('all'))) return;
  finishConfirmAllNodes();
}

function finishConfirmAllNodes() {
  const keys = timelineNodes.value.map((node, index) => node.raw?.step_id || node.id || `fallback-${index}`);
  confirmedStepKeys.value = new Set(keys);
  showToast('全部节点已确认');
  go('confirm');
}

function externalTimelineNodes() {
  return timelineNodes.value.filter((node) => {
    const raw = node?.raw || {};
    const source = String(raw.resource_source || node.resource_source || '');
    return source.startsWith('amap_') || raw.confirmable === false || node.confirmable === false;
  });
}

async function verifyExternalTimelineBeforeConfirm(mode = 'all') {
  const nodes = externalTimelineNodes();
  if (!nodes.length) return true;
  pendingExternalConfirmMode.value = mode;
  for (const node of nodes) {
    const verified = await verifyExternalNodeBeforeConfirm(node);
    if (!verified) return false;
  }
  pendingExternalConfirmMode.value = '';
  return true;
}

async function verifyExternalNodeBeforeConfirm(node, externalDecisionAction = '') {
  const raw = node.raw || {};
  const treeNode = raw.tree_node || treeNodesMap.value[raw.node_id] || {};
  const parentNodeId = treeNode.parent_id || raw.base_node_id || '';
  const selectedChildIndex = Number(treeNode.child_index ?? 0);
  if (!planResponse.value?.plan_id || !parentNodeId || Number.isNaN(selectedChildIndex)) return true;
  isPlanning.value = true;
  try {
    const selection = await API.selectPlanOption({
      user_id: currentUserId.value,
      plan_id: planResponse.value.plan_id,
      parent_node_id: parentNodeId,
      selected_child_index: selectedChildIndex,
      region: currentRegion.value,
      district: currentDistrict.value,
      verify_external: true,
      external_decision_action: externalDecisionAction,
      ...debugPayloadExtra()
    });
    captureDebugTrace(selection);
    if (selection.external_decision_required) {
      externalDecisionDialog.value = { node, decision: selection.external_decision_required };
      activePanel.value = 'externalDecision';
      return false;
    }
    applySelectionResult(selection);
    return true;
  } catch (error) {
    setApiError(error);
    return false;
  } finally {
    isPlanning.value = false;
  }
}

async function applyExternalDecision(action) {
  const context = externalDecisionDialog.value;
  if (!context || action === 'cancel') {
    externalDecisionDialog.value = null;
    pendingExternalConfirmMode.value = '';
    closePanel();
    return;
  }
  const applied = await verifyExternalNodeBeforeConfirm(context.node, action);
  externalDecisionDialog.value = null;
  closePanel();
  if (!applied) return;
  if (pendingExternalConfirmMode.value === 'single') finishConfirmCurrentNode();
  else finishConfirmAllNodes();
  pendingExternalConfirmMode.value = '';
}

function stepIdsForSelectedActions() {
  const candidate = selectedCandidate.value;
  const actions = candidate?.actions || [];
  const timeline = candidate?.timeline || [];
  const selectedStepIds = selectedTimelineStepIds();
  if (selectedStepIds.length) return selectedStepIds;
  if (!actions.length || !timeline.length) {
    return timeline.map((step) => step.step_id).filter((stepId) => stepId && !executedStepIds.value.has(stepId));
  }
  return actions
    .filter((_, index) => selectedActionIndexes.value.has(index))
    .map((action, index) => action.step_id || timeline[index]?.step_id)
    .filter((stepId) => !executedStepIds.value.has(stepId))
    .filter(Boolean);
}

async function executeSelectedActions() {
  const candidate = selectedCandidate.value;
  if (!planResponse.value?.plan_id || !candidate) {
    apiError.value = '后端尚未返回 plan_id，无法执行动作。';
    return;
  }
  const pendingSteps = stepIdsForSelectedActions();
  if (!pendingSteps.length && !(unsupportedActionRows.value.length && !executableActionRows.value.length)) {
    showToast('这些动作已执行，可在执行页查看详情');
    closePanel();
    go('execution');
    return;
  }

  isExecuting.value = true;
  apiError.value = '';
  try {
    executionResult.value = await API.execute({
      user_id: currentUserId.value,
      plan_id: planResponse.value.plan_id,
      candidate_id: candidate.candidate_id || selectedCandidateId.value,
      confirmed_steps: pendingSteps,
      selected_transport_modes: selectedTransportModes.value,
      region: currentRegion.value,
      district: currentDistrict.value,
      ...debugPayloadExtra()
    });
    captureDebugTrace(executionResult.value);
    executionStatus.value = {
      plan_id: planResponse.value.plan_id,
      status: executionResult.value.status,
      result: executionResult.value
    };
    syncExecutionDecisionSelections(executionResult.value);
    closePanel();
    go('execution');
  } catch (error) {
    setApiError(error);
  } finally {
    isExecuting.value = false;
  }
}

function toggleTimelineMode() {
  if (!manualTimelineMode.value) {
    manualTimelineMode.value = true;
    timelineRevealCount.value = 1;
    showToast('已进入逐个查看模式');
    return;
  }
  if (timelineRevealCount.value < timelineNodes.value.length) {
    timelineRevealCount.value += 1;
    showToast(`已显示 ${timelineRevealCount.value} 个节点`);
    return;
  }
  manualTimelineMode.value = false;
  timelineRevealCount.value = timelineNodes.value.length;
  showToast('已恢复完整时间线');
}

function handleHomeClick(event) {
  const quickChip = event.target.closest?.('.input-card .chip-row span');
  if (quickChip) {
    const chips = [...quickChip.parentElement.children];
    const index = chips.indexOf(quickChip);
    const prompt = accountQuickPrompts.value[index]?.text;
    if (prompt) applyQuickPrompt(prompt);
    closeSettingPanel();
    return;
  }

  closeSettingPanel();
}

function handleMemoryClick(event) {
  const switchButton = event.target.closest?.('.switch');
  if (!switchButton) return;
  if (switchButton.classList.contains('weather-switch')) return;
  const switches = [...switchButton.closest('.privacy-card').querySelectorAll('.switch')];
  toggleMemory(switches.indexOf(switchButton) === 0 ? 'memoryPaused' : 'localOnly');
}

function go(target) {
  const normalizedTarget = target === 'risk' ? 'execution' : target;
  if (!screenNames.has(normalizedTarget)) return;
  const nextTarget = normalizedTarget === 'candidates' && clarificationQuestions.value.length ? 'clarification' : normalizedTarget;
  const accessibleTarget = resolveAccessibleScreen(nextTarget);
  screen.value = accessibleTarget;
  window.history.replaceState(null, '', `?screen=${accessibleTarget}`);
  requestAnimationFrame(() => window.scrollTo({ top: 0, behavior: 'auto' }));
  if (accessibleTarget === 'timeline') {
    startTimelineReveal();
    refreshExecutionStatus({ silent: true });
  }
  if (accessibleTarget === 'execution') refreshExecutionStatus({ silent: true });
  if (accessibleTarget === 'memoryTrips') loadMemoryTrips();
}

function resetPlanDerivedState() {
  confirmedStepKeys.value = new Set();
  selectedActionIndexes.value = new Set(Array.from({ length: 12 }, (_, index) => index));
  selectedTransportModes.value = {};
  deferredExecutionTitles.value = new Set();
  executionStatus.value = null;
  executionResult.value = null;
  selectedExecutionDetail.value = null;
  executionDecisionSelections.value = {};
  generatingNodeIds.value = new Set();
  backgroundTask.value = null;
  treeNodesMap.value = {};
  debugEvents.value = [];
  selectedAlternativeKey.value = '';
  shareMessage.value = '';
}

function stopPlanTreePolling() {
  planTreePollActive.value = false;
  window.clearTimeout(planTreePollTimer);
}

function isPlanNotFoundError(error) {
  return error?.code === 'PLAN_NOT_FOUND'
    || error?.error?.code === 'PLAN_NOT_FOUND'
    || String(error?.message || '').includes('plan_id was not found')
    || String(error?.message || '').includes('plan_id not found');
}

function isCurrentPlanId(planId) {
  return Boolean(planId && planResponse.value?.plan_id === planId);
}

function applySelectionResult(selection) {
  if (selection?.plan_id && !isCurrentPlanId(selection.plan_id)) return;
  if (selection?.selected_path?.[1]) {
    selectedCandidateId.value = selection.selected_path[1];
  }
  planResponse.value.timeline = selection.timeline || [];
  planResponse.value.tree = {
    ...(planResponse.value.tree || {}),
    selected_path: selection.selected_path || []
  };
  if (selection.tree?.nodes) {
    treeNodesMap.value = { ...treeNodesMap.value, ...selection.tree.nodes };
    planResponse.value.tree = selection.tree;
  }
  mergeGenerationMetrics(selection.generation_metrics);
  shareMessage.value = selection.share_message || planResponse.value.share_message || shareMessage.value || '';
}

function mergeGenerationMetrics(metrics = []) {
  if (!planResponse.value || !Array.isArray(metrics) || !metrics.length) return;
  const current = Array.isArray(planResponse.value.generation_metrics) ? planResponse.value.generation_metrics : [];
  const seen = new Set(current.map(metricKey));
  const merged = [...current];
  for (const metric of metrics) {
    const key = metricKey(metric);
    if (!seen.has(key)) {
      seen.add(key);
      merged.push(metric);
    }
  }
  planResponse.value.generation_metrics = merged;
}

function metricKey(metric = {}) {
  return [
    metric.node_id || '',
    metric.phase || '',
    metric.elapsed_ms ?? '',
    metric.child_count ?? '',
    metric.status || '',
    metric.error || '',
  ].join('|');
}

async function pollPlanTree() {
  const planId = planResponse.value?.plan_id;
  if (!planId) return;
  try {
    const status = await API.getPlanTree(planId, {
      user_id: currentUserId.value,
      region: currentRegion.value,
      district: currentDistrict.value,
      ...debugPayloadExtra()
    });
    captureDebugTrace(status);
    if (!isCurrentPlanId(planId)) return;
    if (status.tree?.nodes) {
      treeNodesMap.value = { ...treeNodesMap.value, ...status.tree.nodes };
      planResponse.value.tree = status.tree;
      planResponse.value.root_node = status.tree.nodes[status.tree.root_node_id] || planResponse.value.root_node;
    }
    if (Array.isArray(status.timeline)) {
      planResponse.value.timeline = status.timeline;
      timelineRevealCount.value = status.timeline.length || timelineRevealCount.value;
    }

    const depthChildrenIds = status.tree?.main_node_ids || status.tree?.nodes?.n_root?.children_ids || [];
    if (depthChildrenIds.length) {
      planResponse.value.depth_1_children = depthChildrenIds
        .map((nodeId) => status.tree.nodes[nodeId] || treeNodesMap.value[nodeId])
        .filter(Boolean);
      if (!selectedCandidateId.value) {
        selectedCandidateId.value = planResponse.value.depth_1_children[0]?.node_id || null;
      }
    }

    backgroundTask.value = status.background_task || backgroundTask.value;
    mergeGenerationMetrics(status.generation_metrics);
    shareMessage.value = status.share_message || shareMessage.value;

    if (status.status === 'need_clarification' && Array.isArray(status.questions) && status.questions.length) {
      planResponse.value = {
        ...planResponse.value,
        status: 'need_clarification',
        questions: status.questions,
        runtime_clarification: status.runtime_clarification || {}
      };
      clarificationQuestionIndex.value = 0;
      stopPlanTreePolling();
      go('clarification');
      return;
    }

    const newGenerating = new Set();
    if (['running', 'retrying'].includes(status.background_task?.status) && status.background_task?.phase) {
      newGenerating.add(status.background_task.phase);
    }
    for (const nodeId of status.generating_nodes || []) {
      newGenerating.add(nodeId);
    }
    for (const nodeId of status.pending_nodes || []) {
      if (status.background_task?.status === 'running') {
        newGenerating.add(nodeId);
      }
    }
    generatingNodeIds.value = newGenerating;

    if (['done', 'failed', 'partial_failed'].includes(status.background_task?.status)) {
      stopPlanTreePolling();
      return;
    }
  } catch (error) {
    if (!isCurrentPlanId(planId) || isPlanNotFoundError(error)) {
      if (isCurrentPlanId(planId) && isPlanNotFoundError(error)) stopPlanTreePolling();
      return;
    }
    apiError.value = formatApiError(error);
  }
  if (planTreePollActive.value) {
    planTreePollTimer = window.setTimeout(pollPlanTree, PLAN_TREE_POLL_INTERVAL_MS);
  }
}

async function generatePlan() {
  isPlanning.value = true;
  apiError.value = '';
  stopPlanTreePolling();
  timelineRevealCount.value = timelineNodes.value.length || 5;
  executionResult.value = null;
  resetPlanDerivedState();
  generatingNodeIds.value = new Set();
  backgroundTask.value = null;
  treeNodesMap.value = {};

  try {
    await refreshWeatherForecast({ silent: true, force: true });
    const payload = {
      user_id: currentUserId.value,
      raw_text: formState.value.raw_text,
      form_data: buildPlanFormData(),
      region: currentRegion.value,
      district: currentDistrict.value,
      ...debugPayloadExtra()
    };
    const result = await API.plan(payload);
    captureDebugTrace(result);
    planResponse.value = {
      ...result,
      candidates: [],
      timeline: []
    };
    shareMessage.value = result.share_message || '';

    if (result.status === 'need_clarification') {
      if (Object.keys(clarificationAnswers.value || {}).length) {
        clarificationRound.value = Math.min(2, clarificationRound.value + 1);
      }
      clarificationQuestionIndex.value = 0;
      go('clarification');
      return;
    }

    clearClarificationAnswers();
    if (result.root_node) {
      treeNodesMap.value[result.root_node.node_id] = result.root_node;
    }
    for (const child of result.depth_1_children || []) {
      treeNodesMap.value[child.node_id] = child;
    }

    backgroundTask.value = result.background_task || null;
    if (result.background_task?.status === 'running') {
      const runningIds = new Set();
      if (Array.isArray(result.background_task.queued)) {
        for (const nodeId of result.background_task.queued) {
          runningIds.add(nodeId);
        }
      }
      for (let i = 0; i < (result.background_task.running || 0); i++) {
        runningIds.add(`_running_${i}`);
      }
      generatingNodeIds.value = runningIds;
    }

    const depthChildren = result.depth_1_children || [];
    if (depthChildren.length) {
      selectedCandidateId.value = depthChildren[0]?.node_id || null;
    }
    timelineRevealCount.value = Math.max(1, planResponse.value.timeline?.length || depthChildren.length || 1);
    go('timeline');
    stopPlanTreePolling();
    planTreePollActive.value = true;
    planTreePollTimer = window.setTimeout(pollPlanTree, PLAN_TREE_FIRST_POLL_DELAY_MS);
  } catch (error) {
    setApiError(error);
  } finally {
    isPlanning.value = false;
  }
}

async function selectCandidate(candidate) {
  shareMessage.value = candidate.raw?.share_message || planResponse.value?.share_message || shareMessage.value || '';
  if (candidate.raw?.node_id && planResponse.value?.plan_id) {
    selectedCandidateId.value = candidate.raw.node_id;
    currentNodeIndex.value = 0;
    if (candidate.status === 'generating' || isNodeGenerating(candidate.raw.node_id)) {
      showToast('已选择该方案，子节点仍在生成中，暂不做全时间线打分');
      go('timeline');
      return;
    }
    const planId = planResponse.value.plan_id;
    try {
      const selection = await API.selectPlanOption({
        user_id: currentUserId.value,
        plan_id: planId,
        parent_node_id: 'n_root',
        selected_child_index: candidate.raw.child_index || 0,
        region: currentRegion.value,
        district: currentDistrict.value,
        ...debugPayloadExtra()
      });
      captureDebugTrace(selection);
      if (!isCurrentPlanId(planId)) return;
      applySelectionResult(selection);
    } catch (error) {
      if (!isCurrentPlanId(planId)) return;
      if (error.status === 409 || error.code === 'NODE_NOT_READY') {
        showToast('已选择该方案，后续节点仍在生成中，暂不做全时间线打分');
        go('timeline');
        return;
      }
      apiError.value = formatApiError(error);
      return;
    }
    showToast(`已选择 ${candidate.title}`);
    return;
  }
  if (candidate.raw?.candidate_id || candidate.id?.startsWith?.('fallback-') === false) {
    selectedCandidateId.value = candidate.id || candidate.raw?.candidate_id || null;
  }
  if (candidate.id?.startsWith?.('fallback-')) {
    fallbackCandidateIndex.value = Number(candidate.id.replace('fallback-', '')) || 0;
    selectedCandidateId.value = null;
  }
  currentNodeIndex.value = 0;
  if (planResponse.value?.plan_id && candidate.raw?.candidate_id) {
    const selectedIndex = Math.max(0, (planResponse.value.candidates || []).findIndex((item) => item.candidate_id === candidate.raw.candidate_id));
    const planId = planResponse.value.plan_id;
    try {
      const selection = await API.selectPlanOption({
        user_id: currentUserId.value,
        plan_id: planId,
        parent_node_id: 'n_root',
        selected_child_index: selectedIndex,
        region: currentRegion.value,
        district: currentDistrict.value,
        ...debugPayloadExtra()
      });
      captureDebugTrace(selection);
      if (!isCurrentPlanId(planId)) return;
      applySelectionResult(selection);
      candidate.raw.timeline = selection.timeline || candidate.raw.timeline;
    } catch (error) {
      if (!isCurrentPlanId(planId)) return;
      apiError.value = formatApiError(error);
      return;
    }
  }
  showToast(`已选择：${candidate.title}`);
}

async function selectTimelineOption(node, childIndex, { keepIndex = false, parentNodeId: parentNodeIdOverride = '' } = {}) {
  const parentNodeId = parentNodeIdOverride || node.raw?.base_node_id || node.raw?.tree_node?.parent_id || node.raw?.node_id;
  if (!planResponse.value?.plan_id || !parentNodeId) {
    showToast('该节点还没有可展开的树节点 ID');
    return false;
  }
  if (isNodeGenerating(parentNodeId)) {
    showToast('该节点的子节点正在生成中，请稍后选择');
    return false;
  }
  const nodeStatus = treeNodesMap.value[parentNodeId]?.status || 'ready';
  if (nodeStatus !== 'ready') {
    showToast('该节点尚未就绪，请等待生成完成');
    return false;
  }
  isPlanning.value = true;
  apiError.value = '';
  const planId = planResponse.value.plan_id;
  try {
    const selection = await API.selectPlanOption({
      user_id: currentUserId.value,
      plan_id: planId,
      parent_node_id: parentNodeId,
      selected_child_index: childIndex,
      region: currentRegion.value,
      district: currentDistrict.value,
      ...debugPayloadExtra()
    });
    captureDebugTrace(selection);
    if (!isCurrentPlanId(planId)) return false;
    applySelectionResult(selection);
    timelineRevealCount.value = selection.timeline?.length || timelineRevealCount.value;
    currentNodeIndex.value = keepIndex
      ? Math.min(currentNodeIndex.value, Math.max(0, (selection.timeline?.length || 1) - 1))
      : Math.max(0, (selection.timeline?.length || 1) - 1);
    showToast(`已选择路径节点，当前深度 ${selection.current_depth + 1}`);
    return true;
  } catch (error) {
    if (!isCurrentPlanId(planId)) return false;
    if (isAlternativeRouteNotReadyError(error)) {
      showToast('备选路线仍在预热，请稍后再试');
      pollPlanTree();
      return false;
    }
    if (error.status === 409 || error.code === 'NODE_NOT_READY') {
      showToast('该节点尚未生成完毕，请稍后再试');
      return false;
    }
    apiError.value = formatApiError(error);
    return false;
  } finally {
    isPlanning.value = false;
  }
}

function isAlternativeRouteNotReadyError(error) {
  const message = `${error?.message || ''} ${error?.detail || ''} ${error?.error?.message || ''}`;
  return (error?.status === 409 || error?.code === 'NODE_NOT_READY') && message.includes('alternative route is not ready');
}

async function executePlan() {
  const candidate = selectedCandidate.value;
  if (!planResponse.value?.plan_id || !candidate) {
    executionResult.value = null;
    apiError.value = '后端尚未返回 plan_id，无法执行。';
    return;
  }
  const pendingSteps = selectedTimelineStepIds();
  if (!pendingSteps.length && !(unsupportedActionRows.value.length && !executableActionRows.value.length)) {
    showToast('当前计划已执行，可在执行页查看详情');
    go('execution');
    return;
  }

  isExecuting.value = true;
  apiError.value = '';

  try {
    executionResult.value = await API.execute({
      user_id: currentUserId.value,
      plan_id: planResponse.value.plan_id,
      candidate_id: candidate.candidate_id || selectedCandidateId.value,
      confirmed_steps: pendingSteps,
      selected_transport_modes: selectedTransportModes.value,
      region: currentRegion.value,
      district: currentDistrict.value,
      ...debugPayloadExtra()
    });
    captureDebugTrace(executionResult.value);
    executionStatus.value = {
      plan_id: planResponse.value.plan_id,
      status: executionResult.value.status,
      result: executionResult.value
    };
    syncExecutionDecisionSelections(executionResult.value);
    go('execution');
  } catch (error) {
    setApiError(error);
  } finally {
    isExecuting.value = false;
  }
}

async function refreshExecutionStatus({ silent = false } = {}) {
  if (!planResponse.value?.plan_id) {
    executionStatus.value = null;
    if (!silent) apiError.value = '暂无可查询的执行计划。';
    return;
  }
  try {
    const status = await API.getExecutionStatus(planResponse.value.plan_id, {
      user_id: currentUserId.value,
      region: currentRegion.value,
      district: currentDistrict.value,
      ...debugPayloadExtra()
    });
    captureDebugTrace(status);
    executionStatus.value = status;
    if (status.result) {
      executionResult.value = status.result;
      syncExecutionDecisionSelections(status.result);
    }
    if (!silent) showToast(status.status === 'not_started' ? '执行尚未开始' : '执行状态已刷新');
  } catch (error) {
    if (isEndpointUnavailable(error)) {
      executionStatus.value = {
        status: 'unavailable',
        result: null,
        message: '执行状态查询接口待接入'
      };
      if (!silent) showToast('执行状态查询接口待接入');
      return;
    }
    if (!silent) setApiError(error);
  }
}

function startTimelineReveal() {
  window.clearInterval(timelineRevealTimer);
  timelineRevealCount.value = timelineNodes.value.length || 5;
}

function splitTime(value) {
  if (!value) return ['', ''];
  const parts = String(value).split('-').map((item) => item.trim());
  return [parts[0] || '', parts[1] || ''];
}

function sumCost(steps = []) {
  return steps.reduce((total, step) => total + (Number(step.estimated_cost) || 0), 0);
}

function formatMoneyValue(value) {
  const number = Number(value);
  if (!Number.isFinite(number) || number <= 0) return '';
  const rounded = Math.round(number * 10) / 10;
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
}

function formatCost(value) {
  const formatted = formatMoneyValue(value);
  return formatted ? `约 ¥${formatted}` : '';
}

function maxRiskLevel(steps = []) {
  const rank = { high: 3, medium: 2, low: 1 };
  return steps.flatMap((step) => step.risks || []).reduce((max, risk) => {
    return (rank[risk.level] || 0) > (rank[max] || 0) ? risk.level : max;
  }, 'low');
}

function formatRisk(level) {
  return { high: '风险高', medium: '风险中', low: '风险低', none: '风险低' }[level] || '风险低';
}

function scoreToPercent(value) {
  const score = Number(value) || 0;
  return score <= 30 ? Math.min(100, Math.round(score * 3.3)) : Math.min(100, score);
}

function iconForStep(type) {
  return { transport: '🚗', activity: '🎠', restaurant: '🍴', meal: '🍽', delivery: '📦', message: '✈' }[type] || '●';
}

function normalizeTimelineNode(step) {
  const transport = step.transport_from_parent || null;
  const desc = cleanUserVisibleText(step.detail || step.summary || transportTag(transport) || '');
  const stepKey = step.step_id || step.node_id;
  return {
    id: stepKey,
    time: splitTime(step.time || [step.start_time, step.end_time].filter(Boolean).join('-')),
    icon: iconForStep(step.type),
    title: step.title || step.detail,
    tags: tagsForStep(step, transport),
    desc,
    status: executionStatusLabel(stepKey, step),
    price: formatMoneyValue(step.estimated_cost) ? `¥${formatMoneyValue(step.estimated_cost)}` : '',
    warning: step.risks?.[0]?.detail || '',
    external_resource_id: step.external_resource_id || '',
    resource_source: step.resource_source || '',
    confirmable: step.confirmable !== false,
    confirmation_block_reason: step.confirmation_block_reason || '',
    options: (step.options || []).map((option, index) => normalizeTimelineOption(option, index)),
    raw: step
  };
}

function executionStatusLabel(stepKey, step) {
  if (unsupportedStepIds.value.has(stepKey)) return '暂未接入';
  if (failedStepIds.value.has(stepKey)) return '执行失败';
  if (executedStepIds.value.has(stepKey)) return '已执行';
  if (confirmedStepKeys.value.has(stepKey)) return '已确认';
  return statusLabel(step);
}

function transportNodeForStep(step, targetNode, previousEnd = '') {
  const transport = step.transport_from_parent;
  if (!transport || step.type === 'transport') return null;
  const nodeId = step.node_id || targetNode.raw?.node_id || targetNode.id || step.step_id;
  const id = nodeId ? `t_${String(nodeId).replace(/^n_/, '').replace(/:transport$/, '')}` : `transport-${step.step_id || targetNode.id}`;
  const option = transportOptionByMode(transport, selectedTransportModes.value[id] || transport.recommended_mode);
  const time = deriveSequentialTransportTime(previousEnd, targetNode.time?.[0], option?.duration_minutes);
  return {
    id,
    time,
    icon: iconForStep('transport'),
    title: targetNode.title ? `前往${targetNode.title}` : '交通安排',
    tags: transportMetaTags(transport),
    desc: transportTag(transport, option?.mode),
    status: '',
    price: formatMoneyValue(option?.estimated_cost) ? `¥${formatMoneyValue(option.estimated_cost)}` : '',
    warning: '',
    options: [],
    raw: {
      step_id: id,
      node_id: step.node_id ? `${step.node_id}:transport` : id,
      type: 'transport',
      title: targetNode.title ? `前往${targetNode.title}` : '交通安排',
      detail: transportTag(transport, option?.mode),
      transport_from_parent: transport,
      linked_node_id: step.node_id,
      status: step.status || 'pending'
    }
  };
}

function deriveSequentialTransportTime(previousEnd, targetStart, minutes) {
  const duration = Number(minutes);
  if (!Number.isFinite(duration) || duration <= 0) return previousEnd ? [previousEnd, targetStart || previousEnd] : deriveTransportTime(targetStart, minutes);
  const fallback = deriveTransportTime(targetStart, duration);
  if (!previousEnd) return fallback;
  if (!targetStart) return [previousEnd, shiftClockTime(previousEnd, duration)];
  const fallbackStart = fallback[0] || '';
  if (!fallbackStart || compareClockTimes(fallbackStart, previousEnd) < 0) {
    return [previousEnd, shiftClockTime(previousEnd, duration)];
  }
  return fallback;
}

function tagsForStep(step, transport = null) {
  const mealLabel = step.meal_slot === 'lunch' ? '午餐' : step.meal_slot === 'dinner' ? '晚餐' : '正餐';
  const typeLabel = {
    transport: '交通',
    activity: '活动',
    restaurant: '餐厅',
    meal: mealLabel,
    delivery: '配送'
  }[step.type] || step.type;
  if (step.type === 'transport') {
    return transportMetaTags(transport || step.transport_from_parent || {}).filter(Boolean);
  }
  return [typeLabel].filter(Boolean);
}

function transportTag(transport, mode = '') {
  if (!transport) return '';
  const option = transportOptionByMode(transport, mode || transport.recommended_mode);
  if (!option) return '';
  const modeLabel = transportModeLabel(option.mode);
  const minutes = option.duration_minutes;
  const distance = option.distance_km ? `${option.distance_km}km` : '';
  const duration = minutes !== undefined && minutes !== null ? `${minutes}分钟` : '';
  const traffic = transportTrafficLabel(option.traffic_level);
  const summary = cleanUserVisibleText(option.route_summary || '');
  return [modeLabel, distance, duration, traffic, summary].filter(Boolean).join(' · ');
}

function transportCompactTag(transport, mode = '') {
  if (!transport) return '';
  const option = transportOptionByMode(transport, mode || transport.recommended_mode);
  if (!option) return '';
  const modeLabel = transportModeLabel(option.mode);
  const distance = option.distance_km ? `${option.distance_km}km` : '';
  const minutes = option.duration_minutes;
  const duration = minutes !== undefined && minutes !== null ? `约${minutes}分钟` : '';
  const traffic = transportTrafficLabel(option.traffic_level);
  return [modeLabel, distance, duration, traffic].filter(Boolean).join(' · ');
}

function transportMetaTags(transport) {
  if (!transport) return ['交通'];
  const option = recommendedTransportOption(transport);
  return [
    '交通',
    transportTrafficLabel(option?.traffic_level),
  ].filter(Boolean);
}

function transportTrafficLabel(level) {
  return { low: '路况顺畅', medium: '车流适中', high: '拥堵较高' }[level] || '';
}

function transportOptionReason(option, transport = null) {
  if (!option) return '';
  const selected = option.mode === transport?.recommended_mode || option.is_recommended;
  const mode = transportModeLabel(option.mode);
  const traffic = transportTrafficLabel(option.traffic_level);
  const reason = cleanUserVisibleText(option.reason || '');
  if (reason) return reason;
  if (option.mode === 'taxi') {
    return selected ? '耗时更短，适合控制行程节奏；确认后可执行车辆预约。' : `更省体力，${traffic || '路况可控'}，但会增加交通费用。`;
  }
  if (option.mode === 'walk') {
    return selected ? '距离适合步行，零成本且不受堵车影响。' : '零成本，但耗时更久，可能压缩后续活动时间。';
  }
  if (option.mode === 'metro') return '费用稳定，适合跨商圈移动，但需要接驳或换乘。';
  return `${mode}可作为备选交通方式。`;
}

function formatNearbyDistance(value) {
  const distance = Number(value);
  if (!Number.isFinite(distance) || distance <= 0) return '距离待确认';
  if (distance >= 1000) return `${(distance / 1000).toFixed(1)}km`;
  return `${Math.round(distance)}m`;
}

function cleanUserVisibleText(value) {
  return String(value || '')
    .replace(/^✓\s*/u, '')
    .replace(/\s*[›>]\s*$/u, '')
    .replace(/交通拥堵等级\s*(?:low|medium|high|[a-z_-]+|低|中|高|低拥堵|中拥堵|高拥堵)[。\.\s]*/giu, '')
    .replace(/\b(?:low|medium|high)\b/giu, '')
    .replace(/适合作为高德失败时的降级路线[。.]?/giu, '适合作为时间预估参考')
    .replace(/(?:高德失败时的?降级路线|高德失败|降级路线|fallback)/giu, '')
    .replace(/(?:demo_map_v\d+|高置信|中置信|低置信)/giu, '')
    .replace(/\s+([。，；：、])/gu, '$1')
    .replace(/\s{2,}/gu, ' ')
    .trim();
}

function summarizeFeedbackMemoryText(value, kind = '') {
  const text = cleanUserVisibleText(value);
  if (!text) return '';
  const isTripFeedbackRaw = kind === 'trip_feedback_raw' || /历史行程《[^》]+》真实评价|真实链路测试/u.test(text);
  if (!isTripFeedbackRaw) return text;
  const trip = /历史行程《([^》]+)》/u.exec(text)?.[1] || '';
  const rating = /([1-5])星/u.exec(text)?.[1] || '';
  const tags = /标签[:：]\s*([^；;。]+)/u.exec(text)?.[1] || '';
  const commentSource = text.split(/评价[:：]/u).pop() || text;
  const comment = dedupeFeedbackSentences(commentSource
    .replace(/Codex/giu, '')
    .replace(/历史行程《[^》]+》真实评价[；;，,\s]*/gu, '')
    .replace(/[1-5]星[；;，,\s]*/gu, '')
    .replace(/标签[:：][^；;。]+[；;，,\s]*/gu, '')
    .replace(/真实链路测试\s*\d{4}-\d{2}-\d{2}T[\d:.]+Z[:：]?/gu, '')
  );
  return [trip, rating ? `${rating}星` : '', tags, comment]
    .map(cleanUserVisibleText)
    .filter(Boolean)
    .join(' · ') || text;
}

function buildFeedbackMemoryTitle(value, kind = '') {
  const text = cleanUserVisibleText(value);
  if (!text) return kind === 'trip_feedback_raw' ? '行程评价' : '记忆条目';
  if (kind === 'trip_feedback_raw') {
    const trip = text.split('·')[0]?.trim();
    return trip ? `${trip}评价` : '行程评价';
  }
  const topic = text
    .replace(/^后续规划应?/u, '')
    .replace(/^用户偏好/u, '')
    .split(/[。；;，,]/u)[0]
    .trim();
  const compact = topic || text;
  return compact.length > 14 ? `${compact.slice(0, 14)}…` : compact;
}

function dedupeFeedbackSentences(value) {
  const seen = new Set();
  return String(value || '')
    .split(/(?<=[。！？!?；;])\s*/u)
    .map((part) => cleanUserVisibleText(part))
    .filter((part) => {
      if (!part || seen.has(part)) return false;
      seen.add(part);
      return true;
    })
    .join('');
}

function containsWeatherHint(value) {
  return /天气|降雨|雨|风|高温|低温|暴晒|积水|露天|室内|户外|已参考/.test(String(value || ''));
}

function transportWeatherHint(transport) {
  if (!transport) return '';
  const options = Array.isArray(transport.options) ? transport.options : [];
  const candidates = [
    transport.reason,
    transport.route_summary,
    ...options.flatMap((option) => [option.reason, option.route_summary])
  ].map(cleanUserVisibleText).filter(Boolean);
  return candidates.find(containsWeatherHint) || '';
}

function nodeWeatherHint(node) {
  const transport = node?.raw?.transport_from_parent || node?.transport_from_parent || null;
  if (!transport) return '';
  return transportWeatherHint(transport);
}

function taskNumber(value) {
  const number = Number(value);
  return Number.isFinite(number) && number > 0 ? number : 0;
}

function formatMetricPhase(phase = '') {
  const labels = {
    form_parse: '表单解析',
    llm_parse: '解析',
    plan_task_created: '创建任务',
    llm_main_seed: '主线规划',
    generate_main_node: '主链节点',
    generate_alternatives: '备选生成',
    generate_alternatives_fallback: '备选兜底',
    route_hydrating: '路线补全',
    generate_children: '生成子节点',
    depth_1_nodes: '首层节点',
    select_ready_node: '选择节点',
    select_total: '更新时间线',
    total: '总计',
  };
  return labels[phase] || phase || '节点';
}

function deriveTransportTime(targetStart, minutes) {
  if (!targetStart) return ['', ''];
  const duration = Number(minutes);
  if (!Number.isFinite(duration) || duration <= 0) return ['', targetStart];
  return [shiftClockTime(targetStart, -duration), targetStart];
}

function defaultStepDuration(type) {
  if (type === 'restaurant' || type === 'meal') return 90;
  if (type === 'transport') return 15;
  return 75;
}

function normalizeClockTime(value) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(String(value || '').split('-', 1)[0].trim());
  if (!match) return '';
  const hours = String(Number(match[1]) % 24).padStart(2, '0');
  const minutes = String(Math.max(0, Math.min(59, Number(match[2])))).padStart(2, '0');
  return `${hours}:${minutes}`;
}

function shiftClockTime(value, deltaMinutes) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(normalizeClockTime(value));
  if (!match) return '';
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (!Number.isFinite(hours) || !Number.isFinite(minutes)) return '';
  const total = ((hours * 60 + minutes + deltaMinutes) % 1440 + 1440) % 1440;
  const nextHours = String(Math.floor(total / 60)).padStart(2, '0');
  const nextMinutes = String(total % 60).padStart(2, '0');
  return `${nextHours}:${nextMinutes}`;
}

function clockToMinutes(value) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(String(value || '').trim());
  if (!match) return null;
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (!Number.isFinite(hours) || !Number.isFinite(minutes)) return null;
  return hours * 60 + minutes;
}

function compareClockTimes(left, right) {
  const leftMinutes = clockToMinutes(left);
  const rightMinutes = clockToMinutes(right);
  if (leftMinutes === null || rightMinutes === null) return 0;
  return leftMinutes - rightMinutes;
}

function normalizeRiskMessage(risk) {
  if (!risk) return null;
  return {
    node_id: risk.node_id || risk.step_id || '',
    risk_level: risk.risk_level || risk.level || 'medium',
    risk_detail: risk.risk_detail || risk.detail || risk.message || '',
    affected_time: risk.affected_time || risk.time || '',
    sibling_snapshot: risk.sibling_snapshot || {}
  };
}

function isNonBookingTimelineActivity(node) {
  const raw = node?.raw || {};
  if (raw.type !== 'activity') return false;
  const text = [
    raw.title,
    raw.detail,
    raw.category,
    raw.category_v2,
    raw.resource_category,
    node?.title,
    node?.subtitle
  ].filter(Boolean).join(' ').toLowerCase();
  return ['咖啡', '咖啡馆', '咖啡店', '咖啡厅', 'coffee', 'cafe', '茶饮', '奶茶', '饮品', '甜品', '下午茶', '轻食']
    .some((term) => text.includes(term));
}

function actionTypeForStep(type) {
  return {
    transport: 'book_ride',
    activity: 'book_activity_ticket',
    restaurant: 'reserve_restaurant',
    meal: 'reserve_restaurant'
  }[type] || type || 'unknown';
}

function isHiddenExecutionAction(type) {
  return type === ['send', 'message'].join('_');
}

function isUnsupportedActionType(type) {
  return false;
}

function actionTypeForTimelineNode(node) {
  const raw = node.raw || {};
  if (isNonBookingTimelineActivity(node)) return 'visit_activity';
  if (raw.type !== 'transport') return actionTypeForStep(raw.type);
  const mode = selectedTransportModeForNode(node);
  return mode === 'taxi' || mode === 'drive' ? 'book_ride' : 'self_transport';
}

function actionTitleForStep(step) {
  const raw = step.raw || {};
  if (raw.action_title) return raw.action_title;
  if (raw.type === 'transport') {
    const mode = selectedTransportModeForNode(step);
    const title = raw.title || step.title || '';
    if (mode === 'taxi' || mode === 'drive') return title ? `预约车辆：${title}` : '预约车辆';
    return title ? `${transportModeLabel(mode)}前往：${title}` : `${transportModeLabel(mode)}前往`;
  }
  if (raw.type === 'restaurant') return `预约${step.title}`;
  return step.title || raw.detail || '';
}

function actionRowFromTimelineNode(node) {
  const raw = node.raw || {};
  const label = actionTitleForStep(node);
  if (!label) return null;
  const stepId = raw.step_id || raw.node_id || node.id || '';
  const meta = actionMetaForTimelineNode(node, stepId);
  return [
    iconClassForAction(meta.type),
    node.time?.[0] || raw.start_time || '',
    label,
    stepId,
    meta
  ];
}

function actionMetaForAction(action, stepId = '') {
  const type = action?.type || 'unknown';
  if (isUnsupportedActionType(type)) {
    return {
      type,
      status: '暂未接入',
      preview: '该动作当前无法自动执行，执行页会显示后端返回的占位说明'
    };
  }
  if (stepId && executedStepIds.value.has(stepId)) {
    return { type, status: '已执行', preview: '执行结果已生成，可在执行页查看详情' };
  }
  if (type === 'book_ride') {
    return {
      type,
      status: '预约车辆',
      preview: '执行后返回司机、车牌和上车时间'
    };
  }
  return { type, status: '待执行', preview: '' };
}

function actionMetaForTimelineNode(node, stepId = '') {
  const type = actionTypeForTimelineNode(node);
  if (isUnsupportedActionType(type)) {
    return {
      type,
      status: '暂未接入',
      preview: '该动作当前无法自动执行，执行页会显示后端返回的占位说明'
    };
  }
  if (stepId && executedStepIds.value.has(stepId)) {
    return { type, status: '已执行', preview: '执行结果已生成，可在执行页查看详情' };
  }
  if (type !== 'book_ride') {
    return {
      type,
      status: type === 'self_transport' || type === 'visit_activity' ? '待确认' : '待执行',
      preview: type === 'self_transport' || type === 'visit_activity' ? '无需系统预订' : ''
    };
  }
  const option = selectedTransportOptionForNode(node);
  const duration = Number(option?.duration_minutes);
  const fare = formatMoneyValue(option?.estimated_cost);
  const preview = [
    Number.isFinite(duration) && duration > 0 ? `车程约 ${duration} 分钟` : '',
    fare ? `预估 ¥${fare}` : '',
    '执行后返回司机车牌'
  ].filter(Boolean).join(' · ');
  return { type, status: '预约车辆', preview };
}

function dedupeActionRows(rows) {
  const seen = new Set();
  return rows.filter((row) => {
    const labelKey = String(row?.[2] || '').replace(/\s+/g, '');
    const typeKey = String(row?.[0] || '');
    const key = `${typeKey}:${labelKey}`;
    if (!labelKey || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function selectedTimelineStepIds() {
  const selectedRows = actionRows.value.filter((row, index) => (
    selectedActionIndexes.value.has(index) && !isUnsupportedActionType(row[4]?.type)
  ));
  const rowIds = selectedRows.map((row) => row[3]).filter((stepId) => stepId && !executedStepIds.value.has(stepId));
  if (executableActionRows.value.length) return rowIds;
  if (rowIds.length) return rowIds;
  return timelineNodes.value
    .filter((node) => node.raw?.type !== 'message')
    .filter((node) => !isUnsupportedActionType(actionTypeForTimelineNode(node)))
    .map((node) => node.raw?.step_id || node.raw?.node_id || node.id)
    .filter((stepId) => !executedStepIds.value.has(stepId))
    .filter(Boolean);
}

function statusLabel(step) {
  if (step.risks?.length) return formatRisk(step.risks[0].level);
  if (step.status === 'confirmed') return '已确认';
  if (step.status === 'done') return '已完成';
  if (step.status === 'failed') return '失败';
  return '待确认';
}

function isConfirmedStatus(status) {
  return String(status || '').includes('已确认') || String(status || '').includes('已完成') || String(status || '').includes('已执行');
}

function iconClassForAction(type) {
  return {
    book_ride: 'icon-car',
    self_transport: 'icon-route',
    external_navigation: 'icon-route',
    visit_activity: 'icon-checkmark',
    book_activity_ticket: 'icon-ticket',
    reserve_restaurant: 'icon-fork'
  }[type] || 'icon-checkmark';
}

function iconForAction(type) {
  return {
    book_ride: 'icon-car-front',
    self_transport: 'icon-route',
    external_navigation: 'icon-route',
    visit_activity: 'icon-checkmark',
    book_activity_ticket: 'icon-ticket',
    reserve_restaurant: 'icon-fork'
  }[type] || 'icon-dot';
}

function actionLabel(action) {
  const labels = {
    book_ride: '预约打车',
    self_transport: '自行前往',
    external_navigation: '导航前往',
    visit_activity: '到店确认',
    book_activity_ticket: '购买活动门票',
    reserve_restaurant: '预约餐厅'
  };
  return `${labels[action.type] || action.type}${action.target ? ` · ${action.target}` : ''}`;
}

function executionTitle(result) {
  const labels = {
    book_ride: '车辆预约',
    self_transport: '交通方式确认',
    external_navigation: '外部地点确认',
    visit_activity: '到店确认',
    book_activity_ticket: '门票购买',
    reserve_restaurant: '餐厅预约',
    unknown: '节点处理'
  };
  return `${labels[result.action] || '节点处理'}${result.status === 'success' ? '成功' : '失败'}`;
}

function executionStepForResult(result) {
  const stepId = result?.step_id || '';
  return timelineNodes.value.find((node) => (
    node.raw?.step_id === stepId || node.raw?.node_id === stepId || node.id === stepId
  )) || null;
}

function normalizeExecutionResult(result) {
  const success = result.status === 'success';
  const manualRequired = result.status === 'manual_required';
  const orderId = result.result?.order_id || result.result?.id || '';
  const step = executionStepForResult(result);
  const stepTitle = step?.title || result.result?.target || result.step_id || '当前计划节点';
  const fallbackDetail = success
    ? (orderId ? `订单号 · ${orderId}` : '真实后端已返回执行结果')
    : (result.error || result.fallback_suggested?.detail || '后端暂未返回该失败项的替代方案接口。');

  return {
    state: manualRequired ? 'pending' : (success ? 'ok' : 'fail'),
    icon: iconForAction(result.action),
    title: manualRequired ? `${stepTitle}需自行确认` : (success ? successExecutionTitle(result, stepTitle) : `${stepTitle}执行失败`),
    detail: manualRequired ? (result.result?.detail || '请根据地址和联系方式自行确认') : (success ? executionDetail(result, fallbackDetail) : fallbackDetail),
    time: result.result?.pickup_time || result.result?.time || step?.time?.[0] || (manualRequired ? '待确认' : '已返回'),
    fallback: result.fallback_suggested || null,
    vehicle: success && result.action === 'book_ride' ? rideVehicleMeta(result.result || {}) : [],
    raw: result
  };
}

function normalizeUnsupportedExecutionAction(action) {
  const step = executionStepForResult(action);
  return {
    state: 'unsupported',
    icon: iconForAction(action.action),
    title: action.title || step?.title || '执行能力暂未接入',
    detail: action.reason || '该动作后端接口暂未接入，不会自动返回成功结果。',
    time: step?.time?.[0] || '待接入',
    fallback: null,
    vehicle: [],
    raw: action
  };
}

function executionDetail(result, fallbackDetail) {
  if (result.action !== 'book_ride') return result.result?.detail || fallbackDetail;
  const payload = result.result || {};
  return rideExecutionDetail(payload) || payload.detail || fallbackDetail;
}

function rideExecutionDetail(payload) {
  const parts = [
    payload.order_id ? `订单号 ${payload.order_id}` : '',
    payload.driver ? `${payload.driver}${payload.driver_phone ? ` ${payload.driver_phone}` : ''}` : '',
    payload.license_plate ? `车牌 ${payload.license_plate}` : '',
    payload.scheduled_pickup_time ? `预约 ${payload.scheduled_pickup_time} 上车` : '',
    payload.estimated_fare ? `预估 ¥${formatMoneyValue(payload.estimated_fare)}` : ''
  ].filter(Boolean);
  return parts.join(' · ');
}

function rideVehicleMeta(payload) {
  const vehicle = payload.vehicle || [payload.vehicle_color, payload.vehicle_model].filter(Boolean).join('');
  return [
    ['车牌', payload.license_plate],
    ['车型', vehicle],
    ['司机', payload.driver_phone ? `${payload.driver} ${payload.driver_phone}` : payload.driver],
    ['上车', payload.scheduled_pickup_time || payload.pickup_time],
    ['创建', payload.booking_created_time || payload.executed_time],
    ['费用', payload.estimated_fare ? `¥${formatMoneyValue(payload.estimated_fare)}` : '']
  ].filter((item) => item[1]);
}

function successExecutionTitle(result, stepTitle = '') {
  const labels = {
    book_ride: '车辆已预约',
    self_transport: '交通方式已确认',
    external_navigation: '外部地点已校验',
    visit_activity: '到店已确认',
    book_activity_ticket: '门票已确认',
    reserve_restaurant: '餐厅已预约'
  };
  if (result.action === 'visit_activity' && stepTitle) return `${stepTitle}无需预约`;
  if (result.action === 'book_activity_ticket' && stepTitle) return `${stepTitle}门票已确认`;
  if (result.action === 'reserve_restaurant' && stepTitle) return `${stepTitle}已预约`;
  return labels[result.action] || executionTitle(result);
}

function formatApiError(error) {
  const parts = [error?.message || '后端请求失败'];
  if (error?.code) parts.push(`代码：${error.code}`);
  if (error?.detail) parts.push(`详情：${error.detail}`);
  return parts.join(' | ');
}

onMounted(async () => {
  restoreAuthSession();
  const accessibleScreen = resolveAccessibleScreen(screen.value);
  if (accessibleScreen !== screen.value) {
    screen.value = accessibleScreen;
    window.history.replaceState(null, '', `?screen=${accessibleScreen}`);
  }
  await loadCitySources();
  applyAccountQuickDefaults();
  applyAccountDefaultPrompt({ force: true });
  loadPresetAccounts();
  if (authState.value.isLoggedIn && !isOnboardingRequired.value) loadReservedMemoryProfile();
  refreshWeatherForecast({ silent: true });
  if (screen.value === 'timeline') startTimelineReveal();
});
</script>

<template>
  <div class="phone-app" :class="`screen-${screen}`">
    <main class="screen-content">
      <section v-if="screen === 'home'" class="page home-page" @click="handleHomeClick">
        <header class="home-top">
          <div class="logo-box">闲</div>
          <div class="home-title">
            <h1>周末管家</h1>
            <p>本地探索 · 周末更美好</p>
          </div>
          <button class="outline-pill icon-button" type="button" @click="go('clarification')"><span class="line-icon icon-clock"></span>历史记录</button>
        </header>

        <article class="card input-card">
          <h2><span>✦</span> 一句话说说这周想怎么过</h2>
          <div class="textarea-box">
            <textarea v-model="formState.raw_text" rows="3" aria-label="周末计划需求" :placeholder="promptPlaceholder" @input="markPromptEdited"></textarea>
            <button v-if="formState.raw_text" class="close-x" type="button" aria-label="清空计划需求" @click.stop="clearPlanInput">×</button>
            <small>{{ formState.raw_text.length }}/100</small>
          </div>
          <div class="chip-row" aria-label="快捷需求">
            <span v-for="prompt in accountQuickPrompts" :key="prompt.key">
              <i class="line-icon" :class="`icon-${prompt.icon}`"></i>{{ prompt.label }}
            </span>
          </div>
        </article>

        <article class="card condition-card" :class="{ 'quick-expanded': quickSettingsExpanded, 'quick-collapsed': !quickSettingsExpanded }" @click="expandQuickSettingsFromCollapsed">
          <h2>
            <button class="quick-toggle" type="button" @click.stop="toggleQuickSettings">
              <i class="line-icon icon-sliders quick-title-icon" aria-hidden="true"></i><span>快速设置条件 <small>· 可不选</small></span><em>{{ quickSettingsExpanded ? '收起' : '展开' }}</em>
            </button>
          </h2>
          <div class="collapsed-quick-grid" aria-label="竖屏常用快速设置">
            <div
              v-for="row in collapsedQuickSettingRows"
              :key="`collapsed-${row.key}`"
              class="setting-row collapsed-quick-row"
              :class="{ 'setting-row-active': activeSetting === row.key }"
            >
              <button class="setting-line" :class="{ expanded: activeSetting === row.key }" type="button" @click.stop="openCollapsedSetting(row.key)">
                <i class="line-icon" :class="`icon-${row.icon}`"></i><b>{{ row.label }}</b><span>{{ row.display }}</span><em class="chevron-stack" aria-hidden="true"></em>
              </button>
              <Transition name="dropdown-slide">
                <section v-if="activeSetting === row.key && !quickSettingsExpanded" class="inline-dropdown setting-dropdown" @click.stop>
                  <div class="setting-option-grid">
                    <button
                      v-for="option in activeSettingConfig.options"
                      :key="`collapsed-${activeSetting}-${option.value}`"
                      class="setting-option"
                      :class="{ active: String(settingValue(activeSetting)) === String(option.value) }"
                      type="button"
                      @click="selectSettingOption(option.value)"
                    >
                      <span class="option-check">{{ String(settingValue(activeSetting)) === String(option.value) ? '✓' : '' }}</span>
                      <span class="option-label">{{ option.label }}</span>
                    </button>
                  </div>
                  <div v-if="activeSettingConfig.custom" class="custom-setting">
                    <div>
                      <input
                        v-model="customSettingValue"
                        :type="activeSettingConfig.inputType"
                        :min="activeSettingConfig.inputType === 'date' ? dateKeyForOffset(0) : undefined"
                        :max="activeSettingConfig.inputType === 'date' ? dateKeyForOffset(PLANNING_DATE_WINDOW_DAYS) : undefined"
                        :placeholder="activeSettingConfig.placeholder"
                        @keyup.enter="applyCustomSetting"
                      />
                      <button class="primary" type="button" @click="applyCustomSetting">应用</button>
                    </div>
                  </div>
                </section>
              </Transition>
            </div>
          </div>
          <div class="quick-setting-full-list">
            <div
              v-for="row in quickSettingRows"
              :key="row.key"
              class="setting-row"
              :class="{ 'setting-row-active': activeSetting === row.key, 'quick-summary-row': collapsedQuickSettingKeys.includes(row.key) }"
            >
              <button class="setting-line" :class="{ expanded: activeSetting === row.key }" type="button" @click.stop="openCollapsedSetting(row.key)">
                <i class="line-icon" :class="`icon-${row.icon}`"></i><b>{{ row.label }}</b><span>{{ row.display }}</span><em class="chevron-stack" aria-hidden="true"></em>
              </button>
              <Transition name="dropdown-slide">
                <section v-if="activeSetting === row.key" class="inline-dropdown setting-dropdown" @click.stop>
                  <div class="setting-option-grid">
                    <button
                      v-for="option in activeSettingConfig.options"
                      :key="`${activeSetting}-${option.value}`"
                      class="setting-option"
                      :class="{ active: String(settingValue(activeSetting)) === String(option.value) }"
                      type="button"
                      @click="selectSettingOption(option.value)"
                    >
                      <span class="option-check">{{ String(settingValue(activeSetting)) === String(option.value) ? '✓' : '' }}</span>
                      <span class="option-label">{{ option.label }}</span>
                    </button>
                  </div>
                  <div v-if="activeSettingConfig.custom" class="custom-setting">
                    <div>
                      <input
                        v-model="customSettingValue"
                        :type="activeSettingConfig.inputType"
                        :min="activeSettingConfig.inputType === 'date' ? dateKeyForOffset(0) : undefined"
                        :max="activeSettingConfig.inputType === 'date' ? dateKeyForOffset(PLANNING_DATE_WINDOW_DAYS) : undefined"
                        :placeholder="activeSettingConfig.placeholder"
                        @keyup.enter="applyCustomSetting"
                      />
                      <button class="primary" type="button" @click="applyCustomSetting">应用</button>
                    </div>
                  </div>
                </section>
              </Transition>
            </div>
          </div>
        </article>

        <article class="card weather-card" :class="weatherRiskClass">
          <header>
            <div>
              <span class="weather-eyebrow"><i class="line-icon icon-weather"></i>天气预报<em class="weather-source-tag" :class="{ amap: weatherSourceMode === 'amap' }">{{ weatherSourceDisplayLabel }}</em></span>
              <h2>{{ selectedDateLabel }} · {{ currentDistrictName }} · {{ formState.start_time || '时间待定' }}</h2>
            </div>
            <button class="outline-pill mini-action" type="button" :disabled="weatherState.status === 'loading'" @click.stop="refreshWeatherForecast({ force: true })">
              {{ weatherState.status === 'loading' ? '刷新中' : '刷新' }}
            </button>
          </header>
          <div class="weather-main">
            <strong>{{ weatherConditionText }}</strong>
            <span>{{ weatherTemperatureText }}</span>
            <em>{{ weatherRiskLabel }}</em>
          </div>
          <div class="weather-grid">
            <span><b>降水</b>{{ weatherPrecipitationText }}</span>
            <span><b>风力</b>{{ weatherWindText }}</span>
            <span><b>来源</b>{{ weatherSourceDisplayLabel }}</span>
          </div>
          <div v-if="dailyForecast.length" class="weather-week">
            <div v-for="day in dailyForecast" :key="day.date" class="weather-day" :class="{ today: day.date === formState.target_date }">
              <b>{{ day.weekday }}</b>
              <small>{{ day.date.slice(5) }}</small>
              <span class="day-condition">{{ day.day_condition }}</span>
              <em>↑{{ day.temp_high }}℃</em>
              <em class="low">↓{{ day.temp_low }}℃</em>
            </div>
          </div>
          <p>{{ weatherAdviceText }}</p>
          <small v-if="weatherState.status === 'error'">天气接口暂不可用，生成计划不会被阻塞。</small>
        </article>

        <article class="memory-strip home-memory-entry" role="button" tabindex="0" @click="go('memory')" @keyup.enter="go('memory')">
          <i>⚑</i>
          <div><b>记忆</b><small>{{ homeMemoryMeta }}</small><p>{{ homeMemorySummary }}</p></div>
          <em>›</em>
        </article>

        <button class="primary hero-primary" type="button" :class="{ loading: isPlanning }" :disabled="isPlanning" @click="generatePlan">
          <span v-if="isPlanning" class="mini-spinner"></span>
          <span>{{ isPlanning ? '正在生成计划' : '✦ 生成计划' }}</span>
        </button>
        <p v-if="apiError" class="api-error">{{ apiError }}</p>
      </section>

      <section v-else-if="screen === 'clarification'" class="page clarification-page">
        <header class="sub-header left-title">
          <button class="back" type="button" @click="go('home')">‹</button>
          <div class="logo-box small">闲</div>
          <div>
            <h1>补充一下偏好</h1>
            <p>只问会影响结果的问题</p>
          </div>
          <button class="outline-pill remain" type="button">还差 <b>{{ remainingClarificationCount }}</b> 个选择</button>
        </header>
        <p class="hint-line">✦ 为你定制更合适的周末方案，请补充以下偏好</p>

        <article v-if="!clarificationQuestions.length" class="card question-card">
          <h2><span>1</span> 暂无需要补充的问题</h2>
          <p>返回首页调整需求后再生成计划。</p>
        </article>

        <article v-else-if="activeClarificationQuestion" class="card question-card">
          <h2><span>{{ activeClarificationIndex + 1 }}</span> {{ activeClarificationQuestion.question }}</h2>
          <p v-if="activeClarificationQuestion.reason" class="question-reason">{{ activeClarificationQuestion.reason }}</p>
          <div class="question-card-toolbar">
            <button
              class="question-nav-button"
              type="button"
              :disabled="activeClarificationIndex <= 0"
              @click="moveClarificationQuestion(-1)"
            >
              ‹
            </button>
            <p class="question-progress">第 {{ activeClarificationIndex + 1 }} / {{ clarificationQuestions.length }} 题</p>
            <button
              class="question-nav-button"
              type="button"
              :disabled="activeClarificationIndex >= clarificationQuestions.length - 1"
              @click="moveClarificationQuestion(1)"
            >
              ›
            </button>
          </div>
          <template v-for="option in activeClarificationQuestion.options" :key="option.value">
            <label
              v-if="option.custom_input"
              class="choice custom-choice"
              :class="{ active: isClarificationOptionActive(activeClarificationQuestion, option) }"
              @click="selectClarificationOption(activeClarificationQuestion, option)"
            >
              <span>{{ option.label }}<em v-if="option.recommended">推荐</em></span>
              <input
                :value="clarificationCustomInputs[activeClarificationQuestion.id] || ''"
                :placeholder="option.placeholder || '输入你的具体偏好'"
                @focus="selectClarificationOption(activeClarificationQuestion, option)"
                @input="updateClarificationCustomInput(activeClarificationQuestion, $event.target.value)"
              />
            </label>
            <button
              v-else
              class="choice"
              :class="{ active: isClarificationOptionActive(activeClarificationQuestion, option) }"
              type="button"
              @click="selectClarificationOption(activeClarificationQuestion, option)"
            >
              <span>{{ option.label }}<em v-if="option.recommended">推荐</em></span>
              <small v-if="option.description">{{ option.description }}</small>
            </button>
          </template>
        </article>

        <article class="memory-strip simple"><i>★</i><p>记忆：{{ homeMemorySummary }}</p><em>›</em></article>
        <div class="bottom-actions">
          <button class="secondary" type="button" @click="go('home')">返回修改</button>
          <button class="primary" type="button" :disabled="isPlanning || remainingClarificationCount > 0 || !clarificationQuestions.length" @click="continueClarification">
            {{ isPlanning ? '生成中' : '继续生成' }}
          </button>
        </div>
      </section>

      <section v-else-if="screen === 'onboarding'" class="page clarification-page onboarding-page">
        <header class="sub-header left-title">
          <button class="back" type="button" @click="logoutAccount">‹</button>
          <div class="logo-box small">闲</div>
          <div>
            <h1>初始化账号</h1>
            <p>完成问卷后自动生成行为类型画像</p>
          </div>
          <button class="outline-pill remain" type="button">已完成 <b>{{ answeredOnboardingCount }}</b> / {{ onboardingQuestions.length }}</button>
        </header>
        <p class="hint-line">✦ 新账号首次使用时，会先建立偏好基线和行为画像。</p>

        <article v-if="activeOnboardingQuestion" class="card question-card">
          <h2><span>{{ activeOnboardingIndex + 1 }}</span> {{ activeOnboardingQuestion.question }}</h2>
          <p class="question-reason">{{ activeOnboardingQuestion.description }}</p>
          <div class="question-card-toolbar">
            <button
              class="question-nav-button"
              type="button"
              :disabled="activeOnboardingIndex <= 0"
              @click="moveOnboardingQuestion(-1)"
            >
              ‹
            </button>
            <p class="question-progress">第 {{ activeOnboardingIndex + 1 }} / {{ onboardingQuestions.length }} 题</p>
            <button
              class="question-nav-button"
              type="button"
              :disabled="activeOnboardingIndex >= onboardingQuestions.length - 1"
              @click="moveOnboardingQuestion(1)"
            >
              ›
            </button>
          </div>
          <button
            v-for="option in activeOnboardingQuestion.options"
            :key="`${activeOnboardingQuestion.id}-${option.value}`"
            class="choice"
            :class="{ active: isOnboardingOptionActive(activeOnboardingQuestion.id, option.value) }"
            type="button"
            @click="selectOnboardingOption(activeOnboardingQuestion.id, option)"
          >
            <span>{{ option.label }}</span>
            <small v-if="option.description">{{ option.description }}</small>
          </button>
        </article>

        <article class="memory-strip simple onboarding-strip"><i>★</i><p>完成后会立刻写入本地 JSON 记忆，并自动确定账号画像。</p><em>›</em></article>
        <div class="bottom-actions">
          <button class="secondary" type="button" @click="moveOnboardingQuestion(-1)" :disabled="activeOnboardingIndex <= 0">上一题</button>
          <button class="primary" type="button" :disabled="isAuthSubmitting || !onboardingCompleted" @click="submitOnboardingQuestionnaire">
            {{ isAuthSubmitting ? '提交中...' : '完成初始化' }}
          </button>
        </div>
        <p v-if="onboardingError" class="auth-error">{{ onboardingError }}</p>
      </section>

      <section v-else-if="screen === 'candidates'" class="page candidates-page">
        <header class="center-header candidates-head">
          <div>
            <h1>当前主链行程</h1>
            <p>
              <span v-if="backgroundTask?.status === 'running'" class="mini-spinner"></span>
              <span v-else>✓</span>
              {{ backgroundTask?.status === 'running' ? '正在后台追加行程节点...' : '主链行程已生成，可继续查看时间线' }}
            </p>
          </div>
          <button class="outline-pill" type="button" :disabled="isPlanning" @click="generatePlan">{{ isPlanning ? '生成中' : '⟳ 重新生成' }}</button>
        </header>
        <div class="top-metrics">
          <span v-for="item in candidateTopMetrics" :key="item">{{ item }}</span>
        </div>
        <article v-for="(card, index) in candidateCards" :key="card.id || card.title" class="plan-option" :class="{ selected: card.selected, complete: card.complete, generating: card.status === 'generating' || card.status === 'pending' || !card.complete }" @click="selectCandidate(card)">
          <span class="rank-badge">{{ candidateBadgeLabel(index) }}</span>
          <span class="select-ring">{{ card.selected ? '✓' : '' }}</span>
          <h2>{{ card.title }}</h2>
          <strong class="score-badge" :class="{ 'score-pending': card.status !== 'ready' || !card.complete }">{{ card.status === 'ready' && card.complete ? card.score : '···' }}<small v-if="card.status === 'ready' && card.complete">分</small></strong>
          <p>{{ card.summary }}</p>
          <div class="meta-box">
            <span>{{ card.cost }}</span><i>·</i>
            <span>
              <span v-if="card.status === 'generating' || card.status === 'pending' || !card.complete" class="generating-dot"></span>
              {{ card.nodes }}
            </span><i>·</i>
            <span :class="{ green: card.status === 'ready' && card.complete, 'status-generating': card.status === 'generating' || card.status === 'pending' || !card.complete }">
              {{ card.status === 'ready' && card.complete ? '⬟' : '⏳' }} {{ card.complete ? '当前时间线已完成' : card.risk }}
            </span>
          </div>
          <div class="metric-bars">
            <div v-for="(bar, barIndex) in normalizeBars(card.bars)" :key="`${card.id || card.title}-${barIndex}`"><span>{{ bar.label }}</span><b :class="{ 'bar-generating': card.status === 'generating' || card.status === 'pending' || !card.complete }"><i :style="{ width: `${bar.value}%` }"></i></b><em>{{ bar.value }}分</em></div>
          </div>
          <div v-if="card.matchHint" class="match-strip compact"><i class="line-icon icon-style"></i><span>{{ card.matchHint }}</span></div>
          <div v-if="card.status === 'generating' || card.status === 'pending' || !card.complete" class="generating-strip">
            <span class="mini-spinner"></span> 当前时间线仍有节点生成中...
          </div>
          <div v-else class="complete-strip">
            <i class="line-icon icon-checkmark"></i> 当前时间线节点已全部生成
          </div>
          <div v-if="card.warning" class="warning-strip">🌧 {{ card.warning }} <b>›</b></div>
        </article>
        <p v-if="apiError" class="api-error">{{ apiError }}</p>
        <button class="primary sticky-cta" type="button" @click="go('timeline')">查看时间线</button>
      </section>

      <section v-else-if="screen === 'timeline'" class="page timeline-page">
        <header class="title-header timeline-head">
          <h1>{{ timelineTitle || '计划时间线' }}</h1>
          <button v-if="timelineCostLabel" class="price-pill" type="button">{{ timelineCostLabel }}</button>
        </header>
        <article class="card summary-card">
          <p><i class="line-icon icon-date"></i> {{ timelineRangeLabel || '时间待后端返回' }} · {{ timelineNodes.length }} 个节点 <b v-if="timelineRiskLabel">· {{ timelineRiskLabel }}</b></p>
          <p v-if="timelineSummaryText"><i class="line-icon icon-spark"></i> {{ timelineSummaryText }}</p>
          <p class="planning-status" :class="{ 'timeline-complete-status': currentTimelineComplete }">
            <span class="planning-status-icon">
              <i v-if="currentTimelineComplete" class="line-icon icon-checkmark"></i>
              <span v-else class="mini-spinner"></span>
            </span>
            <span>{{ currentTimelineStatusText }}</span>
          </p>
          <p v-if="backgroundTask?.status" class="planning-status metric-status">
            <span class="planning-status-icon"><i class="line-icon icon-route"></i></span>
            <span>{{ backgroundTaskStatusText }}</span>
          </p>
          <section v-if="mainChainGenerationProgress" class="generation-progress main-chain-progress" aria-label="主链生成进度">
            <header>
              <span>主链生成进度</span>
              <b>{{ mainChainGenerationProgress.completed }}/{{ mainChainGenerationProgress.total }}</b>
            </header>
            <div><i :style="{ width: `${mainChainGenerationProgress.percent}%` }"></i></div>
          </section>
          <section v-if="routeHydrationProgress" class="generation-progress route-progress" aria-label="路线补全进度">
            <header>
              <span>路线补全进度</span>
              <b>{{ routeHydrationProgress.completed }}/{{ routeHydrationProgress.total }}</b>
            </header>
            <div><i :style="{ width: `${routeHydrationProgress.percent}%` }"></i></div>
          </section>
          <section v-if="alternativeGenerationProgress" class="generation-progress alternative-progress" aria-label="备选方案生成进度">
            <header>
              <span>备选生成进度</span>
              <b>{{ alternativeGenerationProgress.completed }}/{{ alternativeGenerationProgress.total }}</b>
            </header>
            <div><i :style="{ width: `${alternativeGenerationProgress.percent}%` }"></i></div>
          </section>
          <section v-if="alternativeRouteHydrationProgress" class="generation-progress alternative-route-progress" aria-label="备选路线预热进度">
            <header>
              <span>备选路线预热</span>
              <b>{{ alternativeRouteHydrationProgress.completed }}/{{ alternativeRouteHydrationProgress.total }}</b>
            </header>
            <div><i :style="{ width: `${alternativeRouteHydrationProgress.percent}%` }"></i></div>
          </section>
          <p v-if="generationMetricsText" class="planning-status metric-status">
            <span class="planning-status-icon"><i class="line-icon icon-spark"></i></span>
            <span>{{ generationMetricsText }}</span>
          </p>
        </article>
        <TransitionGroup name="node-reveal" tag="div" class="timeline-list">
          <div v-for="(node, index) in visibleTimelineNodes" :key="node.id || node.title" class="timeline-item">
            <div class="time-col"><span>{{ node.time[0] }}</span><span>{{ node.time[1] }}</span></div>
            <div class="rail-dot"></div>
            <article class="node-card" @click="openNodeDetail(index)">
              <i>{{ node.icon }}</i>
              <div class="node-main">
                <h2>{{ node.title }}</h2>
                <p><span v-for="tag in timelineDisplayTags(node)" :key="tag">{{ tag }}</span></p>
                <small>{{ timelineNodeDisplayDesc(node) }}</small>
                <div v-if="node.warning" class="queue-note">👥 {{ node.warning }}</div>
                <button v-if="nodeAlternativeCount(node)" class="node-option-entry" :class="{ expanded: expandedTimelineOptionIndex === index }" type="button" @click.stop="toggleTimelineAlternatives(index)">
                  <span>{{ timelineOptionEntryLabel(node) }}</span>
                  <i v-if="nodeHasGeneratingAlternatives(node)" class="mini-spinner-inline"></i>
                  <em v-else class="chevron-stack" aria-hidden="true"></em>
                </button>
                <div v-else-if="nodeAlternativePending(node)" class="generating-hint">
                  <span class="mini-spinner"></span> 正在寻找近场备选
                </div>
                <Transition name="dropdown-slide">
                  <section v-if="expandedTimelineOptionIndex === index" class="inline-dropdown timeline-option-dropdown" @click.stop>
                    <button
                      v-for="option in selectedNodeAlternatives"
                      :key="optionKey(option)"
                      class="panel-option"
                      :class="{ active: selectedAlternativeKey === optionKey(option) }"
                      type="button"
                      :disabled="isPlanning || isOptionGenerating(option) || isOptionRoutePreheating(option)"
                      @click="chooseTimelineAlternative(option, index)"
                    >
                      <span>
                        {{ option.title }}
                        <small v-if="isOptionGenerating(option)">生成中</small>
                        <small v-else-if="isOptionRoutePreheating(option)">路线预热中</small>
                      </span>
                      <b>
                        <span v-if="isOptionGenerating(option) || isOptionRoutePreheating(option)" class="mini-spinner-inline"></span>
                        <template v-else>{{ selectedAlternativeKey === optionKey(option) ? '✓' : '' }}</template>
                      </b>
                    </button>
                    <p v-if="!selectedNodeAlternatives.length" class="panel-warning">暂无近距离可用备选。</p>
                  </section>
                </Transition>
                <div v-if="nodeAlternativeCount(node) && nodeHasGeneratingAlternatives(node)" class="generating-hint">
                  <span class="mini-spinner"></span> 选项正在生成中...
                </div>
              </div>
              <aside><b v-if="node.status" :class="{ orange: node.status.includes('风险'), confirmed: isConfirmedStatus(node.status) }">{{ node.status }}</b><strong v-if="node.price">{{ node.price }}</strong><em>›</em></aside>
            </article>
          </div>
        </TransitionGroup>
        <div v-if="timelineNodes.length && !hasExecutionOutcome" class="bottom-actions timeline-actions">
          <button class="secondary" type="button" @click="toggleTimelineMode">{{ manualTimelineMode ? '☷ 继续/展开' : '☷ 逐个查看' }}</button>
          <button class="primary" type="button" :disabled="!currentTimelineComplete" @click="confirmAllNodes">✓ 确认全部节点</button>
        </div>
        <div v-else-if="timelineNodes.length" class="bottom-actions timeline-actions">
          <button class="secondary" type="button" @click="go('execution')">查看执行结果</button>
          <button class="primary" type="button" @click="go('execution')">执行详情</button>
        </div>
      </section>

      <section v-else-if="screen === 'detail'" class="page detail-page">
        <header class="center-header detail-top">
          <button class="back" type="button" @click="go('timeline')">‹</button>
          <h1>节点详情</h1>
          <button class="status-pill" type="button">{{ selectedTimelineNode.status || '◷ 待确认' }}</button>
        </header>
        <article class="card detail-hero">
          <div class="food-photo photo-1"></div>
          <div>
            <h2>{{ selectedTimelineNode.title || '节点详情' }}</h2>
            <p>
              <span v-if="selectedTimelineNode.tags?.[0]">{{ selectedTimelineNode.tags[0] }}</span>
              <span v-if="selectedTimelineNode.time?.filter(Boolean).length">◷ {{ selectedTimelineNode.time.filter(Boolean).join('-') }}</span>
              <span v-if="selectedTimelineNode.price">{{ selectedTimelineNode.price }}</span>
            </p>
            <b v-if="selectedTimelineNode.raw?.evidence">{{ selectedTimelineNode.raw.evidence }}</b>
          </div>
        </article>
        <article class="card reason-card">
          <h2><i>★</i> 推荐理由</h2>
          <div v-for="reason in selectedDetailReasons" :key="reason" class="reason-row">{{ reason }}</div>
          <div v-if="!selectedDetailReasons.length" class="reason-row">{{ cleanUserVisibleText(selectedTimelineNode.desc) || '当前节点来自后端计划树推荐路径' }}</div>
        </article>
        <AmapMapView
          :type="selectedMapData.type"
          :title="selectedMapData.title"
          :location="selectedMapData.location"
          :origin-location="selectedMapData.originLocation"
          :destination-location="selectedMapData.destinationLocation"
          :route-points="selectedMapData.routePoints"
          :mode="selectedMapData.mode"
          :mode-label="selectedMapData.modeLabel"
          :city="selectedMapData.city"
        />
        <article v-if="selectedTransportOptions.length" class="card transport-card">
          <h2><i>↗</i> 交通对比</h2>
          <button
            v-for="option in selectedTransportOptions"
            :key="option.mode"
            class="transport-option"
            :class="{ recommended: option.recommended, selected: option.selected }"
            type="button"
            @click="selectTransportMode(option.mode)"
          >
            <strong>{{ option.label }}<em v-if="option.recommended">推荐</em></strong>
            <p>{{ option.distance_km }}km · {{ option.duration_minutes }}分钟 · ¥{{ formatMoneyValue(option.estimated_cost) || 0 }}</p>
            <small>{{ option.readableReason }}</small>
          </button>
        </article>
        <article v-if="selectedRideReservationPreview" class="card vehicle-reservation-card">
          <h2><i class="line-icon icon-car-front"></i>{{ selectedRideReservationPreview.title }}</h2>
          <p><b>{{ selectedRideReservationPreview.route }}</b><span>{{ selectedRideReservationPreview.eta }} · {{ selectedRideReservationPreview.fare }}</span></p>
          <small>{{ selectedRideReservationPreview.note }}</small>
        </article>
        <article class="card comment-card">
          <h2><i>☷</i> 评论摘要</h2>
          <div class="comment-box"><span aria-hidden="true">👥</span><p>{{ selectedCommentSummary }}</p></div>
        </article>
        <article v-if="selectedNearbyRecommendations.length" class="card nearby-card">
          <h2><i>⌕</i> 周边补给</h2>
          <div class="nearby-list">
            <div v-for="item in selectedNearbyRecommendations" :key="item.key" class="nearby-row">
              <p><b>{{ item.name }}</b><span>{{ item.category || '饮品/便利店' }}</span></p>
              <small>{{ item.distance }}<em v-if="item.address"> · {{ item.address }}</em></small>
            </div>
          </div>
        </article>
        <article v-if="selectedRiskText" class="risk-strip">⚠ <b>排队风险：</b>{{ selectedRiskText }} <em>›</em></article>
        <article v-if="selectedTimelineNode.raw?.type !== 'transport'" class="card alt-card">
          <h2><i>↔</i> 备选方案</h2>
          <button
            v-for="(option, index) in selectedNodeAlternatives"
            :key="optionKey(option)"
            class="alt-row"
            :class="{ selected: selectedAlternativeKey === optionKey(option) }"
            type="button"
            :disabled="isOptionGenerating(option) || isOptionRoutePreheating(option)"
            @click="chooseDetailAlternative(option)"
          >
            <div class="food-photo" :class="option.photoClass || (index === 0 ? 'photo-2' : 'photo-3')"></div>
            <p><b>{{ option.title }}</b><span>{{ optionSummaryText(option) }}</span><small v-if="isOptionRoutePreheating(option)">路线预热中</small><small v-else-if="option.transport_from_parent">{{ optionTransportLabel(option) }}</small></p>
          </button>
          <p v-if="!selectedNodeAlternatives.length" class="empty-state">暂无近距离可用备选</p>
        </article>
        <div class="bottom-actions">
          <button v-if="selectedTimelineNode.raw?.type !== 'transport'" class="secondary" type="button" @click="openPanel('alternatives')">换成备选</button>
          <button class="primary" type="button" @click="confirmCurrentNode">{{ selectedRideReservationPreview ? '确认车辆预约' : '确认这个节点' }}</button>
        </div>
      </section>

      <section v-else-if="screen === 'confirm'" class="page confirm-page">
        <header class="plain-header">
          <button class="back" type="button" @click="go('detail')">‹</button>
          <h1>确认执行</h1>
          <p>将为你处理预约、打车和到店确认</p>
        </header>
        <article class="card stat-card">
          <span v-if="timelineConfirmedText"><i class="line-icon icon-checkmark"></i>{{ timelineConfirmedText }}</span>
          <span v-if="timelineArrivalText"><i class="line-icon icon-clock"></i>{{ timelineArrivalText }}</span>
          <span v-if="timelineCostLabel"><i class="line-icon icon-wallet"></i>{{ timelineCostLabel }}</span>
          <span v-if="!timelineConfirmedText && !timelineArrivalText && !timelineCostLabel"><i class="line-icon icon-shield"></i>确认统计待后端返回</span>
        </article>
        <article class="card action-card">
          <h2>☷ 待执行动作</h2>
          <div v-for="row in actionRows" :key="row[3] || row[2]" class="action-row" :class="{ 'ride-action-row': row[4]?.type === 'book_ride', executed: row[4]?.status === '已执行', unsupported: isUnsupportedActionType(row[4]?.type) }">
            <i class="line-icon" :class="row[0]"></i><b>{{ row[1] }}</b>
            <span class="action-copy"><span>{{ row[2] }}</span><small v-if="row[4]?.preview">{{ row[4].preview }}</small></span>
            <em>{{ row[4]?.status || '待执行' }}</em><strong>›</strong>
          </div>
          <p v-if="!actionRows.length" class="empty-state">待执行动作待后端返回</p>
        </article>
        <article class="mock-note"><span class="line-icon icon-shield"></span><span>{{ allActionsExecuted ? '该计划已执行，可在执行页查看预约结果' : (planResponse?.plan_id ? '执行前会逐项确认预约和出行安排' : '确认计划后可执行预约和到店安排') }}</span><em>›</em></article>
        <div class="bottom-actions">
          <button class="secondary" type="button" :disabled="allActionsExecuted" @click="openPanel('singleConfirm')">单独确认</button>
          <button class="primary" type="button" :disabled="isExecuting" @click="executePlan">
            {{ allActionsExecuted ? '查看执行结果' : (isExecuting ? '正在执行...' : '一键执行') }}
          </button>
        </div>
        <p v-if="apiError" class="api-error">{{ apiError }}</p>
      </section>

      <section v-else-if="screen === 'execution'" class="page execution-page">
        <header class="plain-header execution-head">
          <button class="back" type="button" @click="go('confirm')">‹</button>
          <button class="refresh" type="button" @click="refreshExecutionStatus"><span class="line-icon icon-refresh"></span></button>
          <h1>执行进度</h1>
          <p>{{ executionRows.length ? '正在处理预约与确认' : '等待真实执行结果' }}</p>
        </header>
        <article class="card progress-card">
          <div class="ring" :style="progressRingStyle"><span>{{ executionProgress.completed }}/{{ executionProgress.total }}</span></div>
          <div><h2>{{ executionProgress.title }}</h2><p><b class="ok">{{ executionProgress.success }} 项成功</b> · <b class="fail">{{ executionProgress.failed }} 项失败</b> · {{ executionProgress.pending }} 项待人工/处理中</p></div>
        </article>
        <p v-if="executionStatus?.status === 'unavailable'" class="api-error execution-success">{{ executionStatus.message }}</p>
        <article v-if="executionEmptyText" class="card execution-empty-card">
          <h2><span class="line-icon icon-checkbag"></span>执行结果待生成</h2>
          <p>{{ executionEmptyText }}</p>
        </article>
        <article v-if="executionDecisionRequired.length" class="card execution-decision-card">
          <div class="execution-decision-head">
            <h2>待选择执行方案</h2>
            <p>{{ executionDecisionRequired.length }} 项可恢复问题等待确认</p>
          </div>
          <section v-for="decision in executionDecisionRequired" :key="decision.step_id" class="execution-decision-item">
            <h3>{{ decision.title || '执行项待选择' }}</h3>
            <p>{{ decision.reason || '该动作需要选择后继续执行。' }}</p>
            <div class="execution-decision-options">
              <button
                v-for="option in decision.options"
                :key="`${decision.step_id}-${option.id}`"
                type="button"
                :class="{ active: executionDecisionSelections[decision.step_id] === option.id }"
                @click="chooseExecutionDecision(decision.step_id, option.id)"
              >
                <b>{{ option.label }}</b>
                <span>{{ option.description }}</span>
              </button>
            </div>
          </section>
          <button class="primary execution-decision-submit" type="button" :disabled="isExecuting" @click="submitExecutionDecisions">
            {{ isExecuting ? '正在继续执行...' : '执行备选方案' }}
          </button>
        </article>
        <div class="log-title"><h2>执行日志</h2><button type="button" @click="toggleExecutionSort">{{ executionSortDesc ? '按时间倒序' : '按时间排序' }} <i class="line-icon icon-sliders"></i></button></div>
        <div v-if="sortedExecutionRows.length" class="execution-log">
          <article v-for="(row, index) in sortedExecutionRows" :key="`${row.title}-${index}`" class="exec-row" :class="row.state" role="button" tabindex="0" @click="openExecutionDetail(row)" @keydown.enter.prevent="openExecutionDetail(row)">
            <span class="state-dot">{{ row.state === 'ok' ? '✓' : row.state === 'fail' ? '!' : row.state === 'unsupported' ? '!' : '' }}</span>
            <i class="exec-icon"><span class="line-icon" :class="row.icon"></span></i>
            <div class="exec-main">
              <h3>{{ row.title }}</h3>
              <p>{{ row.detail }}</p>
              <dl v-if="row.vehicle?.length" class="vehicle-meta">
                <div v-for="item in row.vehicle" :key="item[0]"><dt>{{ item[0] }}</dt><dd>{{ item[1] }}</dd></div>
              </dl>
            </div>
            <time>{{ row.time }}</time><em>›</em>
              <div v-if="row.state === 'unsupported'" class="fallback-box">
                <i class="fallback-icon"><span class="fallback-symbol">!</span></i>
                <p><b>后端能力未接入</b><span>{{ row.detail }}</span></p>
              </div>
              <div v-else-if="row.state === 'fail' && row.fallback" class="fallback-box">
              <i class="fallback-icon"><span class="fallback-symbol">↔</span></i>
              <p><b>{{ row.fallback.title || '后端返回替代建议' }}</b><span>{{ row.fallback.detail || '替代方案详情待后端补充' }}</span></p>
              <div class="fallback-actions">
                <button class="primary" type="button" @click="go('timeline')">查看时间线</button>
              </div>
            </div>
          </article>
        </div>
        <button class="primary sticky-cta" type="button" @click="go(executionRows.length ? 'timeline' : 'confirm')">
          {{ executionRows.length ? '查看时间线' : '去确认执行' }}
        </button>
      </section>

      <section v-else-if="screen === 'executionDetail'" class="page execution-page execution-detail-page">
        <header class="plain-header execution-head">
          <button class="back" type="button" @click="go('execution')">‹</button>
          <h1>{{ selectedExecutionDetail?.title || '执行详情' }}</h1>
          <p>{{ selectedExecutionDetail?.time || '已返回执行结果' }}</p>
        </header>
        <article v-if="selectedExecutionDetail" class="card execution-detail-card" :class="selectedExecutionDetail.state">
          <i class="exec-icon"><span class="line-icon" :class="selectedExecutionDetail.icon"></span></i>
          <h2>{{ selectedExecutionDetail.title }}</h2>
          <p>{{ selectedExecutionDetail.detail }}</p>
          <dl v-if="selectedExecutionDetail.vehicle?.length" class="vehicle-meta vehicle-detail-meta">
            <div v-for="item in selectedExecutionDetail.vehicle" :key="item[0]"><dt>{{ item[0] }}</dt><dd>{{ item[1] }}</dd></div>
          </dl>
          <div v-if="selectedExecutionDetail.raw?.result?.pickup_point || selectedExecutionDetail.raw?.result?.dropoff_point" class="execution-route-box">
            <span>{{ selectedExecutionDetail.raw?.result?.pickup_point || selectedExecutionDetail.raw?.result?.from }}</span>
            <b>→</b>
            <span>{{ selectedExecutionDetail.raw?.result?.dropoff_point || selectedExecutionDetail.raw?.result?.to }}</span>
          </div>
          <div v-if="selectedExecutionDetail.state === 'fail' && selectedExecutionDetail.fallback" class="fallback-box execution-detail-fallback">
            <i class="fallback-icon"><span class="fallback-symbol">↔</span></i>
            <p><b>{{ selectedExecutionDetail.fallback.title || '后端返回替代建议' }}</b><span>{{ selectedExecutionDetail.fallback.detail || '替代方案详情待后端补充' }}</span></p>
          </div>
        </article>
        <article v-else class="card execution-empty-card">
          <h2><span class="line-icon icon-checkbag"></span>暂无执行详情</h2>
          <p>请先从执行日志选择一条预约结果。</p>
        </article>
        <button class="primary sticky-cta" type="button" @click="go('timeline')">返回计划界面</button>
      </section>

      <section v-else-if="screen === 'memoryTrips'" class="page memory-trips-page">
        <header class="plain-header memory-trips-head">
          <button class="back" type="button" @click="go('memory')">‹</button>
          <button class="refresh" type="button" @click="loadMemoryTrips"><span class="line-icon icon-refresh"></span></button>
          <h1>历史行程</h1>
          <p>选择一段行程查看详情，并继续补充评价</p>
        </header>
        <article class="card trip-history-list-card">
          <header>
            <h2><span class="section-icon icon-calendar-list"></span>全部行程</h2>
            <small>{{ isLoadingMemoryTrips ? '同步中' : `${memoryTripCards.length} 条` }}</small>
          </header>
          <button
            v-for="trip in memoryTripCards"
            :key="trip.plan_id"
            class="trip-history-row trip-history-list-row"
            type="button"
            @click="openMemoryTrip(trip)"
          >
            <span>
              <b>{{ trip.title }}</b>
              <small>{{ trip.updated_label }} · {{ trip.summary }}</small>
            </span>
            <em>{{ trip.rating ? `${trip.rating}星` : '评价' }}</em>
          </button>
          <p v-if="isLoadingMemoryTrips" class="trip-history-empty"><span><i class="line-icon icon-clock"></i>正在加载历史行程</span></p>
          <p v-else-if="!memoryTripCards.length" class="trip-history-empty"><span><i class="line-icon icon-shield"></i>暂无历史行程</span></p>
        </article>
      </section>

      <section v-else class="page memory-page" :class="{ 'logged-out': !authState.isLoggedIn }" @click="handleMemoryClick">
        <header class="plain-header memory-head">
          <h1>反馈与记忆</h1>
          <p>管理账号、评价反馈和推荐偏好</p>
        </header>
        <template v-if="!authState.isLoggedIn">
          <form class="card login-card" @submit.prevent="loginAccount">
            <h2><span class="section-icon icon-user"></span>账号登录</h2>
            <label>邮箱 / 预设账号<input v-model.trim="loginForm.account" autocomplete="username" placeholder="输入邮箱或选择上方预设账号" /></label>
            <label>密码<input v-model="loginForm.password" autocomplete="current-password" placeholder="输入密码" type="password" /></label>
            <div class="preset-account-grid" aria-label="预设账号">
              <button
                v-for="account in presetAccounts"
                :key="account.account"
                class="preset-account"
                type="button"
                @click="selectPresetAccount(account)"
              >
                <b>{{ account.avatar_text || '号' }}</b>
                <span>{{ account.display_name }}</span>
                <small>{{ accountBehaviorLabel(account) }}</small>
              </button>
            </div>
            <button class="primary" type="submit" :disabled="isAuthSubmitting">{{ isAuthSubmitting ? '正在登录...' : '登录' }}</button>
            <p v-if="authError" class="auth-error">{{ authError }}</p>
            <small>预设账号只用于 demo；密码不会写入 sessionStorage 或 memory。</small>
            <div class="auth-divider"><span>或</span></div>
            <h2 class="login-subtitle"><span class="section-icon icon-plus"></span>创建新账号</h2>
            <label>昵称<input v-model.trim="registerForm.display_name" autocomplete="nickname" placeholder="输入显示昵称" /></label>
            <label>邮箱<input v-model.trim="registerForm.account" autocomplete="username" placeholder="name@example.com" /></label>
            <label>登录密码<input v-model="registerForm.password" autocomplete="new-password" placeholder="至少 6 位密码" type="password" /></label>
            <button class="secondary register-submit" type="button" :disabled="isAuthSubmitting" @click="registerAccount">
              {{ isAuthSubmitting ? '正在创建...' : '创建并开始初始化' }}
            </button>
            <p v-if="registerError" class="auth-error">{{ registerError }}</p>
            <small>新账号创建后会立即进入选择题问卷，完成后自动生成行为类型画像。</small>
          </form>
          <article class="card logged-out-memory-card">
            <div class="logged-out-memory-copy">
              <h2><span class="section-icon icon-shield"></span>登录后可管理账号记忆</h2>
              <p>未登录状态下不会展示偏好、历史反馈、行为画像和隐私控制模块。</p>
            </div>
            <small>创建新账号后会立刻进入初始化问卷，问卷结果会写入本地 JSON 记忆。</small>
          </article>
        </template>
        <template v-if="authState.isLoggedIn">
          <article class="card profile-card">
            <div class="logo-box avatar">{{ currentAvatarText }}</div>
            <div><h2>{{ currentDisplayName }}</h2><p><i class="line-icon icon-user"></i>账号：{{ currentAccountLabel }}</p><p><i class="line-icon icon-pin"></i>常住地：{{ currentDistrictName }}</p><p><i class="line-icon icon-date"></i>加入时间：{{ authState.joined_at || '2024-05-18' }}</p></div>
          </article>
          <div class="memory-column memory-left-stack">
            <article class="card preference-card">
              <header><h2><span class="section-icon icon-heart"></span>偏好设置</h2><button class="outline-pill" type="button" @click="openPanel('preferences')">编辑偏好 ›</button></header>
              <h3><span class="line-icon icon-fork"></span>饮食偏好</h3><div class="chip-row"><span v-for="tag in preferenceTags.food" :key="tag">{{ tag }}</span></div>
              <h3><span class="line-icon icon-walk"></span>活动偏好</h3><div class="chip-row"><span v-for="tag in preferenceTags.activity" :key="tag">{{ tag }}</span></div>
            </article>
            <article class="card style-card">
              <h2><span class="section-icon icon-style"></span>计划风格：轻松稳妥</h2>
              <div><span><i class="line-icon icon-pin"></i>距离敏感</span><b role="slider" tabindex="0" :aria-valuenow="styleState.distance" aria-valuemin="0" aria-valuemax="100" @pointerdown="handleStylePointerDown('distance', $event)" @pointermove="handleStylePointerMove('distance', $event)" @pointerup="handleStylePointerUp('distance', $event)" @lostpointercapture="handleStylePointerUp('distance', $event)"><i :style="{ width: `${styleState.distance}%` }"></i></b><em>{{ styleState.distance }}%</em></div>
              <div><span><i class="line-icon icon-spark"></i>惊喜偏好</span><b role="slider" tabindex="0" :aria-valuenow="styleState.surprise" aria-valuemin="0" aria-valuemax="100" @pointerdown="handleStylePointerDown('surprise', $event)" @pointermove="handleStylePointerMove('surprise', $event)" @pointerup="handleStylePointerUp('surprise', $event)" @lostpointercapture="handleStylePointerUp('surprise', $event)"><i :style="{ width: `${styleState.surprise}%` }"></i></b><em>{{ styleState.surprise }}%</em></div>
              <div><span><i class="line-icon icon-people"></i>排队容忍</span><b role="slider" tabindex="0" :aria-valuenow="styleState.queue" aria-valuemin="0" aria-valuemax="100" @pointerdown="handleStylePointerDown('queue', $event)" @pointermove="handleStylePointerMove('queue', $event)" @pointerup="handleStylePointerUp('queue', $event)" @lostpointercapture="handleStylePointerUp('queue', $event)"><i :style="{ width: `${styleState.queue}%` }"></i></b><em>{{ styleState.queue }}%</em></div>
            </article>
            <article class="card feedback-memory-card">
              <header>
                <h2><span class="section-icon icon-history"></span>反馈与记忆</h2>
                <button class="outline-pill" type="button" @click="openFeedbackMemoryCenter('reviews')">管理 ›</button>
              </header>
              <button class="feedback-memory-entry" type="button" @click="openFeedbackMemoryCenter('reviews')">
                <i class="line-icon icon-star"></i>
                <span><b>过往评价</b><small>{{ feedbackMemorySections[0].count ? `${feedbackMemorySections[0].count} 条真实评价` : '评价历史行程后会同步到这里' }}</small></span>
                <em>查看 ›</em>
              </button>
              <button class="feedback-memory-entry" type="button" @click="openFeedbackMemoryCenter('memories')">
                <i class="line-icon icon-spark"></i>
                <span><b>已有记忆</b><small>{{ feedbackMemorySections[1].count ? `${feedbackMemorySections[1].count} 条可编辑记忆` : '暂无可编辑记忆' }}</small></span>
                <em>编辑 ›</em>
              </button>
              <button class="feedback-memory-entry trip-memory-entry trip-history-entry-card" type="button" @click="go('memoryTrips')">
                <i class="line-icon icon-calendar-list"></i>
                <span><b>{{ memoryTripCards.length ? `${memoryTripCards.length} 条历史行程` : '历史行程评价' }}</b><small>{{ memoryTripSummaryText }}</small></span>
                <em>评价 ›</em>
              </button>
              <p v-if="isLoadingMemoryTrips" class="trip-history-empty"><span><i class="line-icon icon-clock"></i>正在加载历史行程</span></p>
            </article>
          </div>
          <div class="memory-column memory-right-stack">
            <article class="card behavior-card expanded">
              <header>
                <h2><span class="section-icon icon-style"></span>行为类型画像</h2>
                <strong>{{ behaviorProfile.code }}</strong>
              </header>
              <div class="behavior-summary">
                <span><b>{{ behaviorProfile.type_name }}</b><small>{{ behaviorProfile.summary || behaviorProfile.matching_hint }}</small></span>
                <em>置信度 {{ behaviorProfile.confidence }}%</em>
              </div>
              <div class="behavior-radar" aria-label="账号行为类型维度">
                <div v-for="axis in behaviorAxes" :key="axis.key" class="behavior-axis">
                  <span>{{ axis.label }}</span>
                  <b><i :style="{ width: `${axis.value}%` }"></i></b>
                  <em>{{ axis.value }}</em>
                  <small>{{ axis.value >= 50 ? axis.high_label : axis.low_label }}</small>
                </div>
              </div>
              <div v-if="behaviorEvidenceDisplayItems.length" class="behavior-evidence"><span v-for="item in behaviorEvidenceDisplayItems" :key="item">{{ item }}</span></div>
              <footer>
                <span>{{ behaviorProfile.matching_hint }}</span>
              </footer>
            </article>
            <article class="card privacy-card">
              <h2><span class="section-icon icon-privacy"></span>隐私与控制</h2>
              <p><span>暂停记忆 <small>暂停后将不再记录新的行为与反馈</small></span><button class="switch" :class="{ on: preferenceState.memoryPaused }" type="button" @click.stop="toggleMemory('memoryPaused')"></button></p>
              <p><span>仅本地保存 <small>所有记忆仅保存在本地设备</small></span><button class="switch" :class="{ on: preferenceState.localOnly }" type="button" @click.stop="toggleMemory('localOnly')"></button></p>
              <p class="weather-source-setting"><span>天气数据源 <small>当前使用：{{ weatherSourceDisplayLabel }}</small></span><button class="switch weather-switch" :class="{ on: weatherSourceMode === 'amap' }" type="button" @click.stop="toggleWeatherSource"></button></p>
              <div><button class="danger" type="button" @click="openPanel('clearMemory')"><span class="trash-icon"></span>清空我的数据</button></div>
            </article>
          </div>
          <div class="memory-logout-actions">
            <button class="secondary" type="button" :disabled="isAuthSubmitting" @click="logoutAccount">{{ isAuthSubmitting ? '正在退出...' : '退出登录' }}</button>
            <p v-if="authError" class="auth-error">{{ authError }}</p>
          </div>
        </template>
      </section>
    </main>

    <div v-if="activePanel" class="setting-popover interaction-popover" @click.self="closePanel">
      <section class="setting-sheet interaction-sheet" :class="{ 'preference-sheet': activePanel === 'preferences' }" role="dialog" aria-modal="true">
        <header :class="{ 'has-back': activePanel === 'feedbackMemoryItem' }">
          <button v-if="activePanel === 'feedbackMemoryItem'" class="sheet-back" type="button" aria-label="返回反馈与记忆" @click="backToFeedbackMemoryCenter">‹</button>
          <div>
            <h2 v-if="activePanel === 'singleConfirm'">单独确认动作</h2>
            <h2 v-else-if="activePanel === 'alternatives'">选择备选方案</h2>
            <h2 v-else-if="activePanel === 'preferences'">编辑偏好</h2>
            <h2 v-else-if="activePanel === 'history'">编辑反馈与记忆</h2>
            <h2 v-else-if="activePanel === 'feedbackMemoryCenter'">反馈与记忆</h2>
            <h2 v-else-if="activePanel === 'feedbackMemoryItem'">编辑反馈与记忆</h2>
            <h2 v-else-if="activePanel === 'tripFeedback'">评价历史行程</h2>
            <h2 v-else-if="activePanel === 'externalDecision'">外部地点需要确认</h2>
            <h2 v-else>清空我的数据</h2>
            <p v-if="activePanel === 'singleConfirm'">已选择 {{ selectedActionCount }} 项，将只执行这些动作。</p>
            <p v-else-if="activePanel === 'preferences'">保存后会同步到本地记忆，并参与后续计划生成。</p>
            <p v-else-if="activePanel === 'history'">保存后会作为后续路线和餐厅推荐的参考。</p>
            <p v-else-if="activePanel === 'feedbackMemoryCenter'">查看过往评价和已有记忆，可逐条编辑或删除。</p>
            <p v-else-if="activePanel === 'feedbackMemoryItem'">保存后会同步账号全局记忆，并参与后续推荐。</p>
            <p v-else-if="activePanel === 'tripFeedback'">评分、标签和评论会写入记忆，作为后续决策依据。</p>
            <p v-else-if="activePanel === 'externalDecision'">{{ externalDecisionDialog?.decision?.reason || '高德地点校验未完全通过，请选择处理方式。' }}</p>
            <p v-else>{{ activePanel.includes('Memory') ? memoryProfileText : '修改会立即反馈到当前界面。' }}</p>
          </div>
          <button class="sheet-close" type="button" @click="closePanel">×</button>
        </header>

        <div v-if="activePanel === 'externalDecision'" class="panel-stack">
          <button class="primary" type="button" @click="applyExternalDecision('keep_manual')">保留为人工导航</button>
          <button class="secondary" type="button" @click="applyExternalDecision('rollback')">回退原节点并继续确认</button>
          <button class="secondary" type="button" @click="applyExternalDecision('cancel')">取消确认</button>
        </div>

        <div v-else-if="activePanel === 'singleConfirm'" class="panel-stack">
          <button
            v-for="(row, index) in actionRows"
            :key="`confirm-${row[3] || row[2]}`"
            class="panel-option"
            :class="{ active: selectedActionIndexes.has(index), disabled: row[4]?.status === '已执行' }"
            type="button"
            :disabled="row[4]?.status === '已执行'"
            @click="toggleAction(index)"
          >
            <span>{{ row[1] || '待定' }} · {{ row[2] }}<small v-if="row[4]?.preview">{{ row[4].preview }}</small></span><b>{{ selectedActionIndexes.has(index) ? '✓' : '' }}</b>
          </button>
          <p v-if="!actionRows.length" class="panel-warning">待执行动作待后端返回。</p>
          <div class="panel-action-bar">
            <button class="primary" type="button" :disabled="isExecuting || !selectedActionCount" @click="executeSelectedActions">
              {{ isExecuting ? '执行中...' : '执行已选动作' }}
            </button>
          </div>
        </div>

        <div v-else-if="activePanel === 'alternatives'" class="panel-stack compact-choice-list">
          <button
            v-for="option in selectedNodeAlternatives"
            :key="optionKey(option)"
            class="panel-option compact-panel-option"
            :class="{ active: selectedAlternativeKey === optionKey(option) }"
            type="button"
            :disabled="isOptionGenerating(option) || isOptionRoutePreheating(option)"
            @click="selectAlternative(option)"
          >
            <b>{{ selectedAlternativeKey === optionKey(option) ? '✓' : '' }}</b>
            <span>{{ option.title }} · {{ isOptionRoutePreheating(option) ? '路线预热中' : optionSummaryText(option) }}</span>
          </button>
          <p v-if="!selectedNodeAlternatives.length" class="panel-warning">暂无近距离可用备选。</p>
          <div class="panel-action-bar">
            <button class="primary" type="button" :disabled="isPlanning || !selectedAlternativeKey" @click="confirmAlternativeSelection()">
              {{ isPlanning ? '正在同步后端...' : '确认备选' }}
            </button>
          </div>
        </div>

        <div v-else-if="activePanel === 'preferences'" class="panel-stack preference-editor-panel">
          <section class="preference-edit-group">
            <header class="preference-edit-header">
              <h3><span class="line-icon icon-fork"></span>饮食偏好</h3>
              <span>
                <button class="mini-action" type="button" @click="addPreferenceTag('food')">新增偏好</button>
                <button class="mini-action danger-action" type="button" @click="deleteSelectedPreferenceTags('food')">删除选中</button>
              </span>
            </header>
            <label v-for="(tag, index) in preferenceTags.food" :key="`food-${index}`" class="preference-edit-row" :class="{ selected: selectedPreferenceIndexes.food.includes(index) }">
              <button class="preference-select-toggle" type="button" :aria-pressed="selectedPreferenceIndexes.food.includes(index)" @click.prevent="togglePreferenceSelection('food', index)">{{ selectedPreferenceIndexes.food.includes(index) ? '✓' : '' }}</button>
              <span>偏好 {{ index + 1 }}</span>
              <input v-model="preferenceTags.food[index]" placeholder="输入饮食偏好" />
            </label>
          </section>
          <section class="preference-edit-group">
            <header class="preference-edit-header">
              <h3><span class="line-icon icon-walk"></span>活动偏好</h3>
              <span>
                <button class="mini-action" type="button" @click="addPreferenceTag('activity')">新增偏好</button>
                <button class="mini-action danger-action" type="button" @click="deleteSelectedPreferenceTags('activity')">删除选中</button>
              </span>
            </header>
            <label v-for="(tag, index) in preferenceTags.activity" :key="`activity-${index}`" class="preference-edit-row" :class="{ selected: selectedPreferenceIndexes.activity.includes(index) }">
              <button class="preference-select-toggle" type="button" :aria-pressed="selectedPreferenceIndexes.activity.includes(index)" @click.prevent="togglePreferenceSelection('activity', index)">{{ selectedPreferenceIndexes.activity.includes(index) ? '✓' : '' }}</button>
              <span>偏好 {{ index + 1 }}</span>
              <input v-model="preferenceTags.activity[index]" placeholder="输入活动偏好" />
            </label>
          </section>
          <div class="panel-action-bar">
            <button class="primary panel-save-button" type="button" @click="savePreferencesPanel">保存偏好</button>
          </div>
        </div>

        <div v-else-if="activePanel === 'history'" class="panel-stack history-editor-panel">
          <label class="history-feedback-card">
            <span><b>历史反馈</b><small>修改后会作为后续推荐参考</small></span>
            <textarea v-model="historyDraft" rows="3" aria-label="编辑历史反馈" placeholder="输入希望系统记住或调整的反馈"></textarea>
          </label>
          <div class="panel-action-bar">
            <button class="primary" type="button" @click="saveHistoryDraft">保存反馈</button>
          </div>
        </div>

        <div v-else-if="activePanel === 'feedbackMemoryCenter'" class="panel-stack feedback-memory-panel">
          <div class="feedback-memory-tabs" role="tablist" aria-label="反馈与记忆分类">
            <button
              v-for="section in feedbackMemorySections"
              :key="section.id"
              type="button"
              :class="{ active: activeFeedbackMemorySection === section.id }"
              @click="selectFeedbackMemorySection(section.id)"
            >
              {{ section.label }}<small>{{ section.count }}</small>
            </button>
          </div>
          <div class="feedback-memory-list">
            <button
              v-for="item in filteredFeedbackMemoryItems"
              :key="item.id"
              class="feedback-memory-row"
              type="button"
              @click="openFeedbackMemoryItemMenu(item)"
            >
              <span><b>{{ item.title }}</b><small>{{ item.text }}</small></span><em>编辑 ›</em>
            </button>
            <p v-if="!filteredFeedbackMemoryItems.length" class="panel-warning">
              {{ activeFeedbackMemorySection === 'reviews' ? '暂无过往评价，可先进入历史行程补充评价。' : '暂无已有记忆，评价历史行程后会自动提炼。' }}
            </p>
          </div>
          <div v-if="activeFeedbackMemorySection === 'reviews'" class="panel-action-bar">
            <button class="secondary" type="button" @click="openMemoryTripsFromFeedback">进入历史行程评价</button>
          </div>
        </div>

        <div v-else-if="activePanel === 'feedbackMemoryItem'" class="panel-stack history-editor-panel">
          <label class="history-feedback-card">
            <span><b>{{ selectedFeedbackMemoryItem?.title || '反馈与记忆' }}</b><small>可编辑或删除当前条目</small></span>
            <textarea v-model="historyDraft" rows="3" aria-label="编辑反馈与记忆" placeholder="输入希望系统记住或调整的反馈"></textarea>
          </label>
          <div class="panel-action-bar multi-action-bar">
            <button class="primary" type="button" @click="saveFeedbackMemoryItem">保存修改</button>
            <button v-if="selectedFeedbackMemoryItem?.canPromote" class="secondary" type="button" @click="promoteFeedbackMemoryItem">转为记忆</button>
            <button class="danger" type="button" @click="deleteFeedbackMemoryItem">删除当前条目</button>
          </div>
        </div>

        <div v-else-if="activePanel === 'tripFeedback'" class="panel-stack trip-feedback-panel">
          <article v-if="selectedMemoryTrip" class="trip-feedback-summary">
            <b>{{ selectedMemoryTrip.title }}</b>
            <span>{{ selectedMemoryTrip.updated_label }} · {{ selectedMemoryTrip.summary }}</span>
            <small>{{ selectedMemoryTrip.region }} / {{ selectedMemoryTrip.district }} · {{ selectedMemoryTrip.status_label }}</small>
          </article>
          <section v-if="selectedMemoryTrip" class="trip-detail-section">
            <h3>行程明细</h3>
            <div v-if="memoryTripTimelineItems(selectedMemoryTrip).length" class="trip-timeline-list">
              <article v-for="step in memoryTripTimelineItems(selectedMemoryTrip)" :key="step.id" class="trip-timeline-item">
                <time>{{ step.time }}</time>
                <span>
                  <b>{{ step.title }}</b>
                  <small v-if="step.meta.length">{{ step.meta.join(' · ') }}</small>
                  <em v-if="step.detail">{{ step.detail }}</em>
                </span>
              </article>
            </div>
            <p v-else class="trip-detail-empty">暂无可展示的时间线明细。</p>
          </section>
          <section v-if="selectedMemoryTrip" class="trip-detail-section">
            <h3>执行结果</h3>
            <div v-if="memoryTripExecutionRows(selectedMemoryTrip).length" class="trip-execution-list">
              <article v-for="row in memoryTripExecutionRows(selectedMemoryTrip)" :key="row.id" class="trip-execution-item">
                <b>{{ row.status }}</b>
                <span>
                  <strong>{{ row.title }}</strong>
                  <small v-if="row.detail">{{ row.detail }}</small>
                </span>
              </article>
            </div>
            <p v-else class="trip-detail-empty">暂无执行记录，仍可补充本次行程评价。</p>
          </section>
          <section v-if="selectedMemoryTrip?.rating || selectedMemoryTrip?.comment || selectedMemoryTrip?.tags?.length" class="trip-detail-section">
            <h3>已有评价</h3>
            <p class="trip-existing-feedback">
              <b v-if="selectedMemoryTrip.rating">{{ selectedMemoryTrip.rating }}星</b>
              <span v-if="selectedMemoryTrip.tags?.length">{{ selectedMemoryTrip.tags.join('、') }}</span>
              <em v-if="selectedMemoryTrip.comment">{{ selectedMemoryTrip.comment }}</em>
            </p>
          </section>
          <div class="trip-rating-row" aria-label="历史行程评分">
            <button
              v-for="rating in [1, 2, 3, 4, 5]"
              :key="rating"
              type="button"
              :class="{ active: tripFeedbackDraft.rating >= rating }"
              @click="setTripRating(rating)"
            >★</button>
          </div>
          <div class="trip-tag-row">
            <button
              v-for="tag in TRIP_FEEDBACK_TAGS"
              :key="tag"
              type="button"
              :class="{ active: tripFeedbackDraft.tags.includes(tag) }"
              @click="toggleTripFeedbackTag(tag)"
            >{{ tag }}</button>
          </div>
          <label class="history-feedback-card">
            <span><b>评价评论</b><small>一句话说明喜欢或需要调整的地方</small></span>
            <textarea v-model="tripFeedbackDraft.comment" rows="3" aria-label="评价历史行程" placeholder="例如：餐厅满意，但下次希望少换乘"></textarea>
          </label>
          <div class="panel-action-bar">
            <button class="primary" type="button" :disabled="isSavingTripFeedback || !tripFeedbackDraft.rating" @click="submitTripFeedback">
              {{ isSavingTripFeedback ? '保存中...' : '保存评价' }}
            </button>
          </div>
        </div>

        <div v-else class="panel-stack">
          <p class="panel-warning">将清空当前记忆列表；后端接口启用后会同步清空对应记录。</p>
          <div class="panel-action-bar">
            <button class="danger" type="button" @click="clearMemory">确认清空</button>
          </div>
        </div>
      </section>
    </div>

    <div v-if="toastText" class="toast-banner" :class="{ leaving: toastLeaving }">{{ toastText }}</div>

    <nav class="tabbar" aria-label="底部导航">
      <button v-for="item in navItems" :key="item.label" type="button" :class="{ active: activeNav === item.id }" @click="go(item.id)">
        <span class="nav-icon" :class="`icon-${item.icon}`"><i v-if="item.dot"></i></span>{{ item.label }}
      </button>
    </nav>
  </div>
</template>
