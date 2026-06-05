<script setup>
defineProps({
  shareMessage: String,
  confirmedCount: {
    type: Number,
    default: 0
  },
  totalCount: {
    type: Number,
    default: 0
  },
  loading: Boolean,
  disabled: Boolean
});

defineEmits(['execute-all']);
</script>

<template>
  <section class="confirm-panel">
    <div>
      <p class="eyebrow">确认执行</p>
      <p class="share-message">{{ shareMessage || '生成计划后会出现可转发的安排摘要。' }}</p>
    </div>
    <div class="confirm-actions">
      <span>{{ confirmedCount }} / {{ totalCount }} 已确认</span>
      <button class="primary-action" type="button" :disabled="disabled || loading" @click="$emit('execute-all')">
        {{ loading ? '执行中' : '一键执行' }}
      </button>
    </div>
  </section>
</template>
