<script setup>
defineProps({
  step: Object,
  executionResult: Object
});

defineEmits(['confirm', 'replace', 'close']);
</script>

<template>
  <aside class="node-detail" :class="{ empty: !step }">
    <template v-if="step">
      <div class="detail-header">
        <div>
          <p class="eyebrow">节点详情</p>
          <h2>{{ step.title }}</h2>
        </div>
        <button class="icon-button" type="button" aria-label="关闭详情" @click="$emit('close')">×</button>
      </div>

      <div class="detail-meta">
        <span>{{ step.time }}</span>
        <span>{{ step.type }}</span>
        <span v-if="step.estimated_cost !== undefined">约 ¥{{ step.estimated_cost }}</span>
      </div>

      <p class="detail-copy">{{ step.detail }}</p>

      <section v-if="step.evidence" class="detail-block">
        <h3>推荐依据</h3>
        <p>{{ step.evidence }}</p>
      </section>

      <section v-if="step.risks?.length" class="detail-block risk-block">
        <h3>风险提示</h3>
        <p v-for="risk in step.risks" :key="risk.type">
          {{ risk.level }} · {{ risk.detail }}
        </p>
      </section>

      <section v-if="step.alternatives?.length" class="detail-block">
        <h3>备选</h3>
        <button
          v-for="alternative in step.alternatives"
          :key="alternative.poi_id || alternative.restaurant_id || alternative.title"
          class="alternative"
          type="button"
          @click="$emit('replace', step.step_id, alternative)"
        >
          <strong>{{ alternative.title }}</strong>
          <span>{{ alternative.reason }}</span>
        </button>
      </section>

      <section v-if="executionResult" class="detail-block">
        <h3>执行结果</h3>
        <p v-if="executionResult.status === 'success'">已完成：{{ executionResult.result?.detail || executionResult.action }}</p>
        <p v-else>{{ executionResult.error }}</p>
      </section>

      <div class="detail-actions">
        <button class="primary-action" type="button" @click="$emit('confirm', step.step_id)">
          确认节点
        </button>
      </div>
    </template>
    <template v-else>
      <p class="eyebrow">节点详情</p>
      <h2>选择一个节点</h2>
      <p>点击时间线里的任意节点查看推荐理由、风险和备选方案。</p>
    </template>
  </aside>
</template>
