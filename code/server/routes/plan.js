import express from 'express';
import { callAgent } from '../services/pythonAgentClient.js';
import { getPlanTask, restartPlanBackfill, startPlanBackfill } from '../services/planBackfillTasks.js';

export const planRouter = express.Router();

planRouter.post('/plan', async (req, res, next) => {
  try {
    const result = await callAgent('plan', req.body || {});
    if (result.status === 'ready' && result.plan_id) {
      result.background_task = startPlanBackfill(result, req.body || {});
    }
    res.json(result);
  } catch (error) {
    next(error);
  }
});

planRouter.post('/plan/node', async (req, res, next) => {
  try {
    const result = await callAgent('node', req.body || {});
    res.json(result);
  } catch (error) {
    next(error);
  }
});

planRouter.post('/plan/:id/clarification', async (req, res, next) => {
  try {
    const result = await callAgent('plan-clarification', {
      ...(req.body || {}),
      plan_id: req.params.id,
    });
    if (result.status === 'ready' && result.plan_id) {
      result.background_task = restartPlanBackfill(result, req.body || {});
    }
    res.json(result);
  } catch (error) {
    next(error);
  }
});

planRouter.post('/plan/select', async (req, res, next) => {
  try {
    const result = await callAgent('select', req.body || {});
    res.json(result);
  } catch (error) {
    if (error.stderr?.includes('NodeNotReadyError')) {
      res.status(409).json({ error: { code: 'NODE_NOT_READY', message: error.message, detail: error.stderr } });
      return;
    }
    next(error);
  }
});

planRouter.get('/plan/:id/tree', async (req, res, next) => {
  try {
    const result = await callAgent('tree', {
      plan_id: req.params.id,
      user_id: req.query.user_id,
      region: req.query.region,
      district: req.query.district,
      debug: req.query.debug === 'true',
      background_task: getPlanTask(req.params.id),
    });
    res.json(result);
  } catch (error) {
    next(error);
  }
});

planRouter.get('/plan/:id', async (req, res, next) => {
  try {
    const result = await callAgent('reevaluate', {
      plan_id: req.params.id,
      user_id: req.query.user_id,
      region: req.query.region,
      district: req.query.district,
      debug: req.query.debug === 'true',
    });
    if (result.status === 'not_found') {
      res.status(404).json({ error: { code: 'PLAN_NOT_FOUND', message: 'plan_id was not found' } });
      return;
    }
    res.json(result);
  } catch (error) {
    next(error);
  }
});
