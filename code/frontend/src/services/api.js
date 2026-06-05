const API_BASE = import.meta.env.VITE_API_BASE || '/api';
const REQUEST_TIMEOUT_MS = Number(import.meta.env.VITE_API_TIMEOUT_MS || 300000);

async function request(path, options = {}) {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  const { headers = {}, ...fetchOptions } = options;
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...fetchOptions,
      headers: { 'Content-Type': 'application/json', ...headers },
      signal: controller.signal,
    });
  } catch (error) {
    if (error?.name === 'AbortError') {
      const timeoutError = new Error(`请求超时：${REQUEST_TIMEOUT_MS / 1000}s`);
      timeoutError.code = 'REQUEST_TIMEOUT';
      throw timeoutError;
    }
    throw error;
  } finally {
    window.clearTimeout(timeout);
  }

  const payload = await response.json().catch(() => null);

  if (!response.ok) {
    const apiError = payload?.error || {};
    const error = new Error(apiError.message || response.statusText || '后端请求失败');
    error.code = apiError.code || `HTTP_${response.status}`;
    error.detail = apiError.detail;
    error.status = response.status;
    throw error;
  }

  return payload;
}

export function isEndpointUnavailable(error) {
  return error?.status === 404 || error?.status === 405 || error?.status === 501;
}

function buildQuery(params) {
  const query = new URLSearchParams();
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      query.set(key, value);
    }
  });
  const text = query.toString();
  return text ? `?${text}` : '';
}

function toNumberOrNull(value) {
  const numberValue = Number(value);
  return Number.isFinite(numberValue) ? numberValue : null;
}

function parseWindLevel(value) {
  const text = String(value || '');
  const match = text.match(/\d+/);
  return match ? Number(match[0]) : null;
}

function amapWeatherRisk(condition = '', windLevel = null) {
  const text = String(condition || '');
  if (/[暴雷雪雹沙尘霾]/.test(text) || Number(windLevel || 0) >= 6) return 'high';
  if (/[雨阴雾风]/.test(text) || Number(windLevel || 0) >= 4) return 'medium';
  return 'low';
}

const AMAP_WEEKDAY = { '1': '周一', '2': '周二', '3': '周三', '4': '周四', '5': '周五', '6': '周六', '7': '周日' };

function normalizeAmapDailyForecast(casts) {
  if (!Array.isArray(casts) || !casts.length) return [];
  return casts.map((cast) => ({
    date: cast.date || '',
    weekday: AMAP_WEEKDAY[cast.week] || '',
    day_condition: cast.dayweather || '',
    night_condition: cast.nightweather || '',
    temp_high: toNumberOrNull(cast.daytemp),
    temp_low: toNumberOrNull(cast.nighttemp),
    precipitation_probability: null,
    wind_level: parseWindLevel(cast.daypower),
    wind_direction: cast.daywind || ''
  }));
}

function isNightWeatherTime(time = '') {
  const hour = Number(String(time || '').match(/\d{1,2}/)?.[0]);
  return Number.isFinite(hour) && (hour < 6 || hour >= 18);
}

function amapCastValueByTime(cast, dayKey, nightKey, time = '') {
  if (!cast) return '';
  const useNight = isNightWeatherTime(time);
  return useNight ? (cast[nightKey] || cast[dayKey] || '') : (cast[dayKey] || cast[nightKey] || '');
}

function normalizeAmapWeather(payload, params = {}) {
  const live = Array.isArray(payload?.lives) ? payload.lives[0] : null;
  const amapForecasts = Array.isArray(payload?.forecasts) ? payload.forecasts : [];
  const forecast = amapForecasts.length ? amapForecasts[0] : null;
  const casts = Array.isArray(forecast?.casts) ? forecast.casts : [];
  const targetCast = casts.find((cast) => cast.date === params.date) || casts[0] || null;
  const timedCondition = amapCastValueByTime(targetCast, 'dayweather', 'nightweather', params.time);
  const timedWindPower = amapCastValueByTime(targetCast, 'daypower', 'nightpower', params.time);
  const timedWindDirection = amapCastValueByTime(targetCast, 'daywind', 'nightwind', params.time);
  const timedTemperature = amapCastValueByTime(targetCast, 'daytemp', 'nighttemp', params.time);
  const shouldUseTimedForecast = Boolean(params.time && targetCast);
  const condition = shouldUseTimedForecast ? timedCondition : (live?.weather || timedCondition || '');
  const windLevel = parseWindLevel(shouldUseTimedForecast ? timedWindPower : (live?.windpower ?? timedWindPower));
  const temperature = toNumberOrNull(shouldUseTimedForecast ? timedTemperature : (live?.temperature_float ?? live?.temperature ?? timedTemperature));
  const humidity = toNumberOrNull(live?.humidity_float ?? live?.humidity);
  const riskLevel = amapWeatherRisk(condition, windLevel);
  const avoidLongWalk = riskLevel !== 'low';
  const preferIndoor = riskLevel !== 'low';
  return {
    weather_provider: 'amap_weather_v1',
    region: params.region || '',
    district: params.district || '',
    requested_date: params.date || '',
    requested_time: params.time || '',
    forecast_time: live?.reporttime || forecast?.reporttime || '',
    current: {
      condition,
      temperature_c: temperature,
      precipitation_probability: null,
      wind_level: windLevel,
      wind_direction: shouldUseTimedForecast ? timedWindDirection : (live?.winddirection || timedWindDirection || ''),
      humidity,
      province: live?.province || forecast?.province || '',
      city: live?.city || forecast?.city || '',
      adcode: live?.adcode || forecast?.adcode || params.city || ''
    },
    daily_forecast: normalizeAmapDailyForecast(casts),
    risk_level: riskLevel,
    planning_advice: [
      preferIndoor ? '当前天气建议优先安排室内或短距离活动。' : '当前天气适合常规户外与室内组合安排。',
      avoidLongWalk ? '通勤建议减少长距离步行，优先选择打车、地铁或近距离动线。' : '通勤可保留步行选项，并继续比较距离与时间。'
    ],
    activity_bias: {
      prefer_indoor: preferIndoor,
      avoid_long_walk: avoidLongWalk,
      weather_condition: condition
    },
    raw: payload
  };
}

