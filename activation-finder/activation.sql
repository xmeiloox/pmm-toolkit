-- First look in SQL: retention for users who did each action in week one versus those who didn't.
-- Runs in SQLite on a table events(user_id, day, event). No train/test split or engagement check here;
-- activation_finder.py adds those. tests/ checks that both give the same counts on the sample.
WITH users AS (
  SELECT user_id,
         MAX(CASE WHEN day BETWEEN 28 AND 34 THEN 1 ELSE 0 END) AS retained
  FROM events GROUP BY user_id
),
did AS (
  SELECT DISTINCT user_id, event FROM events
  WHERE day < 7 AND event NOT IN ('signed_up', 'session')
),
actions AS (SELECT DISTINCT event FROM did)
SELECT a.event,
       COUNT(d.user_id)                                        AS doers,
       SUM(CASE WHEN d.user_id IS NOT NULL THEN u.retained END) AS doers_kept,
       COUNT(*) - COUNT(d.user_id)                             AS others,
       SUM(CASE WHEN d.user_id IS NULL THEN u.retained END)     AS others_kept
FROM actions a
CROSS JOIN users u
LEFT JOIN did d ON d.user_id = u.user_id AND d.event = a.event
GROUP BY a.event
ORDER BY a.event;
