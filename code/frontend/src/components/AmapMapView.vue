<script setup>
import AMapLoader from '@amap/amap-jsapi-loader';
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';

const props = defineProps({
  type: { type: String, default: 'place' },
  title: { type: String, default: '' },
  location: { type: [String, Array, Object], default: '' },
  originLocation: { type: [String, Array, Object], default: '' },
  destinationLocation: { type: [String, Array, Object], default: '' },
  routePoints: { type: Array, default: () => [] },
  mode: { type: String, default: '' },
  modeLabel: { type: String, default: '' },
  city: { type: String, default: '广州' }
});

const amapKey = import.meta.env.VITE_AMAP_JS_KEY || '';
const amapSecurityJsCode = import.meta.env.VITE_AMAP_SECURITY_JS_CODE || '';
const mapEl = ref(null);
const statusText = ref('');
const isLoading = ref(false);

let loaderPromise = null;
let map = null;
let currentPlanner = null;
let fallbackOverlays = [];
let exactOverlays = [];
let resizeObserver = null;
let renderSequence = 0;

const normalizedPlace = computed(() => parseLocation(props.location));
const normalizedOrigin = computed(() => parseLocation(props.originLocation));
const normalizedDestination = computed(() => parseLocation(props.destinationLocation));
const routeCity = computed(() => normalizeCity(props.city));
const canRenderTransport = computed(() => normalizedOrigin.value && normalizedDestination.value);
const canRenderPlace = computed(() => normalizedPlace.value);

watch(
  () => [
    props.type,
    props.mode,
    props.title,
    JSON.stringify(props.location || ''),
    JSON.stringify(props.originLocation || ''),
    JSON.stringify(props.destinationLocation || ''),
    JSON.stringify(props.routePoints || []),
    props.city
  ],
  () => {
    renderMap();
  }
);

onMounted(() => {
  renderMap();
});

onBeforeUnmount(() => {
  clearRoute();
  if (resizeObserver) {
    resizeObserver.disconnect();
    resizeObserver = null;
  }
  if (map) {
    map.destroy();
    map = null;
  }
});

async function loadAmap() {
  if (!amapKey) {
    statusText.value = '地图配置待接入';
    return null;
  }
  if (amapSecurityJsCode) {
    window._AMapSecurityConfig = { securityJsCode: amapSecurityJsCode };
  }
  if (!loaderPromise) {
    loaderPromise = AMapLoader.load({
      key: amapKey,
      version: '2.0',
      plugins: ['AMap.Scale', 'AMap.ToolBar', 'AMap.Driving', 'AMap.Walking', 'AMap.Transfer']
    });
  }
  return loaderPromise;
}

async function ensureMap(AMap) {
  await nextTick();
  if (!mapEl.value) return null;
  if (!map) {
    map = new AMap.Map(mapEl.value, {
      zoom: 14,
      center: toLngLat(AMap, normalizedPlace.value || normalizedDestination.value || normalizedOrigin.value || [113.2644, 23.1291]),
      viewMode: '2D',
      resizeEnable: true
    });
    map.addControl(new AMap.Scale());
    map.addControl(new AMap.ToolBar({ position: 'RT' }));
    bindResizeObserver();
  }
  scheduleMapResize();
  return map;
}

async function renderMap() {
  const sequence = ++renderSequence;
  isLoading.value = true;
  try {
    const AMap = await loadAmap();
    if (sequence !== renderSequence) return;
    if (!AMap) return;
    const currentMap = await ensureMap(AMap);
    if (sequence !== renderSequence) return;
    if (!currentMap) return;
    clearRoute();
    if (props.type === 'transport') {
      await renderTransport(AMap, sequence);
    } else {
      renderPlace(AMap);
    }
  } catch (error) {
    statusText.value = '地图加载失败';
  } finally {
    if (sequence === renderSequence) isLoading.value = false;
  }
}

function renderPlace(AMap) {
  const point = normalizedPlace.value;
  if (!point) {
    statusText.value = '暂无地点坐标';
    return;
  }
  statusText.value = '';
  const marker = createExactPoint(AMap, point, props.title || '地点位置', '#1677ff');
  map.add(marker);
  exactOverlays = [marker];
  map.setCenter(toLngLat(AMap, point));
  map.setZoom(15);
  scheduleMapResize();
}

function renderTransport(AMap, sequence) {
  const origin = normalizedOrigin.value;
  const destination = normalizedDestination.value;
  if (!origin || !destination) {
    statusText.value = '暂无路线坐标';
    return Promise.resolve();
  }
  statusText.value = '';
  const backendRoute = normalizedRoutePoints();
  if (backendRoute.length >= 2) {
    renderBackendRoute(AMap, backendRoute, origin, destination);
    return Promise.resolve();
  }
  const Planner = plannerClass(AMap, props.mode);
  if (!Planner) {
    renderFallbackLine(AMap, origin, destination, '暂不支持该交通方式路线');
    return Promise.resolve();
  }
  currentPlanner = new Planner({
    map,
    city: routeCity.value,
    autoFitView: true,
    hideMarkers: true
  });
  return new Promise((resolve) => {
    currentPlanner.search(toLngLat(AMap, origin), toLngLat(AMap, destination), (status) => {
      if (sequence !== renderSequence) {
        resolve();
        return;
      }
      if (status !== 'complete') {
        renderFallbackLine(AMap, origin, destination, '路线规划失败，已显示起终点');
      } else {
        renderEndpointMarkers(AMap, origin, destination);
        map.setFitView(exactOverlays, false, [40, 40, 40, 40]);
        scheduleMapResize();
      }
      resolve();
    });
  });
}

