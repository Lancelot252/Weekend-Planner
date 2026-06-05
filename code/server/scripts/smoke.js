import { callAgent } from '../services/pythonAgentClient.js';

const user_id = 'u_smoke';
process.env.DEMO_USE_FAKE_LLM = 'true';

const summary = await callAgent('demo-mock-summary', {});
const plan = await callAgent('plan', {
  user_id,
  raw_text: '今天下午带孩子出门玩，要吃晚饭，预算中等，优先亲子活动和健康餐厅。',
  form_data: {
    location: '珠江新城',
    party_size: 3,
    start_time: '14:00',
  },
  region: 'guangzhou',
  district: 'tianhe',
});
if (!plan.plan_id || plan.tree?.status !== 'building') {
  throw new Error('smoke plan did not create an incremental plan task');
}

const generated = await callAgent('node', {
  user_id,
  plan_id: plan.plan_id,
  parent_node_id: 'n_root',
  region: 'guangzhou',
  district: 'tianhe',
});
const firstMainId = generated.tree?.main_node_ids?.[0];
if (!firstMainId) {
  throw new Error('smoke node generation did not append a main node');
}

const selection = await callAgent('select', {
  user_id,
  plan_id: plan.plan_id,
  parent_node_id: 'n_root',
  selected_child_index: 0,
  region: 'guangzhou',
  district: 'tianhe',
});
const execute = await callAgent('execute', {
  user_id,
  plan_id: plan.plan_id,
  candidate_id: firstMainId,
  confirmed_steps: (selection.timeline || []).map((step) => step.step_id),
  region: 'guangzhou',
  district: 'tianhe',
});

const reevaluate = await callAgent('reevaluate', {
  user_id,
  plan_id: plan.plan_id,
  region: 'guangzhou',
  district: 'tianhe',
});

const feedback = await callAgent('feedback', {
  user_id,
  plan_id: plan.plan_id,
  selected_candidate_id: firstMainId,
  user_action: 'selected',
  reward_detail: {
    accepted_first_choice: true,
    final_rating: 5,
  },
  region: 'guangzhou',
  district: 'tianhe',
});

console.log(
  JSON.stringify(
    {
      plan_status: plan.status,
      generated_main_nodes: generated.tree?.main_node_ids || [],
      selected_path: selection.selected_path,
      timeline_steps: selection.timeline?.length || 0,
      execute_status: execute.status,
      reevaluate_status: reevaluate.status,
      feedback_status: feedback.status,
      demo_mock_summary: summary,
    },
    null,
    2,
  ),
);
