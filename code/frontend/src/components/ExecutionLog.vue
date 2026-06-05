<script setup>
defineProps({
  results: {
    type: Array,
    default: () => []
  }
});
</script>

<template>
  <section class="execution-log">
    <div class="section-title compact">
      <p class="eyebrow">执行状态</p>
      <h2>执行日志</h2>
    </div>

    <p v-if="!results.length" class="muted">确认执行后，这里会显示预订、打车和消息发送状态。</p>

    <ul v-else>
      <li v-for="result in results" :key="`${result.step_id}-${result.action}`" :class="result.status">
        <strong>{{ result.action }}</strong>
        <span>{{ result.status === 'success' ? '成功' : '失败' }}</span>
        <p v-if="result.error">{{ result.error }}</p>
        <p v-if="result.fallback_suggested">
          备选：{{ result.fallback_suggested.title }}，{{ result.fallback_suggested.reason }}
        </p>
      </li>
    </ul>
  </section>
</template>