function renderBackendRoute(AMap, routePoints, origin, destination) {
  renderEndpointMarkers(AMap, origin, destination);
  const line = new AMap.Polyline({
    path: routePoints.map((point) => toLngLat(AMap, point)),
    strokeColor: '#1677ff',
    strokeWeight: 6,
    strokeOpacity: 0.86,
    strokeStyle: 'solid'
  });
  map.add(line);
  fallbackOverlays = [line];
  map.setFitView([...exactOverlays, line], false, [32, 32, 32, 32]);
  scheduleMapResize();
}

function plannerClass(AMap, mode) {
  if (mode === 'walk') return AMap.Walking;
  if (mode === 'metro' || mode === 'bus') return AMap.Transfer;
  if (mode === 'taxi' || mode === 'drive' || !mode) return AMap.Driving;
  return null;
}

function renderFallbackLine(AMap, origin, destination, message) {
  statusText.value = message;
  renderEndpointMarkers(AMap, origin, destination);
  const line = new AMap.Polyline({
    path: [toLngLat(AMap, origin), toLngLat(AMap, destination)],
    strokeColor: '#1677ff',
    strokeWeight: 6,
    strokeOpacity: 0.8,
    strokeStyle: 'dashed'
  });
  map.add(line);
  fallbackOverlays = [line];
  map.setFitView([...exactOverlays, line], false, [32, 32, 32, 32]);
}

function clearRoute() {
  if (currentPlanner?.clear) {
    currentPlanner.clear();
  }
  currentPlanner = null;
  if (map && fallbackOverlays.length) {
    map.remove(fallbackOverlays);
  }
  if (map && exactOverlays.length) {
    map.remove(exactOverlays);
  }
  fallbackOverlays = [];
  exactOverlays = [];
}

function bindResizeObserver() {
  if (!mapEl.value || resizeObserver || typeof ResizeObserver === 'undefined') return;
  resizeObserver = new ResizeObserver(() => scheduleMapResize());
  resizeObserver.observe(mapEl.value);
}

function scheduleMapResize() {
  if (!map) return;
  requestAnimationFrame(() => {
    map?.resize();
    setTimeout(() => map?.resize(), 120);
  });
}

function renderEndpointMarkers(AMap, origin, destination) {
  const start = createExactPoint(AMap, origin, '起点', '#16a05a');
  const end = createExactPoint(AMap, destination, props.title || '终点', '#ff6a21');
  map.add([start, end]);
  exactOverlays = [start, end];
}

function createExactPoint(AMap, point, label, color) {
  const center = toLngLat(AMap, point);
  const marker = new AMap.CircleMarker({
    center,
    radius: 7,
    strokeColor: '#ffffff',
    strokeWeight: 3,
    strokeOpacity: 1,
    fillColor: color,
    fillOpacity: 0.95,
    zIndex: 120
  });
  marker.setExtData({ label });
  return marker;
}

function toLngLat(AMap, point) {
  return new AMap.LngLat(Number(point[0]), Number(point[1]));
}

function parseLocation(value) {
  if (Array.isArray(value) && value.length >= 2) {
    const lng = Number(value[0]);
    const lat = Number(value[1]);
    return Number.isFinite(lng) && Number.isFinite(lat) ? [lng, lat] : null;
  }
  if (value && typeof value === 'object') {
    return parseLocation([value.lng ?? value.longitude, value.lat ?? value.latitude]);
  }
  const text = String(value || '').trim();
  if (!text) return null;
  const [lngText, latText] = text.split(',');
  const lng = Number(lngText);
  const lat = Number(latText);
  return Number.isFinite(lng) && Number.isFinite(lat) ? [lng, lat] : null;
}

function normalizedRoutePoints() {
  return (props.routePoints || [])
    .map((point) => parseLocation(point))
    .filter(Boolean);
}

function normalizeCity(value) {
  const text = String(value || '').trim();
  if (!text) return '广州';
  const lowered = text.toLowerCase();
  if (lowered.includes('guangzhou')) return '广州';
  return text;
}

</script>

<template>
  <article class="card amap-card">
    <header>
      <h2>
        <i class="amap-title-icon" aria-hidden="true">{{ type === 'transport' ? '↗' : '⌖' }}</i>
        {{ type === 'transport' ? '导航路线' : '地点位置' }}
      </h2>
      <span v-if="type === 'transport' && modeLabel" class="amap-mode-pill">{{ modeLabel }}</span>
    </header>
    <div ref="mapEl" class="amap-view" :class="{ loading: isLoading }"></div>
    <p v-if="statusText" class="amap-status">{{ statusText }}</p>
    <p v-else-if="type === 'transport' && !canRenderTransport" class="amap-status">暂无路线坐标</p>
    <p v-else-if="type !== 'transport' && !canRenderPlace" class="amap-status">暂无地点坐标</p>
  </article>
</template>
