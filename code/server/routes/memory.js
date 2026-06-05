import express from 'express';
import { callAgent } from '../services/pythonAgentClient.js';

export const memoryRouter = express.Router();

function memoryPayload(req, extra = {}) {
  return {
    user_id: req.params.user_id,
    region: req.body?.region || req.query.region,
    district: req.body?.district || req.query.district,
    ...extra,
  };
}

memoryRouter.get('/memory/users/:user_id', async (req, res, next) => {
  try {
    const result = await callAgent('memory-profile', memoryPayload(req));
    res.json(result);
  } catch (error) {
    next(error);
  }
});

memoryRouter.get('/memory/users/:user_id/trips', async (req, res, next) => {
  try {
    const result = await callAgent('memory-trips', memoryPayload(req, {
      limit: req.query.limit,
    }));
    res.json(result);
  } catch (error) {
    next(error);
  }
});

memoryRouter.get('/memory/users/:user_id/trips/:plan_id', async (req, res, next) => {
  try {
    const result = await callAgent('memory-trip-detail', memoryPayload(req, {
      plan_id: req.params.plan_id,
    }));
    if (result.status === 'not_found') {
      res.status(404).json({ error: { code: 'TRIP_NOT_FOUND', message: 'plan_id was not found' } });
      return;
    }
    res.json(result);
  } catch (error) {
    next(error);
  }
});

memoryRouter.patch('/memory/users/:user_id/preferences', async (req, res, next) => {
  try {
    const result = await callAgent('memory-preferences', memoryPayload(req, {
      preferences: req.body?.preferences || {},
    }));
    res.json(result);
  } catch (error) {
    next(error);
  }
});

memoryRouter.patch('/memory/users/:user_id/style', async (req, res, next) => {
  try {
    const result = await callAgent('memory-style', memoryPayload(req, {
      style: req.body?.style || {},
    }));
    res.json(result);
  } catch (error) {
    next(error);
  }
});

memoryRouter.patch('/memory/users/:user_id/privacy', async (req, res, next) => {
  try {
    const result = await callAgent('memory-privacy', memoryPayload(req, {
      memory_paused: req.body?.memory_paused,
      local_only: req.body?.local_only,
    }));
    res.json(result);
  } catch (error) {
    next(error);
  }
});

memoryRouter.post('/memory/users/:user_id/onboarding', async (req, res, next) => {
  try {
    const result = await callAgent('memory-onboarding', memoryPayload(req, {
      answers: req.body?.answers || {},
    }));
    res.json(result);
  } catch (error) {
    next(error);
  }
});

memoryRouter.patch('/memory/users/:user_id/history/:history_id', async (req, res, next) => {
  try {
    const result = await callAgent('memory-history-update', memoryPayload(req, {
      history_id: req.params.history_id,
      text: req.body?.text || '',
    }));
    res.json(result);
  } catch (error) {
    next(error);
  }
});

memoryRouter.post('/memory/users/:user_id/history/:history_id/promote', async (req, res, next) => {
  try {
    const result = await callAgent('memory-history-promote', memoryPayload(req, {
      history_id: req.params.history_id,
    }));
    res.json(result);
  } catch (error) {
    next(error);
  }
});

memoryRouter.delete('/memory/users/:user_id/history/:history_id', async (req, res, next) => {
  try {
    const result = await callAgent('memory-history-delete', memoryPayload(req, {
      history_id: req.params.history_id,
    }));
    res.json(result);
  } catch (error) {
    next(error);
  }
});

memoryRouter.delete('/memory/users/:user_id/history', async (req, res, next) => {
  try {
    const result = await callAgent('memory-history-clear', memoryPayload(req, {
      scope: req.body?.scope,
    }));
    res.json(result);
  } catch (error) {
    next(error);
  }
});
