-- 20 research dimensions for the Pilot 100 subject chosen by Sylvain Lévy
-- (face-à-face Chine–États-Unis), 23 Dec 2026. Run once against the
-- production database. Idempotent on name (see UNIQUE constraint on
-- dimensions.name).
INSERT INTO dimensions (name, description) VALUES
  ('trade-and-tariffs', 'Tariff policy, trade deficits, and de-risking/decoupling measures between the US and China.'),
  ('tech-export-controls', 'Semiconductor and advanced-technology export controls and their effects on both economies.'),
  ('taiwan-strait-tensions', 'Military posture, diplomatic signaling, and crisis risk around Taiwan.'),
  ('south-china-sea', 'Territorial disputes, naval activity, and freedom-of-navigation operations in the South China Sea.'),
  ('ai-race', 'Competition in artificial intelligence capability, governance, and industrial policy.'),
  ('military-modernization', 'PLA modernization, US defense posture, and the regional balance of forces.'),
  ('currency-and-finance', 'Renminbi internationalization, dollar dominance, and financial decoupling.'),
  ('supply-chain-reshoring', 'Reshoring, friend-shoring, and the reconfiguration of global supply chains.'),
  ('multilateral-institutions', 'Strain on the WTO, IMF, UN and other multilateral bodies from US-China rivalry.'),
  ('alliance-structures', 'US alliance networks (Quad, AUKUS, NATO outreach) versus China''s partnerships.'),
  ('ideological-competition', 'Competing political/economic governance narratives (democracy vs. state capitalism).'),
  ('academic-and-scientific-exchange', 'Research collaboration, student exchange, and restrictions on scientific ties.'),
  ('energy-and-climate', 'Cooperation and competition on climate policy, critical minerals, and energy security.'),
  ('cyber-and-espionage', 'Cyber operations, intellectual-property disputes, and espionage allegations.'),
  ('domestic-politics-impact', 'How domestic politics in each country (elections, leadership) shapes the rivalry.'),
  ('middle-power-positioning', 'How third countries (EU, ASEAN, Global South) navigate the US-China rivalry.'),
  ('economic-growth-trajectories', 'Comparative GDP growth, demographic trends, and long-term economic trajectories.'),
  ('public-opinion-and-media', 'Public opinion trends and media framing of the rivalry in both countries.'),
  ('business-investment-flows', 'Foreign direct investment flows, corporate decoupling, and market access.'),
  ('scenario-and-forecasting', 'Expert forecasts and scenario analysis for the trajectory of the relationship.')
ON CONFLICT (name) DO UPDATE SET description = EXCLUDED.description;
