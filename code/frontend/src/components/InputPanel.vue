<script setup>
import { reactive } from 'vue';

defineProps({
  parsedPreview: Object,
  questions: {
    type: Array,
    default: () => []
  },
  loading: Boolean,
  error: String
});

const emit = defineEmits(['submit', 'answer']);

const form = reactive({
  raw_text: '今天下午和老婆孩子出去玩，孩子5岁，老婆在减肥，别离家太远',
  start_time: '14:00',
  duration_hours: 5,
  party_size: 3,
  location: '珠江新城',
  max_distance_km: 8,
  budget_level: 'medium'
});

const sceneLabels = {
  family: '家庭',
  friends: '朋友',
  solo: '个人'
};

function submit() {
  emit('submit', {
    raw_text: form.raw_text,
    form_data: {
      start_time: form.start_time,
      duration_hours: Number(form.duration_hours) || undefined,
      party_size: Number(form.party_size) || undefined,
      location: form.location,
      max_distance_km: Number(form.max_distance_km) || undefined,
      budget_level: form.budget_level
    }
  });
}
</script>

<template>
  <section class="home-screen">
    <header class="home-hero">
      <div class="brand-mark hero-mark">闲</div>
      <div>
        <h1>周末管家</h1>
        <p>本地探索 · 周末更美好</p>
      </div>
      <button class="history-pill" type="button">历史记录</button>
    </header>

    <aside class="input-panel">
      <div class="panel-heading">
        <p class="eyebrow">本地探索 · 周末变简单</p>
        <h2>一句话说说这周想怎么过</h2>
      </div>

      <label class="field text-field">
        <span>需求描述</span>
        <textarea
          v-model="form.raw_text"
          rows="6"
          placeholder="比如：周六下午带孩子出去玩，别太累，晚上吃清淡一点"
        />
      </label>

      <div class="quick-chip-row" aria-label="快捷记忆">
        <span>亲子短距离</span>
        <span>低卡晚餐</span>
        <span>避开排队</span>
      </div>
    </aside>

    <section class="settings-card condition-card">
      <div class="section-title compact">
        <h2>快速设置条件</h2>
        <small>可调整</small>
      </div>

      <label class="setting-row">
        <i>⏱</i>
        <span>时间</span>
        <input v-model="form.start_time" type="time" />
      </label>
      <label class="setting-row">
        <i>👥</i>
        <span>人数</span>
        <input v-model="form.party_size" type="number" min="1" max="12" />
      </label>
      <label class="setting-row">
        <i>⌖</i>
        <span>区域</span>
        <input v-model="form.location" type="text" />
      </label>
      <label class="setting-row">
        <i>◎</i>
        <span>距离</span>
        <input v-model="form.max_distance_km" type="number" min="1" max="50" />
        <b>km</b>
      </label>
      <label class="setting-row">
        <i>¥</i>
        <span>预算</span>
        <select v-model="form.budget_level">
          <option value="low">低预算</option>
          <option value="medium">中等预算</option>
          <option value="high">高预算</option>
        </select>
      </label>
    </section>

    <section class="memory-note home-memory">
      <strong>记忆</strong>
      <span>基于你过去的选择：偏好短距离亲子活动，不喜欢排队太久</span>
    </section>

    <button class="primary-action hero-action" type="button" :disabled="loading" @click="submit">
      <span>{{ loading ? '生成中' : '生成计划' }}</span>
    </button>

    <p v-if="error" class="error-text">{{ error }}</p>

    <section v-if="questions.length" class="clarify-box">
      <h2>补充一下偏好</h2>
      <div v-for="question in questions" :key="question.id" class="question-block">
        <p>{{ question.question }}</p>
        <div class="option-row">
          <button
            v-for="option in question.options"
            :key="option.value"
            type="button"
            @click="emit('answer', { question_id: question.id, value: option.value })"
          >
            {{ option.label }}
          </button>
        </div>
      </div>
    </section>

    <section v-if="parsedPreview" class="parsed-preview">
      <h2>已理解的信息</h2>
      <dl>
        <div>
          <dt>场景</dt>
          <dd>{{ sceneLabels[parsedPreview.scene_type] || parsedPreview.scene_type || '未识别' }}</dd>
        </div>
        <div>
          <dt>地点</dt>
          <dd>{{ parsedPreview.location || '待补充' }}</dd>
        </div>
        <div>
          <dt>偏好</dt>
          <dd>{{ (parsedPreview.activity_preferences || []).join(' / ') || '待补充' }}</dd>
        </div>
      </dl>
    </section>
  </section>
</template>