export const API = {
  base: API_BASE,

  async getAuthAccounts() {
    return request('/auth/accounts');
  },

  async login(payload) {
    return request('/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  },

  async register(payload) {
    return request('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  },

  async logout(payload = {}, token = '') {
    return request('/auth/logout', {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: JSON.stringify(payload)
    });
  },

  async plan(payload) {
    return request('/plan', {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  },

  async selectPlanOption(payload) {
    return request('/plan/select', {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  },

  async generatePlanNode(payload) {
    return request('/plan/node', {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  },

  async resumePlanClarification(planId, payload) {
    return request(`/plan/${encodeURIComponent(planId)}/clarification`, {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  },

  async execute(payload) {
    return request('/execute', {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  },

  async getExecutionStatus(planId, params = {}) {
    return request(`/execute/${encodeURIComponent(planId)}${buildQuery(params)}`);
  },

  async feedback(payload) {
    return request('/feedback', {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  },

  async getPlanStatus(planId, params = {}) {
    return request(`/plan/${encodeURIComponent(planId)}${buildQuery(params)}`);
  },

  async getPlanTree(planId, params = {}) {
    return request(`/plan/${encodeURIComponent(planId)}/tree${buildQuery(params)}`);
  },

  async getDemoMockSummary() {
    return request('/demo-mock/summary');
  },

  async getDemoMockCitySources() {
    return request('/demo-mock/city-sources');
  },

  async getWeatherForecast(params = {}) {
    if (params.source === 'amap') {
      return this.getAmapWeatherForecast(params);
    }
    return request(`/demo-mock/weather${buildQuery(params)}`);
  },

  async getAmapWeatherForecast(params = {}) {
    const requestWeather = (extensions) => request('/amap', {
      method: 'POST',
      body: JSON.stringify({
        action: 'weather',
        params: {
          city: params.city || '440100',
          extensions
        }
      })
    });
    const [baseResult, forecastResult] = await Promise.allSettled([
      requestWeather('base'),
      requestWeather('all')
    ]);
    const basePayload = baseResult.status === 'fulfilled' ? baseResult.value : null;
    const forecastPayload = forecastResult.status === 'fulfilled' ? forecastResult.value : null;
    if (!basePayload && !forecastPayload) {
      throw baseResult.reason || forecastResult.reason || new Error('高德天气接口暂不可用');
    }
    const payload = {
      ...(forecastPayload || {}),
      ...(basePayload || {}),
      lives: basePayload?.lives || forecastPayload?.lives || [],
      forecasts: forecastPayload?.forecasts || basePayload?.forecasts || []
    };
    return normalizeAmapWeather(payload, params);
  },

  async getMemoryProfile(userId, params = {}) {
    return request(`/memory/users/${encodeURIComponent(userId)}${buildQuery(params)}`);
  },

  async getMemoryTrips(userId, params = {}) {
    return request(`/memory/users/${encodeURIComponent(userId)}/trips${buildQuery(params)}`);
  },

  async getMemoryTripDetail(userId, planId, params = {}) {
    return request(`/memory/users/${encodeURIComponent(userId)}/trips/${encodeURIComponent(planId)}${buildQuery(params)}`);
  },

  async updateMemoryProfile(userId, payload) {
    return request(`/memory/users/${encodeURIComponent(userId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload)
    });
  },

  async updateMemoryPreferences(userId, payload) {
    return request(`/memory/users/${encodeURIComponent(userId)}/preferences`, {
      method: 'PATCH',
      body: JSON.stringify(payload)
    });
  },

  async updateMemoryStyle(userId, payload) {
    return request(`/memory/users/${encodeURIComponent(userId)}/style`, {
      method: 'PATCH',
      body: JSON.stringify(payload)
    });
  },

  async updateMemoryPrivacy(userId, payload) {
    return request(`/memory/users/${encodeURIComponent(userId)}/privacy`, {
      method: 'PATCH',
      body: JSON.stringify(payload)
    });
  },

  async submitOnboarding(userId, payload) {
    return request(`/memory/users/${encodeURIComponent(userId)}/onboarding`, {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  },

  async updateMemoryHistory(userId, historyId, payload) {
    return request(`/memory/users/${encodeURIComponent(userId)}/history/${encodeURIComponent(historyId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload)
    });
  },

  async deleteMemoryHistory(userId, historyId) {
    return request(`/memory/users/${encodeURIComponent(userId)}/history/${encodeURIComponent(historyId)}`, {
      method: 'DELETE'
    });
  },

  async promoteMemoryHistory(userId, historyId, payload = {}) {
    return request(`/memory/users/${encodeURIComponent(userId)}/history/${encodeURIComponent(historyId)}/promote`, {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  },

  async clearMemory(userId, payload = {}) {
    return request(`/memory/users/${encodeURIComponent(userId)}/history`, {
      method: 'DELETE',
      body: JSON.stringify(payload)
    });
  }
};
