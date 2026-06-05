<script setup>
const props = defineProps({
  steps: {
    type: Array,
    default: () => []
  },
  activeStepId: String
});

defineEmits(['step-click']);

const typeMeta = {
  transport: { icon: '车', label: '交通' },
  activity: { icon: '玩', label: '活动' },
  restaurant: { icon: '店', label: '餐饮' },
  meal: { icon: '餐', label: '正餐' },
  delivery: { icon: '送', label: '配送' },
  message: { icon: '信', label: '消息' }
};

function meta(type) {
  return typeMeta[type] || { icon: '•', label: type || '节点' };
}

function statusLabel(step) {
  if (step.status === 'done') return '已完成';
  if (step.status === 'failed') return '失败';
  if (step.status === 'confirmed') return '已确认';
  if (step.status === 'replaced') return '已替换';
  return '待确认';
}
</script>

<template>
  <section class="timeline-section">
    <div class="section-title">
      <p class="eyebrow">今天 14:00-19:00</p>
      <h2>行程节点</h2>
    </div>

    <div v-if="!props.steps.length" class="empty-state">
      输入需求后，这里会出现可确认的时间线。
    </div>

    <ol v-else class="timeline">
      <li v-for="step in props.steps" :key="step.step_id" :class="`type-${step.type}`">
        <button
          class="timeline-node"
          :class="{ active: step.step_id === activeStepId, [step.status]: true }"
          type="button"
          @click="$emit('step-click', step.step_id)"
        >
          <span class="node-icon">{{ meta(step.type).icon }}</span>
          <span class="node-main">
            <span class="node-kicker">
              {{ step.time }} · {{ meta(step.type).label }}
              <span class="node-status">{{ statusLabel(step) }}</span>
            </span>
            <strong>{{ step.title }}</strong>
            <small>{{ step.detail }}</small>
          </span>
          <span v-if="step.estimated_cost !== undefined" class="cost">¥{{ step.estimated_cost }}</span>
        </button>
      </li>
    </ol>
  </section>
</template>
