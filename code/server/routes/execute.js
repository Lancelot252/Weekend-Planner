import express from 'express';
import { callAgent } from '../services/pythonAgentClient.js';

export const executeRouter = express.Router();

executeRouter.post('/execute', async (req, res, next) => {
  try {
    const result = await callAgent('execute', req.body || {});
    res.json(result);
  } catch (error) {
    next(error);
  }
});

executeRouter.get('/execute/:id', async (req, res, next) => {
  try {
    const result = await callAgent('execute-status', {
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
