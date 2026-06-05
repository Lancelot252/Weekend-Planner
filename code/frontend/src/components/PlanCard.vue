<script setup>
const props = defineProps({
  candidate: {
    type: Object,
    required: true
  },
  isSelected: Boolean,
  rank: {
    type: Number,
    required: true
  }
});

defineEmits(['select']);

const scoreLabels = {
  crowd_fit: '人群匹配',
  executability: '可执行性',
  distance_transport: '距离交通',
  time_flow: '节奏顺畅',
  surprise: '新鲜感'
};

function barWidth(value) {
  return `${Math.min(Number(value) * 3.35, 100)}%`;
}

function displayScore(value) {
  return `${Math.min(Math.round(Number(value) * 3.35), 99)}分`;
}

function totalCost(candidate) {
  return candidate.timeline?.reduce((sum, step) => sum + (Number(step.estimated_cost) || 0), 0) || 0;
}

function riskText() {
  return props.rank === 1 ? '风险低' : '可替换';
}
</script>

<template>
  <button
    class="plan-card"
    :class="{ selected: isSelected }"
    type="button"
    @click="$emit('select', candidate.candidate_id)"
  >
    <span class="rank">{{ rank === 1 ? '首推' : `方案 ${rank}` }}</span>
    <span class="score">{{ candidate.score }}分</span>
    <strong>{{ candidate.title }}</strong>
    <p>{{ candidate.summary || candidate.share_message }}</p>
    <div class="plan-meta">
      <span class="meta-price">约 ¥{{ totalCost(candidate) }}</span>
      <span>{{ candidate.timeline?.length || 0 }} 节点</span>
      <span :class="{ success: rank === 1 }">{{ riskText() }}</span>
    </div>
    <div class="score-bars">
      <span
        v-for="(value, key) in candidate.score_breakdown"
        :key="key"
        :style="{ '--bar': barWidth(value) }"
      >
        <b>{{ scoreLabels[key] || key }}</b>
        <i></i>
        <em>{{ displayScore(value) }}</em>
      </span>
    </div>
  </button>
</template>
